#!/usr/bin/env python3
"""Compare the shipped FastForest and XGBoost margins on retained feature witnesses."""
import argparse
import json
import math
from pathlib import Path
import subprocess

from agc_compare import digest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--probe", type=Path, required=True)
    p.add_argument("--models", type=Path, required=True)
    p.add_argument("--witness", type=Path, action="append", required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    import numpy as np
    import xgboost as xgb

    boosters = {}
    manifest = json.loads((args.models / "manifest.json").read_text())["assets"]
    result = []
    for source in args.witness:
        for witness in json.loads(source.read_text())["events"]:
            if not witness["features_bit_equal_for_both_ranks"]:
                continue
            fold = witness["model_fold"]
            model = args.models / f"model_{fold}.json"
            forest = model.with_suffix(".txt")
            if any(digest(f) != manifest[f.name] for f in (model, forest)):
                raise ValueError("model digest differs from the training artifact manifest")
            if fold not in boosters:
                booster = xgb.Booster(params={"nthread": 1})
                booster.load_model(model)
                booster.set_param({"nthread": 1})
                boosters[fold] = booster
            booster = boosters[fold]
            ranks = [witness["ranking"][name]["winner"] for name in ("core", "coffea")]
            rows = np.asarray(witness["ranking"]["core"]["features_for_both_ranks"], dtype="float32")
            text = "\n".join(" ".join(format(float(value), ".9g") for value in row) for row in rows) + "\n"
            native = subprocess.run([args.probe, forest], text=True, input=text,
                                    check=True, capture_output=True)
            fastforest_margins = list(map(float, native.stdout.splitlines()))
            xgb_margins = booster.inplace_predict(rows, predict_type="margin").tolist()
            xgb_leaves = booster.predict(xgb.DMatrix(rows, nthread=1), pred_leaf=True).astype(int)
            trees = json.loads(model.read_text())["learner"]["gradient_booster"]["model"]["trees"]
            leaf_sums = [math.fsum(tree["split_conditions"][node] for tree, node in zip(trees, indices, strict=True))
                         for indices in xgb_leaves]

            def winner(values):
                return ranks[max(range(len(ranks)), key=lambda i: (values[i], -ranks[i]))]

            result.append({"event": witness["event"], "fold": fold, "candidate_ranks": ranks,
                           "original_core_probability_winner": ranks[0], "original_xgboost_probability_winner": ranks[1],
                           "fastforest_margins": fastforest_margins, "xgboost_margins": xgb_margins,
                           "xgboost_leaf_sums_without_intercept": leaf_sums,
                           "fastforest_margin_preferred_rank": winner(fastforest_margins),
                           "xgboost_margin_preferred_rank": winner(xgb_margins)})
    with args.output.open("x") as stream:
        json.dump({"scope": "Two retained candidates per changed event, exact saved float32 inputs.",
                   "first_maximum_tie_break": "lowest original permutation rank", "events": result},
                  stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
