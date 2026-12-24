#!/usr/bin/env python3
"""Validate and benchmark complete ATLAS HZZ inputs against the pinned processor."""
import argparse
import ast
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from common import AGC, HERE, REPO, BRANCHES, compare_atlas, samples
from agc_compare import digest
from worker_config import write_config
from benchmark_inputs import uproot_options
from benchmark_metrics import enrich, rates

from benchmark_inputs import DEFAULT_CHUNKSIZE


def prepare_inputs(directory, output, sample=None):
    import uproot
    inventory = json.loads((AGC / "datasets/atlas-v2-files.json").read_text())
    files = []
    for entry in inventory["files"]:
        name = entry["url"].rsplit("/", 1)[1]
        if sample is not None and Path(name).stem != sample:
            continue
        path = directory.resolve() / name
        before = path.stat()
        if before.st_size != entry["bytes"]:
            raise ValueError(f"incomplete/different ATLAS copy: {path}")
        with uproot.open(str(path), **uproot_options(str(path))) as source:
            tree = source["mini"]
            if tree.num_entries != entry["entries"] or set(BRANCHES)-set(tree.keys()):
                raise ValueError(f"ATLAS metadata/branch mismatch: {path}")
        checksum = digest(path)
        if checksum != entry["sha256"]:
            raise ValueError(f"ATLAS file digest differs from the pinned public copy: {path}")
        after = path.stat()
        if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
            raise ValueError(f"ATLAS copy changed during validation: {path}")
        files.append({**entry, "origin": entry["url"], "url": str(path), "sha256": checksum,
                      "bytes": before.st_size, "entries": entry["entries"]})
    if not files:
        raise ValueError("sample absent from the ATLAS input manifest")
    manifest = output / "inputs.json"
    manifest.write_text(json.dumps({**inventory, "files": files}, indent=2))
    return manifest, files


