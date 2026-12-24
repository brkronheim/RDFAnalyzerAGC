#!/usr/bin/env python3
"""Record the selected candidates and scores for ranking differences in two audit files."""
import argparse
from bisect import bisect_right
from itertools import accumulate
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("core", "coffea", "inputs", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--variation", default="Nominal")
    args = parser.parse_args()

    import awkward as ak
    import numpy as np
    import uproot

    def read(path):
        with uproot.open(path) as f:
            tree = "Events" if args.variation == "Nominal" else "Events_" + args.variation
            suffix = ""
            if tree not in f:
                tree, suffix = "Events", "_" + args.variation
            cols = ["source_entry", "event", "agc_features" + suffix, "agc_scores" + suffix]
            mask = "agc_pass_" + args.variation
            data = f[tree].arrays(cols + [mask] if mask in f[tree] else cols, library="ak")
            if mask in data.fields:
                data = data[data[mask]]
            ordered = data[np.argsort(ak.to_numpy(data.source_entry))]
            return ordered, ordered[cols[2]], ordered[cols[3]]

    core, core_features, core_scores = read(args.core)
    coffea, coffea_features, coffea_scores = read(args.coffea)
    for key in ("source_entry", "event"):
        np.testing.assert_array_equal(ak.to_numpy(core[key]), ak.to_numpy(coffea[key]))
    np.testing.assert_array_equal(ak.to_numpy(ak.num(core_scores)), ak.to_numpy(ak.num(coffea_scores)))
    idx = [ak.to_numpy(ak.argmax(scores, axis=1)) for scores in (core_scores, coffea_scores)]
    different = np.flatnonzero(idx[0] != idx[1])
    files = json.loads(args.inputs.read_text())
    files = files["files"] if isinstance(files, dict) else files
    last = list(accumulate(row["expected_entries"] for row in files))
    witnesses = []
    for row in different:
        entry = int(core.source_entry[row])
        file_index = bisect_right(last, entry)
        local = entry - (last[file_index - 1] if file_index else 0)
        ranks = [int(r[row]) for r in idx]
        first = np.asarray(core_features[row], dtype="float32").reshape(-1, 20)
        second = np.asarray(coffea_features[row], dtype="float32").reshape(-1, 20)
        ranking = {}
        for name, rank, scores, matrix in zip(("core", "coffea"), ranks, (core_scores, coffea_scores),
                                              (first, second), strict=True):
            values = np.asarray(scores[row])
            ranking[name] = {"winner": rank, "scores_for_both_ranks": values[ranks].tolist(),
                             "features_for_both_ranks": matrix[ranks].tolist(),
                             "gap_for_both_ranks": float(values[ranks[0]] - values[ranks[1]])}
        witnesses.append({"event": int(core.event[row]), "source_entry": entry,
                          "file": files[file_index]["url"], "file_entry": local,
                          "model_fold": "odd" if int(core.event[row]) % 2 == 0 else "even",
                          "features_bit_equal_for_both_ranks": bool(np.array_equal(first[ranks], second[ranks])),
                          "ranking": ranking})
    with args.output.open("x") as stream:
        json.dump({"variation": args.variation, "selected_events": len(core),
                   "changed_winners": len(witnesses), "events": witnesses}, stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
