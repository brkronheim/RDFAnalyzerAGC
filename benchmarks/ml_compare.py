#!/usr/bin/env python3
"""Compare AGC v2 FastForest graph inference against Coffea/XGBoost.

Canonical feature preparation is excluded. Each timed child loads models,
reads the same feature TTree, evaluates both routed folds and writes row/score.
"""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import resource
import shutil
import statistics
import subprocess
import sys
import time
import platform
from datetime import datetime, timezone

from agc_compare import ANALYSIS, REPO, digest

from benchmark_inputs import DEFAULT_CHUNKSIZE


def coffea_worker(args):
    started = time.perf_counter()
    import numpy as np
    import awkward as ak
    import uproot
    import xgboost as xgb
    from coffea import processor
    from coffea.nanoevents import BaseSchema
    models = {}
    for fold in ("even", "odd"):
        model = xgb.Booster(params={"nthread": 1})
        model.load_model(args.dataset / f"model_{fold}.json")
        model.set_param({"nthread": 1})
        models[fold] = model
    loaded = time.perf_counter()

    class Inference(processor.ProcessorABC):
        def process(self, events):
            features = np.column_stack([ak.to_numpy(events[f"f{i}"]) for i in range(20)])
            event = ak.to_numpy(events.event)
            score = np.empty(len(events), dtype="float32")
            for fold in ("even", "odd"):
                selected = event % 2 == (1 if fold == "even" else 0)
                if np.any(selected):
                    score[selected] = models[fold].inplace_predict(features[selected])
            return {"row": processor.column_accumulator(ak.to_numpy(events.row)),
                    "score": processor.column_accumulator(score)}

        def postprocess(self, accumulator):
            return accumulator

    runner = processor.Runner(executor=processor.IterativeExecutor(), schema=BaseSchema,
                              chunksize=args.chunksize)
    booked = time.perf_counter()
    result = runner({"agc_ml": [str(args.dataset / "features.root")]}, Inference(), treename="Events",
                    uproot_options={"handler": uproot.source.file.MultithreadedFileSource, "num_workers": 1})
    arrays = {key: result[key].value for key in ("row", "score")}
    with uproot.recreate(args.output.parent / "predictions.root", compression=uproot.ZLIB(1)) as output:
        output.mktree("Events", {key: value.dtype for key, value in arrays.items()})
        output["Events"].extend(arrays)
    finished = time.perf_counter()
    payload = {"backend": "coffea", "rows": len(arrays["row"]),
               "setup_s": booked - started, "model_load_s": loaded - started,
               "execute_s": finished - booked, "cpu_s": time.process_time(),
               "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.,
               "versions": {key: importlib.metadata.version(key) for key in ("coffea", "numpy", "uproot")},
               "xgboost_version": xgb.__version__}
    args.output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def validate(path, reference, counts):
    import numpy as np
    import uproot
    with uproot.open(path, handler=uproot.source.file.MultithreadedFileSource, num_workers=1,
                     decompression_executor=uproot.source.futures.TrivialExecutor(),
                     interpretation_executor=uproot.source.futures.TrivialExecutor()) as source:
        values = source["Events"].arrays(["row", "score"], library="np")
    order = np.argsort(values["row"])
    row, score = values["row"][order], values["score"][order]
    if not np.array_equal(row, np.arange(len(reference))):
        return {"equal": False, "reason": "missing or duplicate permutation rows"}
    equal = np.isfinite(score).all() and np.allclose(score, reference, rtol=2e-5, atol=2e-6)
    exact_winners = 0
    material_winners = 0
    begin = 0
    for count in counts:
        end = begin + count
        chosen = int(np.argmax(score[begin:end]))
        expected = int(np.argmax(reference[begin:end]))
        exact_winners += chosen != expected
        material_winners += (reference[begin + expected] - reference[begin + chosen]) > 2e-6
        begin = end
    return {"equal": bool(equal and material_winners == 0), "rtol": 2e-5, "atol": 2e-6,
            "max_abs_score_delta": float(np.max(np.abs(score - reference))),
            "different_winner_indices": int(exact_winners), "materially_different_winners": int(material_winners),
            "winner_policy": "report exact index differences; reject reference-score loss above 2e-6"}