def suite(args):
    args.output.mkdir(parents=True, exist_ok=False)
    args.output = args.output.resolve()
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=args.reference, text=True).strip()
    if commit != "c37bf595519089fb1f20272721c705a20cd34d24":
        raise ValueError("reference must be pinned to AGC v2.0.0")
    reference_assets = ["HZZ_analysis_pipeline.py", "utils/infofile.py"]
    for relative in reference_assets:
        path = "analyses/atlas-open-data-hzz/"+relative
        if (args.reference / path).read_bytes() != subprocess.check_output(["git", "show", f"HEAD:{path}"], cwd=args.reference):
            raise ValueError(f"modified upstream reference: {relative}")
    normalization_path = args.reference / "analyses/atlas-open-data-hzz/utils/infofile.py"
    normalization_node = next(node for node in ast.parse(normalization_path.read_text()).body
                              if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "infos"
                                                                      for target in node.targets))
    upstream_normalizations = ast.literal_eval(normalization_node.value)
    local_normalizations = json.loads((HERE / "config/normalizations.json").read_text())
    if local_normalizations["source_sha256"] != digest(normalization_path) or any(
            record != upstream_normalizations[sample] for sample, record in local_normalizations["samples"].items()):
        raise ValueError("normalization table differs from pinned upstream source")
    manifest, files = prepare_inputs(args.inputs, args.output, args.sample)
    snapshot_start = time.perf_counter()
    git_hash = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=AGC, text=True).strip()
    git_dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=AGC))
    snapshot_s = time.perf_counter()-snapshot_start
    from oracle import reference
    oracle = reference(manifest, args.reference)
    (args.output / "upstream-reference.json").write_text(json.dumps(oracle, indent=2))
    runtime = args.output / "runtime"
    runtime.mkdir()
    executable = runtime / "rdf-agc-atlas"
    shutil.copy2(args.executable, executable)
    module = runtime / "python"
    module.mkdir()
    for path in (args.module_dir or REPO / "build/python").glob("rdfanalyzer*.so"):
        shutil.copy2(path, module / path.name)
    info = {"schema_version": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
            "agc_commit": commit, "task": "ATLAS HZZ direct TTree; FuncADL four-lepton preselection",
            "input": {"files": files, "total_entries": sum(item["entries"] for item in files),
                      "total_bytes": sum(item["bytes"] for item in files)},
            "sources": {str(path.relative_to(AGC)): digest(path) for path in HERE.rglob("*")
                        if path.is_file() and path.suffix in (".py", ".cc", ".h", ".txt", ".json")},
            "executable_sha256": digest(executable),
            "python_modules": {path.name: digest(path) for path in module.glob("*.so")},
            "analysis_git_snapshot": {"hash": git_hash, "dirty": git_dirty, "collection_s": snapshot_s,
                                      "used_by_workers": not args.live_git_provenance},
            "strict_systematics": args.strict, "cpu_affinity": args.cpu, "chunksize": args.chunksize, "runs": []}
    for repeat in range(args.repeats):
        order = args.backends if repeat % 2 == 0 else args.backends[::-1]
        for backend in order:
            directory = args.output / f"{repeat}_{backend}"
            directory.mkdir()
            scratch = TemporaryDirectory(prefix="rdf-agc-atlas-") if args.worker_storage == "scratch" else None
            worker_directory = Path(scratch.name) if scratch else directory
            output = worker_directory / "result.json"
            if backend in ("bare", "core"):
                jobs = worker_directory / "jobs.txt"
                configs = []
                for item in samples(manifest):
                    config = worker_directory / f"{item['name']}.yaml"
                    settings = dict(fileList=item['url'], treeList="mini", threads=1, enableSkim=False,
                                    batch=True, enableSystematics=True, enableCounters=True,
                                    intConfig=str(HERE / "config/selection.yaml"),
                                    saveFile=str(worker_directory / "unused.root"),
                                    metaFile=str(worker_directory / (item['name'] + "-metadata.root")),
                                    atlasSample=item['name'], atlasCategory=item['category'],
                                    atlasData=item['is_data'], atlasNormalization=format(item['normalization'], '.17g'))
                    if not args.live_git_provenance:
                        settings.update(metadataAnalysisGitHash=git_hash, metadataAnalysisGitDirty=git_dirty)
                    if backend == "core" and args.strict:
                        settings["strictSystematics"] = True
                    if args.audit_events:
                        settings["atlasAuditEvents"] = True
                    write_config(settings, config)
                    configs.append(str(config))
                jobs.write_text("\n".join(configs)+"\n")
                command = [str(executable), backend, str(jobs), str(output)]
            else:
                script = "analysis.py" if backend == "python" else "coffea_analysis.py"
                command = [str(args.python), str(HERE / script), "--manifest", str(manifest), "--output", str(output)]
                if args.audit_events:
                    command.append("--audit-events")
                if backend == "python" and args.strict:
                    command.append("--strict")
                if backend == "coffea":
                    command += ["--chunksize", str(args.chunksize)]
            command = ["taskset", "-c", args.cpu, *command]
            env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1",
                       RDF_AGC_PYTHON_MODULE_DIR=str(module))
            if not args.live_git_provenance:
                env.update(RDF_AGC_ANALYSIS_GIT_HASH=git_hash, RDF_AGC_ANALYSIS_GIT_DIRTY=str(git_dirty).lower())
            if args.phase_hooks and backend != "coffea":
                env["LD_PRELOAD"] = str(args.phase_hooks.resolve()) + (
                    ":"+env["LD_PRELOAD"] if env.get("LD_PRELOAD") else "")
            start = time.perf_counter()
            with open(worker_directory / "stdout.log", "w") as stdout, open(worker_directory / "stderr.log", "w") as stderr:
                subprocess.run(command, env=env, stdout=stdout, stderr=stderr, check=True, timeout=args.timeout)
            wall = time.perf_counter()-start
            payload = json.loads(output.read_text())
            stage_start = time.perf_counter()
            if scratch:
                shutil.copytree(worker_directory, directory, dirs_exist_ok=True)
                scratch.cleanup()
            stageout = time.perf_counter()-stage_start
            payload.update(wall_s=wall, repeat=repeat, command=command, worker_storage=args.worker_storage,
                           stageout_s=stageout, wall_with_stageout_s=wall+stageout,
                           throughput_with_stageout_khz=payload["counts"]["input"]/(wall+stageout)/1000)
            payload.update(rates(payload))
            payload["comparison"] = compare_atlas(oracle, payload)
            if backend != "coffea" and any(item["event_loops"] != 1 for item in payload["samples"]):
                raise RuntimeError("expected one event loop per sample")
            info["runs"].append(payload)
            (args.output / "results.json").write_text(json.dumps(info, indent=2))
            print(f"{backend} r{repeat}: {payload['throughput_khz']:.2f} kHz; "
                  f"agreement={payload['comparison']['equal']}", flush=True)
    enrich(info)
    if args.audit_events:
        import numpy as np
        from hashlib import sha256
        def index(run):
            rows = {row[0]: row[1:] for row in run["event_rows"]}
            if len(rows) != len(run["event_rows"]) or len(rows) != run["counts"][args.sample + "/selected"]:
                raise ValueError("ATLAS audit row inventory differs from the selected count")
            return rows
        reference_rows = index(next(run for run in info["runs"] if run["backend"] == "coffea"))
        info["event_comparisons"] = []
        for run in info["runs"]:
            rows = index(run)
            keys = sorted(reference_rows.keys() & rows.keys())
            ref = np.asarray([reference_rows[key] for key in keys])
            observed = np.asarray([rows[key] for key in keys])
            missing = sorted(reference_rows.keys() - rows.keys())
            extra = sorted(rows.keys() - reference_rows.keys())
            mismatch = ~np.isclose(observed, ref, rtol=1e-10, atol=1e-8)
            info["event_comparisons"].append({"backend": run["backend"], "equal": not missing and not extra and not mismatch.any(),
                "selected": len(rows), "negative": sum(value[1] < 0 for value in rows.values()),
                "entry_sha256": sha256(json.dumps(sorted(rows)).encode()).hexdigest(),
                "missing": missing, "extra": extra, "numeric_mismatches": [keys[i] for i in np.flatnonzero(mismatch.any(axis=1))],
                "max_abs_by_column": np.max(np.abs(observed - ref), axis=0).tolist() if keys else []})
    info["complete"] = True
    info["all_equal"] = all(run["comparison"]["equal"] for run in info["runs"]) and all(
        check["equal"] for check in info.get("event_comparisons", []))
    (args.output / "results.json").write_text(json.dumps(info, indent=2))
    if not info["all_equal"]:
        raise RuntimeError("ATLAS output differs from pinned upstream processor; inspect comparison records")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--executable", type=Path, default=REPO / "build/analyses/AGC/rdf-agc-atlas")
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--module-dir", type=Path, help="directory with the matching rdfanalyzer module")
    parser.add_argument("--sample", help="one sample stem for a focused validation")
    parser.add_argument("--audit-events", action="store_true")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--chunksize", type=int, default=DEFAULT_CHUNKSIZE)
    parser.add_argument("--cpu", default=str(min(os.sched_getaffinity(0))))
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--worker-storage", choices=["scratch", "output"], default="scratch",
                        help="scratch writes worker artifacts to the system temporary directory; parent stage-out is measured separately")
    parser.add_argument("--live-git-provenance", action="store_true", help="ablation: rescan Git for every Analyzer")
    parser.add_argument("--phase-hooks", type=Path, help="diagnostic ROOT JIT/event-loop timers")
    parser.add_argument("--backends", nargs="+", choices=["bare", "core", "python", "coffea"],
                        default=["bare", "core", "python", "coffea"])
    args = parser.parse_args()
    if args.repeats < 1 or args.chunksize < 1 or len(set(args.backends)) != len(args.backends):
        parser.error("positive repeat/chunk counts and unique backends required")
    if args.audit_events and (not args.sample or args.sample.startswith("data_") or "coffea" not in args.backends):
        parser.error("event audit requires one named MC sample and the Coffea control")
    suite(args)
