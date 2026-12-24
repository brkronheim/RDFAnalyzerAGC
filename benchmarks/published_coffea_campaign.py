#!/usr/bin/env python3
"""Process the pinned remote inventory in bounded, resumable published Coffea workers."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
import subprocess
from pathlib import Path
import sys

from process_metrics import run_monitored
from remote_campaign import ANALYSIS, metadata_records, ranges, write_json

sys.path.insert(0, str(ANALYSIS / "integrated"))
from sample_contract import CROSS_SECTIONS_PB


def run_shard(args, key, files, cpus, normalization):
    affinity = ",".join(map(str, cpus))
    directory = args.output / key
    directory.mkdir(exist_ok=True)
    commit = directory / "receipt.json"
    if commit.exists():
        return json.loads(commit.read_text())
    manifest = directory / "inputs.json"
    write_json(manifest, {"files": files})
    failures_path = directory / "failures.json"
    failed = json.loads(failures_path.read_text()) if failures_path.exists() else []
    failed_attempts = {row["attempt"] for row in failed}
    for attempt in range(args.attempts):
        if attempt in failed_attempts:
            continue
        work = directory / f"attempt-{attempt}"
        report = work / "results.json"
        metrics = work / "metrics.json"
        if not work.exists():
            work.mkdir()
            cmd = ["taskset", "-c", affinity, sys.executable, str(ANALYSIS / "benchmarks/published_coffea.py"),
                   "--mode", args.mode, "--reference", str(args.reference), "--input-list", str(manifest),
                   "--process", files[0]["process"], "--variation", files[0]["variation"],
                   "--cross-section", str(CROSS_SECTIONS_PB[files[0]["process"]]),
                   "--normalization-entries", str(normalization), "--chunksize", str(args.chunksize),
                   "--output", str(report)]
            if args.mode == "dask":
                cmd += ["--calver", str(args.calver), "--workers", str(len(cpus))]
            try:
                measured = run_monitored(cmd, work, os.environ.copy(), args.timeout, cpu_list=affinity)
            except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                failed.append(dict(attempt=attempt, reason=str(error).splitlines()[0]))
                write_json(failures_path, failed)
                continue
            write_json(metrics, {key: measured[key] for key in (
                "wall_s", "aggregate_cpu_s", "cpu_accounting", "sampled_tree_peak_rss_mib",
                "host_cpu_observation") if key in measured})
        if not report.exists() or not metrics.exists():
            failed.append(dict(attempt=attempt, reason="worker or resource report is incomplete"))
            write_json(failures_path, failed)
            continue
        payload = json.loads(report.read_text())
        wanted = [(row["url"], 0, row["expected_entries"]) for row in files]
        observed = [(row["url"], row["first_entry"], row["stop_entry"]) for row in payload["receipts"]]
        if wanted != observed or not payload["histograms"]:
            raise ValueError(f"observed ranges or histogram inventory differ for {key}")
        result = dict(complete=True, shard=key, files=[item["id"] for item in files], ranges=payload["receipts"],
                      metrics=json.loads(metrics.read_text()), failures=failed,
                      expected_and_observed_entries=sum(row[2] for row in wanted),
                      output=str(report.relative_to(args.output)), sample=payload["sample"], phases=payload["phases"])
        write_json(commit, result)
        return result
    return dict(complete=False, shard=key, failures=failed, files=[item["id"] for item in files])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inventory", "metadata", "reference", "output"):
        parser.add_argument("--" + name, type=lambda v: Path(v).resolve(), required=True)
    parser.add_argument("--mode", choices=("virtual", "dask"), required=True)
    parser.add_argument("--calver", type=Path)
    parser.add_argument("--cpus", nargs="+", type=int, required=True)
    parser.add_argument("--threads-per-worker", type=int, default=1)
    parser.add_argument("--files-per-shard", type=int, default=4)
    parser.add_argument("--chunksize", type=int, default=500_000)
    parser.add_argument("--attempts", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=2700)
    args = parser.parse_args()
    if args.mode == "dask" and not args.calver:
        parser.error("--calver is required for Dask")
    if len(set(args.cpus)) != len(args.cpus) or not set(args.cpus) <= os.sched_getaffinity(0):
        parser.error("pass available and distinct CPUs")
    if min(args.files_per_shard, args.chunksize, args.attempts, args.timeout) < 1:
        parser.error("positive shard and worker bounds are required")
    width = args.threads_per_worker
    if width < 1 or len(args.cpus) % width or (width != 1 and args.mode != "dask"):
        parser.error("CPU allocation must split evenly across workers; only Dask uses multiple threads")
    slots = [args.cpus[i:i+width] for i in range(0, len(args.cpus), width)]
    plan_bytes = args.inventory.read_bytes()
    plan = json.loads(plan_bytes)
    metadata = metadata_records(args.metadata)
    groups = ranges(plan, args.files_per_shard, stratified=False)
    denominators = {(item["process"], item["variation"]): item["normalization_entries"] for item in plan["samples"]}
    jobs = []
    for n in range(max(map(len, groups))):
        for group in groups:
            if n >= len(group):
                continue
            rows = []
            for item in group[n]:
                checked = metadata.get(item["id"], {})
                if checked.get("entries") != item["expected_entries"] or checked.get("url") not in (item["url"], item["alternate_url"]):
                    raise ValueError(f"missing or inconsistent preflight for {item['id']}")
                rows.append({**item, **checked})
            pair = rows[0]["process"], rows[0]["variation"]
            jobs.append((f"{pair[0]}__{pair[1]}-{n:03d}", rows, denominators[pair]))
    args.output.mkdir(parents=True, exist_ok=True)
    stage = ANALYSIS / "benchmarks/published_coffea.py"
    config = dict(inventory_sha256=sha256(plan_bytes).hexdigest(), mode=args.mode, cpus=args.cpus,
                  files_per_shard=args.files_per_shard, chunksize=args.chunksize,
                  published_driver_sha256=sha256(stage.read_bytes()).hexdigest())
    if width != 1:
        config["threads_per_worker"] = width
    path = args.output / "config.json"
    if path.exists() and json.loads(path.read_text()) != config:
        raise ValueError("refusing to mix published worker or campaign settings")
    write_json(path, config)

    now = []
    with ThreadPoolExecutor(max_workers=len(slots)) as pool:
        for start in range(0, len(jobs), len(slots)):
            futures = [pool.submit(run_shard, args, key, rows, cpu, norm)
                       for (key, rows, norm), cpu in zip(jobs[start:start+len(slots)], slots)]
            for future in futures:
                done = future.result()
                now.append(done)
                print(done["shard"], done["complete"], flush=True)
            write_json(args.output / "progress.json", {"expected_shards": len(jobs), "shards": now})
    # A targeted retry can finish while a longer campaign processes other ranges.
    for index, result in enumerate(now):
        if not result["complete"]:
            replacement = args.output / result["shard"] / "receipt.json"
            if replacement.exists():
                recovered = json.loads(replacement.read_text())
                if recovered["complete"] and recovered["files"] == result["files"]:
                    now[index] = recovered | {"failures": result["failures"] + recovered.get("failures", [])}
    selected = [row for row in now if row["complete"]]
    covered = {item for row in selected for item in row["files"]}
    if len(covered) != sum(len(row["files"]) for row in selected):
        raise ValueError("duplicate input range committed")
    expected = {row["id"] for row in plan["files"]}
    manifest = {"complete": covered == expected, "expected_files": len(expected), "completed_files": len(covered),
                "completed_entries": sum(row["expected_and_observed_entries"] for row in selected),
                "remaining_files": sorted(expected - covered), "shards": selected,
                "failed_shards": [row for row in now if not row["complete"]]}
    if not manifest["complete"]:
        write_json(args.output / "receipt.json", manifest)
        return 1

    import numpy as np
    combined = defaultdict(list)
    for item in selected:
        sample = item["sample"]
        combined[sample["process"], sample["variation"]].append(json.loads((args.output / item["output"]).read_text()))
    merged = args.output / "templates"
    merged.mkdir(exist_ok=True)
    for (process, variation), records in combined.items():
        names = records[0]["histograms"].keys()
        if any(record["histograms"].keys() != names for record in records):
            raise ValueError(f"shard histogram inventory differs for {process}/{variation}")
        shapes = defaultdict(list)
        for record in records:
            for key, histogram in record["histograms"].items():
                shapes[key].append(histogram)
        bank = {}
        for key, shapes_for_key in shapes.items():
            edges = shapes_for_key[0]["edges"]
            if any(row["edges"] != edges for row in shapes_for_key):
                raise ValueError(f"shard binning differs for {process}/{variation}/{key}")
            bank[key] = {"edges": edges, **{moment: np.sum([row[moment] for row in shapes_for_key], axis=0).tolist()
                                          for moment in ("sumw", "sumw2")}}
        write_json(merged / f"{process}__{variation}.json", {"sample": records[0]["sample"], "histograms": bank})
    write_json(args.output / "receipt.json", manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
