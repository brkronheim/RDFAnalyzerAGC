#!/usr/bin/env python3
"""Compare the published pT-derived jet smearing with the event-keyed AGC smearing."""
import argparse
import json
import subprocess
from pathlib import Path
import sys

from benchmark_inputs import load_inputs, uproot_options
from published_root import ROOT_REVISION
from remote_campaign import write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integrated"))
from coffea_systematics import resolution_pt


def stats(values):
    import numpy as np

    return np.asarray((len(values), np.sum(values), np.sum(values**2)), dtype=float)


def moments(values):
    count, total, square = values
    if count == 0:
        return {"jets": 0, "mean_fractional_shift": None, "fractional_shift_rms": None}
    return {"jets": int(count), "mean_fractional_shift": float(total / count),
            "fractional_shift_rms": float((square / count)**0.5)}


def validate_formula(checkout):
    import numpy as np
    import ROOT
    from scipy.special import ndtri

    revision = subprocess.check_output(["git", "-C", str(checkout), "rev-parse", "HEAD"], text=True).strip()
    if revision != ROOT_REVISION or subprocess.check_output(["git", "-C", str(checkout), "diff", "HEAD", "--"]).strip():
        raise ValueError("expected clean published ROOT source at the pinned revision")
    header = checkout.resolve() / "analyses/cms-open-data-ttbar/helpers.h"
    if not ROOT.gInterpreter.Declare("#include " + json.dumps(str(header))):
        raise ValueError("published ROOT helper could not be loaded")
    grid = np.concatenate([np.arange(low, high, spacing, dtype=np.float32)
                           for low, high, spacing in ((20, 40, 1/64), (40, 80, 1/32), (80, 200, 1/16))])
    values = ROOT.VecOps.RVec("float")()
    for value in grid:
        values.push_back(float(value))
    actual = np.asarray(ROOT.jet_pt_resolution(values), dtype=np.float32)
    digits = (grid * np.float32(1000)).astype(np.int32) % 1000
    replay = (1. + .05 * ndtri(digits * .001 + .0005)).astype(np.float32)
    np.testing.assert_array_equal(actual, replay)
    return {"grid_points": len(grid), "all_float32_factors_identical": True, "root_revision": revision}


def region(events, pt, eligible, one_lepton):
    import awkward as ak
    import numpy as np

    selected = (pt > 30) & eligible
    jets = ak.to_numpy(ak.sum(selected, axis=1))
    tags = ak.to_numpy(ak.sum(selected & (events.Jet_btagCSVV2 > np.float32(.5)), axis=1))
    four_jets = one_lepton & (jets >= 4)
    return np.where(four_jets & (tags == 1), 1, np.where(four_jets & (tags >= 2), 2, 0))


def one_lepton_mask(events):
    import awkward as ak
    import numpy as np

    electrons = (
        (events.Electron_pt > 30) & (np.abs(events.Electron_eta) < np.float32(2.1))
        & (events.Electron_cutBased == 4) & (events.Electron_sip3d < 4)
    )
    muons = (
        (events.Muon_pt > 30) & (np.abs(events.Muon_eta) < np.float32(2.1))
        & (events.Muon_tightId != 0) & (events.Muon_sip3d < 4) & (events.Muon_pfRelIso04_all < np.float32(.15))
    )
    return ak.to_numpy(ak.sum(electrons, axis=1) + ak.sum(muons, axis=1)) == 1


