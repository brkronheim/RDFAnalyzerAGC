#!/usr/bin/env python3
"""Matched AGC branch-payload comparisons with per-branch validation."""
import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE.parent/"benchmarks"))
from agc_compare import digest
from worker_config import write_config
from benchmark_inputs import inspect_inputs, load_inputs, core_options
from benchmark_metrics import rates
from process_metrics import run_monitored

from benchmark_inputs import DEFAULT_CHUNKSIZE


def compare(reference, candidate):
    differences = []
    if reference["counts"] != candidate["counts"]:
        differences.append("input counts differ")
    if reference["moments"].keys() != candidate["moments"].keys():
        differences.append("branch inventories differ")
    for branch in reference["moments"].keys() & candidate["moments"].keys():
        left, right = reference["moments"][branch], candidate["moments"][branch]
        if len(left) != 4 or len(right) != 4 or not all(math.isfinite(v) for v in (*left, *right)):
            differences.append(f"{branch}: invalid/nonfinite moments")
            continue
        if left[0] != right[0]:
            differences.append(f"{branch}: element counts differ")
        # Signed sum tolerance also uses absolute sum to handle cancellation.
        tolerances = (0, 2e-12 * max(left[3], 1), 2e-12 * max(left[2], 1), 2e-12 * max(left[3], 1))
        for k in range(1, 4):
            if abs(left[k] - right[k]) > tolerances[k]:
                differences.append(f"{branch}: moment {k} differs")
    return {"equal": not differences, "differences": differences,
            "tolerance": "element counts exact; floating reductions absolute error <= 2e-12 times reference square/absolute sum (minimum scale 1)"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-list", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--backends", nargs="+", choices=("bare", "core", "python", "coffea"),
                        default=["bare", "core", "python", "coffea"])
    parser.add_argument("--recipes", nargs="+", choices=("4.1", "15", "25", "50"), default=["4.1", "15", "25", "50"])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--chunksize", type=int, default=DEFAULT_CHUNKSIZE)
    parser.add_argument("--cpu", default=str(min(os.sched_getaffinity(0))))
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--executable", type=Path, default=REPO/"build/analyses/AGC/rdf-agc-io")
    parser.add_argument("--module-dir", type=Path, default=REPO/"build/python")
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--remote-checksums", action="store_true")
    parser.add_argument("--core-option", action="append", default=[])
    args = parser.parse_args()
    if args.repeats < 1 or args.chunksize < 1 or len(args.backends) < 2 or any(len(set(v)) != len(v) for v in (args.backends, args.recipes)):
        parser.error("positive repeats/chunks, at least two backends, and unique backends/recipes required")
    options = core_options(args.core_option)
    recipes = json.loads((HERE/"recipes.json").read_text())
    branches = sorted({branch for recipe in args.recipes for branch in recipes["recipes"][recipe]})
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    items = load_inputs(manifest=args.input_list)
    validated = inspect_inputs(items, branches, checksums=args.remote_checksums)
    manifest = args.output/"inputs.json"
    manifest.write_text(json.dumps({"files": items}, indent=2))
    runtime = args.output/"runtime"
    runtime.mkdir()
    binary = runtime/"rdf-agc-io"
    shutil.copy2(args.executable, binary)
    module_dir = runtime/"python"
    module_dir.mkdir()
    for source in args.module_dir.glob("rdfanalyzer*.so"):
        shutil.copy2(source, module_dir/source.name)
    files = [item["url"] for item in items]
    if len({url.startswith("root://") for url in files}) != 1:
        raise ValueError("use one access method per comparison")
    info = {"complete": False, "created_utc": datetime.now(timezone.utc).isoformat(),
            "scope": "upstream AGC I/O branch recipes plus matched payload reduction; not zero-compute pure I/O",
            "recipes": recipes, "input": validated, "cpu": args.cpu, "chunksize": args.chunksize,
            "core_options": options, "runs": [], "summary": {},
            "executable_sha256": digest(binary), "module_sha256": {p.name: digest(p) for p in module_dir.glob("*.so")},
            "sources": {str(p.relative_to(REPO)): digest(p) for p in
                        [HERE/"compare.py", HERE/"worker.py", HERE/"kernels.py", HERE/"recipes.json",
                         HERE.parent/"src/io.cc", REPO/"core/python/rdfanalysis.py",
                         REPO/"core/python/bindings/python_bindings.cpp", HERE.parent/"benchmarks/process_metrics.py"]},
            "rate_definition": "all input events / whole-worker wall seconds / 1000",
            "read_metrics": "ROOT TFile global bytes/calls and Coffea Uproot metrics are different instrumentation boundaries; not wire bytes"}
    references = {}
    cases = [(recipe, backend) for recipe in args.recipes for backend in args.backends]
    for repeat in range(args.repeats):
        order = cases[repeat % len(cases):] + cases[:repeat % len(cases)]
        if repeat % 2:
            order.reverse()
        for recipe, backend in order:
            directory = args.output/f"r{repeat}-{recipe}-{backend}"
            directory.mkdir()
            result_path = directory/"result.json"
            if backend in ("bare", "core"):
                config = directory/"analysis.yaml"
                settings = dict(fileList=files, threads=1, enableSkim=False, saveFile=str(directory/"unused.root"),
                                  metaFile=str(directory/"metadata.root"), agcIoBranches=','.join(recipes['recipes'][recipe]),
                                  enableSystematics=False, enableCounters=False, batch=True)
                write_config({**settings, **options}, config)
                command = [str(binary), backend, str(config), str(result_path)]
            else:
                command = [str(args.python), str(HERE/"worker.py"), backend, "--input-list", str(manifest),
                           "--output", str(result_path), "--recipe", recipe, "--chunksize", str(args.chunksize)]
                if backend == "python":
                    for k, v in options.items():
                        command.extend(["--core-option", f"{k}={v}"])
            command = ["taskset", "-c", args.cpu, *command]
            env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1",
                       RDF_AGC_PYTHON_MODULE_DIR=str(module_dir))
            measured = run_monitored(command, directory, env, args.timeout)
            run = {**json.loads(result_path.read_text()), **measured, "recipe": recipe, "backend": backend,
                   "repeat": repeat, "command": command}
            run.update(rates(run))
            if run["counts"]["input"] != validated["total_entries"]:
                raise RuntimeError("worker input count differs from validated files")
            if backend != "coffea" and run["event_loops"] != 1:
                raise RuntimeError("expected one RDF event loop")
            if backend == "coffea" and sum(int(k)*v for k, v in run["chunk_entries"].items()) != validated["total_entries"]:
                raise RuntimeError("Coffea chunks do not cover inputs")
            references.setdefault(recipe, run)
            run["comparison"] = compare(references[recipe], run)
            info["runs"].append(run)
            if not run["comparison"]["equal"]:
                (args.output/"results.json").write_text(json.dumps(info, indent=2))
                raise RuntimeError(f"payload differs: {run['comparison']}")
            for label, name in cases:
                selected = [r for r in info["runs"] if r["recipe"] == label and r["backend"] == name]
                if not selected:
                    continue
                info["summary"][f"{label}/{name}"] = {
                    **{k: statistics.median(r[k] for r in selected) for k in
                       ("throughput_khz", "execute_throughput_khz", "wall_s", "aggregate_cpu_s", "sampled_tree_peak_rss_mib")},
                    "runs": len(selected), "min_khz": min(r["throughput_khz"] for r in selected),
                    "max_khz": max(r["throughput_khz"] for r in selected)}
            (args.output/"results.json").write_text(json.dumps(info, indent=2))
            write_report(info, args.output/"README.md")
            print(f"{repeat} recipe={recipe} {backend}: {run['throughput_khz']:.2f} kHz; validated", flush=True)
    info["complete"] = True
    (args.output/"results.json").write_text(json.dumps(info, indent=2))
    write_report(info, args.output/"README.md")


def write_report(info, path):
    lines = ["# AGC branch-payload comparison", "", f"Complete: {info['complete']}", "",
             info["scope"], "Recipe labels are not measured percentages. All input events are counted.",
             "Moments: element count, signed sum, squared sum, absolute sum for every requested branch.", "",
             "| Recipe | Backend | Runs | Whole-worker kHz | Range kHz | Execute kHz | Sampled tree RSS MiB |",
             "|---|---|---:|---:|---:|---:|---:|"]
    for key, row in info["summary"].items():
        recipe, backend = key.split("/")
        lines.append(f"| {recipe} | {backend} | {row['runs']} | {row['throughput_khz']:.2f} | "
                     f"{row['min_khz']:.2f}–{row['max_khz']:.2f} | {row['execute_throughput_khz']:.2f} | "
                     f"{row['sampled_tree_peak_rss_mib']:.0f} |")
    lines.extend(["", "Full branch inventories, moments, reader metrics, hashes and commands: `results.json`.",
                  "Read metrics have different instrumentation boundaries and are not wire traffic.",
                  "NFS paths are pre-read for checksums; caches and shared-host load are uncontrolled.", ""])
    path.write_text("\n".join(lines))


if __name__ == "__main__":
    main()
