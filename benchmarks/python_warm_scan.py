#!/usr/bin/env python3
"""Diagnose Python startup amortization with repeated validated graphs per worker."""
import argparse
import json
import os
import sys
from pathlib import Path
import shutil
import statistics

from agc_compare import ANALYSIS, REPO, BRANCHES, compare, digest
from benchmark_inputs import inspect_inputs, load_inputs
from process_metrics import run_monitored


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", type=Path, required=True, help="a completed agc_compare suite with frozen modules")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cpu", required=True)
    parser.add_argument("--graphs", type=int, default=4)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    args = parser.parse_args()
    if args.graphs < 2 or args.repeats < 1:
        parser.error("at least two graphs and positive repetitions required")
    reference = json.loads((args.suite/"results.json").read_text())
    if not reference.get("comparisons") or not all(x["equal"] for x in reference["comparisons"]):
        raise ValueError("reference suite must be complete and validated")
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    inputs = load_inputs(manifest=args.suite/"inputs.json")
    validated = inspect_inputs(inputs, BRANCHES, checksums=True)
    for a, b in zip(reference["input"]["files"], validated["files"], strict=True):
        for key in ("url", "sha256", "entries", "bytes", "adler32"):
            if key in a and a[key] != b.get(key):
                raise ValueError(f"input changed: {key}")
    runtime = args.output/"runtime/python"
    shutil.copytree(args.suite/"runtime/python", runtime)
    info = {"complete": False, "scope": "persistent-process reuse diagnostic; several full input passes per worker",
            "graphs_per_worker": args.graphs, "threads": reference["threads"], "cpu": args.cpu,
            "input": validated, "reference_suite_sha256": digest(args.suite/"results.json"),
            "source_sha256": digest(ANALYSIS/"python/analysis.py"),
            "module_sha256": {p.name: digest(p) for p in runtime.glob("*.so")}, "runs": []}
    for repeat in range(args.repeats):
        directory = args.output/f"r{repeat}"
        directory.mkdir()
        command = ["taskset", "-c", args.cpu, str(args.python), str(ANALYSIS/"python/analysis.py"),
                   "--input-list", str((args.suite/"inputs.json").resolve()), "--output", str(directory/"result.json"),
                   "--threads", str(reference["threads"]), "--repeat-in-process", str(args.graphs)]
        for key, value in reference["core_reader_options"].items():
            command.extend(["--core-option", f"{key}={value}"])
        measured = run_monitored(command, directory,
            dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1",
                 RDF_AGC_PYTHON_MODULE_DIR=str(runtime)), timeout=1800)
        result = json.loads((directory/"result.json").read_text())
        check = compare(reference["runs"][0], result)
        if not check["equal"] or len(result["warm_runs"]) != args.graphs-1:
            raise RuntimeError("persistent-worker output differs")
        if any(r["event_loops"] != 1 or not r["comparison"]["equal"] for r in result["warm_runs"]):
            raise RuntimeError("warm graph output/loop contract failed")
        info["runs"].append({**result, **measured, "comparison": check, "command": command,
                             "amortized_throughput_khz": args.graphs*validated["total_entries"]/measured["wall_s"]/1000})
        (args.output/"results.json").write_text(json.dumps(info, indent=2))
    info["medians"] = {"amortized_whole_worker_khz": statistics.median(r["amortized_throughput_khz"] for r in info["runs"]),
                       "cold_graph_khz": statistics.median(r["graph_throughput_khz"] for r in info["runs"]),
                       "warm_graph_khz": statistics.median(w["graph_throughput_khz"] for r in info["runs"] for w in r["warm_runs"]),
                       "warm_setup_s": statistics.median(w["setup_s"] for r in info["runs"] for w in r["warm_runs"])}
    info["complete"] = True
    (args.output/"results.json").write_text(json.dumps(info, indent=2))
    print(json.dumps(info["medians"], indent=2))


if __name__ == "__main__":
    main()