def main():
    import awkward as ak
    import numpy as np
    from scipy.special import ndtri
    import uproot

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-list", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--root-checkout", type=Path, help="also verify the replay against the pinned ROOT helper")
    parser.add_argument("--formula-check-only", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--chunk-size", type=int, default=300_000)
    args = parser.parse_args()
    if args.formula_check_only:
        if args.root_checkout is None:
            parser.error("--root-checkout is required")
        print(json.dumps(validate_formula(args.root_checkout)))
        return
    if args.input_list is None or args.output is None or args.chunk_size < 1:
        parser.error("pass an input list, an output and a positive chunk size")
    verified_formula = None
    if args.root_checkout:
        # Keep the PyROOT and Python XRootD TLS libraries in separate processes.
        verified_formula = json.loads(subprocess.check_output(
            [sys.executable, __file__, "--root-checkout", str(args.root_checkout), "--formula-check-only"],
            text=True,
        ))
    windows = ((20, 30), (30, 40), (40, 80), (80, None))
    branches = ["Jet_pt", "Jet_eta", "Jet_jetId", "Jet_btagCSVV2", "event", "run", "luminosityBlock",
                "Electron_pt", "Electron_eta", "Electron_cutBased", "Electron_sip3d",
                "Muon_pt", "Muon_eta", "Muon_tightId", "Muon_sip3d", "Muon_pfRelIso04_all"]
    migration = {key: np.zeros((3, 3), dtype=np.int64) for key in
                 ("nominal_to_root", "nominal_to_event_keyed", "root_to_event_keyed")}
    seen = []
    accumulator = [{"digits": np.zeros(1000, dtype=np.int64), "root": np.zeros(3),
                    "keyed": np.zeros(3), "jet_pt_pass": np.zeros(3, dtype=np.int64)} for _ in windows]
    for item in load_inputs(manifest=args.input_list):
        url = item["url"]
        with uproot.open(url, **uproot_options(url), object_cache=None, array_cache=None) as source:
            tree = source[item.get("tree", "Events")]
            if tree.num_entries != item["expected_entries"]:
                raise ValueError(f"unexpected header count for {url}")
            observed = 0
            for events in tree.iterate(branches, step_size=args.chunk_size, library="ak"):
                observed += len(events)
                nominal = events.Jet_pt
                # Match helpers.h: float multiplication and integer truncation
                # before mapping the last three digits to the Gaussian quantile.
                digits = ak.values_astype(nominal * np.float32(1000), np.int32) % 1000
                flat_digits = ak.to_numpy(ak.flatten(digits))
                pt = ak.to_numpy(ak.flatten(nominal))
                root_factor = (1. + .05 * ndtri(.001 * flat_digits + .0005)).astype(np.float32)
                shifted = resolution_pt(ak.zip({"pt": nominal}), events)
                keyed = ak.to_numpy(ak.flatten(shifted))
                keep = (np.abs(events.Jet_eta) < np.float32(2.4)) & ((events.Jet_jetId & 4) != 0)
                eligible = ak.to_numpy(ak.flatten(keep))
                leptons = one_lepton_mask(events)
                nominal_region = region(events, nominal, keep, leptons)
                root_region = region(events, ak.unflatten(pt * root_factor, ak.num(nominal)), keep, leptons)
                keyed_region = region(events, shifted, keep, leptons)
                for key, (source_region, target_region) in zip(
                    migration, ((nominal_region, root_region), (nominal_region, keyed_region), (root_region, keyed_region)),
                    strict=True
                ):
                    migration[key] += np.bincount(3 * source_region + target_region, minlength=9).reshape(3, 3)
                for (lower, upper), row in zip(windows, accumulator, strict=True):
                    mask = eligible & (pt >= lower)
                    if upper is not None:
                        mask &= pt < upper
                    selected = pt[mask]
                    row["digits"] += np.bincount(flat_digits[mask], minlength=1000)
                    row["root"] += stats(root_factor[mask].astype(float) - 1.)
                    row["keyed"] += stats(keyed[mask] / selected - 1.)
                    row["jet_pt_pass"] += np.array([np.count_nonzero(selected > 30),
                                                   np.count_nonzero(selected * root_factor[mask] > 30),
                                                   np.count_nonzero(keyed[mask] > 30)])
            if observed != tree.num_entries:
                raise ValueError(f"unexpected executed range for {url}")
            seen.append({"url": url, "first_entry": 0, "stop_entry": observed})

    report = []
    for (lower, upper), row in zip(windows, accumulator, strict=True):
        report.append({"nominal_pt_gev": [lower, upper], "root": moments(row["root"]),
                       "event_keyed": moments(row["keyed"]), "root_integer_digit_counts": row["digits"].tolist(),
                       "eligible_jets_passing_pt_gt_30": dict(zip(("nominal", "root", "event_keyed"),
                                                                 row["jet_pt_pass"].tolist(), strict=True))})
    write_json(args.output, {"scope": "same source jets with |eta| < 2.4 and the jet ID bit set; per-jet response and migration",
                             "root_pin": ROOT_REVISION, "formula_validation": verified_formula,
                             "ranges": seen, "windows": report,
                             "migration": {"axes": ["outside", "4j1b", "4j2b"],
                                           "scope": "common selections; only the resolution function varies",
                                           "matrices": {key: matrix.tolist() for key, matrix in migration.items()}}})


if __name__ == "__main__":
    main()
