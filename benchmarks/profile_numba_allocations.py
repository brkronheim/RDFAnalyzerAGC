#!/usr/bin/env python3
"""Untimed Numba runtime-allocation diagnostics; never performance evidence."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--runtime',type=Path,required=True)
    parser.add_argument('--input',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--layout',choices=('vector','scalar','split'),required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=False)
    if 'numba' in sys.modules:raise RuntimeError('use a fresh process so NUMBA_NRT_STATS is enabled before import')
    os.environ['NUMBA_NRT_STATS']='1'
    sys.path[:0]=[str(args.runtime/'python'),str(args.runtime/'frontend')]
    spec=importlib.util.spec_from_file_location('profiled_agc_simple',args.runtime/'simple/analysis.py')
    implementation=importlib.util.module_from_spec(spec);spec.loader.exec_module(implementation)
    from rdfanalysis import Analysis,AnalysisConfig
    from numba.core.runtime import rtsys
    from numba.core.ccallback import CFunc
    import numba
    import ROOT
    analysis=Analysis(AnalysisConfig(files=[str(args.input.resolve())],
        output=str(args.output/'unused.root'),skim=False,systematics=False,
        options={'batch':'true','enableCounters':'true','metaFile':str(args.output/'metadata.root')}))
    original_filter=analysis.filter
    def counted_filter(name,*values,**kwargs):
        result=original_filter(name,*values,**kwargs)
        if name=='lepton':analysis.count('diagnostic_after_lepton')
        return result
    analysis.filter=counted_filter
    implementation.build(analysis,summary_layout=args.layout)
    before=rtsys.get_allocation_stats()
    analysis.run()
    after=rtsys.get_allocation_stats()
    functions=[implementation.one_lepton]
    functions+=([implementation.ht_summary] if args.layout=='vector' else [implementation.selected_ht]
                if args.layout=='scalar' else [implementation.accepted_jets,implementation.jet_ht])
    callbacks={}
    for function in functions:
        owner=getattr(function,'__numba_cfunc__',None)
        if not isinstance(owner,CFunc):raise RuntimeError('ROOT fell back to a Python/ctypes callback: '+function.__name__)
        callbacks[function.__name__]=type(owner).__module__+'.'+type(owner).__name__
        (args.output/(function.__name__+'.ll')).write_text(owner.inspect_llvm())
    result={'scope':'untimed diagnostic with NRT instrumentation and one extra cut counter; not a throughput result',
        'layout':args.layout,'counts':{name:analysis.counts[name] for name in ('input','selected')},
        'after_lepton':analysis.counts['diagnostic_after_lepton'],'event_loops':analysis.native.event_loops,
        'histograms':analysis.histograms,'bookkeeping':analysis.sums,
        'nrt_delta':{name:getattr(after,name)-getattr(before,name) for name in before._fields},
        'root_version':ROOT.gROOT.GetVersion(),'numba_version':numba.__version__}
    result['native_callbacks']=callbacks
    (args.output/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(args.layout,result['nrt_delta'],flush=True)


if __name__=='__main__':main()
