#!/usr/bin/env python3
"""Recheck two workspace fits from the same parameters with tighter Minuit settings."""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("workspace", "comparison", "start-fit", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--curvature-parameter", default="b-tag NP 2")
    parser.add_argument("--profile", action="store_true", help="also solve the profile likelihood crossings at delta twice NLL = 1")
    args = parser.parse_args()
    import cabinetry
    import numpy as np
    import pyhf

    pyhf.set_backend("numpy", pyhf.optimize.minuit_optimizer())
    initial = json.loads(args.start_fit.read_text())["parameters"]
    results = {}
    for name, path in (("generated", args.workspace), ("conditional", args.comparison)):
        model, data = cabinetry.model_utils.model_and_data(json.loads(path.read_text()))
        labels = list(model.config.par_names)
        start = np.asarray([initial[label]["value"] for label in labels], dtype="float64")
        idx = labels.index(args.curvature_parameter)

        def objective(parameters):
            return float(np.asarray(pyhf.infer.mle.twice_nll(parameters, data, model)).item())

        center = objective(start)
        curvature = {}
        for step in (0.002, 0.01, 0.05):
            up, down = start.copy(), start.copy()
            up[idx] += step
            down[idx] -= step
            curvature[str(step)] = (objective(up) - 2*center + objective(down)) / step**2

        fitted, opt = pyhf.infer.mle.fit(data, model, init_pars=start.tolist(),
                                       strategy=2, tolerance=1e-4, return_result_obj=True)
        minuit = opt.minuit
        uncertainties = np.asarray(opt.unc, dtype="float64")
        covariance = np.asarray(opt.corr) * np.outer(uncertainties, uncertainties)
        eigenvalues = np.linalg.eigvalsh(covariance)
        positive = eigenvalues[eigenvalues > 1e-14]
        results[name] = {
            "parameters": {label: {"value": float(value), "uncertainty": float(error)}
                           for label, value, error in zip(labels, fitted, uncertainties, strict=True)},
            "covariance_order": labels, "covariance": covariance.tolist(), "best_twice_nll": float(opt.fun),
            "edm": float(minuit.fmin.edm), "edm_goal": float(minuit.fmin.edm_goal),
            "accurate_covariance": bool(minuit.fmin.has_accurate_covar), "calls": int(opt.nfev),
            "twice_nll_at_shared_start": center, "shared_start_curvature": curvature,
            "covariance_positive_eigenvalue_ratio": float(positive[-1]/positive[0]),
        }
        if args.profile:
            from iminuit import Minuit
            from scipy.optimize import brentq

            poi_index = model.config.poi_index
            bounds = model.config.suggested_bounds()
            fixed = model.config.suggested_fixed()
            minimum = float(opt.fun)
            scanned = []

            def delta(value):
                point = np.asarray(fitted).copy()
                point[poi_index] = value
                optimizer = Minuit(lambda *pars: objective(pars), *point)
                optimizer.errordef = Minuit.LEAST_SQUARES
                optimizer.limits = bounds
                optimizer.fixed = fixed
                optimizer.fixed[poi_index] = True
                optimizer.strategy = 1
                optimizer.tol = 1e-4
                optimizer.migrad()
                if not optimizer.valid:
                    optimizer.strategy = 2
                    optimizer.migrad()
                if not optimizer.valid:
                    raise RuntimeError(f"profile fit failed at {model.config.poi_name}={value}")
                contrast = float(optimizer.fval - minimum)
                scanned.append({"poi": float(value), "delta_twice_nll": contrast})
                return contrast - 1.

            central = float(fitted[poi_index])
            intervals = []
            for direction, bound in zip((-1, 1), bounds[poi_index], strict=True):
                distance = .025
                while True:
                    edge = max(bound, central - distance) if direction == -1 else min(bound, central + distance)
                    if delta(edge) >= 0.:
                        intervals.append(brentq(delta, *sorted((central, edge)), xtol=5e-6))
                        break
                    if edge == bound:
                        raise RuntimeError("profile crossing is outside the parameter bounds")
                    distance *= 2
            results[name]["poi_profile"] = {"central": central, "lower": intervals[0],
                                             "upper": intervals[1], "scan": scanned}

    from validate_fit import compare_fits

    for record in results.values():
        record["poi"] = "ttbar_norm"
    report = {"strategy": 2, "tolerance": 1e-4, "curvature_parameter": args.curvature_parameter,
              "scope": "a shared-start optimizer sensitivity check, preserving the primary fit reports",
              "results": results, "conditional_vs_generated": compare_fits(results["generated"], results["conditional"])}
    with args.output.open("x") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
