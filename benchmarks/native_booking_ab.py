#!/usr/bin/env python3
"""Interleave native integrated booking modes using one completed frozen comparison."""
import argparse
import json
import os
from pathlib import Path

from agc_compare import compare, digest
from process_metrics import run_monitored
from runtime_artifacts import rdf_runtime_environment, runtime_matches
from worker_config import read_config, write_config

MODES = {"legacy-manual": (False, False), "strict-manual": (True, False),
         "strict-helper": (True, True)}


def run(args):
    path = args.source / "results.json"
    source = json.loads(path.read_text())
    runtime = (args.source / "runtime").resolve()
    if not source["complete"] or source["audit_rows"] or source["feature_call_instrumentation"]:
        raise ValueError("use a completed production-shaped comparison without audit actions")
    if not runtime_matches(runtime, source["runtime_sha256"]):
        raise ValueError("the frozen runtime changed")
    if any(not run["equal"] for run in source["comparisons"]):
        raise ValueError("frozen comparison failed physics agreement")
    expected = next(worker for worker in source["runs"] if worker["backend"] == "coffea")
    template = read_config(args.source / "r0-core/analysis.yaml")
    binary = runtime / "rdf-agc-integrated"
    results = {"input_sha256": [item.get("sha256") for item in source["input"]["files"]],
               "input_events": expected["counts"]["input"], "cpu": args.cpu,
               "executable_sha256": digest(binary), "systematic_mode": source["systematic_mode"],
               "threads": source["threads"], "source_comparison_sha256": digest(path), "runs": []}
    output = args.output.resolve()
    output.mkdir(parents=True)
    env = rdf_runtime_environment(runtime, dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1"))
    for trial in range(args.repeats):
        order = list(MODES) if trial % 2 == 0 else list(reversed(MODES))
        for mode in order:
            strict, helper = MODES[mode]
            directory = output / f"{trial}-{mode}"
            directory.mkdir()
            config, result = directory / "analysis.yaml", directory / "result.json"
            settings = {**template, "strictSystematics": str(strict).lower(),
                        "agcNativeHistogramHelper": str(helper).lower(),
                        "saveFile": str(directory / "unused.root"), "metaFile": str(directory / "metadata.root")}
            write_config(settings, config)
            command = ["taskset", "-c", args.cpu, str(binary), str(config), str(result)]
            measured = run_monitored(command, directory, env, 900, cpu_list=args.cpu,
                                     library_directory=runtime / "lib")
            worker = json.loads(result.read_text())
            check = compare(expected, worker)
            if not check["equal"] or worker["event_loops"] != 1:
                raise ValueError(f"{mode} failed equal output or one-loop requirement: {check}")
            record = {key: worker[key] for key in (
                "native_histogram_booking", "initialization_s", "booking_s", "setup_s", "execute_s",
                "histogram_actions", "defined_columns_on_analysis_node", "event_loops", "cpu_s", "peak_rss_mib")}
            record.update({key: measured[key] for key in ("wall_s", "aggregate_cpu_s", "sampled_tree_peak_rss_mib",
                                                            "host_cpu_observation") if key in measured})
            results["runs"].append({**record, "mode": mode, "trial": trial, "comparison": check})
            (output / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cpu", required=True)
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("provide a positive trial count")
    raise SystemExit(run(args))
