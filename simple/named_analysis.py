#!/usr/bin/env python3
"""AGC simple: named Numba vector outputs, with the original native graph."""
import argparse
import json
from pathlib import Path
import time
from analysis import ht_summary,one_lepton


def build(analysis):
    from rdfanalysis import CollectionRef,KernelOutputs,Stage
    jets=CollectionRef('jets',{'pt':'Jet_pt','eta':'Jet_eta','btag':'Jet_btagCSVV2','id':'Jet_jetId'},
                       alignment='input-jet-order')
    summary=KernelOutputs('summary',('accepted','ht'))
    analysis.apply(Stage('input').count('input'))
    analysis.apply(Stage('generator').define_nominal('simple_genweight','double(genWeight)').sum('genweight_sum','simple_genweight'))
    analysis.apply(Stage('sign').define_nominal('simple_sign','double((genWeight > 0)-(genWeight < 0))').sum('genweight_sign_sum','simple_sign'))
    selection=Stage('selection').define_numba('one_lepton',one_lepton,
        ['Electron_pt','Electron_eta','Electron_cutBased','Electron_sip3d','Muon_pt','Muon_eta','Muon_tightId','Muon_sip3d','Muon_pfRelIso04_all'],return_type='bool')
    selection.filter('lepton','one_lepton')
    selection.define_numba_outputs(summary,ht_summary,[jets['pt'],jets['eta'],jets['btag'],jets['id']],return_type='RVec<double>')
    selection.project('accepted',summary['accepted']).filter('4j1b','accepted != 0.')
    analysis.apply(selection.project('ht',summary['ht']).count('selected').histogram('ht','ht',25,50,550))
    return analysis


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
        kernel_outputs=description['details']['inventory']['kernel_outputs']),indent=2)+'\n')


if __name__=='__main__':main()
