#!/usr/bin/env python3
"""Explicit pinned environment wrapper; default planning launches no child."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from worker import plan
from worker_contract import Accumulator, ChunkCoverage, load_manifest


def validate_completed_result(result, planned, manifest):
    if (result.get("complete") is not True or result.get("backend") != "columnflow"
        or type(result.get("event_loops")) is not int or result["event_loops"] != 1
        or result.get("input_manifest_sha256") != planned["input_manifest_sha256"]
        or result.get("input_urls") != planned["input_urls"]):
        raise ValueError("result completion/backend/loop/input identity differs")
    Accumulator().add(result, planned["declared_entries"])
    files, _ = load_manifest(manifest)
    coverage = ChunkCoverage(files)
    for chunk in result.get("actual_chunks", []):
        occurrence = chunk["occurrence"]
        if chunk["file"] != files[occurrence]["url"]:
            raise ValueError("chunk file identity differs")
        coverage.add(occurrence, chunk["start"], chunk["stop"], chunk["entries"])
    coverage.finish()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--input-list", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chunksize", type=int, default=500000)
    parser.add_argument("--verify-input-sha256", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    try:
        planned = plan(args)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    here = Path(__file__).resolve().parent
    command = [str(args.python.absolute()), str(here / "worker.py"),
               "--input-list", str(args.input_list.absolute()), "--output", str(args.output.absolute()),
               "--chunksize", str(args.chunksize), "--run"]
    if args.verify_input_sha256:
        command.append("--verify-input-sha256")
    if not args.run:
        print(json.dumps(dict(plan=planned, command_requires_explicit_run=command,
                              subprocess_launched=False, work_directory_created=False), indent=2))
        return 0
    if args.work.exists() or args.output.exists():
        parser.error("choose fresh work and output paths")
    from offline_audit import audit
    source_state, _ = audit(args.reference.resolve(), here.parents[1] / "results/20261106-columnflow-preflight/reference")
    sys.path.insert(0, str(here.parent))
    from run_local import environment
    env = environment(args.reference, args.work)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    failure = None
    with (args.work / "stdout.log").open("x") as stdout, (args.work / "stderr.log").open("x") as stderr:
        try:
            completed = subprocess.run(command, env=env, cwd=args.work.resolve(), stdout=stdout, stderr=stderr, timeout=7200)
        except subprocess.TimeoutExpired:
            completed = subprocess.CompletedProcess(command, 124)
            failure = "worker exceeded7200second timeout"
    result = None
    if args.output.is_file():
        try:
            result = json.loads(args.output.read_text())
        except json.JSONDecodeError as error:
            failure = "invalid worker JSON: " + str(error)
    succeeded = completed.returncode == 0 and result is not None
    if succeeded:
        try:
            validate_completed_result(result, planned, args.input_list)
        except (ValueError, KeyError, IndexError, TypeError) as error:
            succeeded = False
            failure = str(error)
    record = dict(format="columnflow-ht10-launch-v1", command=command, source_audit=source_state,
                  returncode=completed.returncode, backend_run_succeeded=succeeded,
                  validation_failure=failure,
                  result_path=str(args.output.absolute()),
                  result_sha256=hashlib.sha256(args.output.read_bytes()).hexdigest() if args.output.is_file() else None,
                  native_oracle_accepted=False, accepted_for_timing=False)
    (args.work / "LAUNCH.json").write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps({key: record[key] for key in ("returncode", "backend_run_succeeded", "result_path")}, indent=2))
    return completed.returncode if completed.returncode else (0 if succeeded else 1)


if __name__ == "__main__":
    sys.exit(main())
