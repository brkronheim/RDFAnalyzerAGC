#!/usr/bin/env python3
"""Collect validated CERN scan outputs; label partial data until both scans finish."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import statistics
import time

from agc_compare import compare, digest


def atomic_write(path, value):
    temporary = path.with_name(path.name+f".{os.getpid()}.tmp")
    temporary.write_text(value)
    temporary.replace(path)


def collect(args):
    reference = json.loads(args.reference.read_text())
    if not reference.get("comparisons") or not all(c["equal"] for c in reference["comparisons"]):
        raise ValueError("reference suite has not passed validation")
    info = {"collected_utc": datetime.now(timezone.utc).isoformat(), "complete": True,
            "reference": str(args.reference), "reference_sha256": digest(args.reference),
            "rate_definition": "all input events / whole-worker wall seconds / 1000",
            "events": reference["input"]["total_entries"], "scans": [], "points": [],
            "native_cern_repetitions": 1,
            "native_cern_rates": {r["backend"]: info_rate(r) for r in reference["runs"] if r["backend"] != "coffea"}}
    for source in args.scans:
        try:
            raw = source.read_text()
            data = json.loads(raw)
        except (OSError, json.JSONDecodeError):
            info["complete"] = False
            info["scans"].append({"source": str(source), "status": "waiting"})
            continue
        if data["reference_sha256"] != info["reference_sha256"]:
            raise ValueError("scan reference hash differs")
        for original, observed in zip(reference["input"]["files"], data["input"]["files"], strict=True):
            for field in ("url", "entries", "bytes", "adler32"):
                if original[field] != observed[field]:
                    raise ValueError(f"scan input {field} differs")
        for run in data["runs"]:
            if not run["comparison"]["equal"] or not compare(reference["runs"][0], run)["equal"]:
                raise ValueError("scan histogram/count comparison failed")
        done = bool(data.get("complete")) and len(data["runs"]) == len(data["order"])
        info["complete"] &= done
        info["scans"].append({"source": str(source), "sha256": hashlib.sha256(raw.encode()).hexdigest(), "complete": done,
                              "completed_runs": len(data["runs"]), "planned_runs": len(data["order"])})
        atomic_write(args.output/(source.parent.name+".json"), raw)
        for requested in sorted({r["chunksize"] for r in data["runs"]}):
            runs = [r for r in data["runs"] if r["chunksize"] == requested]
            point = {"requested_chunksize": requested, "repetitions": len(runs),
                     "actual_chunk_counts": [sum(r["chunk_entries"].values()) for r in runs],
                     "actual_chunk_entries": [r["chunk_entries"] for r in runs],
                     "all_equal": True,
                     "median": {key: statistics.median(r[key] for r in runs) for key in
                                ("throughput_khz", "execute_throughput_khz", "wall_s", "cpu_s", "peak_rss_mib")},
                     "throughput_range_khz": [min(r["throughput_khz"] for r in runs), max(r["throughput_khz"] for r in runs)]}
            info["points"].append(point)
    lines = ["# Collected CERN Coffea chunk scans", "",
             "Status: **"+("final; both scans complete" if info["complete"] else "preliminary; waiting for remaining runs")+"**.", "",
             f"All {info['events']:,} input events count toward throughput. One CPU per worker; CERN XRootD inputs.",
             "Every collected output is rechecked against the validated histogram/count reference.", "",
             "| Requested chunk | Runs | Actual chunks | Whole-worker kHz | Range kHz | Execute kHz | RSS MiB |",
             "|---:|---:|---:|---:|---:|---:|---:|"]
    for point in sorted(info["points"], key=lambda p:p["requested_chunksize"]):
        med = point["median"]
        lines.append(f"| {point['requested_chunksize']} | {point['repetitions']} | "
                     f"{','.join(map(str, sorted(set(point['actual_chunk_counts']))))} | {med['throughput_khz']:.2f} | "
                     f"{point['throughput_range_khz'][0]:.2f}–{point['throughput_range_khz'][1]:.2f} | "
                     f"{med['execute_throughput_khz']:.2f} | {med['peak_rss_mib']:.1f} |")
    lines += ["", "Native CERN rates remain single-pass measurements: " + ", ".join(
        f"{name} {rate:.2f} kHz" for name, rate in info["native_cern_rates"].items())+".",
        "Do not interpret repeated Coffea versus single-pass RDF ratios as final uncertainty-controlled speedups.", "",
        "`results.json` records completion, ranges, actual chunk entry counts and source hashes.",
        "Copied scan JSONs retain all worker commands, metrics and comparison evidence.", ""]
    atomic_write(args.output/"results.json", json.dumps(info, indent=2)+"\n")
    atomic_write(args.output/"README.md", "\n".join(lines))
    return info["complete"]


def info_rate(run):
    return run["counts"]["input"]/run["wall_s"]/1000


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--scans", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--timeout", type=float, default=10800)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("positive timeout required")
    args.output.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic()+args.timeout
    while True:
        done = collect(args)
        if done or not args.watch:
            print(f"Collected CERN results; final={done}", flush=True)
            return
        if time.monotonic() >= deadline:
            raise TimeoutError("CERN scans not complete; retained explicitly preliminary collection")
        time.sleep(30)


if __name__ == "__main__":
    main()
