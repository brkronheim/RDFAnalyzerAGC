#!/usr/bin/env python3
"""Compare published reconstruction outputs with an explicit upstream reference."""
import argparse
import json
from pathlib import Path

from agc_compare import ANALYSIS, digest
from upstream_ttbar import ATOL, RTOL, UPSTREAM


def compare(reference, actual, scale=1.0):
    import numpy as np

    checks = {}
    for name in reference.keys() & actual.keys():
        expected, seen = reference[name], actual[name]
        if expected.get("edges") is not None:
            np.testing.assert_allclose(seen["edges"], expected["edges"], rtol=0, atol=1e-12)
        record = {"resolution": "pt_res_up" in name, "differences": {}}
        for moment in ("sumw", "sumw2"):
            if moment not in expected:
                continue
            a = np.asarray(seen[moment], dtype=float) / (scale if moment == "sumw" else scale * scale)
            b = np.asarray(expected[moment], dtype=float)
            if a.shape != b.shape:
                raise ValueError(f"{name} has a different binning")
            residual = a - b
            bad = np.flatnonzero(~np.isclose(a, b, rtol=RTOL, atol=ATOL))
            record["differences"][moment] = {
                "incl_flow_bins": len(a), "mismatched_bins": bad.tolist(),
                "signed_residuals": residual[bad].tolist(), "max_abs": float(max(abs(residual))),
                "integral_residual": float(residual.sum()),
            }
        checks[name] = record
    required = {k for k in reference if "pt_res_up" not in k}
    passing = {name for name in required & checks.keys()
               if all(not field["mismatched_bins"] for field in checks[name]["differences"].values())}
    return dict(rtol=RTOL, atol=ATOL, deterministic_pass=len(passing), deterministic_expected=len(required),
                strict_equal=required == passing, missing=sorted(reference.keys() - actual.keys()),
                extra=sorted(actual.keys() - reference.keys()), templates=dict(sorted(checks.items())))


def json_histograms(path, official_keys):
    import numpy as np

    rows = [json.loads(path.read_text())] if path.is_file() else [
        json.loads(p.read_text()) for p in sorted(path.glob("*.json"))]
    histograms = {}
    for row in rows:
        for key, histogram in row["histograms"].items():
            if not key.startswith(("4j1b/", "4j2b/")):
                continue
            name, label = key.split("/")
            if official_keys:
                process = row["sample"]["process"]
                name = f"{name}_{process}" + ("" if label == "nominal" else "_" + label)
            else:
                name = key
            if name in histograms:
                raise ValueError(f"duplicate contribution to {name}")
            histograms[name] = histogram
    # Published pseudodata uses half of each independent alternate ttbar
    # template plus W+jets. Published JSON has no variance contract.
    if official_keys:
        for region in ("4j1b", "4j2b"):
            names = [f"{region}_{sample}" for sample in ("ttbar_ME_var", "ttbar_PS_var", "wjets")]
            if all(name in histograms for name in names):
                me, ps, w = [histograms[name] for name in names]
                histograms[f"{region}_pseudodata"] = {
                    "edges": w["edges"], "sumw": (0.5 * (np.asarray(me["sumw"]) + ps["sumw"]) + w["sumw"]).tolist(),
                }
    return histograms


def root_histograms(path):
    import uproot

    with uproot.open(path) as file:
        return {name: {"edges": item.axis().edges().tolist(), "sumw": item.values(flow=True).tolist(),
                       "sumw2": item.variances(flow=True).tolist()}
                for name in file.keys(cycle=False) if (item := file[name]).classname.startswith("TH1")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "actual", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--tier", choices=("checkpoint", "1", "all"), required=True)
    parser.add_argument("--scale", type=float, default=1.)
    args = parser.parse_args()
    if args.tier == "checkpoint":
        expected = json.loads(args.reference.read_text())["histograms"]
    else:
        source = UPSTREAM / f"reference/histos_{args.tier}_file_per_process.json"
        pin = json.loads((ANALYSIS / "agc-reference.json").read_text())
        target = args.reference / source
        if digest(target) != pin["reference_files_sha256"][str(source)]:
            raise ValueError("unexpected upstream reference bytes")
        expected = {name: {"sumw": row["contents"], "edges": row["edges"]} for name, row in json.loads(target.read_text()).items()}
    if args.actual.suffix == ".root":
        actual = root_histograms(args.actual)
        if args.tier == "checkpoint":
            actual = {f"{name[:4]}/{name.removeprefix(name[:4] + '_ttbar').lstrip('_') or 'nominal'}": row
                      for name, row in actual.items() if name.startswith(("4j1b_ttbar", "4j2b_ttbar"))}
    else:
        actual = json_histograms(args.actual, args.tier != "checkpoint")
    report = compare(expected, actual, args.scale)
    with args.output.open("x") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return 0 if report["strict_equal"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
