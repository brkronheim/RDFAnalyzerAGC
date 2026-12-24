#!/usr/bin/env python3
"""Python-authored RDFAnalyzerCore graph for AGC v2 (histograms, ML disabled)."""
import argparse
import json
import os
from pathlib import Path
import resource
import sys
import time

if __package__:
    from . import kernels
else:
    import kernels



def build(analysis, graph_layout="bundled"):
    """Book the complete CMS graph; usable by standalone and session workers."""
    analysis.count("input")
    analysis.define_nominal("agc_pt", "Jet_pt")
    analysis.define_numba("agc_pt_scale", kernels.scale_jets, ["Jet_pt"],
                          return_type="RVec<float>", nominal=True)
    analysis.register_variation("agc_pt", "pt_scale_up", "agc_pt_scale")
    analysis.define_numba("agc_one_lepton", kernels.one_lepton,
                          ["Electron_pt", "Electron_eta", "Electron_cutBased", "Electron_sip3d",
                           "Muon_pt", "Muon_eta", "Muon_tightId", "Muon_sip3d", "Muon_pfRelIso04_all"],
                          return_type="bool")
    analysis.filter("lepton", "agc_one_lepton")
    if graph_layout == "bundled":
      analysis.define_numba("agc_result", kernels.summarize,
                          ["agc_pt", "Jet_eta", "Jet_phi", "Jet_mass", "Jet_btagCSVV2", "Jet_jetId"],
                          return_type="RVec<double>")
      analysis.project("agc_region", "agc_result", 0)
    elif graph_layout in ("split", "factored"):
      analysis.define_numba("agc_quality", kernels.split_quality, ["Jet_eta", "Jet_jetId"], return_type="RVec<int>")
      analysis.define_numba("agc_selected", kernels.split_selected, ["agc_pt", "agc_quality"], return_type="RVec<int>")
      analysis.define_numba("agc_region", kernels.split_region, ["agc_selected", "Jet_btagCSVV2"], return_type="int")
      analysis.define_numba("agc_ht", kernels.split_ht, ["agc_pt", "agc_selected", "agc_region"], return_type="double")
      analysis.define_numba("agc_first_four", kernels.split_first_four, ["agc_pt", "agc_selected", "agc_region"], return_type="RVec<float>")
      if graph_layout == "factored":
        analysis.define_numba("agc_geometry", kernels.split_geometry, ["Jet_eta", "Jet_phi", "Jet_mass", "agc_quality"], return_type="RVec<double>")
      else:
        analysis.define_numba("agc_geometry", kernels.empty_geometry, [], return_type="RVec<double>", nominal=True)
      analysis.define_numba("agc_trijet", kernels.split_trijet,
          ["agc_pt", "Jet_eta", "Jet_phi", "Jet_mass", "Jet_btagCSVV2", "agc_selected", "agc_region", "agc_geometry"], return_type="double")
      analysis.define_numba("agc_result", kernels.split_assemble,
          ["agc_region", "agc_ht", "agc_trijet", "agc_first_four"], return_type="RVec<double>")
    else:
      raise ValueError("unknown graph layout")
    analysis.project("agc_observable", "agc_result", 1)
    analysis.filter("jets", "agc_region >= 0")
    analysis.define("agc_4j1b", "agc_region == 0")
    analysis.define("agc_4j2b", "agc_region == 1")
    analysis.define_numba("agc_weights", kernels.btag_weights, ["agc_result"],
                          return_type="RVec<double>", nominal=True)
    for index in range(4):
        for sign, direction in ((1, "up"), (-1, "down")):
            label = f"btag_var_{index}_{direction}"
            analysis.project(label, "agc_weights", 2 * index + (sign < 0), nominal=True)
    for region in ("4j1b", "4j2b"):
        for label in ("nominal", "pt_scale_up"):
            analysis.histogram(f"{region}/{label}", "agc_observable", 25, 50, 550,
                               selection=f"agc_{region}",
                               variation="Nominal" if label == "nominal" else label)
        for index in range(4):
            for direction in ("up", "down"):
                label = f"btag_var_{index}_{direction}"
                analysis.histogram(f"{region}/{label}", "agc_observable", 25, 50, 550,
                                   selection=f"agc_{region}", weight=label)

