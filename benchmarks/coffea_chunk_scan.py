#!/usr/bin/env python3
"""Scan Coffea chunks on fixed inputs, with one untimed validation pass."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time

from agc_compare import BRANCHES, compare, digest
from benchmark_inputs import inspect_inputs, load_inputs
from benchmark_metrics import rates, summarize


def write_report(info, path):
    lines = ["# Coffea chunk-size scan", "",
             "Status: " + ("complete" if info["complete"] else "running; available points are preliminary"), "",
             "Primary rate uses all input events divided by whole-process wall time, in kHz.",
             "Execution rate includes I/O and backend execution but excludes import/setup.", "",
             "| Requested chunk | Runs | Whole-process kHz | Execute kHz | Wall s | Peak RSS MiB |",
             "|---:|---:|---:|---:|---:|---:|"]
    for size in sorted(info["summary"], key=int):
        row = info["summary"][size]
        count = sum(run["chunksize"] == int(size) for run in info["runs"])
        lines.append(f"| {size} | {count} | {row['throughput_khz']:.2f} | "
                     f"{row['execute_throughput_khz']:.2f} | {row['wall_s']:.3f} | {row['peak_rss_mib']:.1f} |")
    lines.extend(["", "Actual per-chunk entry counts, commands, package versions, CPU time and",
                  "output-equivalence checks are preserved in `results.json` and worker logs.", ""])
    path.write_text("\n".join(lines))


def wait_for_result(path, timeout):
    deadline = time.monotonic() + timeout
    while True:
        if path.exists():
            try:
                payload = json.loads(path.read_text())
            except json.JSONDecodeError:
                payload = {}
            if payload.get("comparisons") and "medians" in payload:
                if not all(item["equal"] for item in payload["comparisons"]):
                    raise RuntimeError(f"reference benchmark failed validation: {path}")
                return payload
        if time.monotonic() >= deadline:
            raise TimeoutError(f"reference benchmark did not finish: {path}")
        time.sleep(5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-list", type=Path, required=True)
    parser.add_argument("--reference-results", type=Path, required=True,
                        help="validated four-backend result JSON for identical inputs")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--coffea-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--chunksizes", nargs="+", type=int, default=[500000, 1000000, 2000000])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--cpu", default=str(min(os.sched_getaffinity(0))))
    parser.add_argument("--timeout", type=int, default=3600)
    parser.add_argument("--wait-timeout", type=int, default=3600)
    args = parser.parse_args()
    if args.repeats < 1 or min(args.chunksizes) < 1 or len(set(args.chunksizes)) != len(args.chunksizes):
        parser.error("positive repetitions and unique positive chunk sizes required")
    args.output.mkdir(parents=True, exist_ok=False)
    print("Waiting for the reference benchmark to finish before using its CPU/input location", flush=True)
    reference = wait_for_result(args.reference_results, args.wait_timeout)
    print("Validating inputs once, outside all timed scan points", flush=True)
    items = load_inputs(manifest=args.input_list)
    inputs = inspect_inputs(items, BRANCHES, checksums=True)
    original = reference["input"]["files"]
    if len(original) != len(inputs["files"]):
        raise ValueError("reference input list length differs")
    for first, current in zip(original, inputs["files"]):
        for field in ("url", "bytes", "entries", "adler32"):
            if first[field] != current[field]:
                raise ValueError(f"reference {field} differs: {current['url']}")
    manifest = args.output.resolve() / "inputs.json"
    manifest.write_text(json.dumps({"files": items}, indent=2))
    worker = Path(__file__).with_name("agc_compare.py")
    plan = []
    order = list(args.chunksizes)
    random.Random(1741).shuffle(order)
    for repeat in range(args.repeats):
        shifted = order[repeat % len(order):] + order[:repeat % len(order)]
        plan.extend((repeat, size) for size in (shifted if repeat % 2 == 0 else shifted[::-1]))
    info = {"schema_version": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
            "reference_results": str(args.reference_results), "reference_sha256": digest(args.reference_results),
            "input": inputs, "cpu_affinity": args.cpu, "worker_sha256": digest(worker),
            "chunk_sizes_are_requested": True, "actual_chunk_sizes": "recorded in each worker's chunk_entries",
            "rate_definition": reference.get("rate_definition", "input events / process wall seconds / 1000"),
            "order": plan, "runs": []}
    states = {item["url"]: (Path(item["url"]).stat().st_size, Path(item["url"]).stat().st_mtime_ns)
              for item in items if not item["url"].startswith("root://")}
    for repeat, size in plan:
        for url, state in states.items():
            stat = Path(url).stat()
            if (stat.st_size, stat.st_mtime_ns) != state:
                raise ValueError(f"local input changed during scan: {url}")
        directory = args.output / f"r{repeat}-chunk{size}"
        directory.mkdir()
        output = directory / "result.json"
        command = ["taskset", "-c", args.cpu, str(args.coffea_python), str(worker), "coffea-worker",
                   "--input-list", str(manifest), "--output", str(output), "--chunksize", str(size)]
        env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
        started = time.perf_counter()
        with open(directory / "stdout.log", "w") as stdout, open(directory / "stderr.log", "w") as stderr:
            subprocess.run(command, env=env, stdout=stdout, stderr=stderr, timeout=args.timeout, check=True)
        payload = json.loads(output.read_text())
        run = {**payload, "backend": "coffea", "chunksize": size, "repeat": repeat,
               "wall_s": time.perf_counter() - started, "command": command}
        run.update(rates(run))
        run["comparison"] = compare(reference["runs"][0], run)
        info["runs"].append(run)
        info["summary"] = {str(chunk): summarize([r for r in info["runs"] if r["chunksize"] == chunk])
                           for chunk in args.chunksizes if any(r["chunksize"] == chunk for r in info["runs"])}
        info["complete"] = len(info["runs"]) == len(plan)
        (args.output / "results.json").write_text(json.dumps(info, indent=2))
        write_report(info, args.output / "README.md")
        if not run["comparison"]["equal"]:
            raise RuntimeError("scan output differs from the validated benchmark reference")
        print(f"chunk={size} repeat={repeat}: {run['throughput_khz']:.2f} kHz, "
              f"execute={run['execute_throughput_khz']:.2f} kHz, RSS={run['peak_rss_mib']:.1f} MiB", flush=True)
    best = min(info["summary"], key=lambda size: info["summary"][size]["wall_s"])
    info["best_measured_chunksize"] = int(best)
    (args.output / "results.json").write_text(json.dumps(info, indent=2))
    print(f"Best measured chunk size: {best}; {info['summary'][best]['throughput_khz']:.2f} kHz", flush=True)


if __name__ == "__main__":
    main()
