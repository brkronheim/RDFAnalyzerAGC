#!/usr/bin/env python3
"""Original NanoAOD -> Numba features -> core collection BDTs -> ML histograms."""
import argparse
import json
import os
import resource
import sys
import time
from pathlib import Path
from common import HERE,REPO,FEATURE_COLUMNS,PARAMETER_COLUMNS
import kernels


def build(analysis):
    """Book the integrated graph; AnalysisSession owns execution and lifetime."""
    booking=analysis.config.options.get('agcHistogramBooking','single')
    if booking not in ('single','batch'):raise ValueError('agcHistogramBooking must be single or batch')
    analysis.native.AddPlugin('bdt','BDTManager')
    analysis.count('input')
    book_genweights=analysis.config.options.get('agcBookGenWeights')=='true'
    if book_genweights:
        analysis.define_nominal('agc_book_genweight','double(genWeight)').sum('genweight_sum','agc_book_genweight')
        analysis.define_nominal('agc_book_sign','double((genWeight > 0)-(genWeight < 0))').sum('genweight_sign_sum','agc_book_sign')
    systematic=analysis.config.options.get('agcMlSystematics')=='true'
    if systematic:
        from systematic_setup import setup
        LABELS=setup(analysis)
    else:LABELS=('Nominal',)
    analysis.define_numba('agc_lepton',kernels.one_lepton,
        ['Electron_pt','Electron_eta','Electron_cutBased','Electron_sip3d','Muon_pt','Muon_eta','Muon_tightId','Muon_sip3d','Muon_pfRelIso04_all',
         'agc_ml_pt_min','agc_ml_lepton_eta_max','agc_ml_sip_max','agc_ml_muon_iso_max','agc_ml_electron_id'],return_type='bool')
    analysis.filter('one_lepton','agc_lepton')
    if analysis.config.options.get('agcReconstruction')=='true':
        pending_reconstruction=[]
        analysis.define_numba('agc_reconstruction',kernels.reconstruct,
            ['agc_pt' if systematic else 'Jet_pt','Jet_eta','Jet_phi','Jet_mass','Jet_btagCSVV2','Jet_jetId'],return_type='RVec<double>')
        analysis.project('agc_reco_region','agc_reconstruction',0)
        analysis.project('agc_reco_observable','agc_reconstruction',1)
        for index,region in enumerate(('4j1b','4j2b')):
            selection='agc_reco_pass_'+region
            analysis.define(selection,f'agc_reco_region == {index}')
            for label in LABELS:
                key='reco/'+region if label=='Nominal' else label+'/reco/'+region
                item=dict(name=key,variable='agc_reco_observable',bins=25,low=50,high=550,selection=selection,
                    weight='agc_weight' if systematic else '',variation=label)
                if booking=='batch':pending_reconstruction.append(item)
                else:analysis.histogram(**item)
        if pending_reconstruction:analysis.histogram_batch(pending_reconstruction)
    analysis.define_numba('agc_parameters',kernels.parameter_vector,PARAMETER_COLUMNS,return_type='RVec<double>',nominal=True)
    inputs=FEATURE_COLUMNS.copy()
    if systematic:inputs[0]='agc_pt'
    analysis.define_numba('agc_features',kernels.features,inputs+['agc_parameters'],return_type='RVec<float>')
    analysis.filter('ml_region','!agc_features.empty()')
    analysis.count('selected')
    if 'bdtFlatRowsInputColumn' not in analysis.config.options:
        analysis.define('input_score_even','agc_features')
        analysis.define('input_score_odd','agc_features')
    analysis.define_nominal('run_even_model','event % 2 == 1')
    analysis.define_nominal('run_odd_model','event % 2 == 0')
    analysis.native.applyAllBDTs()
    analysis.define_numba('agc_scores',kernels.choose_scores,['score_even','score_odd','event'],return_type='RVec<float>')
    analysis.define_numba('agc_winner',kernels.winning_features,['agc_features','agc_scores'],return_type='RVec<float>')
    analysis.define_nominal('source_entry','rdfentry_')
    if systematic:
        for label in [label for label in LABELS if not label.startswith('btag_var_')]:
            analysis.define_nominal('agc_pass_'+label,analysis.selection_masks[label])
    analysis.define('agc_nrows','double(agc_scores.size())')
    analysis.sum('permutation_rows','agc_nrows')
    contract=json.loads((HERE/'config/contract.json').read_text())
    pending_features=[]
    for i,name in enumerate(contract['feature_names']):
        column='agc_feature_'+str(i)
        analysis.project(column,'agc_winner',i)
        for label in LABELS:
            key=name if label=='Nominal' else label+'/'+name
            item=dict(name=key,variable=column,bins=contract['bins'],low=contract['low'][i],high=contract['high'][i],
                      weight='agc_weight' if systematic else '',variation=label)
            if booking=='batch':pending_features.append(item)
            else:analysis.histogram(**item)
    if pending_features:analysis.histogram_batch(pending_features)
    graph=analysis.inspect()
    return graph,LABELS


def run(config,output):
    started=time.perf_counter()
    sys.path.insert(0,os.environ.get('RDF_AGC_FRONTEND_DIR',str(REPO/'core/python')))
    sys.path.insert(0,os.environ.get('RDF_AGC_PYTHON_MODULE_DIR',str(REPO/'build/python')))
    from rdfanalysis import Analysis,AnalysisConfig
    import ROOT
    analysis=Analysis(AnalysisConfig.from_file(config))
    graph,LABELS=build(analysis)
    book_genweights=analysis.config.options.get('agcBookGenWeights')=='true'
    systematic=analysis.config.options.get('agcMlSystematics')=='true'
    contract=json.loads((HERE/'config/contract.json').read_text())
    ready=time.perf_counter()
    analysis.run()
    executed=time.perf_counter()
    result={'backend':'python','counts':{**{k:analysis.counts[k] for k in ('input','selected')},'permutation_rows':int(analysis.sums['permutation_rows'])},
            'histograms':analysis.histograms,'setup_s':ready-started,'execute_s':executed-ready,
            'event_loops':analysis.native.event_loops,'compilation':analysis.compilation_stats,
            'cpu_s':time.process_time(),'peak_rss_mib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
            'root_version':ROOT.gROOT.GetVersion(),
            'root_io':{'bytes_read':int(ROOT.TFile.GetFileBytesRead()),
                       'read_calls':int(ROOT.TFile.GetFileReadCalls())},
            'histogram_booking':analysis.config.options.get('agcHistogramBooking','single'),
            'correction_booking':analysis.config.options.get('agcCorrectionBooking','single'),
            'binding_module':sys.modules['rdfanalyzer'].__file__}
    if book_genweights:result['bookkeeping']={name:analysis.sums[name] for name in ('genweight_sum','genweight_sign_sum')}
    if systematic:
        first=contract['feature_names'][0]
        result['counts']['selected']=analysis.counts[first]
        for label in LABELS:result['counts']['selected/'+label]=analysis.counts[first if label=='Nominal' else label+'/'+first]
        # Absence of weight-only feature/score columns is an explicit dependency
        # audit, not a claim of measured function-call instrumentation.
        result['dependency_audit']={key:[column for column in graph['columns'] if column==key or column.startswith(key+'_')]
                                    for key in ('agc_features','agc_scores','score_even','score_odd')}
        result['selection_masks']=graph['selection_masks']
    output.write_text(json.dumps(result,indent=2))
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    run(args.config,args.output)
