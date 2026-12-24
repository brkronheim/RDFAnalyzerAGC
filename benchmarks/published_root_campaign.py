#!/usr/bin/env python3
"""Resume the published ROOT reconstruction in independent, whole-file shards."""
import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

from process_metrics import run_monitored
from remote_campaign import ANALYSIS, ranges, write_json


def read(path):
    return json.loads(path.read_text())


def process(args, job, cpu):
    name, files = job
    shard = args.output / name
    shard.mkdir(exist_ok=True)
    commit = shard / "committed.json"
    if commit.exists():
        return read(commit)
    inputs = shard / "inputs.json"
    write_json(inputs, {"files": files})
    failures = shard / "failures.json"
    errors = read(failures) if failures.exists() else []
    failed_attempts = {item["attempt"] for item in errors}
    for index in range(args.attempts):
        if index in failed_attempts:
            continue
        directory = shard / f"attempt-{index}"
        result = directory / "result"
        stats = directory / "resource.json"
        if not directory.exists():
            directory.mkdir()
            command = ["taskset", "-c", str(cpu), sys.executable, str(ANALYSIS/"benchmarks/published_root.py"),
                       "--checkout", str(args.checkout), "--inventory", str(inputs), "--metadata", str(args.metadata),
                       "--normalization-manifest", str(args.inventory), "--output", str(result), "--skip-plots"]
            try:
                record = run_monitored(command, directory, os.environ.copy(), args.timeout, cpu_list=str(cpu))
            except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                errors.append({"attempt": index, "reason": type(error).__name__, "returncode": getattr(error, "returncode", None)})
                write_json(failures, errors)
                continue
            write_json(stats, {key: record[key] for key in (
                "wall_s", "aggregate_cpu_s", "cpu_accounting", "sampled_tree_peak_rss_mib")})
        proof = result / "receipt.json"
        if not proof.exists() or not stats.exists():
            errors.append({"attempt": index, "reason": "missing worker or resource receipt"})
            write_json(failures, errors)
            continue
        receipt = read(proof)
        samples = receipt["samples"]
        expected = [(x["id"], 0, x["expected_entries"]) for x in files]
        if not receipt["complete"] or len(samples) != 1:
            raise ValueError("published ROOT shard has an incomplete sample inventory")
        actual = [(x["id"], x["first_entry"], x["stop_entry"]) for x in samples[0]["ranges"]]
        if actual != expected:
            raise ValueError("published ROOT shard does not cover its source ranges")
        result = {
            "complete": True, "shard": name, "file_count": len(expected), "sample": samples[0],
            "metrics": read(stats), "failures": errors, "root_io": receipt["root_io"],
            "histograms": str((proof.parent/"histograms.root").relative_to(args.output)),
        }
        write_json(commit, result)
        return result
    return {"complete": False, "shard": name, "files": [row["id"] for row in files], "failures": errors}


def merge(directory, receipts):
    import uproot

    bank = {}
    for row in receipts:
        with uproot.open(directory / row["histograms"]) as source:
            for name in source.keys(cycle=False):
                histogram = source[name].to_hist()
                bank[name] = bank[name] + histogram if name in bank else histogram
    for region in ("4j1b", "4j2b"):
        bank[f"{region}_pseudodata"] = (
            bank[f"{region}_wjets"] + .5*bank[f"{region}_ttbar_ME_var"] + .5*bank[f"{region}_ttbar_PS_var"])
    temporary = directory / "histograms.root.tmp"
    with uproot.recreate(temporary) as target:
        for name, histogram in bank.items():
            target[name] = histogram
    temporary.replace(directory / "histograms.root")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "inventory", "metadata", "output"):
        parser.add_argument("--" + name, type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--cpus", required=True, nargs="+", type=int)
    parser.add_argument("--files-per-shard", type=int, default=8)
    parser.add_argument("--attempts", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=2700)
    args = parser.parse_args()
    if min(args.attempts, args.files_per_shard, args.timeout) < 1:
        parser.error("positive limits are required")
    if len(set(args.cpus)) != len(args.cpus) or not set(args.cpus) <= os.sched_getaffinity(0):
        parser.error("pass available and distinct logical CPUs")

    raw = args.inventory.read_bytes()
    plan = json.loads(raw)
    groups = ranges(plan, args.files_per_shard, stratified=False)
    jobs = [(f"{rows[0]['process']}__{rows[0]['variation']}-{i:03d}",rows)
            for i in range(max(map(len, groups))) for group in groups if i < len(group) for rows in (group[i],)]
    args.output.mkdir(parents=True, exist_ok=True)
    config = {"cpus":args.cpus, "files_per_shard":args.files_per_shard, "inventory_sha256":sha256(raw).hexdigest(),
              "driver_sha256":sha256((ANALYSIS/"benchmarks/published_root.py").read_bytes()).hexdigest()}
    config_path = args.output/"config.json"
    if config_path.exists() and read(config_path) != config:
        raise ValueError("refusing to merge different ROOT campaign settings")
    write_json(config_path, config)

    receipts = []
    slots = list(args.cpus)
    active = {}
    with ThreadPoolExecutor(max_workers=len(slots)) as pool:
        while active or jobs:
            while slots and jobs:
                name, files = jobs.pop(0)
                cpu = slots.pop(0)
                active[pool.submit(process, args, (name, files), cpu)] = cpu
            finished, _ = wait(active, return_when=FIRST_COMPLETED)
            for future in finished:
                slots.append(active.pop(future))
                row = future.result()
                receipts.append(row)
                print(row["shard"], row["complete"], flush=True)
            write_json(args.output/"progress.json", {"shards": receipts})
    good = [r for r in receipts if r["complete"]]
    files = [row["id"] for shard in good for row in shard["sample"]["ranges"]]
    expected = {row["id"] for row in plan["files"]}
    if len(set(files)) != len(files):
        raise ValueError("duplicate source ranges in committed ROOT shards")
    summary = {"complete": set(files) == expected, "completed_files": len(files),
               "completed_entries": sum(row["sample"]["expected_and_observed_entries"] for row in good),
               "remaining_files": sorted(expected - set(files)), "shards": receipts}
    if summary["complete"] and not (args.output/"histograms.root").exists():
        merge(args.output, good)
    write_json(args.output/"receipt.json", summary)
    return 0 if summary["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
