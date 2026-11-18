#!/usr/bin/env python3
"""Minimal nominal 4j1b HT graph; pure Python physics is compiled with Numba."""
import argparse
import json
import os
from pathlib import Path
import sys
import time
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'python'))
from kernels import one_lepton


def ht_summary(pt,eta,tags,ids):
    n,b=0,0;ht=0.
    for i in range(len(pt)):
        if pt[i]>30. and abs(eta[i])<np.float32(2.4) and ids[i]&4:
            n+=1;b+=tags[i]>.5;ht+=np.float64(pt[i])
    return np.array([1. if n>=4 and b==1 else 0.,ht],dtype='float64')


def selected_ht(pt,eta,tags,ids):
    """Scalar sentinel is safe here: every selected jet has positive pT."""
    n,b=0,0;ht=0.
    for i in range(len(pt)):
        if pt[i]>30. and abs(eta[i])<np.float32(2.4) and ids[i]&4:
            n+=1;b+=tags[i]>.5;ht+=np.float64(pt[i])
    return ht if n>=4 and b==1 else -1.


def accepted_jets(pt,eta,tags,ids):
    n,b=0,0
    for i in range(len(pt)):
        if pt[i]>30. and abs(eta[i])<np.float32(2.4) and ids[i]&4:
            n+=1;b+=tags[i]>.5
    return n>=4 and b==1


def jet_ht(pt,eta,ids):
    ht=0.
    for i in range(len(pt)):
        if pt[i]>30. and abs(eta[i])<np.float32(2.4) and ids[i]&4:
            ht+=np.float64(pt[i])
    return ht


def build(analysis,*,summary_layout='vector',filter_layout='expression'):
    if summary_layout not in ('vector','scalar','split'):raise ValueError('unknown summary layout')
    if filter_layout not in ('expression','column'):raise ValueError('unknown filter layout')
    analysis.count('input')
    analysis.define_nominal('simple_genweight','double(genWeight)').sum('genweight_sum','simple_genweight')
    analysis.define_nominal('simple_sign','double((genWeight > 0)-(genWeight < 0))').sum('genweight_sign_sum','simple_sign')
    analysis.define_numba('one_lepton',one_lepton,
        ['Electron_pt','Electron_eta','Electron_cutBased','Electron_sip3d','Muon_pt','Muon_eta','Muon_tightId','Muon_sip3d','Muon_pfRelIso04_all'],return_type='bool')
    if filter_layout=='column':analysis.filter_column('lepton','one_lepton')
    else:analysis.filter('lepton','one_lepton')
    inputs=['Jet_pt','Jet_eta','Jet_btagCSVV2','Jet_jetId']
    if summary_layout=='vector':
        analysis.define_numba('summary',ht_summary,inputs,return_type='RVec<double>')
        analysis.project('accepted','summary',0).filter('4j1b','accepted != 0.')
        analysis.project('ht','summary',1)
    elif summary_layout=='scalar':
        analysis.define_numba('ht',selected_ht,inputs,return_type='double')
        analysis.filter('4j1b','ht >= 0.')
    else:
        analysis.define_numba('accepted',accepted_jets,inputs,return_type='bool')
        if filter_layout=='column':analysis.filter_column('4j1b','accepted')
        else:analysis.filter('4j1b','accepted')
        analysis.define_numba('ht',jet_ht,['Jet_pt','Jet_eta','Jet_jetId'],return_type='double')
    analysis.count('selected').histogram('ht','ht',25,50,550)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--summary-layout',choices=('vector','scalar','split'),default='vector')
    parser.add_argument('--filter-layout',choices=('expression','column'),default='expression')
    args=parser.parse_args();start=time.perf_counter()
    if os.environ.get('RDF_AGC_PYTHON_MODULE_DIR'):sys.path.insert(0,os.environ['RDF_AGC_PYTHON_MODULE_DIR'])
    from rdfanalysis import Analysis,AnalysisConfig
    analysis=Analysis(AnalysisConfig.from_file(args.config));build(analysis,summary_layout=args.summary_layout,filter_layout=args.filter_layout);ready=time.perf_counter()
    analysis.run();end=time.perf_counter()
    args.output.write_text(json.dumps({'counts':{name:analysis.counts[name] for name in ('input','selected')},
        'histograms':analysis.histograms,'bookkeeping':analysis.sums,'setup_s':ready-start,'execute_s':end-ready,
        'compilation':analysis.compilation_stats,'event_loops':analysis.native.event_loops,'summary_layout':args.summary_layout,
        'filter_layout':args.filter_layout,'binding_module':sys.modules['rdfanalyzer'].__file__},indent=2))


if __name__=='__main__':main()
