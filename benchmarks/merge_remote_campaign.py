#!/usr/bin/env python3
"""Merge a complete remote campaign into the nine-sample fit export schema."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path

from agc_compare import compare
from remote_campaign import write_json


def worker_artifacts(sha):
    # The driver archives its own source and the optional direct RDF source
    # alongside runtime assets. Running jobs use the executable and the
    # frozen worker modules, rather than either of those copied files.
    driver_sources = {"analysis/compare.py", "analysis/bare_analysis.cc"}
    worker_helpers = {
        "agc/agc-reference.json", "agc/benchmarks/agc_compare.py", "agc/benchmarks/benchmark_inputs.py",
        "agc/benchmarks/prepare_ml.py", "agc/benchmarks/prepare_ml_stream.py",
    }
    return {key: value for key, value in sha.items() if key not in driver_sources and (
        key in ({"rdf-agc-integrated", "rdf-agc-integrated-bare", "corrections.json"} | worker_helpers)
        or key.startswith(("analysis/", "models/", "python/", "frontend/", "lib/"))
    )}


def accumulate(runs):
    import numpy as np

    first = runs[0]
    counts = first["counts"].keys()
    moments = first.get("bookkeeping", {}).keys()
    histograms = first["histograms"].keys()
    for run in runs:
        if run["counts"].keys() != counts or run.get("bookkeeping", {}).keys() != moments:
            raise ValueError("different counter inventory among shards")
        if run["histograms"].keys() != histograms:
            raise ValueError("different histogram inventory among shards")
    bank = {
        key: {
            moment: np.sum([run["histograms"][key][moment] for run in runs], axis=0).tolist()
            for moment in ("sumw", "sumw2")
        } for key in histograms
    }
    return {
        "backend": "python" if first["backend"] == "python-batch" else first["backend"], "repeat": 0,
        "counts": {name: sum(run["counts"][name] for run in runs) for name in counts},
        "bookkeeping": {name: math.fsum(run["bookkeeping"][name] for run in runs) for name in moments},
        "histograms": bank,
        **{key: math.fsum(run[key] for run in runs) for key in ("wall_s", "execute_s", "setup_s", "aggregate_cpu_s")},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("campaign", "inventory", "output"):
        parser.add_argument("--" + option, type=Path, required=True)
    args = parser.parse_args()
    directory = args.campaign.resolve()
    config = json.loads((directory / "config.json").read_text())
    receipt = json.loads((directory / "receipt.json").read_text())
    raw = args.inventory.read_bytes()
    if config["manifest_sha256"] != sha256(raw).hexdigest() or not receipt["complete"]:
        raise ValueError("complete campaign and original input manifest required")
    plan = json.loads(raw)
    if not config["stratified"] and receipt["completed_entries"] != plan["total_expected_entries"]:
        raise ValueError("the full input inventory was not processed")
    groups = defaultdict(list)
    seen = set()
    physics_artifacts = None
    driver_revisions = Counter()
    observed_archives = defaultdict(set)
    for shard in receipt["shards"].values():
        for row in shard["ranges"]:
            if row["first_entry"] != 0 or row["id"] in seen:
                raise ValueError("overlap or unexpected range in source receipt")
            seen.add(row["id"])
        result = json.loads((directory / shard["result"]).read_text())
        sample = result["sample"]
        if not result["runtime_verified_unchanged"]:
            raise ValueError("a remote worker runtime changed during execution")
        archived = result["runtime_sha256"]
        artifacts = worker_artifacts(archived)
        if artifacts.get("rdf-agc-integrated") != config["executable_sha256"]:
            raise ValueError("native executable disagrees with the campaign plan")
        if config.get("bare_executable_sha256") != artifacts.get("rdf-agc-integrated-bare"):
            raise ValueError("direct RDF executable disagrees with the campaign plan")
        if physics_artifacts is None:
            physics_artifacts = artifacts
        if artifacts != physics_artifacts:
            changed = sorted(key for key in artifacts.keys() | physics_artifacts.keys()
                             if artifacts.get(key) != physics_artifacts.get(key))
            raise ValueError(f"physics runtime changed between remote shards: {changed}")
        driver_revisions[result["driver_sha256"]] += 1
        for key, digest in archived.items():
            if key not in artifacts:
                observed_archives[key].add(digest)
        groups[sample["process"], sample["variation"]].append(result)
    expected = {row["id"] for row in plan["files"]}
    if not config["stratified"] and seen != expected:
        raise ValueError("source range union differs from the official plan")
    args.output.mkdir(parents=True, exist_ok=False)
    cases = []
    for (process, variation), parts in sorted(groups.items()):
        sample = {"process": process, "variation": variation}
        merged = [accumulate([next(run for run in chunk["runs"] if run["backend"] == backend)
                              for chunk in parts]) for backend in config["backends"]]
        checks = [{**compare(merged[0], run), "backend": run["backend"]} for run in merged]
        expected_count = sum(part["physical_input"]["total_entries"] for part in parts)
        if not all(check["equal"] for check in checks) or any(run["counts"]["input"] != expected_count for run in merged):
            raise ValueError(f"merged validation failed for {sample}")
        for run in merged:
            if run["bookkeeping"].keys() != merged[0]["bookkeeping"].keys() or not all(
                math.isclose(value, merged[0]["bookkeeping"][name], rel_tol=1e-10, abs_tol=1e-8)
                for name, value in run["bookkeeping"].items()
            ):
                raise ValueError(f"merged generator-weight validation failed for {sample}")
        yields = {}
        for run in merged:
            yields[run["backend"]] = {
                key: {moment: {"sum_in_range": math.fsum(values[1:-1]), "underflow": values[0],
                               "overflow": values[-1], "sum_with_flows": math.fsum(values)}
                      for moment, values in payload.items()}
                for key, payload in run["histograms"].items() if "reco/" in key
            }
        path = args.output.resolve() / (process + "__" + variation + ".json")
        write_json(path, {"complete": True, "contract": parts[0]["contract"], "runs": merged,
                          "scope": "disjoint whole-file shard reduction", "chunksize": config["chunksize"],
                          "medians": {row["backend"]: {"throughput_khz": expected_count / row["wall_s"] / 1000}
                                      for row in merged}, "checks": checks, "normalization": parts[0]["normalization"], "region_yields": yields})
        cases.append({**sample, "events": expected_count, "results": str(path), "histograms": len(merged[0]["histograms"])})
    write_json(args.output / "suite.json", {"complete": len(cases) == len(plan["samples"]), "cases": cases,
               "total_input_events": sum(case["events"] for case in cases), "aggregate_rates": {},
               "worker_runtime_sha256": physics_artifacts, "driver_sha256_counts": driver_revisions,
               "archived_outside_worker_runtime": {key: sorted(variants) for key, variants in sorted(observed_archives.items())
                                                   if len(variants) > 1},
               "rate_definition": "sum of worker durations for the group, independent of campaign wall time"})


if __name__ == "__main__":
    main()
