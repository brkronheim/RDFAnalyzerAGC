#!/usr/bin/env python3
"""ATLAS HZZ graph authored in Python, using core-managed Numba kernels."""
import argparse
import json
import os
from pathlib import Path
import resource
import sys
import time

from common import HERE, REPO, LABELS, add_sample, constants, empty_result, samples
import kernels


def run(args):
    started = time.perf_counter()
    sys.path.insert(0, os.environ.get("RDF_AGC_CORE_PYTHON_DIR", str(REPO / "core/python")))
    sys.path.insert(0, os.environ.get("RDF_AGC_PYTHON_MODULE_DIR", str(REPO / "build/python")))
    import ROOT
    import numba
    from rdfanalysis import Analysis, AnalysisConfig
    strict = {"strict_systematics": True} if args.strict else {}
    cfg = constants()
    result = empty_result("python", cfg)
    result["import_s"] = time.perf_counter()-started
    audit = getattr(args, "audit_events", False)
    audit_columns = ("atlas_entry", "atlas_mass", "mcWeight", "atlas_weight_0", "atlas_weight_1", "atlas_weight_2")
    for item in samples(args.manifest):
        before = time.perf_counter()
        snapshot = {key: os.environ[env] for key, env in (
            ("metadataAnalysisGitHash", "RDF_AGC_ANALYSIS_GIT_HASH"),
            ("metadataAnalysisGitDirty", "RDF_AGC_ANALYSIS_GIT_DIRTY")) if env in os.environ}
        output = args.output.parent / ("events.root" if audit else "unused.root")
        analysis = Analysis(AnalysisConfig(files=[item["url"]], tree="mini", skim=audit,
            save_columns=audit_columns if audit else None, output=str(output), options={
                "intConfig": str(HERE / "config/selection.yaml"), "batch": "true", "enableCounters": "true",
                "metaFile": str(args.output.parent / f"{item['name']}-metadata.root"), **snapshot}, **strict))
        analysis.count("input")
        analysis.filter("four", "lep_n == atlas_nleptons")
        analysis.count("four_leptons")
        analysis.define_numba("atlas_selected", kernels.select, ["lep_charge", "lep_type", "atlas_nleptons",
            "atlas_charge", "atlas_types_4e", "atlas_types_2e2mu", "atlas_types_4mu"], return_type="bool", nominal=True)
        analysis.filter("flavour", "atlas_selected")
        analysis.count("selected")
        analysis.define_numba("atlas_mass", kernels.mass, ["lep_pt", "lep_eta", "lep_phi", "lep_E",
            "atlas_mass_unit", "atlas_nleptons"], return_type="double", nominal=True)
        if item["is_data"]:
            analysis.histogram("nominal", "atlas_mass", cfg["atlas_bins"], cfg["atlas_low"], cfg["atlas_high"])
        else:
            analysis.define_nominal("atlas_norm", repr(item["normalization"]))
            analysis.define_nominal("atlas_negative", "mcWeight < 0")
            # Histogram counts remain before this auxiliary selection.
            analysis.histogram("negative_counter", "atlas_negative", 2, -.5, 1.5)
            analysis.define_numba("atlas_weights", kernels.weights, ["mcWeight", "scaleFactor_ELE", "scaleFactor_MUON",
                "scaleFactor_LepTRIGGER", "scaleFactor_PILEUP", "atlas_norm", "atlas_sf_up", "atlas_sf_down", "atlas_sf_den"],
                return_type="RVec<float>", nominal=True)
            for i in range(3):
                analysis.project(f"atlas_weight_{i}", "atlas_weights", i, nominal=True)
            for label, numerator in (("up", "atlas_mass_up_num"), ("down", "atlas_mass_down_num")):
                analysis.define_numba(f"atlas_mass_{label}", kernels.scale,
                    ["atlas_mass", numerator, "atlas_mass_den"], return_type="double", nominal=True)
            for column, label, varied in (("atlas_mass", "m4lUP", "atlas_mass_up"),
                                         ("atlas_mass", "m4lDOWN", "atlas_mass_down"),
                                         ("atlas_weight_0", "scaleFactorUP", "atlas_weight_1"),
                                         ("atlas_weight_0", "scaleFactorDOWN", "atlas_weight_2")):
                analysis.register_variation(column, label, varied)
            for label in LABELS:
                analysis.histogram(label, "atlas_mass", cfg["atlas_bins"], cfg["atlas_low"], cfg["atlas_high"],
                                   weight="atlas_weight_0", variation="Nominal" if label == "nominal" else label)
        if audit:
            analysis.define_nominal("atlas_entry", "rdfentry_")
        ready = time.perf_counter()
        analysis.run()
        executed = time.perf_counter()
        if audit:
            import uproot
            with uproot.open(output) as source:
                rows = source["mini"].arrays(audit_columns, library="np")
            result["event_rows"] = [[int(entry), *map(float, values)] for entry, *values in
                                    zip(*(rows[name] for name in audit_columns))]
        histograms = analysis.histograms
        counts = {key: analysis.counts[key] for key in ("input", "four_leptons", "selected")}
        counts["negative_selected"] = 0 if item["is_data"] else int(histograms.pop("negative_counter")["sumw"][2])
        add_sample(result, item, histograms, counts)
        result["setup_s"] += ready-before
        result["execute_s"] += executed-ready
        result["samples"].append({"name": item["name"], "event_loops": analysis.native.event_loops,
                                  "compilation": analysis.compilation_stats})
    result.update(cpu_s=time.process_time(), peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
                  root_version=ROOT.gROOT.GetVersion(), numba_version=numba.__version__,
                  root_registry="stock ROOT in Python process", kernel_backend="Numba nopython")
    args.output.write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-events", action="store_true")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args())
