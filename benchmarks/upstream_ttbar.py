#!/usr/bin/env python3
"""Validate the matched CMS histogram subset against the pinned IRIS-HEP processor."""
import argparse
import ast
import copy
import json
import os
from pathlib import Path
from types import SimpleNamespace

from agc_compare import ANALYSIS, digest
from benchmark_inputs import uproot_options

UPSTREAM = Path("analyses/cms-open-data-ttbar")
RTOL = 1e-10
ATOL = 1e-8
REGIONS = ("4j1b", "4j2b")
STATES = ("nominal", "pt_scale_up")
SLICES = STATES + tuple(f"btag_var_{i}_{d}" for i in range(4) for d in ("up", "down"))


def upstream_processor(reference, *, inference=False):
    """Load only the hash-checked processor and support files, without notebook side effects."""
    import awkward as ak
    import correctionlib
    import hist
    import numpy as np
    from coffea import processor
    from coffea.analysis_tools import PackedSelection

    pin = json.loads((ANALYSIS / "agc-reference.json").read_text())
    for relative, expected in pin["reference_files_sha256"].items():
        if digest(reference / relative) != expected:
            raise ValueError(f"Unexpected content in pinned upstream file {relative}")

    directory = reference / UPSTREAM
    support = {}
    for name in ("config", "systematics"):
        namespace = {}
        path = directory / "utils" / (name + ".py")
        exec(compile(path.read_bytes(), str(path), "exec"), namespace)
        support[name] = namespace
    path = directory / "ttbar_analysis_pipeline.py"
    module = ast.parse(path.read_bytes())
    node, = (node for node in module.body if isinstance(node, ast.ClassDef) and node.name == "TtbarAnalysis")
    namespace = dict(ak=ak, correctionlib=correctionlib, hist=hist, np=np, processor=processor,
                     PackedSelection=PackedSelection, copy=copy,
                     utils=SimpleNamespace(config=support["config"]["config"],
                                           systematics=SimpleNamespace(**support["systematics"])))
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), namespace)
    if inference:
        # Load the exact ML module with its relative config import, without importing
        # unrelated notebook clients and services from utils.__init__.
        from importlib.util import module_from_spec, spec_from_file_location
        import sys
        from types import ModuleType
        pkg = ModuleType("_agc_release_upstream_utils")
        pkg.__path__ = [str(directory / "utils")]
        sys.modules[pkg.__name__] = pkg
        module_name = pkg.__name__ + ".ml"
        spec = spec_from_file_location(module_name, directory / "utils/ml.py")
        module = module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        namespace["utils"].ml = module
    # The upstream constructor opens corrections.json relative to its working directory.
    previous = Path.cwd()
    try:
        os.chdir(directory)
        result = namespace["TtbarAnalysis"](use_inference=inference, use_triton=False)
        if inference:
            namespace["utils"].ml.load_models()
        return result
    finally:
        os.chdir(previous)


def input_audit(events, np, ak):
    electrons, muons, jets = events.Electron, events.Muon, events.Jet
    selected_e = ((electrons.pt > 30) & (abs(electrons.eta) < 2.1)
                  & (electrons.cutBased == 4) & (electrons.sip3d < 4))
    selected_m = ((muons.pt > 30) & (abs(muons.eta) < 2.1) & muons.tightId
                  & (muons.sip3d < 4) & (muons.pfRelIso04_all < 0.15))
    nlep = ak.to_numpy(ak.sum(selected_e, axis=-1) + ak.sum(selected_m, axis=-1))
    one_lepton = nlep == 1
    bins = {}
    categories = []
    for state in STATES:
        pt = jets.pt if state == "nominal" else jets.pt * np.full(len(events), 1.03)
        keep = (pt > 30) & (abs(jets.eta) < 2.4) & jets.isTightLeptonVeto
        njet = ak.to_numpy(ak.sum(keep, axis=-1))
        ntag = ak.to_numpy(ak.sum(keep & (jets.btagCSVV2 > 0.5), axis=-1))
        selected = one_lepton & (njet >= 4)
        category = np.where(selected & (ntag == 1), 1, np.where(selected & (ntag >= 2), 2, 0))
        categories.append(category)
        bins[state] = {
            "one_lepton_at_least_four_jets": int(selected.sum()),
            "jet_multiplicity_after_one_lepton": np.bincount(njet[one_lepton]).tolist(),
            "tag_multiplicity_after_four_jets": np.bincount(ntag[selected]).tolist(),
        }
    migration = np.bincount(3 * categories[0] + categories[1], minlength=9).reshape(3, 3)
    audit = {"lepton_multiplicity": np.bincount(nlep).tolist(), "objects": bins,
             "migration_axes": ["outside", *REGIONS], "nominal_to_scale_up": migration.tolist()}
    if "genWeight" in events.fields:
        weights = ak.to_numpy(events.genWeight).astype("float64")
        audit["genWeight_sum"] = float(weights.sum())
        audit["genWeight_sumw2"] = float(weights @ weights)
    return audit


