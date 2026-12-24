#!/usr/bin/env python3
"""Alternate live and explicitly snapshotted provenance with the same frozen binary."""
import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
from tempfile import TemporaryDirectory
import time

from common import REPO, compare_atlas
from benchmark_metrics import rates
from worker_config import read_config, write_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cpu", default=str(min(os.sched_getaffinity(0))))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    reference = json.loads((args.suite / "upstream-reference.json").read_text())
    records = []
    for repeat in range(3):
        for mode in (["snapshot", "live"] if repeat % 2 == 0 else ["live", "snapshot"]):
            directory = args.output / f"{repeat}_{mode}"
            directory.mkdir()
            envelope_start = time.perf_counter()
            settings = {}
            if mode == "snapshot":
                revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip()
                dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=REPO))
                settings = {"metadataAnalysisGitHash": revision, "metadataAnalysisGitDirty": dirty}
            snapshot_s = time.perf_counter()-envelope_start
            with TemporaryDirectory(prefix="atlas-provenance-ab-") as temporary:
                scratch = Path(temporary)
                jobs = []
                for original in sorted((args.suite / "0_core").glob("*.4lep.*")):
                    if original.suffix not in {".txt", ".yaml", ".yml"}:
                        continue
                    cfg = read_config(original)
                    cfg.pop("metadataAnalysisGitHash", None)
                    cfg.pop("metadataAnalysisGitDirty", None)
                    for key in ("saveFile", "metaFile"):
                        cfg[key] = str(scratch / Path(cfg[key]).name)
                    target = (scratch / original.name).with_suffix(".yaml")
                    write_config({**cfg, **settings}, target)
                    jobs.append(str(target))
                if len(jobs) != 12:
                    raise ValueError("expected twelve archived per-sample configurations")
                (scratch / "jobs.txt").write_text("\n".join(jobs)+"\n")
                command = ["taskset", "-c", args.cpu, str((args.suite / "runtime/rdf-agc-atlas").resolve()),
                           "core", str(scratch / "jobs.txt"), str(scratch / "result.json")]
                start = time.perf_counter()
                with open(scratch / "stdout.log", "w") as stdout, open(scratch / "stderr.log", "w") as stderr:
                    subprocess.run(command, stdout=stdout, stderr=stderr, check=True,
                                   env=dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1"))
                wall = time.perf_counter()-start
                envelope = time.perf_counter()-envelope_start
                payload = json.loads((scratch / "result.json").read_text())
                payload.update(wall_s=wall, mode=mode, repeat=repeat, snapshot_collection_s=snapshot_s,
                               wall_with_snapshot_s=envelope,
                               throughput_with_snapshot_khz=payload["counts"]["input"]/envelope/1000)
                payload.update(rates(payload))
                payload["comparison"] = compare_atlas(reference, payload)
                if not payload["comparison"]["equal"]:
                    raise RuntimeError("provenance optimization changed physics outputs")
                shutil.copytree(scratch, directory, dirs_exist_ok=True)
            records.append(payload)
            (args.output / "results.json").write_text(json.dumps({"runs": records}, indent=2))
            print(f"{mode} r{repeat}: worker={payload['throughput_khz']:.2f} kHz, "
                  f"including snapshot={payload['throughput_with_snapshot_khz']:.2f} kHz", flush=True)
    medians = {mode: {key: statistics.median(record[key] for record in records if record["mode"] == mode)
                      for key in ("wall_s", "throughput_khz", "throughput_with_snapshot_khz", "snapshot_collection_s")}
               for mode in ("snapshot", "live")}
    (args.output / "results.json").write_text(json.dumps({"runs": records, "medians": medians, "complete": True}, indent=2))


if __name__ == "__main__":
    main()
