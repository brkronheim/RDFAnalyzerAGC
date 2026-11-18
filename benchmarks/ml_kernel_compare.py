#!/usr/bin/env python3
"""In-memory evaluator diagnostic; distinct from the RDF/Coffea graph benchmark."""
import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time

from agc_compare import REPO, digest


def xgboost_worker(args):
    import numpy as np
    import xgboost as xgb
    models, inputs = [], []
    for fold in ("even", "odd"):
        model = xgb.Booster(params={"nthread": 1})
        model.load_model(args.dataset / f"model_{fold}.json")
        model.set_param({"nthread": 1})
        models.append(model)
        inputs.append(np.fromfile(args.dataset / f"{fold}.bin", dtype="float32").reshape(-1, 20))
    times = []
    for iteration in range(-1, args.repeats):
        start = time.perf_counter()
        scores = [model.inplace_predict(features) for model, features in zip(models, inputs)]
        elapsed = time.perf_counter()-start
        if iteration >= 0:
            times.append(elapsed)
    for i, score in enumerate(scores):
        score.tofile(str(args.output)+f".{i}.bin")
    args.output.write_text(json.dumps({"backend": "xgboost", "rows": sum(len(x) for x in scores),
                                     "evaluation_s": times, "xgboost_version": xgb.__version__}, indent=2))


def suite(args):
    import numpy as np
    import uproot
    args.output.mkdir(parents=True, exist_ok=False)
    runtime = args.output.resolve()/"runtime"
    runtime.mkdir()
    dataset = runtime/"inputs"
    dataset.mkdir()
    source_manifest = json.loads((args.dataset/"manifest.json").read_text())
    for name, expected in source_manifest["assets"].items():
        if digest(args.dataset/name) != expected:
            raise ValueError(f"canonical asset hash differs: {name}")
    # Input extraction, grouping and packing are deliberately outside timers.
    with uproot.open(args.dataset/"features.root", handler=uproot.source.file.MultithreadedFileSource,
                     num_workers=1) as source:
        arrays = source["Events"].arrays([*[f"f{i}" for i in range(20)], "event", "reference_score"], library="np")
    for fold, parity in (("even", 1), ("odd", 0)):
        selected = arrays["event"]%2 == parity
        np.column_stack([arrays[f"f{i}"][selected] for i in range(20)]).astype("float32").tofile(dataset/f"{fold}.bin")
        arrays["reference_score"][selected].tofile(dataset/f"{fold}-reference.bin")
        for suffix in ("txt", "json"):
            shutil.copy2(args.dataset/f"model_{fold}.{suffix}", dataset/f"model_{fold}.{suffix}")
    del arrays
    binary = runtime/"rdf-agc-inference-kernel"
    shutil.copy2(args.executable, binary)
    frozen_worker = runtime/"ml_kernel_compare.py"
    shutil.copy2(__file__, frozen_worker)
    shutil.copy2(Path(__file__).with_name("agc_compare.py"), runtime/"agc_compare.py")
    # The frozen worker only needs agc_compare's top-level constants/digest.
    for name in ("benchmark_inputs.py", "benchmark_metrics.py"):
        shutil.copy2(Path(__file__).with_name(name), runtime/name)
    info = {"scope": "preloaded contiguous matrices, folded before timing, one warmup per worker",
            "excluded": ["model loading", "input", "packing", "routing", "output", "RDF", "Coffea", "feature construction"],
            "cpu": args.cpu, "kernel_passes_per_worker": args.repeats,
            "binary_sha256": digest(binary), "source_sha256": digest(REPO/"analyses/AGC/src/inference_kernel.cc"),
            "fastforest_sources": {str(p.relative_to(REPO)): digest(p) for p in
                (REPO/"core/extern/XGBoost-FastForest/src").glob("*.cpp")},
            "folded_input_sha256": {p.name: digest(p) for p in dataset.glob("*.bin")},
            "source_dataset_manifest": source_manifest, "runs": []}
    for repeat in range(args.workers):
        for backend in (("fastforest", "xgboost") if repeat%2 == 0 else ("xgboost", "fastforest")):
            output = (args.output/f"{repeat}_{backend}.json").resolve()
            command = ([str(binary.resolve()), str(dataset), str(output), str(args.repeats)] if backend == "fastforest" else
                       [sys.executable, str(frozen_worker.resolve()), "worker", "--dataset", str(dataset),
                        "--output", str(output), "--repeats", str(args.repeats)])
            command = ["taskset", "-c", args.cpu, *command]
            env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
            subprocess.run(command, check=True, env=env)
            payload = json.loads(output.read_text())
            comparisons = []
            for i, fold in enumerate(("even", "odd")):
                scores = np.fromfile(str(output)+f".{i}.bin", dtype="float32")
                expected = np.fromfile(dataset/f"{fold}-reference.bin", dtype="float32")
                equal = scores.shape == expected.shape and np.isfinite(scores).all() and np.allclose(scores, expected, rtol=2e-5, atol=2e-6)
                comparisons.append({"fold": fold, "equal": bool(equal), "max_abs_delta": float(np.max(np.abs(scores-expected)))})
            if not all(item["equal"] for item in comparisons):
                raise RuntimeError(comparisons)
            payload.update(repeat=repeat, command=command, comparison=comparisons)
            payload["median_evaluation_s"] = statistics.median(payload["evaluation_s"])
            payload["permutation_throughput_khz"] = payload["rows"]/payload["median_evaluation_s"]/1000
            info["runs"].append(payload)
            (args.output/"results.json").write_text(json.dumps(info, indent=2))
            print(backend, repeat, payload["permutation_throughput_khz"], "krows/s", flush=True)
    info["medians"] = {backend: statistics.median(r["permutation_throughput_khz"] for r in info["runs"] if r["backend"] == backend)
                       for backend in ("fastforest", "xgboost")}
    info["complete"] = True
    (args.output/"results.json").write_text(json.dumps(info, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "worker"))
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--executable", type=Path, default=REPO/"build/analyses/AGC/rdf-agc-inference-kernel")
    parser.add_argument("--cpu", default=str(min(os.sched_getaffinity(0))))
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if min(args.repeats, args.workers) < 1:
        parser.error("positive passes/workers required")
    (suite if args.command == "run" else xgboost_worker)(args)


if __name__ == "__main__":
    main()