def run(source, output, options=None, graph_layout="bundled", threads=1, strict=False, audit_events=False):
    started = time.perf_counter()
    cpu_started = time.process_time()
    analysis_root = Path(__file__).resolve().parents[1]
    repo = analysis_root.parents[1]
    sys.path.insert(0, os.environ.get("RDF_AGC_CORE_PYTHON_DIR", str(repo / "core/python")))
    sys.path.insert(0, os.environ.get("RDF_AGC_PYTHON_MODULE_DIR", str(repo / "build/python")))
    import ROOT
    from rdfanalysis import Analysis, AnalysisConfig
    imported = time.perf_counter()
    strict_settings = {"strict_systematics": True} if strict else {}
    weights = tuple(f"btag_var_{i}_{direction}" for i in range(4) for direction in ("up", "down"))
    audit_columns = ("run", "luminosityBlock", "event", "agc_region", "agc_region_pt_scale_up",
                     "agc_observable", "agc_observable_pt_scale_up", *weights)
    tree_path = output.parent / ("events.root" if audit_events else "unused.root")
    analysis = Analysis(AnalysisConfig(
        files=[str(item) for item in source] if isinstance(source, (list, tuple)) else [str(source)], output=str(tree_path),
        skim=audit_events, save_columns=audit_columns if audit_events else None, threads=threads, options={"metaFile": str(output.parent / "metadata.root"), "batch": "true",
                             "enableCounters": "true", **(options or {})}, **strict_settings))
    build(analysis, graph_layout)
    booked = time.perf_counter()
    analysis.run()
    executed = time.perf_counter()
    counts = {name: count for name, count in analysis.counts.items()
              if name == "input" or name.endswith(("/nominal", "/pt_scale_up"))}
    payload = {"backend": "python", "histograms": analysis.histograms, "counts": counts,
               "setup_s": booked - started, "execute_s": executed - booked,
               "import_s": imported - started, "compilation": analysis.compilation_stats,
               "cpu_s": time.process_time(),
               "cpu_delta_s": time.process_time() - cpu_started,
               "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.,
               "event_loops": analysis.native.event_loops,
               "root_version": ROOT.gROOT.GetVersion(),
               "root_registry": "stock ROOT in Python process",
               "kernel_backend": "Numba nopython (Python/NumPy source)",
               "numba_version": __import__("numba").__version__}
    if audit_events:
        import uproot
        with uproot.open(tree_path) as tree_output:
            values = tree_output["Events"].arrays(audit_columns, library="np")
        rows = []
        for state, suffix in (("nominal", ""), ("pt_scale_up", "_pt_scale_up")):
            for idx, region in enumerate(values["agc_region" + suffix]):
                if region < 0:
                    continue
                identity = [int(values[name][idx]) for name in ("run", "luminosityBlock", "event")]
                varied = [float(values[name][idx]) for name in weights] if state == "nominal" else []
                rows.append([state, *identity, int(region), float(values["agc_observable" + suffix][idx]), *varied])
        payload["event_rows"] = rows
    payload["graph_throughput_khz"] = counts["input"] / (executed - started) / 1000
    payload["execute_throughput_khz"] = counts["input"] / (executed - booked) / 1000
    output.write_text(json.dumps(payload, indent=2, sort_keys=True))
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--input")
    inputs.add_argument("--input-list", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--core-option", action="append", default=[], metavar="KEY=VALUE")
    parser.add_argument("--graph-layout", choices=("bundled", "split", "factored"), default="bundled")
    parser.add_argument("--audit-events", action="store_true")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--repeat-in-process", type=int, default=1,
                        help="also record subsequent graphs reusing compiled Numba signatures")
    args = parser.parse_args()
    if args.repeat_in_process < 1 or args.threads < 1:
        parser.error("--repeat-in-process and --threads must be positive")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
    from benchmark_inputs import load_inputs, core_options
    from agc_compare import compare
    files = [item["url"] for item in load_inputs(args.input, args.input_list)]
    options = core_options(args.core_option)
    first = run(files, args.output, options, args.graph_layout, args.threads, args.strict, args.audit_events)
    warm = []
    for index in range(1, args.repeat_in_process):
        directory = args.output.parent / f"warm-{index}"
        directory.mkdir(exist_ok=False)
        current = run(files, directory / "result.json", options, args.graph_layout, args.threads, args.strict, args.audit_events)
        check = compare(first, current)
        if not check["equal"]:
            raise RuntimeError("in-process warm result differs from cold result")
        warm.append({"comparison": check, **{key: current[key] for key in
                     ("setup_s", "execute_s", "cpu_delta_s", "compilation", "event_loops",
                      "graph_throughput_khz", "execute_throughput_khz")}})
    if warm:
        first["warm_runs"] = warm
        args.output.write_text(json.dumps(first, indent=2, sort_keys=True))
