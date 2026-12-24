#!/usr/bin/env python3
"""Interleave strictly matched workers over a verified, frozen integrated case."""
import argparse
import json
from math import isclose
import os
from pathlib import Path
import re
import statistics
import sys

import yaml

from agc_compare import compare, digest
from process_metrics import run_monitored
from remote_campaign import write_json
from runtime_artifacts import rdf_runtime_environment
from worker_config import bare_integrated_command, write_config

def timings(runs):
    return {
        lane: {key: statistics.median(row[key] for row in runs if row["backend"] == lane)
               for key in ("wall_s", "execute_s", "setup_s", "aggregate_cpu_s", "sampled_tree_peak_rss_mib")}
        for lane in {row["backend"] for row in runs}
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("case", "output"):
        parser.add_argument("--" + name, type=lambda path: Path(path).resolve(), required=True)
    control = parser.add_mutually_exclusive_group(required=True)
    control.add_argument("--bare", type=lambda path: Path(path).resolve(), help="compare to the integrated direct RDF executable")
    control.add_argument("--cache-prefetch", action="store_true", help="compare Core basket prefetch on and off")
    parser.add_argument("--cpu", type=int, required=True)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args()
    if args.repeats < 1 or args.timeout < 1 or args.cpu not in os.sched_getaffinity(0):
        parser.error("positive repetitions, timeout and an available CPU are required")

    reference = json.loads((args.case / "results.json").read_text())
    if not all(reference[key] for key in ("complete", "reconstruction_histograms", "strict_systematics",
                                          "shared_feature_matrix", "runtime_verified_unchanged")):
        raise ValueError("expected a completed strict reconstruction and BDT case")
    if reference["native_booking"] != "helper" or reference["systematic_mode"] not in ("all", "nominal"):
        raise ValueError("source case has different booking or systematic scope")
    runtime = args.case / "runtime"
    candidate = next(run for run in reference["runs"] if run["backend"] == "core")
    settings = yaml.safe_load((args.case / f"r{candidate['repeat']}-core" / "analysis.yaml").read_text())
    tracked_paths = ("rdf-agc-integrated", "corrections.json", "models/model_even.txt", "models/model_odd.txt",
                     "analysis/config/floats.yaml", "analysis/config/ints.yaml", "analysis/config/histograms.yaml")
    for name in tracked_paths:
        if digest(runtime / name) != reference["runtime_sha256"][name]:
            raise ValueError(f"frozen source changed: {name}")
    args.output.mkdir(parents=True, exist_ok=False)
    if settings.get("agcBookGenWeights") != "true":
        raise ValueError("source case must include generator-weight sums")
    urls = settings["fileList"].split(",")

    environment = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    report = {"scope": reference["scope"], "source_case_sha256": digest(args.case / "results.json"),
              "source_runtime_sha256": {name: str(reference["runtime_sha256"][name]) for name in tracked_paths},
              "physical_input": reference["physical_input"],
              "normalization": reference["normalization"], "threads": 1, "cpu": args.cpu,
              "systematic_mode": reference["systematic_mode"], "runs": [], "complete": False}
    output = args.output / "results.json"
    lanes = ("core-sync", "core-async") if args.cache_prefetch else ("bare", "core")
    report["mode"] = "core-root-cache-prefetch" if args.cache_prefetch else "core-vs-direct-rdataframe"
    if args.bare:
        report["bare_executable_sha256"] = digest(args.bare)
    for trial in range(args.repeats):
        for lane in lanes if trial % 2 == 0 else reversed(lanes):
            directory = args.output / f"r{trial}-{lane}"
            directory.mkdir()
            result = directory / "result.json"
            if lane.startswith("core"):
                config = directory / "analysis.yaml"
                options = settings | {"enableSkim": "false", "saveFile": str(directory / "skim.root"),
                                      "metaFile": str(directory / "metadata.root")}
                if args.cache_prefetch:
                    options.update(treeCacheEnabled="1", treeCacheSizeMB="32", treeCacheAsyncOpenNext="0",
                                   treeCachePrefetchNextFile="0", treeCacheAsyncPrefetch=str(int(lane == "core-async")))
                write_config(options, config)
                command = [str(runtime / "rdf-agc-integrated"), str(config), str(result)]
                worker_env = rdf_runtime_environment(runtime, environment)
            else:
                command = bare_integrated_command(args.bare, runtime, settings, urls, directory)
                worker_env = environment
            resource = run_monitored(["taskset", "-c", str(args.cpu), *command], directory, worker_env,
                                     timeout=args.timeout, cpu_list=str(args.cpu))
            run = json.loads(result.read_text())
            if args.cache_prefetch:
                log = (directory / "stdout.log").read_text()
                found = re.findall(r"\[InputCache\] file=\S+ bytes=(\d+) async=([01])", log)
                if not found or any(int(size) != 32 * 2**20 or int(prefetch) != int(lane == "core-async")
                                    for size, prefetch in found):
                    raise ValueError(f"{lane}: runtime did not observe the configured cache mode")
                waits = re.findall(r"prefetch_wait_lifetime_s=([0-9.eE+-]+)", log)
                run["worker_cache"] = {"cache_bytes": 32 * 2**20, "basket_prefetch": lane == "core-async",
                                       "terminal_prefetch_wait_s": float(waits[-1]) if waits else None}
            validation = compare(candidate, run)
            if run["counts"] != candidate["counts"] or run["event_loops"] != 1:
                raise ValueError(f"{lane}: source coverage, selection or loop count differs")
            if not all(isclose(value, run["bookkeeping"][key], rel_tol=1e-10, abs_tol=1e-8)
                       for key, value in candidate["bookkeeping"].items()):
                raise ValueError(f"{lane}: generator-weight sums differ")
            report["runs"].append(run | resource | {"backend": lane, "repeat": trial, "comparison": validation})
            write_json(output, report)
            print(trial, lane, resource["wall_s"], validation["equal"], flush=True)
    report.update(complete=True, medians=timings(report["runs"]),
                  all_bins_match=all(row["comparison"]["equal"] for row in report["runs"]))
    write_json(output, report)
    return 0 if report["all_bins_match"] else 1


if __name__ == "__main__":
    sys.exit(main())
