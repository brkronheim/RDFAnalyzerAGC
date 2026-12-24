#!/usr/bin/env python3
"""Resume disjoint whole-file CMS shards with full-group normalization."""
import argparse
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ANALYSIS = Path(__file__).resolve().parents[1]


def write_json(path, payload):
    scratch = path.with_suffix(path.suffix + ".tmp")
    scratch.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n")
    scratch.replace(path)


def ranges(plan, batch_size, stratified):
    groups = defaultdict(list)
    for item in plan["files"]:
        groups[item["process"], item["variation"]].append(item)
    # Submit the first shard from every group before their successors.
    slices = [items[:1] if stratified else items for items in groups.values()]
    return [[items[begin:begin + batch_size] for begin in range(0, len(items), batch_size)]
            for items in slices]


def receipt(result, supplied, denominator, backends):
    observed = result["physical_input"]["files"]
    if not result["complete"] or not result["runtime_verified_unchanged"]:
        raise ValueError("incomplete graph or changed artifact")
    if not result["strict_systematics"] or result["native_booking"] != "helper":
        raise ValueError("shard did not use the qualified analysis graph")
    if result["normalization"]["denominator_events"] != denominator:
        raise ValueError("unexpected sample denominator")
    for want, seen in zip(supplied, observed, strict=True):
        if (want["url"], want["expected_entries"], want["bytes"]) != (seen["url"], seen["entries"], seen["bytes"]):
            raise ValueError(f"file metadata does not match preflight: {want['id']}")
    total = sum(item["expected_entries"] for item in supplied)
    if [run["backend"] for run in result["runs"]] != backends:
        raise ValueError("unexpected worker set")
    for run in result["runs"]:
        if run["counts"]["input"] != total or not run["histograms"]:
            raise ValueError("observed graph total or histogram inventory does not match")
    return {
        "expected_and_observed_entries": total,
        "coverage_contract": "Each full source range is metadata-verified; all workers count the same shard total. Coffea additionally verifies executed chunk coverage.",
        "ranges": [dict(id=item["id"], url=item["url"], uuid=item["uuid"], bytes=item["bytes"],
                        first_entry=0, stop_entry=item["expected_entries"]) for item in supplied],
        "normalization": result["normalization"],
        "comparisons": result["comparisons"],
        "runs": [{key: run[key] for key in (
            "backend", "counts", "bookkeeping", "wall_s", "aggregate_cpu_s", "execute_s", "setup_s",
            "sampled_tree_peak_rss_mib", "histogram_actions", "event_loops", "metrics", "coverage", "root_io"
        ) if key in run} for run in result["runs"]],
    }


def run_shard(args, job, slot, metadata):
    key, items, denominator = job
    directory = args.output / key
    directory.mkdir(exist_ok=True)
    success = directory / "committed.json"
    if success.exists():
        return json.loads(success.read_text())
    supplied = []
    for item in items:
        checked = metadata.get(item["id"], {})
        if "entries" not in checked:
            return {"state": "waiting_for_metadata", "id": key, "files": [row["id"] for row in items]}
        if checked["url"] not in (item["url"], item["alternate_url"]) or checked["entries"] != item["expected_entries"]:
            raise ValueError(f"unexpected preflight metadata for {item['id']}")
        supplied.append({**item, **{field: checked[field] for field in ("url", "uuid", "bytes")}})
    manifest = directory / "inputs.json"
    write_json(manifest, supplied)
    cpu = args.cpus[slot]
    failures = []
    for attempt in range(args.attempts):
        work = directory / f"attempt-{attempt}"
        result_path = work / "results.json"
        if work.exists() and not result_path.exists():
            failures.append(dict(attempt=attempt, reason="no final result", resumed=True))
            continue
        command = [
            sys.executable, str(ANALYSIS / "integrated/compare.py"),
            "--input-list", str(manifest), "--output", str(work), "--reference", str(args.reference),
            "--models", str(args.models), "--cpu", str(cpu), "--repeats", "1", "--chunksize", str(args.chunksize),
            "--executable", str(args.executable), "--python-module-directory", str(args.sdk / "python"),
            "--core-build-directory", str(args.core_build_directory),
            "--systematics", "--process", items[0]["process"], "--sample-variation", items[0]["variation"],
            "--normalization-entries", str(denominator), "--reconstruction", "--book-genweights",
            "--strict", "--native-booking", "helper", "--share-matrix", "--prune-records",
            "--timeout", str(args.worker_timeout), "--backends", *args.backends,
        ]
        for setting in args.native_setting:
            command += ["--native-setting", setting]
        if args.bare_executable is not None:
            command += ["--bare-executable", str(args.bare_executable)]
        exit_code = None
        if not work.exists():
            timing = directory / f"attempt-{attempt}.resources.tsv"
            # Record the full attempt, including input inspection, staging and
            # worker shutdown, when the inner worker never produces a result.
            command = ["/usr/bin/time", "--quiet", "--output", str(timing),
                       "--format", "%e\t%U\t%S\t%M\t%x", *command]
            with (directory / f"attempt-{attempt}.log").open("w") as stream:
                exit_code = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT).returncode
        try:
            if exit_code:
                raise ValueError(f"worker driver exit {exit_code}")
            result = receipt(json.loads(result_path.read_text()), supplied, denominator, args.backends)
        except (ValueError, OSError, KeyError) as error:
            failures.append(dict(attempt=attempt, reason=str(error), exit_code=exit_code))
            write_json(directory / "failures.json", failures)
            continue
        result.update(state="complete", id=key, backend_order=args.backends, cpu=cpu, attempt=attempt,
                      failures=failures, result=str(result_path.relative_to(args.output)))
        write_json(success, result)
        return result
    return {"state": "failed", "id": key, "failures": failures, "files": [item["id"] for item in items]}


