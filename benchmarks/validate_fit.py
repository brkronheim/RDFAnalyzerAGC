#!/usr/bin/env python3
"""Check one-file-per-sample templates and compare the three pyhf workspaces."""
import argparse
import json
from pathlib import Path

import numpy as np
import uproot

from agc_compare import ANALYSIS, digest
from upstream_ttbar import ATOL, RTOL, UPSTREAM


def compare_workspace(reference, candidate):
    """Compare JSON structure exactly and track every numeric residual."""
    residuals = {"max_abs": 0.0, "mismatches": []}

    def visit(left, right, path):
        if isinstance(left, dict) and isinstance(right, dict) and left.keys() == right.keys():
            for key in left:
                visit(left[key], right[key], f"{path}/{key}")
        elif isinstance(left, list) and isinstance(right, list) and len(left) == len(right):
            for index, (first, second) in enumerate(zip(left, right)):
                visit(first, second, f"{path}/{index}")
        elif type(left) in (int, float) and type(right) in (int, float):
            residuals["max_abs"] = max(residuals["max_abs"], abs(left - right))
            if not np.isclose(right, left, rtol=RTOL, atol=ATOL):
                residuals["mismatches"].append(path)
        elif type(left) is not type(right) or left != right:
            residuals["mismatches"].append(path)

    visit(reference, candidate, "")
    return residuals


def compare_templates(path, official):
    summary = {}
    with uproot.open(path) as source:
        inventory = set(source.keys(cycle=False))
        for name, reference in official.items():
            if name not in inventory:
                continue
            item = source[name]
            np.testing.assert_allclose(item.axis().edges(), reference["edges"], rtol=0, atol=1e-12)
            actual = item.values(flow=True)
            expected = np.asarray(reference["contents"])
            np.testing.assert_equal(actual.shape, expected.shape)
            mismatches = np.flatnonzero(~np.isclose(actual, expected, rtol=RTOL, atol=ATOL))
            summary[name] = {
                "flow_bins_included": len(actual),
                "max_abs": float(np.max(np.abs(actual - expected))),
                "mismatched_bins": mismatches.tolist(),
                "signed_residuals": (actual[mismatches] - expected[mismatches]).tolist(),
                "stochastic_resolution": "pt_res_up" in name,
            }
    missing = sorted(official.keys() - inventory)
    extra = sorted(inventory - official.keys())
    equal = not missing and not extra and all(
        not entry["mismatched_bins"] for entry in summary.values() if not entry["stochastic_resolution"])
    return {"deterministic_equal": equal, "missing": missing, "extra": extra, "histograms": summary}


def compare_fits(reference, candidate):
    if reference["parameters"].keys() != candidate["parameters"].keys():
        raise ValueError("fit parameter inventory differs")
    shifts = {name: {key: candidate["parameters"][name][key] - values[key]
                     for key in ("value", "uncertainty")}
              for name, values in reference["parameters"].items()}
    summary = {"poi_delta": shifts[reference["poi"]],
               "max_parameter_delta": {key: max(abs(row[key]) for row in shifts.values())
                                       for key in ("value", "uncertainty")}}
    if "covariance" in reference and "covariance" in candidate:
        order = candidate["covariance_order"]
        indices = [order.index(name) for name in reference["covariance_order"]]
        diff = np.asarray(candidate["covariance"])[np.ix_(indices, indices)] - np.asarray(reference["covariance"])
        summary["covariance_max_abs_delta"] = float(np.max(np.abs(diff)))
        summary["covariance_frobenius_delta"] = float(np.linalg.norm(diff))
        summary["best_twice_nll_delta"] = candidate["best_twice_nll"] - reference["best_twice_nll"]
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "core", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("python", "coffea"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--reference-tier", choices=("1", "all"), default="1")
    args = parser.parse_args()
    pin = json.loads((ANALYSIS / "agc-reference.json").read_text())
    relative = UPSTREAM / f"reference/histos_{args.reference_tier}_file_per_process.json"
    reference = args.reference / relative
    if digest(reference) != pin["reference_files_sha256"][str(relative)]:
        raise ValueError("unrecognized upstream histogram release")
    official = json.loads(reference.read_text())
    workspace = json.loads((args.core / "workspace.json").read_text())
    reference_fit = json.loads((args.core / "fit.json").read_text())
    payload = {"reference_commit": pin["reference_commit"], "reference_sha256": digest(reference),
               "reference_tier": args.reference_tier, "rtol": RTOL, "atol": ATOL, "workers": {}}
    for name in ("core", "python", "coffea"):
        directory = getattr(args, name)
        if directory is None:
            continue
        candidate = json.loads((directory / "fit.json").read_text())
        if digest(directory / "workspace.json") != candidate["workspace_sha256"]:
            raise ValueError(f"workspace checksum differs from the fit record for {name}")
        payload["workers"][name] = {
            "official_templates": compare_templates(directory / "histograms.root", official),
            "workspace_vs_cpp": compare_workspace(workspace, json.loads((directory / "workspace.json").read_text())),
            "fit": candidate,
            "fit_vs_cpp": compare_fits(reference_fit, candidate),
        }
    with args.output.open("x") as stream:
        json.dump(payload, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return 0 if all(result["official_templates"]["deterministic_equal"] and not result["workspace_vs_cpp"]["mismatches"]
                    for result in payload["workers"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
