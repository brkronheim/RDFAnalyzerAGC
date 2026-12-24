#!/usr/bin/env python3
"""Probe the softest full-AGC fit directions without regenerating templates."""
import argparse
import json
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("workspace", "comparison", "reference", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    args = p.parse_args()
    import numpy as np
    import pyhf

    profiles = json.loads(args.reference.read_text())["results"]
    rows = {}
    for name, source in (("generated", args.workspace), ("conditional", args.comparison)):
        workspace = pyhf.Workspace(json.loads(source.read_text()))
        model = workspace.model()
        observed = workspace.data(model)
        old = profiles[name]
        labels = model.config.par_names
        if labels != old["covariance_order"]:
            raise ValueError("workspace and stored fit covariance order differ")
        values = np.array([old["parameters"][label]["value"] for label in labels])
        matrix = np.asarray(old["covariance"], dtype="float64")
        eigenvalues, eigenvectors = np.linalg.eigh(matrix)

        def nll(point):
            return float(np.asarray(pyhf.infer.mle.twice_nll(point, observed, model)).item())

        directions = []
        center = nll(values)
        for index in (-1, -2, -3, 0):
            axis = eigenvectors[:, index]
            leading = sorted(range(len(axis)), key=lambda i: -abs(axis[i]))[:5]
            curvature = {}
            for radius in (0.002, 0.01, 0.05, 0.1):
                left, right = values - radius * axis, values + radius * axis
                if any(a < low or b > high for a, b, (low, high) in
                       zip(np.minimum(left, right), np.maximum(left, right), model.config.suggested_bounds(), strict=True)):
                    continue
                curvature[str(radius)] = (nll(left) + nll(right) - 2 * center) / radius**2
            directions.append({"covariance_eigenvalue": float(eigenvalues[index]),
                               "twice_nll_curvature_expected_if_quadratic": float(2 / eigenvalues[index]),
                               "leading_unit_vector_coefficients": {labels[i]: float(axis[i]) for i in leading},
                               "finite_difference_curvature": curvature})
        pyhf.set_backend("numpy", pyhf.optimize.scipy_optimizer(tolerance=1e-10))
        fitted, opt = pyhf.infer.mle.fit(observed, model, init_pars=values.tolist(),
                                       return_result_obj=True, maxiter=2000)
        poi = model.config.poi_index
        rows[name] = {"recorded_twice_nll": center, "directions": directions,
                      "scipy": {"success": bool(opt.success), "twice_nll": float(opt.fun),
                                "ttbar_norm": float(fitted[poi]), "calls": int(opt.nfev),
                                "largest_parameter_shift": float(np.max(np.abs(values-fitted)))}}
    with args.output.open("x") as stream:
        json.dump({"scope": "Same pyhf workspace and likelihood, independent SciPy optimizer and finite-difference probes.",
                   "results": rows}, stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