def compare_run(run, expected, counts, np):
    differences = []
    if run["counts"] != counts:
        differences.append({"candidate_counts": run["counts"], "reference_counts": counts})
    if set(run["histograms"]) != set(expected):
        differences.append({"missing": sorted(expected.keys() - run["histograms"].keys()),
                            "extra": sorted(run["histograms"].keys() - expected.keys())})
    residuals = {}
    for key in sorted(expected.keys() & run["histograms"].keys()):
        residuals[key] = {}
        for field in ("sumw", "sumw2"):
            candidate = np.asarray(run["histograms"][key][field])
            reference = np.asarray(expected[key][field])
            if candidate.shape != (27,) or reference.shape != (27,):
                differences.append({"histogram": key, "field": field, "error": "expected 25 bins and two flows"})
                continue
            bad = np.flatnonzero(~np.isclose(candidate, reference, rtol=RTOL, atol=ATOL))
            differences.extend({"histogram": key, "field": field, "flow_inclusive_index": int(i),
                                "candidate": float(candidate[i]), "reference": float(reference[i])}
                               for i in bad)
            residuals[key][field] = float(np.max(np.abs(candidate - reference)))
    return {"backend": run["backend"], "repeat": run["repeat"], "equal": not differences,
            "differences": differences, "max_abs_residual": residuals}


def validate(args):
    import awkward as ak
    import numpy as np
    from coffea.nanoevents import NanoAODSchema, NanoEventsFactory

    benchmark = json.loads(args.benchmark.read_text())
    files = benchmark["input"]["files"]
    if len(files) != 1 or digest(args.input) != files[0]["sha256"]:
        raise ValueError("the benchmark must use exactly the same local file")
    pin = json.loads((ANALYSIS / "agc-reference.json").read_text())
    if benchmark["task"]["reference_commit"] != pin["reference_commit"]:
        raise ValueError("benchmark uses a different AGC specification")
    pinned_files = json.loads((ANALYSIS / "datasets/cms-six.json").read_text())["files"]
    pinned = next((entry for entry in pinned_files if Path(entry["url"]).name == args.input.name), None)
    if pinned is None or files[0]["sha256"] != pinned["sha256"]:
        raise ValueError("the upstream validation requires a checksum-pinned nominal ttbar file")
    inventory = json.loads((args.reference / UPSTREAM / "nanoaod_inputs.json").read_text())
    item, = (item for item in inventory["ttbar"]["nominal"]["files"]
             if Path(item["path"]).name == args.input.name)
    if files[0]["entries"] != item["nevts"]:
        raise ValueError("input entry count disagrees with the pinned nominal ttbar inventory")

    # Unit normalization is the comparison contract. Use the official cross section and one-file
    # event count inside the processor, then undo the constant factor for the matched slices.
    xsec = 396.87 + 332.97
    normalization = xsec * 3378 / item["nevts"]
    metadata = dict(dataset="ttbar__nominal", process="ttbar", variation="nominal",
                    xsec=xsec, nevts=item["nevts"])
    NanoAODSchema.warn_missing_crossrefs = False
    events = NanoEventsFactory.from_root({str(args.input.resolve()): "Events"}, mode="virtual",
                                        schemaclass=NanoAODSchema, metadata=metadata,
                                        uproot_options=uproot_options(str(args.input))).events()
    audit = input_audit(events, np, ak)
    # The processor also constructs a stochastic pT-resolution shift. It is outside this comparison.
    np.random.seed(1741)
    analysis = upstream_processor(args.reference.resolve())
    result = analysis.process(events)
    counts = {"input": result["nevents"]["ttbar__nominal"]}
    expected = {}
    for region in REGIONS:
        for state in SLICES:
            hist = result["hist_dict"][region][{"process": "ttbar", "variation": state}]
            np.testing.assert_allclose(hist.axes[0].edges, np.linspace(50, 550, 26), rtol=0, atol=1e-12)
            expected[f"{region}/{state}"] = {
                "sumw": (hist.values(flow=True) / normalization).tolist(),
                "sumw2": (hist.variances(flow=True) / normalization**2).tolist(),
            }
            if state in STATES:
                selected = sum(expected[f"{region}/{state}"]["sumw"])
                np.testing.assert_allclose(selected, round(selected), rtol=0, atol=ATOL)
                counts[f"{region}/{state}"] = round(selected)
    runs = [compare_run(run, expected, counts, np) for run in benchmark["runs"]]
    return {"schema_version": 1, "reference_commit": pin["reference_commit"],
            "input": {"upstream_url": item["path"], "sha256": files[0]["sha256"],
                      "bytes": files[0]["bytes"], "entries": counts["input"]},
            "normalization_removed": normalization, "counts": counts, "input_audit": audit,
            "rtol": RTOL, "atol": ATOL, "histograms": expected, "comparisons": runs,
            "equal": bool(runs) and all(run["equal"] for run in runs)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("input", "reference", "benchmark", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    result = validate(args)
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return 0 if result["equal"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