def suite(args):
    import numpy as np
    dataset = args.dataset.resolve()
    manifest = json.loads((dataset / "manifest.json").read_text())
    for name, expected in manifest["assets"].items():
        if digest(dataset / name) != expected:
            raise ValueError(f"prepared asset hash differs: {name}")
    if manifest["reference_commit"] != "c37bf595519089fb1f20272721c705a20cd34d24":
        raise ValueError("expected AGC v2.0.0")
    args.output.mkdir(parents=True, exist_ok=False)
    with np.load(dataset / "reference.npz") as reference:
        scores, counts = reference["score"], reference["permutation_counts"]
    info = {"schema_version": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
            "host": platform.platform(), "cpu_affinity": args.cpu, "task": manifest, "runs": [],
            "sources": {name: digest(ANALYSIS / name) for name in
                        ("src/inference.cc", "python/inference.py", "benchmarks/prepare_ml.py",
                         "benchmarks/prepare_ml_stream.py", "benchmarks/ml_compare.py")},
            "executable_sha256": digest(args.executable),
            "framework_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip(),
            "framework_diff_sha256": hashlib.sha256(subprocess.check_output(["git", "diff"], cwd=REPO)).hexdigest(),
            "python_modules": {str(path): digest(path) for path in (REPO / "build/python").glob("rdfanalyzer*.so")},
            "chunksize": args.chunksize,
            "rate_definition": {"permutation_throughput_khz": "canonical permutation rows / worker wall seconds / 1000",
                                "canonical_event_throughput_khz": "selected canonical events / worker wall seconds / 1000"},
            "output_compression": "ZLIB level 1 in ROOT and Uproot; basket layouts are backend defaults",
            "environment": subprocess.check_output([str(args.coffea_python), "-m", "pip", "freeze", "--local"], text=True).splitlines()}
    if args.baseline_executable:
        info["baseline_executable_sha256"] = digest(args.baseline_executable)
    runtime = args.output.resolve() / "runtime"
    runtime.mkdir()
    current_binary = runtime / "rdf-agc-inference"
    shutil.copy2(args.executable, current_binary)
    if args.baseline_executable:
        shutil.copy2(args.baseline_executable, runtime / "rdf-agc-inference-baseline")
    module_dir = runtime / "python"
    module_dir.mkdir()
    for path in (REPO / "build/python").glob("rdfanalyzer*.so"):
        shutil.copy2(path, module_dir / path.name)
    for relative in ("core/plugins/BDTManager/BDTManager.cc", "core/extern/XGBoost-FastForest/src/fastforest.cpp",
                     "core/extern/XGBoost-FastForest/src/fastforest_functions.cpp", "core/python/bindings/python_bindings.cpp",
                     "core/src/RDFColumnPacker.cc", "core/interface/RDFColumnPacker.h"):
        info["sources"][relative] = digest(REPO / relative)
    columns = args.output / "columns.txt"
    columns.write_text("row\nscore\n")
    bdt = args.output / "models.txt"
    features = ",".join(f"f{i}" for i in range(20))
    bdt.write_text("\n".join(f"file={dataset / ('model_' + fold + '.txt')} name=score_{fold} "
                              f"inputVariables={features} runVar=run_{fold}_model" for fold in ("even", "odd")) + "\n")
    for repeat in range(args.repeats):
        order = list(args.backends)
        if repeat % 2:
            order.reverse()
        for backend in order:
            directory = args.output / f"{repeat}_{backend}"
            directory.mkdir()
            output = directory / "result.json"
            config = directory / "analysis.txt"
            config.write_text(f"fileList={dataset / 'features.root'}\nthreads=1\nenableSkim=true\nsaveTree=Events\n"
                              f"saveFile={directory / 'predictions.root'}\nsaveConfig={columns.resolve()}\n"
                              f"bdtConfig={bdt.resolve()}\nmetaFile={directory / 'metadata.root'}\n"
                              "skimCompressionAlgorithm=zlib\nskimCompressionLevel=1\n"
                              "enableSystematics=false\nenableCounters=true\nbatch=true\n")
            if backend in ("core", "core-baseline"):
                executable = runtime / "rdf-agc-inference-baseline" if backend == "core-baseline" else current_binary
                command = [str(executable.resolve()), str(config.resolve()), str(output.resolve())]
            elif backend == "python":
                command = [str(args.rdf_python), str(ANALYSIS / "python/inference.py"),
                           "--config", str(config.resolve()), "--output", str(output.resolve())]
            else:
                command = [str(args.coffea_python), str(Path(__file__).resolve()), "coffea-worker",
                           "--dataset", str(dataset), "--output", str(output.resolve()), "--chunksize", str(args.chunksize)]
            if args.cpu:
                command = ["taskset", "-c", args.cpu, *command]
            environment = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
            environment["RDF_AGC_PYTHON_MODULE_DIR"] = str(module_dir)
            if args.phase_hooks and backend != "coffea":
                environment["LD_PRELOAD"] = str(args.phase_hooks.resolve()) + (
                    ":" + environment["LD_PRELOAD"] if environment.get("LD_PRELOAD") else "")
            started = time.perf_counter()
            with (directory / "stdout.log").open("w") as stdout, (directory / "stderr.log").open("w") as stderr:
                subprocess.run(command, env=environment, stdout=stdout, stderr=stderr, check=True, timeout=args.timeout)
            payload = json.loads(output.read_text())
            if backend != "coffea" and payload["event_loops"] != 1:
                raise RuntimeError("expected exactly one RDF loop")
            wall = time.perf_counter() - started
            comparison = validate(directory / "predictions.root", scores, counts)
            info["runs"].append({**payload, "backend": backend, "repeat": repeat, "wall_s": wall,
                                 "permutation_throughput_khz": len(scores)/wall/1000,
                                 "canonical_event_throughput_khz": len(counts)/wall/1000,
                                 "command": command, "comparison": comparison})
            (args.output / "results.json").write_text(json.dumps(info, indent=2, sort_keys=True) + "\n")
            if not comparison["equal"]:
                raise RuntimeError(f"{backend}: inference differs: {comparison}")
    info["medians"] = {backend: {key: statistics.median(run[key] for run in info["runs"] if run["backend"] == backend)
                                for key in ("wall_s", "cpu_s", "peak_rss_mib", "setup_s", "execute_s",
                                            "permutation_throughput_khz", "canonical_event_throughput_khz")}
                       for backend in args.backends}
    (args.output / "results.json").write_text(json.dumps(info, indent=2, sort_keys=True) + "\n")
    print(json.dumps(info["medians"], indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    for name in ("dataset", "output", "coffea-python", "rdf-python"):
        run.add_argument("--" + name, type=Path, required=True)
    run.add_argument("--executable", type=Path, default=REPO / "build/analyses/AGC/rdf-agc-inference")
    run.add_argument("--baseline-executable", type=Path)
    run.add_argument("--phase-hooks", type=Path)
    run.add_argument("--backends", nargs="+", choices=["core", "core-baseline", "python", "coffea"], default=["core", "python", "coffea"])
    run.add_argument("--repeats", type=int, default=3)
    run.add_argument("--chunksize", type=int, default=DEFAULT_CHUNKSIZE)
    run.add_argument("--cpu")
    run.add_argument("--timeout", type=int, default=600)
    worker = commands.add_parser("coffea-worker")
    worker.add_argument("--dataset", type=Path, required=True)
    worker.add_argument("--output", type=Path, required=True)
    worker.add_argument("--chunksize", type=int, default=DEFAULT_CHUNKSIZE)
    args = parser.parse_args()
    if args.chunksize < 1 or getattr(args, "repeats", 1) < 1:
        parser.error("chunk and repeat counts must be positive")
    if args.command == "run" and len(set(args.backends)) != len(args.backends):
        parser.error("backends must be unique")
    if args.command == "run" and "core-baseline" in args.backends and not args.baseline_executable:
        parser.error("core-baseline requires --baseline-executable")
    suite(args) if args.command == "run" else coffea_worker(args)


if __name__ == "__main__":
    main()
