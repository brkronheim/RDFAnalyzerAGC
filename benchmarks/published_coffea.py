#!/usr/bin/env python3
"""Run pinned upstream Coffea physics through virtual arrays or the calver Dask graph."""
import argparse
import ast
from importlib.metadata import version
import json
from pathlib import Path
import os
import subprocess
import time

from benchmark_inputs import uproot_options
from upstream_ttbar import upstream_processor

CALVER = "803e59b29785097f943e4320b52973c9142c64ba"


def load_calver(checkout):
    """Extract the original lazy functions without executing the demo's notebook cells."""
    revision = subprocess.check_output(["git", "-C", checkout, "rev-parse", "HEAD"], text=True).strip()
    if revision != CALVER or subprocess.check_output(["git", "-C", checkout, "diff", "HEAD", "--"]).strip():
        raise ValueError("expected a clean pinned calver checkout")

    import awkward as ak
    from coffea.analysis_tools import PackedSelection
    import correctionlib
    import dask_awkward as dak
    import hist.dask
    import numpy as np

    namespace = dict(ak=ak, dak=dak, hist=hist, np=np, PackedSelection=PackedSelection,
                     B_TAG_THRESHOLD=0.5,
                     cset=correctionlib.CorrectionSet.from_file(str(checkout / "corrections.json")))
    systematics = checkout / "utils/systematics.py"
    exec(compile(systematics.read_bytes(), str(systematics), "exec"), namespace)
    script = checkout / "agc-coffea-2024.py"
    tree = ast.parse(script.read_bytes())
    names = {"object_selection", "region_selection", "calculate_m_reco_top", "create_histograms"}
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    if {node.name for node in functions} != names:
        raise ValueError("missing calver source functions")
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(script), "exec"), namespace)
    return namespace["create_histograms"]


def virtual(args, sample, files):
    import awkward as ak
    from coffea.nanoevents import NanoAODSchema, NanoEventsFactory
    import uproot

    analysis = upstream_processor(args.reference, inference=args.inference)
    NanoAODSchema.warn_missing_crossrefs = False
    acquired = time.monotonic()
    bank, receipts = {}, []
    for item in files:
        url, tree = item["url"], item.get("tree", "Events")
        with uproot.open(url, **uproot_options(url), object_cache=None, array_cache=None) as source:
            events_count = source[tree].num_entries
            if events_count != item["expected_entries"]:
                raise ValueError(f"unexpected entry count for {url}")
            for lo in range(0, events_count, args.chunksize):
                hi = min(lo + args.chunksize, events_count)
                events = NanoEventsFactory.from_root(source, treepath=tree, mode="virtual", schemaclass=NanoAODSchema,
                                                    entry_start=lo, entry_stop=hi, metadata=sample).events()
                payload = analysis.process(events)
                result = dict(payload["hist_dict"])
                if args.inference:
                    result.update(payload["ml_hist_dict"])
                if payload["nevents"][sample["dataset"]] != hi - lo or ak.backend(events) != "cpu":
                    raise ValueError("unexpected virtual array range")
                for key, histogram in result.items():
                    bank[key] = bank[key] + histogram if key in bank else histogram
            io = source.file.source
            receipts.append(dict(url=url, first_entry=0, stop_entry=events_count,
                                 bytes_requested=io.num_requested_bytes,
                                 requests=io.num_requests, chunks=io.num_requested_chunks))
    return bank, receipts, {"setup_s": acquired - args.start, "execute_s": time.monotonic() - acquired}


