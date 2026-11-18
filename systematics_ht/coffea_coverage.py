#!/usr/bin/env python3
"""Genuine HT10 Coffea Runner with exact file/range coverage; describe by default.

Physics is delegated to the existing accepted HT10 ProcessorABC. This new reader
metadata path needs its own fixture/replay acceptance; it changes no frozen run.
"""
import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent


def exact_coverage(items, chunks):
    expected = {item["url"]: item["entries"] for item in items}
    if len(expected) != len(items):
        raise ValueError("exact range coverage requires distinct occurrence URLs")
    observed = {name: [] for name in expected}
    for chunk in chunks:
        filename = chunk.get("filename")
        start, stop, entries = chunk.get("start"), chunk.get("stop"), chunk.get("entries")
        if filename not in observed or any(type(value) is not int for value in (start, stop, entries)):
            raise ValueError("unknown file or invalid chunk boundary types")
        if start < 0 or stop <= start or entries != stop - start or stop > expected[filename]:
            raise ValueError("invalid chunk interval/length")
        observed[filename].append((start, stop))
    for filename, ranges in observed.items():
        offset = 0
        for start, stop in sorted(ranges):
            if start != offset:
                raise ValueError("chunk gap/overlap: " + filename)
            offset = stop
        if offset != expected[filename]:
            raise ValueError("incomplete chunk coverage: " + filename)
    return dict(complete=True, files=len(items), chunks=len(chunks), entries=sum(expected.values()))


def _physics_module():
    benchmark = HERE.parent / "benchmarks"
    sys.path.insert(0, str(benchmark))
    path = benchmark / "ht_systematics_coffea.py"
    spec = importlib.util.spec_from_file_location("accepted_ht10_coffea_physics", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def process_with_ranges(inner, events):
    """Reader metadata wrapper, independently testable with stdlib fake events."""
    metadata = events.metadata
    chunk = dict(filename=metadata["filename"], start=int(metadata["entrystart"]),
                 stop=int(metadata["entrystop"]), entries=len(events))
    if chunk["stop"] - chunk["start"] != chunk["entries"]:
        raise ValueError("actual Runner metadata/event length differs")
    result = inner.process(events)
    result["actual_chunks"] = [chunk]
    return result


def run(args):
    if args.chunksize < 500000:
        raise ValueError("requested chunks must be at least500000")
    if args.output.exists() or not args.output.parent.is_dir():
        raise ValueError("fresh output with an existing parent directory required")
    if args.cpu not in os.sched_getaffinity(0):
        raise ValueError("requested CPU is outside the allowed affinity")
    os.sched_setaffinity(0, {args.cpu})
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS"):
        os.environ[name] = "1"
    physics = _physics_module()
    from benchmark_inputs import load_inputs, uproot_options
    items = load_inputs(manifest=args.input_list)
    manifest = json.loads(args.input_list.read_text())
    declared = manifest["files"]
    if [item["url"] for item in items] != [item["url"] for item in declared]:
        raise ValueError("normalized URLs differ; use a canonical manifest or validated agc-file-replay-v1 aliases")
    if any("://" in item["url"] for item in items):
        raise ValueError("this finite local correctness reader does not support remote URLs")
    specification = json.loads((HERE / "contract.json").read_text())
    contract_hash = hashlib.sha256(json.dumps(specification, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if tuple(specification["labels"]) != physics.LABELS:
        raise ValueError("shared physics labels differ")
    started = time.perf_counter()
    if importlib.metadata.version("coffea") != "2026.9.0":
        raise ValueError("pinned modern Coffea2026.9.0 required")
    from coffea import processor
    from coffea.nanoevents import NanoAODSchema
    import uproot
    NanoAODSchema.warn_missing_crossrefs = False
    inner = physics.processor_instance()

    class CoverageProcessor(processor.ProcessorABC):
        def process(self, events):
            return process_with_ranges(inner, events)

        def postprocess(self, accumulator):
            return inner.postprocess(accumulator)

    runner = processor.Runner(executor=processor.IterativeExecutor(), schema=NanoAODSchema,
                              chunksize=args.chunksize, savemetrics=True)
    options = dict(uproot_options(items[0]["url"]),
                   decompression_executor=uproot.source.futures.TrivialExecutor(),
                   interpretation_executor=uproot.source.futures.TrivialExecutor())
    ready = time.perf_counter()
    result, metrics = runner({"agc": [item["url"] for item in items]}, CoverageProcessor(),
                             treename="Events", uproot_options=options)
    executed = time.perf_counter()
    coverage = exact_coverage(items, result["actual_chunks"])
    if coverage["entries"] != result["counts"]["input"]:
        raise ValueError("observed count differs from exact occurrence coverage")
    payload = dict(schema="agc-4j1b-systematics-result-v1", backend="coffea",
        contract_sha256=contract_hash, counts=result["counts"], bookkeeping=result["bookkeeping"],
        histograms={"4j1b/" + label: dict(sumw=result["histograms"][label].values(flow=True).tolist(),
                         sumw2=result["histograms"][label].variances(flow=True).tolist()) for label in physics.LABELS},
        input_manifest_sha256=hashlib.sha256(args.input_list.read_bytes()).hexdigest(),
        input_urls=[item["url"] for item in items], requested_chunksize=args.chunksize,
        actual_chunks=result["actual_chunks"], chunk_coverage=coverage,
        chunk_entries=result["chunk_entries"], setup_s=ready-started, execute_s=executed-ready,
        execute_khz=result["counts"]["input"] / (executed-ready) / 1000.0,
        input_passes=1, complete=True,
        packages={name: importlib.metadata.version(name) for name in ("coffea", "awkward", "numpy", "hist", "uproot")},
        modules={name: sys.modules[name].__file__ for name in ("coffea", "awkward", "numpy", "uproot")},
        source_sha256={str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in (
            HERE / "coffea_coverage.py", HERE / "contract.json", Path(physics.__file__),
            HERE.parent / "benchmarks/benchmark_inputs.py", HERE.parent / "benchmarks/replay_inputs.py")},
        metrics={key: value for key, value in metrics.items() if type(value) in (int, float) and math.isfinite(value)},
        scope="one genuine Runner/accepted HT10 ProcessorABC plus actual filename/start/stop audit; no real-file/sustained acceptance",
        accepted_for_timing=False)
    with args.output.open("x") as stream:
        json.dump(payload, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--mode", choices=("describe", "run"), default="describe")
    parser.add_argument("--input-list", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--chunksize", type=int, default=1000000)
    parser.add_argument("--cpu", type=int, default=82)
    args = parser.parse_args()
    if args.mode == "describe":
        print(json.dumps(dict(scope="source-only describe; no framework/data imports",
            actual_range_coverage_implemented=True, reader_path_fixture_accepted=False,
            replay="existing load_inputs validates agc-file-replay-v1 and preserves its alias names",
            ordinary_symlink_limit="untagged manifest normalization may differ; execution rejects changed URLs"), indent=2))
        return 0
    if args.input_list is None or args.output is None or args.chunksize < 500000:
        parser.error("run requires input/output and requested chunks>=500k")
    run(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
