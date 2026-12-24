#!/usr/bin/env python3
"""Check one strict Python/Numba session across independently normalized AGC jobs."""
import argparse
import json
import os
from pathlib import Path
import resource
import sys
import time

from agc_compare import compare, digest
from remote_campaign import write_json
from runtime_artifacts import runtime_matches


def case_records(campaign):
    summary = json.loads((campaign / "receipt.json").read_text())
    if not summary["complete"]:
        raise ValueError("the source campaign must have complete range coverage")
    cases = []
    for receipt in summary["shards"].values():
        path = campaign / receipt["result"]
        report = json.loads(path.read_text())
        runtime = path.parent / "runtime"
        if not runtime_matches(runtime, report["runtime_sha256"]) or not report["strict_systematics"]:
            raise ValueError(f"invalid source runtime for {receipt['id']}")
        cases.append((receipt, report, runtime))
    # Exercise transitions between the nominal mixed graph and alternate samples.
    cases.sort(key=lambda case: (case[1]["sample"]["variation"] != "nominal",
                                 case[1]["sample"]["process"] != "ttbar", case[0]["id"]))
    ordered = []
    while cases:
        ordered.append(cases.pop(0))
        if cases and cases[-1][1]["sample"]["variation"] != "nominal":
            ordered.append(cases.pop())
    return ordered


def replay(cases, output):
    sys.path[:0] = [str(cases[0][2] / name) for name in ("analysis", "frontend", "python")]
    from analysis import build
    from rdfanalysis import AnalysisConfig, AnalysisSession
    import ROOT

    first = cases[0][1]["contract"]["feature_names"][0]
    base = cases[0][1]["runtime_sha256"]
    common = {name: checksum for name, checksum in base.items()
              if name in ("corrections.json", "rdf-agc-integrated") or name.startswith(("models/", "python/"))}
    rows = []
    with AnalysisSession(max_jobs=len(cases), max_numba_signatures=64) as session:
        for receipt, case, runtime in cases:
            if any(case["runtime_sha256"].get(name) != checksum for name, checksum in common.items()):
                raise ValueError("different model, binding or correction artifact in source jobs")
            source = next(run for run in case["runs"] if run["backend"] == "python-batch")
            config_path = Path(source["command"][source["command"].index("--config") + 1])
            settings = json.loads(config_path.read_text())
            options = settings["options"]
            options.pop("metaFile", None)
            cfg = AnalysisConfig(files=settings["files"], output=str(output / (receipt["id"] + ".root")),
                                 skim=False, systematics=settings["systematics"],
                                 strict_systematics=settings["strict_systematics"], options=options)
            start = time.monotonic()
            before_bytes = ROOT.TFile.GetFileBytesRead()
            before_calls = ROOT.TFile.GetFileReadCalls()
            run = session.run(cfg, build).as_dict()
            elapsed = time.monotonic() - start
            counts = {"input": run["counts"]["input"], "selected": run["counts"][first],
                      "permutation_rows": int(run["sums"]["permutation_rows"])}
            for key in source["counts"]:
                if key.startswith("selected/"):
                    label = key.split("/", 1)[1]
                    counts[key] = run["counts"][first if label == "Nominal" else label + "/" + first]
            candidate = {"counts": counts, "histograms": run["histograms"]}
            check = compare(source, candidate)
            if not check["equal"] or counts["input"] != receipt["expected_and_observed_entries"]:
                raise ValueError(f"persistent session changes physics or coverage for {receipt['id']}: {check}")
            if run["event_loops"] != 1:
                raise ValueError("expected a single RDataFrame event loop per job")
            sums = {name: run["sums"][name] for name in source["bookkeeping"]}
            if sums != source["bookkeeping"]:
                raise ValueError(f"persistent session changes generator sums for {receipt['id']}")
            with Path("/proc/self/statm").open() as statm:
                resident = int(statm.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**20
            rows.append({
                "id": receipt["id"], "ranges": receipt["ranges"], "sample": case["sample"],
                "normalization": receipt["normalization"], "systematic_mode": case["systematic_mode"],
                "counts": counts, "bookkeeping": sums, "wall_s": elapsed,
                "histogram_slices": len(candidate["histograms"]), "comparison": check,
                "compilation": run["compilation"], "event_loops": run["event_loops"],
                "rss_after_job_mib": resident, "peak_process_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
                "root_io": {"bytes_read": ROOT.TFile.GetFileBytesRead() - before_bytes,
                            "read_calls": ROOT.TFile.GetFileReadCalls() - before_calls},
            })
            write_json(output / "progress.json", {"jobs": rows})
            print(receipt["id"], counts["input"], run["compilation"]["numba_kernels_compiled"], flush=True)
        return {"jobs": rows, "cache": session.cache_info, "verified_runtime_sha256": common}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign", required=True, type=lambda path: Path(path).resolve())
    parser.add_argument("--output", required=True, type=lambda path: Path(path).resolve())
    args = parser.parse_args()
    cases = case_records(args.campaign)
    args.output.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()
    report = replay(cases, args.output)
    write_json(args.output / "results.json", report | {
        "complete": True, "scope": "strict single-process session; per-job fresh process outputs are physics oracles",
        "source_receipt_sha256": digest(args.campaign / "receipt.json"), "cpu_affinity": sorted(os.sched_getaffinity(0)),
        "session_wall_s": time.monotonic() - start, "cpu_s": time.process_time(),
    })


if __name__ == "__main__":
    main()