def metadata_records(path):
    if not path.exists():
        return {}
    # A concurrent preflight appends complete journal records.
    raw = path.read_text()
    return {row["id"]: row for row in (json.loads(line) for line in raw[:raw.rfind("\n")+1].splitlines())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("inventory", "metadata", "reference", "models", "executable", "sdk", "core-build-directory", "output"):
        parser.add_argument("--" + key, required=True, type=lambda value: Path(value).resolve())
    parser.add_argument("--core-revision", required=True)
    parser.add_argument("--cpus", nargs="+", type=int, required=True)
    parser.add_argument("--backends", nargs="+", choices=("core", "python-batch", "bare", "coffea"), default=["core", "coffea"])
    parser.add_argument("--bare-executable", type=lambda value: Path(value).resolve())
    parser.add_argument("--files-per-shard", type=int, default=8)
    parser.add_argument("--chunksize", type=int, default=500_000)
    parser.add_argument("--worker-timeout", type=int, default=7200)
    parser.add_argument("--attempts", type=int, default=2)
    parser.add_argument("--native-setting", action="append", default=[],
                        help="candidate-specific native worker setting as KEY=VALUE")
    parser.add_argument("--stratified", action="store_true")
    parser.add_argument("--wait-for-preflight", type=int, default=0, help="seconds to wait while the preflight is active")
    args = parser.parse_args()
    if min(args.files_per_shard, args.chunksize, args.worker_timeout, args.attempts) < 1:
        parser.error("positive shard, timeout and attempt limits required")
    if len(set(args.backends)) != len(args.backends) or not set(args.cpus) <= os.sched_getaffinity(0) or len(set(args.cpus)) != len(args.cpus):
        parser.error("backend and CPU lists must be distinct and CPUs available")
    if ("bare" in args.backends) != (args.bare_executable is not None):
        parser.error("the bare backend requires --bare-executable")
    sdk_source = os.environ.get("RDF_AGC_REPO_ROOT")
    if not sdk_source or subprocess.check_output(["git", "-C", sdk_source, "rev-parse", "HEAD"], text=True).strip() != args.core_revision:
        parser.error("RDF_AGC_REPO_ROOT must select the requested Core commit")
    raw = args.inventory.read_bytes()
    plan = json.loads(raw)
    by_group = {(row["process"], row["variation"]): row for row in plan["samples"]}
    groups = ranges(plan, args.files_per_shard, args.stratified)
    jobs = []
    for index in range(max(map(len, groups))):
        for group in groups:
            if index >= len(group):
                continue
            items = group[index]
            sample = by_group[items[0]["process"], items[0]["variation"]]
            key = f"{sample['process']}__{sample['variation']}-{index:03d}"
            denominator = (sum(item["expected_entries"] for item in items) if args.stratified
                           else sample["normalization_entries"])
            jobs.append((key, items, denominator))
    metadata = metadata_records(args.metadata)
    args.output.mkdir(parents=True, exist_ok=True)
    config = dict(manifest_sha256=sha256(raw).hexdigest(), core_revision=args.core_revision,
                  executable_sha256=sha256(args.executable.read_bytes()).hexdigest(),
                  backends=args.backends, files_per_shard=args.files_per_shard,
                  stratified=args.stratified, chunksize=args.chunksize,
                  cpu_slots=args.cpus, native_settings=args.native_setting)
    if args.bare_executable is not None:
        config["bare_executable_sha256"] = sha256(args.bare_executable.read_bytes()).hexdigest()
    previous = args.output / "config.json"
    if previous.exists() and json.loads(previous.read_text()) != config:
        raise ValueError("refusing to mix shards from different campaign contracts")
    write_json(previous, config)

    state = {}
    expiry = time.monotonic() + args.wait_for_preflight
    pending = list(jobs)
    free_slots = list(range(len(args.cpus)))
    active = {}
    with ThreadPoolExecutor(max_workers=len(args.cpus)) as pool:
        while pending or active:
            metadata = metadata_records(args.metadata)
            for job in pending[:]:
                if not free_slots:
                    break
                if not all("entries" in metadata.get(row["id"], {}) for row in job[1]):
                    continue
                slot = free_slots.pop(0)
                active[pool.submit(run_shard, args, job, slot, metadata)] = slot
                pending.remove(job)
            if not active:
                if not pending or time.monotonic() >= expiry:
                    break
                time.sleep(5)
                continue
            completed_tasks, _ = wait(active, return_when=FIRST_COMPLETED, timeout=5)
            for task in completed_tasks:
                free_slots.append(active.pop(task))
                result = task.result()
                state[result["id"]] = result
                print(result["id"], result["state"], flush=True)
            if completed_tasks:
                write_json(args.output / "progress.json", {"updated_utc": datetime.now(timezone.utc).isoformat(),
                           "expected_shards": len(jobs), "states": state})
    finished = [row for row in state.values() if row["state"] == "complete"]
    completed = {row["id"] for shard in finished for row in shard["ranges"]}
    expected = {row["id"] for _, items, _ in jobs for row in items}
    if len(completed) != sum(len(row["ranges"]) for row in finished):
        raise ValueError("duplicate completed source ranges")
    write_json(args.output / "receipt.json", {"complete": expected == completed,
               "expected_files": len(expected), "completed_files": len(completed),
               "expected_entries": sum(row["expected_entries"] for _, files, _ in jobs for row in files),
               "completed_entries": sum(row["expected_and_observed_entries"] for row in finished),
               "remaining_files": sorted(expected - completed), "shards": state})
    return 0 if expected == completed else 1


if __name__ == "__main__":
    raise SystemExit(main())
