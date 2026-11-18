#!/usr/bin/env python3
"""Consume AGC recipe payloads and reduce count/sum/square/absolute moments."""
import argparse
import json
import os
from pathlib import Path
import resource
import sys
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE.parent/"benchmarks"))
from benchmark_inputs import load_inputs, uproot_options
import kernels

from benchmark_inputs import DEFAULT_CHUNKSIZE


def python_worker(args, files, branches):
    import ROOT
    sys.path.insert(0, str(REPO/"core/python"))
    sys.path.insert(0, os.environ.get("RDF_AGC_PYTHON_MODULE_DIR", str(REPO/"build/python")))
    from rdfanalysis import Analysis, AnalysisConfig
    analysis = Analysis(AnalysisConfig(files=files, output=str(args.output.parent/"unused.root"),
        skim=False, systematics=False, options={"batch": "true", "metaFile": str(args.output.parent/"metadata.root"),
                                              **dict(x.split("=", 1) for x in args.core_option)}))
    analysis.count("input")
    for branch in branches:
        column = "__io_" + branch
        analysis.define_numba(column, kernels.moments, [branch], return_type="RVec<double>", nominal=True)
        for k in range(4):
            name = column + "_" + str(k)
            analysis.project(name, column, k, nominal=True)
            analysis.sum(name, name)
    booked = time.perf_counter()
    analysis.run()
    executed = time.perf_counter()
    result = {"moments": {b: [analysis.sums[f"__io_{b}_{k}"] for k in range(4)] for b in branches},
              "counts": analysis.counts, "execute_s": executed - booked,
              "event_loops": analysis.native.event_loops, "compilation": analysis.compilation_stats,
              "root_file_bytes_read": int(ROOT.TFile.GetFileBytesRead()),
              "root_file_read_calls": int(ROOT.TFile.GetFileReadCalls())}
    return result


def coffea_worker(args, files, branches):
    import awkward as ak
    import numba
    from coffea import processor
    from coffea.nanoevents import NanoAODSchema
    NanoAODSchema.warn_missing_crossrefs = False
    ak.numba.register_and_check()
    reduction = numba.njit(kernels.jagged_moments)

    class Payload(processor.ProcessorABC):
        def process(self, events):
            payload = {}
            for branch in branches:
                collection, separator, field = branch.partition("_")
                array = events[collection][field] if separator else events[branch]
                array = ak.materialize(array)
                payload[branch] = reduction(array)
            return {"moments": payload, "counts": {"input": len(events)},
                    "chunk_entries": {str(len(events)): 1}}

        def postprocess(self, accumulator):
            return accumulator

    booked = time.perf_counter()
    runner = processor.Runner(processor.IterativeExecutor(status=False), schema=NanoAODSchema,
                              chunksize=args.chunksize, savemetrics=True)
    result, metrics = runner({"agc": files}, Payload(), treename="Events", uproot_options=uproot_options(files[0]))
    executed = time.perf_counter()
    result["moments"] = {b: values.tolist() for b, values in result["moments"].items()}
    return {**result, "execute_s": executed - booked,
            "metrics": {k: v for k, v in metrics.items() if isinstance(v, (float, int))},
            "packages": {name: __import__("importlib.metadata", fromlist=["version"]).version(name)
                         for name in ("coffea", "numba", "awkward", "uproot")}}


def main():
    started = time.perf_counter()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", choices=("python", "coffea"))
    parser.add_argument("--input-list", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--recipe", choices=("4.1", "15", "25", "50"), required=True)
    parser.add_argument("--chunksize", type=int, default=DEFAULT_CHUNKSIZE)
    parser.add_argument("--core-option", action="append", default=[])
    args = parser.parse_args()
    if args.chunksize < 1:
        parser.error("positive chunksize required")
    from benchmark_inputs import core_options
    core_options(args.core_option)
    branches = json.loads((HERE/"recipes.json").read_text())["recipes"][args.recipe]
    files = [item["url"] for item in load_inputs(manifest=args.input_list)]
    if len({url.startswith("root://") for url in files}) != 1:
        raise ValueError("use a single input access method per comparison")
    result = (python_worker if args.backend == "python" else coffea_worker)(args, files, branches)
    result.update(backend=args.backend, recipe=args.recipe,
                  setup_s=time.perf_counter() - started - result["execute_s"],
                  cpu_s=time.process_time(), peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
    args.output.write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
