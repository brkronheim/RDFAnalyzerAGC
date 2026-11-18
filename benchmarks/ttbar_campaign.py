#!/usr/bin/env python3
"""Run identical ttbar inputs locally and from CERN, with strict copy preflight."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

from agc_compare import ANALYSIS, BRANCHES, compare
from benchmark_inputs import inspect_inputs, load_inputs

DATASET = "TT_TuneCUETP8M1_13TeV-powheg-pythia8"

from benchmark_inputs import DEFAULT_CHUNKSIZE


def ttbar_files(local_dir=None):
    starter = json.loads((ANALYSIS / "datasets/v2-starter-files.json").read_text())
    files = starter["datasets"]["ttbar-first-five"]["files"]
    result = []
    for index in range(6):
        if index < 5:
            name = files[index]["url"].rsplit("/", 1)[1]
            size, events = files[index]["bytes"], files[index]["expected_entries"]
        else:
            name = result[0]["name"].replace("0000.root", "0005.root")
            size, events = 92732586, 36651
        result.append({"name": name, "bytes": size, "expected_entries": events,
                       "cern": f"root://eospublic.cern.ch//eos/opendata/cms/upload/agc/1.0.0/{DATASET}/{name}"})
    if local_dir is not None:
        for item in result:
            item["local"] = str(local_dir.resolve() / item["name"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-dir", type=Path, help="directory containing the six input files for local runs")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stage", choices=["smoke", "one", "six", "all"], default="six")
    parser.add_argument("--locations", nargs="+", choices=["local", "cern"], default=["local", "cern"])
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--coffea-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--rdf-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--executable", type=Path, default=ANALYSIS.parents[1] / "build/analyses/AGC/rdf-agc-benchmark")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--chunksize", type=int, default=DEFAULT_CHUNKSIZE)
    parser.add_argument("--cpu", default=str(min(os.sched_getaffinity(0))))
    parser.add_argument("--timeout", type=int, default=3600, help="seconds per backend process")
    parser.add_argument("--phase-hooks", type=Path)
    parser.add_argument("--core-option", action="append", default=[], metavar="KEY=VALUE")
    args = parser.parse_args()
    if args.repeats < 1 or args.chunksize < 1 or len(set(args.locations)) != len(args.locations):
        parser.error("positive repetitions/chunk size and unique locations required")
    if "local" in args.locations and args.local_dir is None:
        parser.error("--local-dir required when running the local location")
    args.output.mkdir(parents=True, exist_ok=False)
    files = ttbar_files(args.local_dir)
    (args.output / "campaign-inputs.json").write_text(json.dumps({
        "agc_tag": "v2.0.0", "files": files,
        "created_utc": datetime.now(timezone.utc).isoformat()}, indent=2))
    stages = ["smoke", "one", "six"] if args.stage == "all" else [args.stage]
    all_results = {}
    for stage in stages:
        selected = files[5:] if stage == "smoke" else files[:1] if stage == "one" else files
        by_location = {}
        for location in args.locations:
            manifest = args.output.resolve() / f"{stage}-{location}.json"
            items = [{"url": item[location], "bytes": item["bytes"],
                      "expected_entries": item["expected_entries"]} for item in selected]
            manifest.write_text(json.dumps({"files": items}, indent=2))
            if args.preflight_only:
                by_location[location] = {"input": inspect_inputs(load_inputs(manifest=manifest), BRANCHES,
                                                                  checksums=True)}
                (args.output / f"{stage}-{location}-preflight.json").write_text(
                    json.dumps(by_location[location], indent=2))
            else:
                output = args.output / f"{stage}-{location}"
                command = [str(args.coffea_python), str(ANALYSIS / "benchmarks/agc_compare.py"), "run",
                           "--input-list", str(manifest), "--output", str(output),
                           "--input-origin", "AGC v2.0.0 nominal ttbar; paired CERN/local campaign",
                           "--coffea-python", str(args.coffea_python), "--rdf-python", str(args.rdf_python),
                           "--executable", str(args.executable), "--repeats", str(args.repeats),
                           "--chunksize", str(args.chunksize), "--cpu", args.cpu,
                           "--timeout", str(args.timeout), "--remote-checksums"]
                if args.phase_hooks:
                    command.extend(["--phase-hooks", str(args.phase_hooks)])
                for value in args.core_option:
                    command.extend(["--core-option", value])
                print(f"Starting {stage}/{location}", flush=True)
                with open(args.output / f"{stage}-{location}.log", "w") as log:
                    subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
                by_location[location] = json.loads((output / "results.json").read_text())
            all_results[stage] = by_location
            (args.output / "campaign-progress.json").write_text(json.dumps(all_results, indent=2))
        if set(by_location) == {"local", "cern"}:
            local, remote = by_location["local"], by_location["cern"]
            for a, b in zip(local["input"]["files"], remote["input"]["files"]):
                for field in ("bytes", "entries", "adler32"):
                    if a[field] != b[field]:
                        raise RuntimeError(f"local/CERN {field} mismatch: {a['url']}")
            if not args.preflight_only:
                checks = [compare(local["runs"][0], run) for run in remote["runs"]]
                (args.output / f"{stage}-cross-location.json").write_text(json.dumps(checks, indent=2))
                if not all(item["equal"] for item in checks):
                    raise RuntimeError("local and CERN outputs differ")
        print(f"Validated {stage}", flush=True)


if __name__ == "__main__":
    main()
