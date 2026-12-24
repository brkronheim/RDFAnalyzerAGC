#!/usr/bin/env python3
"""Measure merged BDT bin residuals and inventory the available event-ranking audits."""
import argparse
import json
import math
from pathlib import Path


def analyze(native, alternate, audits):
    comparison = {}
    for path in sorted(native.glob("*__*.json")):
        core, other = (json.loads(p.read_text())["runs"][0]
                       for p in (path, alternate / path.name))
        hist = {key: value for key, value in core["histograms"].items() if "reco/" not in key}
        if hist.keys() != {key for key in other["histograms"] if "reco/" not in key}:
            raise ValueError(f"{path.stem}: BDT histogram inventory differs")
        states = {}
        for name, bins in hist.items():
            state = name.split("/")[0] if "/" in name else "Nominal"
            record = states.setdefault(state, {"histograms": 0, "selected_core": core["counts"]["selected/" + state],
                                               "selected_other": other["counts"]["selected/" + state],
                                               "core_absolute_yield_across_observables": 0.,
                                               "metrics": {}})
            record["histograms"] += 1
            record["core_absolute_yield_across_observables"] += math.fsum(map(abs, bins["sumw"]))
            for field in ("sumw", "sumw2"):
                paired = list(zip(bins[field], other["histograms"][name][field], strict=True))
                residuals = [x-y for x,y in paired]
                metrics = record["metrics"].setdefault(field, {"bins": 0, "bins_above_tolerance": 0,
                                                                "sum_absolute_residual": 0., "sum_signed_residual": 0.,
                                                                "maximum_absolute_bin_residual": 0.})
                metrics["bins"] += len(residuals)
                metrics["bins_above_tolerance"] += sum(not math.isclose(x, y, abs_tol=1e-6, rel_tol=1e-9)
                                                       for x, y in paired)
                metrics["sum_absolute_residual"] += math.fsum(map(abs, residuals))
                metrics["sum_signed_residual"] += math.fsum(residuals)
                largest = max(range(len(residuals)), key=lambda i: abs(residuals[i]))
                if abs(residuals[largest]) > metrics["maximum_absolute_bin_residual"]:
                    metrics["maximum_absolute_bin_residual"] = abs(residuals[largest])
                    metrics["maximum_bin"] = {"histogram": name, "index_including_flow": largest,
                                              "core": paired[largest][0], "coffea": paired[largest][1]}
        comparison[path.stem] = states
    if not comparison:
        raise ValueError("no merged sample outputs")
    coverage = {}
    for path in audits:
        audit = json.loads(path.read_text())
        selected = audit["selected_events"]
        count = audit.get("changed_winners", audit.get("different_winning_features"))
        if isinstance(count, list):
            count = len(count)
        coverage[path.stem] = {"selected_events": selected, "event_differences": count,
                               "fraction": count/selected, "variation": audit.get("variation", "Nominal"),
                               "definition": "winning candidate rank" if "changed_winners" in audit
                               else "winning feature row"}
    return {"comparison": "Core FastForest minus Coffea XGBoost", "includes_flow_bins": True,
            "tolerance": {"absolute": 1e-6, "relative": 1e-9},
            "scope": "Merged histogram residuals across observables. Event fractions apply only to the retained audit populations.",
            "by_sample_and_state": comparison, "retained_event_audits": coverage}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("core", "coffea", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--audit", type=Path, action="append", default=[])
    args = p.parse_args()
    report = analyze(args.core, args.coffea, args.audit)
    with args.output.open("x") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
