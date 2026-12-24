#!/usr/bin/env python3
"""Export the fitted parameters and covariance from a published ROOT AGC result."""
import argparse
from pathlib import Path

from remote_campaign import write_json


def read_fit(path):
    import ROOT

    with ROOT.TFile.Open(str(path), "READ") as source:
        fit = source.Get("fitResult")
        if not fit or not fit.InheritsFrom("RooFitResult"):
            raise ValueError(f"missing RooFitResult in {path}")
        parameters = fit.floatParsFinal()
        covariance = fit.covarianceMatrix()
        names = [item.GetName() for item in parameters]
        return {
            "status": int(fit.status()),
            "covariance_quality": int(fit.covQual()),
            "edm": float(fit.edm()),
            "min_nll": float(fit.minNll()),
            "covariance_order": names,
            "parameters": {
                item.GetName(): {"value": float(item.getVal()), "error": float(item.getError())}
                for item in parameters
            },
            "covariance": [[float(covariance[i][j]) for j in range(len(names))] for i in range(len(names))],
        }


def compare(fit, reference):
    import numpy as np

    names = fit["covariance_order"]
    original = reference["covariance_order"]
    if set(names) != set(original):
        raise ValueError("ROOT fits have different free parameters")
    order = [original.index(name) for name in names]
    aligned = np.asarray(reference["covariance"])[np.ix_(order, order)]
    return {
        "max_abs_parameter_delta": {
            field: max(abs(fit["parameters"][name][field] - reference["parameters"][name][field]) for name in names)
            for field in ("value", "error")
        },
        "max_abs_covariance_delta": float(np.max(np.abs(np.asarray(fit["covariance"]) - aligned))),
        "min_nll_delta": fit["min_nll"] - reference["min_nll"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fit", type=Path, required=True)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    fit = read_fit(args.fit)
    result = {"published_root_fit": fit}
    if args.reference:
        reference = read_fit(args.reference)
        result.update(reference_fit=reference, comparison=compare(fit, reference))
    write_json(args.output, result)
    return 0 if fit["status"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
