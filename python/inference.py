#!/usr/bin/env python3
"""AGC v2 inference through RDFAnalyzerCore's existing BDTManager bindings."""
import argparse
import json
import os
from pathlib import Path
import resource
import sys
import time


def run(config, output):
    started = time.perf_counter()
    repo = Path(__file__).resolve().parents[3]
    sys.path.insert(0, os.environ.get("RDF_AGC_PYTHON_MODULE_DIR", str(repo / "build/python")))
    import rdfanalyzer
    import ROOT
    analysis = rdfanalyzer.Analyzer(str(config))
    analysis.AddPlugin("bdt", "BDTManager")
    loaded = time.perf_counter()
    analysis.define_nominal("run_even_model", "event % 2 == 1")
    analysis.define_nominal("run_odd_model", "event % 2 == 0")
    analysis.applyAllBDTs()
    # Routing is a basic expression; all inference is provided by the core plugin.
    analysis.define_nominal("score", "score_even >= 0 ? score_even : score_odd")
    analysis.book_count("rows")
    booked = time.perf_counter()
    analysis.run()
    finished = time.perf_counter()
    payload = {"backend": "python", "rows": analysis.counts["rows"],
               "setup_s": booked - started, "model_load_s": loaded - started,
               "execute_s": finished - booked, "cpu_s": time.process_time(),
               "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.,
               "event_loops": analysis.event_loops, "root_version": ROOT.gROOT.GetVersion()}
    output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.config, args.output)
