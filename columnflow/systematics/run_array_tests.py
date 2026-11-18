#!/usr/bin/env python3
"""Explicit launcher for deferred array correctness tests; no dataset workers."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    here = Path(__file__).resolve().parent
    parser.add_argument("--lock", type=Path,
                        default=here.parents[1] / "results/20261106-columnflow-preflight/reference",
                        help="Source lock directory produced by columnflow/freeze_reference.py")
    args = parser.parse_args()
    if args.work.exists():
        parser.error("choose a fresh work directory")
    from offline_audit import audit
    source_state, _ = audit(args.reference.resolve(), args.lock.resolve())
    sys.path.insert(0, str(here.parent))
    from run_local import environment
    env = environment(args.reference, args.work)
    env["CF_HT_ARRAY_EVIDENCE"] = str(args.work.resolve() / "loaded-runtime.json")
    # Existing explicit environment helper: no setup scripts, installations,
    # task submission or modifications to the pinned source tree.
    # Preserve the virtualenv interpreter path: resolving its symlink would
    # launch the base interpreter and silently lose the pinned environment.
    command = [str(args.python.absolute()), str(here / "test_arrays.py")]
    print("Deferred array correctness command:", repr(command), flush=True)
    log_path = args.work / "array-tests.log"
    with log_path.open("x") as log:
        completed = subprocess.run(command, env=env, cwd=args.work.resolve(), timeout=300,
                                   stdout=log, stderr=subprocess.STDOUT)
    loaded_runtime = (json.loads((args.work / "loaded-runtime.json").read_text())
                      if (args.work / "loaded-runtime.json").is_file() else None)
    passed = (completed.returncode == 0 and loaded_runtime is not None
              and loaded_runtime.get("passed") is True and loaded_runtime.get("tests_run") == 3)
    record = dict(format="columnflow-ht-systematics-array-readiness-v1", command=command,
                  array_tests_passed=passed, returncode=completed.returncode,
                  source_audit=source_state,
                  log_sha256=hashlib.sha256(log_path.read_bytes()).hexdigest(),
                  loaded_runtime=loaded_runtime,
                  native_oracle_accepted=False, dataset_worker_implemented=True, dataset_worker_executed=False,
                  timing_ready=False, event_loops="synthetic array calls only; no ROOT event loop")
    (args.work / "ARRAY_READINESS.json").write_text(json.dumps(record, indent=2) + "\n")
    print(log_path.read_text(), end="")
    return completed.returncode if completed.returncode else (0 if passed else 1)


if __name__ == "__main__":
    sys.exit(main())
