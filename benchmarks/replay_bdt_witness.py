#!/usr/bin/env python3
"""Replay a candidate-ranking witness without rereading its remote input."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess

from agc_compare import digest
from worker_config import write_config, write_models


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("witness", "models", "executable", "output"):
        parser.add_argument("--" + option, type=lambda p: Path(p).resolve(), required=True)
    parser.add_argument("--index", type=int, default=0)
    args = parser.parse_args()

    import numpy as np
    import uproot
    import xgboost as xgb

    dataset = json.loads(args.witness.read_text())
    witness = dataset["events"][args.index]
    if not witness["features_bit_equal_for_both_ranks"]:
        raise ValueError("this score-only replay requires identical feature tensors")
    manifest = json.loads((args.models / "manifest.json").read_text())
    for mode in ("even", "odd"):
        for extension in ("json", "txt"):
            label = f"model_{mode}.{extension}"
            if digest(args.models / label) != manifest["assets"][label]:
                raise ValueError(f"model checksum differs for {label}")

    rows = np.asarray(witness["ranking"]["core"]["features_for_both_ranks"], dtype="float32")
    features = [f"f{i}" for i in range(rows.shape[1])]
    if rows.shape != (2, 20):
        raise ValueError("expected two twenty-feature inputs")
    args.output.mkdir(parents=True, exist_ok=False)
    input_file = args.output / "rows.root"
    with uproot.recreate(input_file) as root:
        columns = {"event": np.full(2, witness["event"], dtype="uint64"),
                   **{name: rows[:, index] for index, name in enumerate(features)}}
        root.mktree("Events", {k: v.dtype for k, v in columns.items()})
        root["Events"].extend(columns)

    config = args.output / "analysis.yaml"
    models = args.output / "models.yaml"
    selected = args.output / "columns.yaml"
    native = args.output / "scores.root"
    write_models(models, args.models)
    write_config(["event", "score"], selected)
    write_config(dict(fileList=str(input_file), treeList="Events", saveTree="Events", saveFile=str(native),
                      saveConfig=str(selected), bdtConfig=str(models), metaFile=str(args.output/"metadata.root"),
                      threads="1", strictSystematics="true", enableSystematics="false", enableSkim="true",
                      agcInferenceMode="plugin", agcInferenceSink="snapshot"), config)
    with (args.output / "core.log").open("w") as log:
        subprocess.run([str(args.executable), str(config), str(args.output/"core.json")],
                       stdout=log, stderr=subprocess.STDOUT, check=True,
                       env=dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1"))
    with uproot.open(native) as output:
        native_scores = output["Events"]["score"].array(library="np")

    model_path = args.models / f"model_{witness['model_fold']}.json"
    booster = xgb.Booster(params={"nthread": 1})
    booster.load_model(model_path)
    booster.set_param({"nthread": 1})
    scores = booster.inplace_predict(rows)
    margins = booster.inplace_predict(rows, predict_type="margin")
    leaves = booster.predict(xgb.DMatrix(rows, nthread=1), pred_leaf=True).astype("int64")
    trees = json.loads(model_path.read_text())["learner"]["gradient_booster"]["model"]["trees"]
    sums = [math.fsum(tree["split_conditions"][node] for tree, node in zip(trees, row, strict=True))
            for row in leaves]
    ranks = [witness["ranking"][backend]["winner"] for backend in ("core", "coffea")]

    def preferred_rank(values):
        # Reproduce first-maximum handling in the original permutation order.
        return ranks[max(range(len(ranks)), key=lambda index: (values[index], -ranks[index]))]

    result = dict(event=witness["event"], fold=witness["model_fold"], candidate_ranks=ranks,
                  core_scores=native_scores.tolist(), xgboost_scores=scores.tolist(),
                  xgboost_margins=margins.tolist(), leaf_sum_without_intercept=sums,
                  core_preferred_candidate_rank=preferred_rank(native_scores),
                  xgboost_preferred_candidate_rank=preferred_rank(scores))
    (args.output/"replay.json").write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")


if __name__ == "__main__":
    main()
