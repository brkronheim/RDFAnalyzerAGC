#!/usr/bin/env python3
"""Publish kHz-first tables without modifying hashed benchmark reference JSON."""
import argparse
import json
import os
from pathlib import Path
import time

from benchmark_metrics import enrich
from coffea_chunk_scan import write_report


def report(paths, output):
    lines = ["# Six-file ttbar campaign: throughput in kHz", "",
             "All input events count toward throughput, including rejected events.",
             "Primary kHz includes the whole worker process; execute kHz excludes setup.",
             "Preflight and checksums are excluded. `/data` paths are NFS; CERN uses XRootD.", ""]
    finished = True
    for path in paths:
        lines.extend([f"## {path.parent.name} ({path.parent.parent.name})", ""])
        try:
            payload = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            lines.extend(["Waiting for results.", ""])
            finished = False
            continue
        if "summary" in payload:
            write_report(payload, path.parent / "README.md")
            done = payload.get("complete", False)
            finished = finished and done
            lines.extend([f"Scan {'complete' if done else 'running'}: {len(payload['runs'])}/{len(payload['order'])} points.", "",
                          "| Chunk request | Repetitions | Whole-process kHz | Execute kHz | RSS MiB |",
                          "|---:|---:|---:|---:|---:|"])
            for size in sorted(payload["summary"], key=int):
                row = payload["summary"][size]
                repetitions = sum(run["chunksize"] == int(size) for run in payload["runs"])
                lines.append(f"| {size} | {repetitions} | {row['throughput_khz']:.2f} | "
                             f"{row['execute_throughput_khz']:.2f} | {row['peak_rss_mib']:.1f} |")
            if done:
                best = max(payload["summary"], key=lambda key: payload["summary"][key]["throughput_khz"])
                lines.extend(["", f"Best measured request: **{best}**, {payload['summary'][best]['throughput_khz']:.2f} kHz."])
        else:
            payload = enrich(payload)
            done = bool(payload.get("comparisons"))
            finished = finished and done
            if done and not all(item["equal"] for item in payload["comparisons"]):
                lines.extend(["Output validation failed: do not use these timings.", ""])
                continue
            (path.parent / "results-khz.json").write_text(json.dumps(payload, indent=2))
            lines.extend(["| Backend | Repetitions | Whole-process kHz | Execute kHz | RSS MiB |",
                          "|---|---:|---:|---:|---:|"])
            for backend, row in payload["medians"].items():
                repetitions = sum(run["backend"] == backend for run in payload["runs"])
                lines.append(f"| {backend} | {repetitions} | {row['throughput_khz']:.2f} | "
                             f"{row['execute_throughput_khz']:.2f} | {row['peak_rss_mib']:.1f} |")
        lines.extend(["", f"Source: [{path.name}]({os.path.relpath(path, output.parent)})", ""])
    output.write_text("\n".join(lines))
    return finished


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--interval", type=float, default=15)
    parser.add_argument("--timeout", type=float, default=14400)
    args = parser.parse_args()
    if args.interval <= 0 or args.timeout <= 0:
        parser.error("interval and timeout must be positive")
    deadline = time.monotonic() + args.timeout
    while True:
        done = report(args.results, args.output)
        if not args.watch or done:
            print(f"Updated {args.output}; all comparisons/scans complete={done}", flush=True)
            return
        if time.monotonic() >= deadline:
            raise TimeoutError("report watch timed out; existing report retains partial results")
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
