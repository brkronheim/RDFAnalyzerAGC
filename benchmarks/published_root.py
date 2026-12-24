#!/usr/bin/env python3
"""Run the pinned ROOT AGC CLI with an external manifest and input counters."""
import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from remote_campaign import metadata_records, write_json

ROOT_REVISION = "ee7946440d27a730d67a366ee495ca5c0735a57e"


def run(args):
    revision = subprocess.check_output(["git", "-C", args.checkout, "rev-parse", "HEAD"], text=True).strip()
    if revision != ROOT_REVISION or subprocess.check_output(["git", "-C", args.checkout, "diff", "HEAD", "--"]).strip():
        raise ValueError("expected a clean ROOT AGC source at the pinned commit")
    if not 1 <= args.threads <= len(os.sched_getaffinity(0)):
        raise ValueError("threads must fit the allocated CPUs")
    plan = json.loads(args.inventory.read_text())
    rows = plan["files"] if isinstance(plan, dict) else plan
    metadata = metadata_records(args.metadata) if args.metadata else {}
    grouped = defaultdict(lambda: defaultdict(list))
    ids = set()
    for row in rows:
        if row["id"] in ids:
            raise ValueError(f"duplicate source identity: {row['id']}")
        ids.add(row["id"])
        checked = metadata.get(row["id"])
        if args.metadata:
            if not checked or checked.get("entries") != row["expected_entries"]:
                raise ValueError(f"missing or invalid preflight for {row['id']}")
            if checked["url"] not in (row["url"], row["alternate_url"]):
                raise ValueError("endpoint is outside the pinned inventory")
            row = {**row, **checked}
        grouped[row["process"]][row["variation"]].append(row)
    if not grouped:
        raise ValueError("input manifest has no files")
    args.output.mkdir(parents=True, exist_ok=False)
    analysis_dir = args.checkout / "analyses/cms-open-data-ttbar"
    spec = {
        process: {
            variation: {"nevts_total": sum(item["expected_entries"] for item in files),
                        "files": [{"path": item["url"], "nevts": item["expected_entries"]} for item in files]}
            for variation, files in variations.items()
        } for process, variations in grouped.items()
    }
    write_json(args.output / "nanoaod_inputs.json", spec)
    for name in ("helpers.h", "ml_helpers.h", "models"):
        (args.output / name).symlink_to(analysis_dir / name)
    sys.path.insert(0, str(analysis_dir))
    import ROOT
    import analysis

    original = analysis.book_histos
    counts = {}
    denominators = {}
    if args.normalization_manifest is not None:
        normalized = json.loads(args.normalization_manifest.read_text())
        denominators = {(item["process"], item["variation"]): item["normalization_entries"]
                        for item in normalized["samples"]}
        if any((process, variation) not in denominators for process, groups in grouped.items() for variation in groups):
            raise ValueError("normalization manifest is missing an input group")
    if args.skip_plots:
        def skip_plots(_):
            return None

        analysis.save_plots = skip_plots
        analysis.save_ml_plots = skip_plots

    def observed(df, process, variation, nevents, inference=False):
        counts[process, variation] = (df, df.Count(), nevents)
        denominator = denominators.get((process, variation), nevents)
        if denominator < nevents:
            raise ValueError("published histogram normalization does not cover supplied events")
        return original(df, process, variation, denominator, inference=inference)

    analysis.book_histos = observed
    options = ["analysis.py", "--ncores", str(args.threads), "--no-fitting"]
    if args.inference:
        options.append("--inference")
    old_argv = sys.argv
    old_cwd = Path.cwd()
    start = time.monotonic()
    try:
        sys.argv = options
        os.chdir(args.output)
        analysis.main()
    finally:
        os.chdir(old_cwd)
        sys.argv = old_argv
    samples = []
    for (process, variation), (df, count, expected) in counts.items():
        entries = int(count.GetValue())
        if entries != expected or df.GetNRuns() != 1:
            raise ValueError(f"count or event-loop gate failed for {process}/{variation}")
        samples.append(dict(process=process, variation=variation, expected_and_observed_entries=entries,
                            event_loops=int(df.GetNRuns()),
                            normalization_entries=denominators.get((process, variation), expected), ranges=[
            dict(id=row["id"], url=row["url"], first_entry=0, stop_entry=row["expected_entries"],
                 **{key: row[key] for key in ("uuid", "bytes") if key in row})
            for row in grouped[process][variation]
        ]))
    if len(samples) != sum(len(variations) for variations in grouped.values()):
        raise ValueError("sample inventory differs")
    write_json(args.output / "receipt.json", dict(complete=True, revision=revision,
               threads=args.threads, inference=args.inference, samples=samples,
               analysis_and_output_wall_s=time.monotonic() - start,
               root_io={"bytes_read": int(ROOT.TFile.GetFileBytesRead()),
                        "read_calls": int(ROOT.TFile.GetFileReadCalls())}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("checkout", "inventory", "output"):
        parser.add_argument("--" + option, type=lambda path: Path(path).resolve(), required=True)
    parser.add_argument("--metadata", type=Path)
    parser.add_argument("--normalization-manifest", type=Path, help="preserve full-sample denominators for a shard")
    parser.add_argument("--skip-plots", action="store_true", help="skip intermediate plots in resumable runs")
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--inference", action="store_true")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
