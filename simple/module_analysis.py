#!/usr/bin/env python3
"""Optional module contract around the unchanged named-output AGC workload."""
import argparse
import json
from pathlib import Path
import time
from named_analysis import build as named_build


def _build(analysis,settings):
    named_build(analysis)


def make_module():
    from rdfanalysis import ActionClaim,AnalysisModule,ModuleSpec
    spec=ModuleSpec('agc.simple',requires=('genWeight','Electron_pt','Electron_eta','Electron_cutBased','Electron_sip3d',
        'Muon_pt','Muon_eta','Muon_tightId','Muon_sip3d','Muon_pfRelIso04_all','Jet_pt','Jet_eta','Jet_btagCSVV2','Jet_jetId'),
        produces=('simple_genweight','simple_sign','one_lepton','summary','accepted','ht'),
        resources=('analysis.agc.simple',),
        actions=(ActionClaim('count','input'),ActionClaim('count','selected'),ActionClaim('histogram','ht'),
                 ActionClaim('sum','genweight_sum'),ActionClaim('sum','genweight_sign_sum')),
        capabilities=('numba','stages','histograms'),
        documentation='Original AGC simple workload; physics functions and operation order are unchanged.')
    return AnalysisModule(spec,_build)


def build(analysis):
    return analysis.use(make_module())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();started=time.perf_counter()
    from rdfanalysis import Analysis,AnalysisConfig
    analysis=Analysis(AnalysisConfig.from_file(args.config));build(analysis);ready=time.perf_counter()
    description=analysis.describe().as_dict();analysis.run();ended=time.perf_counter()
    args.output.write_text(json.dumps(dict(counts={name:analysis.counts[name] for name in ('input','selected')},
        histograms=analysis.histograms,bookkeeping=analysis.sums,setup_s=ready-started,execute_s=ended-ready,
        compilation=analysis.compilation_stats,event_loops=analysis.native.event_loops,
        modules=description['details']['inventory']['modules']),indent=2)+'\n')


if __name__=='__main__':main()
