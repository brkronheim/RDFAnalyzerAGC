#!/usr/bin/env python3
"""Controlled CMS graph and ML routing/sink experiments with frozen binaries."""
import argparse
import json
import os
import sys
from pathlib import Path
import shutil
import statistics
import subprocess
import time

from agc_compare import REPO, compare, digest
from benchmark_inputs import inspect_inputs, load_inputs
from ml_compare import validate


def main():
    import numpy as np
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workload", choices=("cms", "ml"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--input-list", type=Path)
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--modes", nargs="+")
    parser.add_argument("--sinks", nargs="+", default=["snapshot"], choices=("snapshot", "checksum"))
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--cpu", default=str(min(os.sched_getaffinity(0))))
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--warmup", type=int, default=0, help="untimed full first-case passes before comparisons")
    parser.add_argument("--shape-scales", nargs="+", type=float, help="CMS stress scales, first must be 1.03; new contract")
    parser.add_argument("--executable", type=Path)
    parser.add_argument("--frontend", choices=("native", "python"), default="native")
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("positive repeats required")
    args.output.mkdir(parents=True, exist_ok=False)
    runtime = args.output.resolve()/"runtime"
    runtime.mkdir()
    name = "rdf-agc-benchmark" if args.workload == "cms" else "rdf-agc-inference"
    executable = args.executable or REPO/"build/analyses/AGC"/name
    binary = runtime/name
    shutil.copy2(executable, binary)
    info = {"workload": args.workload, "cpu": args.cpu, "executable_sha256": digest(binary), "runs": [],
            "sources": {str(p.relative_to(REPO)): digest(p) for p in (REPO/"analyses/AGC/src").glob("*") if p.is_file()},
            "rate_definition": "all input events (CMS) or permutation rows (ML) / worker wall seconds / 1000"}
    info["frontend"] = args.frontend
    module_dir = runtime/"python"
    module_dir.mkdir()
    info["python_native_modules"] = {}
    for path in (REPO/"build/python").glob("rdfanalyzer*.so"):
        shutil.copy2(path, module_dir/path.name)
        info["python_native_modules"][path.name] = digest(path)
    info["python_sources"] = {p.name: digest(p) for p in (REPO/"analyses/AGC/python").glob("*.py")}
    if args.workload == "cms":
        if args.reference is None or args.input_list is None:
            parser.error("CMS requires --reference and --input-list")
        reference = json.loads(args.reference.read_text())
        expected = reference["runs"][0]
        items = load_inputs(manifest=args.input_list)
        from agc_compare import BRANCHES
        info["input"] = inspect_inputs(items, BRANCHES)
        for before, after in zip(reference["input"]["files"], info["input"]["files"], strict=True):
            for field in ("url", "entries", "bytes", "sha256"):
                if before[field] != after[field]:
                    raise ValueError(f"reference input {field} changed")
        files = [item["url"] for item in items]
        cases = args.modes or ["bundled", "split", "factored"]
        if not set(cases) <= {"bundled", "split", "factored", "factored-gated", "fused"}:
            parser.error("unknown CMS layout")
        if args.shape_scales:
            if cases[0] != "bundled": parser.error("shape stress needs bundled first as its reference")
            expected = None
            info["shape_stress_scales"] = args.shape_scales
        if args.frontend == "python" and (args.shape_scales or not set(cases) <= {"bundled", "split", "factored"}):
            parser.error("CMS Python supports the three nominal-scale layouts only")
    else:
        if args.dataset is None:
            parser.error("ML requires --dataset")
        dataset = args.dataset.resolve()
        manifest = json.loads((dataset/"manifest.json").read_text())
        for name, expected_hash in manifest["assets"].items():
            if digest(dataset/name) != expected_hash:
                raise ValueError(f"canonical asset hash differs: {name}")
        with np.load(dataset/"reference.npz") as values:
            scores, counts = values["score"], values["permutation_counts"]
        info["input"] = manifest
        models = args.output.resolve()/"models.txt"
        models.write_text("\n".join(f"file={dataset / ('model_'+fold+'.txt')} name=score_{fold} "
                                    f"inputVariables={','.join('f'+str(i) for i in range(20))} runVar=run_{fold}_model"
                                    for fold in ("even", "odd"))+"\n")
        columns = args.output.resolve()/"columns.txt"
        columns.write_text("row\nscore\n")
        cases = [f"{mode}:{sink}" for mode in (args.modes or ["plugin", "routed-vector", "routed"]) for sink in args.sinks]
    for repeat in range(-args.warmup, args.repeats):
        order = cases[:1] if repeat < 0 else cases[repeat%len(cases):]+cases[:repeat%len(cases)]
        if repeat%2: order = order[::-1]
        for case in order:
            directory = args.output.resolve()/f"{repeat}_{case.replace(':', '_')}"
            directory.mkdir()
            output = directory/"result.json"
            config = directory/"analysis.txt"
            if args.workload == "cms":
                config.write_text(f"fileList={','.join(files)}\nthreads=1\nenableSkim=false\n"
                                  f"metaFile={directory/'metadata.root'}\nenableSystematics=true\n"
                                  f"enableCounters=true\nbatch=true\nagcGraphLayout={case}\n")
                if args.shape_scales:
                    with config.open("a") as stream: stream.write("agcShapeScales="+','.join(map(str, args.shape_scales))+"\n")
                command = [str(binary), "core", str(config), str(output)]
                if args.frontend == "python":
                    command = [str(args.python), str(REPO/"analyses/AGC/python/analysis.py"),
                               "--input-list", str(args.input_list), "--output", str(output), "--graph-layout", case]
            else:
                mode, sink = case.split(":")
                config.write_text(f"fileList={dataset/'features.root'}\nthreads=1\nenableSystematics=false\n"
                                  f"enableSkim={str(sink == 'snapshot').lower()}\nsaveTree=Events\n"
                                  f"saveFile={directory/'predictions.root'}\nsaveConfig={columns}\nbdtConfig={models}\n"
                                  f"metaFile={directory/'metadata.root'}\nskimCompressionAlgorithm=zlib\nskimCompressionLevel=1\n"
                                  f"enableCounters=true\nbatch=true\nagcInferenceMode={mode}\nagcInferenceSink={sink}\n")
                if mode == "combined":
                    with config.open("a") as stream: stream.write("bdtCombineModels=true\n")
                if mode == "plugin-prepacked":
                    aliases = directory/"aliases.txt"
                    aliases.write_text("existingName=features newName=input_score_even\nexistingName=features newName=input_score_odd\n")
                    with config.open("a") as stream: stream.write(f"aliasConfig={aliases}\n")
                command = [str(binary), str(config), str(output)]
                if args.frontend == "python":
                    if mode not in ("plugin", "combined", "plugin-prepacked"):
                        parser.error("Python diagnostic uses existing plugin modes only")
                    command = [str(args.python), str(REPO/"analyses/AGC/python/inference.py"),
                               "--config", str(config), "--output", str(output)]
            command = ["taskset", "-c", args.cpu, *command]
            started = time.perf_counter()
            with (directory/"stdout.log").open("w") as stdout, (directory/"stderr.log").open("w") as stderr:
                subprocess.run(command, check=True, timeout=args.timeout, stdout=stdout, stderr=stderr,
                               env=dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1",
                                        RDF_AGC_PYTHON_MODULE_DIR=str(module_dir)))
            wall = time.perf_counter()-started
            payload = json.loads(output.read_text())
            if payload["event_loops"] != 1:
                raise ValueError("expected one event loop")
            if args.workload == "cms":
                if expected is None:
                    if payload["counts"]["input"] != info["input"]["total_entries"]:
                        raise ValueError("stress reference entry count differs")
                    expected = payload
                    info["stress_reference"] = payload
                comparison = compare(expected, payload)
                entries = payload["counts"]["input"]
            elif sink == "snapshot":
                comparison = validate(directory/"predictions.root", scores, counts)
                entries = payload["rows"]
            else:
                comparison = {"equal": payload["rows"] == len(scores) and all(np.isfinite(payload[k]) for k in ("score_sum", "score_square_sum")),
                              "scope": "finite moments and row count; cross-mode moments checked at suite completion"}
                entries = payload["rows"]
            if not comparison["equal"]:
                raise ValueError(comparison)
            payload.update(case=case, repeat=repeat, command=command, wall_s=wall, throughput_khz=entries/wall/1000,
                           execute_throughput_khz=entries/payload["execute_s"]/1000, comparison=comparison)
            info.setdefault("warmups" if repeat < 0 else "runs", []).append(payload)
            (args.output/"results.json").write_text(json.dumps(info, indent=2))
            print(case, repeat, round(payload["throughput_khz"], 3), "kHz", flush=True)
    checksums = [r for r in info["runs"] if r.get("sink") == "checksum"]
    if checksums:
        for r in checksums:
            for field in ("score_sum", "score_square_sum"):
                if not np.isclose(r[field], checksums[0][field], rtol=1e-12, atol=1e-8):
                    raise ValueError(f"checksum mismatch: {r['case']} {field}")
        info["checksum_comparison"] = "row counts and both double moments agree across modes; snapshot variants validate every score/winner"
    info["medians"] = {case: {key: statistics.median(r[key] for r in info["runs"] if r["case"] == case)
                              for key in ("wall_s", "execute_s", "cpu_s", "peak_rss_mib", "throughput_khz", "execute_throughput_khz")}
                       for case in cases}
    info["complete"] = True
    (args.output/"results.json").write_text(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