def lazy(args, sample, files):
    import dask
    import dask_awkward as dak
    from coffea.nanoevents import NanoAODSchema, NanoEventsFactory

    create_histograms = load_calver(args.calver)
    NanoAODSchema.warn_missing_crossrefs = False
    graphs, counts = [], []
    # One source collection per file supports observed file-level coverage.
    for item in files:
        url = item["url"]
        length = item["expected_entries"]
        steps = [[lo, min(lo + args.chunksize, length)] for lo in range(0, length, args.chunksize)]
        events = NanoEventsFactory.from_root(
            {url: {"object_path": item.get("tree", "Events"), "steps": steps}},
            mode="dask", schemaclass=NanoAODSchema, metadata=sample,
            uproot_options=uproot_options(url),
        ).events()
        graphs.append(create_histograms(events))
        # Shape touches provide input counts and do not require an additional value buffer.
        counts.append(dak.num(events, axis=0))

    necessary = dak.report_necessary_columns([h for bank in graphs for h in bank.values()] + counts)
    acquired = time.monotonic()
    computed, observed = dask.compute(graphs, counts, scheduler="threads", num_workers=args.workers)
    finished = time.monotonic()
    bank, receipts = {}, []
    for item, histograms, entries in zip(files, computed, observed, strict=True):
        if entries != item["expected_entries"]:
            raise ValueError(f"unexpected entry count for {item['url']}: {entries}")
        receipts.append(dict(url=item["url"], first_entry=0, stop_entry=int(entries)))
        for key, histogram in histograms.items():
            bank[key] = bank[key] + histogram if key in bank else histogram
    metrics = {"setup_s": acquired - args.start, "execute_s": finished - acquired,
               "necessary_columns": {str(key): sorted(value) for key, value in necessary.items() if value}}
    return bank, receipts, metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("virtual", "dask"), required=True)
    parser.add_argument("--input-list", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--calver", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--process", default="ttbar")
    parser.add_argument("--variation", default="nominal")
    parser.add_argument("--cross-section", type=float, required=True)
    parser.add_argument("--normalization-entries", type=int, required=True)
    parser.add_argument("--chunksize", type=int, default=500_000)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--inference", action="store_true", help="pinned v2.0.0 upstream XGBoost jet assignment")
    args = parser.parse_args()
    args.start = time.monotonic()
    if args.mode == "dask" and (args.calver is None or args.inference):
        parser.error("Dask requires --calver and covers the reconstruction templates")
    if args.workers < 1 or args.workers > len(os.sched_getaffinity(0)) or args.chunksize < 1:
        parser.error("worker count must fit the CPU allocation and chunk size must be positive")
    manifest = json.loads(args.input_list.read_text())
    files = manifest["files"] if isinstance(manifest, dict) else manifest
    if not files or len({item["url"] for item in files}) != len(files):
        raise ValueError("input inventory must be nonempty and unique")
    if not 0 < sum(item["expected_entries"] for item in files) <= args.normalization_entries:
        raise ValueError("input must fit the normalization sample")
    for item in files:
        if (item.get("process", args.process), item.get("variation", args.variation)) != (args.process, args.variation):
            raise ValueError("mixed normalization group")
    sample = dict(dataset=f"{args.process}__{args.variation}", process=args.process,
                  process_label=args.process, variation=args.variation,
                  xsec=args.cross_section, nevts=args.normalization_entries)
    worker = virtual if args.mode == "virtual" else lazy
    bank, receipts, phases = worker(args, sample, files)
    histograms = {}
    for region, histogram in bank.items():
        for label in histogram.axes["variation"]:
            slice_ = histogram[{"process": args.process, "variation": label}]
            histograms[f"{region}/{label}"] = dict(sumw=slice_.values(flow=True).tolist(),
                                                  sumw2=slice_.variances(flow=True).tolist(),
                                                  edges=slice_.axes[0].edges.tolist())
    packages = ["coffea", "awkward", "uproot", "xrootd", "hist", "correctionlib"]
    if args.inference:
        packages.append("xgboost-cpu")
    if args.mode == "dask":
        packages += ["dask", "dask-awkward", "dask-histogram", "fsspec-xrootd", "boost-histogram", "numpy"]
    payload = dict(mode=args.mode, inference=args.inference, sample=sample, phases=phases,
                   receipts=receipts, histograms=histograms, versions={name: version(name) for name in packages})
    with args.output.open("x") as stream:
        json.dump(payload, stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
