#!/usr/bin/env python3
"""Synthetic NDHistogramManager storage/occupancy and nuisance fan-out matrix."""
import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import sys

from agc_compare import REPO,ANALYSIS,digest
from worker_config import write_config
from process_metrics import run_monitored
from runtime_artifacts import copy_verified,freeze_project_libraries,rdf_runtime_environment


BASE={'bins':64,'regions':16,'categories':4,'active':64,'weights':4,'shapes':0}
CASES={'baseline':{},'weights0':{'weights':0},'weights16':{'weights':16},
       'shapes2':{'shapes':2},'shapes8':{'shapes':8},'regions1':{'regions':1},'regions64':{'regions':64},
       'occupancy512':{'active':512},'occupancy4096':{'active':4096}}


def compare_cells(first,second):
    import numpy as np
    if first['input']!=second['input'] or first['systematic_slices']!=second['systematic_slices']:
        raise ValueError('counts or systematic inventory differ')
    if first['cells'].keys()!=second['cells'].keys():
        raise ValueError('occupied cell inventory differs')
    for key,expected in first['cells'].items():
        if not np.allclose(expected,second['cells'][key],rtol=1e-10,atol=1e-8):
            raise ValueError(f'histogram cell differs: {key}: {expected} vs {second["cells"][key]}')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--entries',type=int,default=1_000_000)
    parser.add_argument('--cases',nargs='+',choices=tuple(CASES),default=list(CASES))
    parser.add_argument('--repeats',type=int,default=3)
    parser.add_argument('--cpu',default=str(min(os.sched_getaffinity(0))))
    parser.add_argument('--python',type=Path,default=Path(sys.executable))
    parser.add_argument('--baseline-executable',type=Path)
    parser.add_argument('--executable',type=Path,default=REPO/'build/analyses/AGC/rdf-agc-hist-stress')
    parser.add_argument('--core-build-directory',type=Path)
    parser.add_argument('--strict',action='store_true')
    parser.add_argument('--modes',nargs='+',choices=('boost-sparse','boost-dense','root-sparse','coffea','boost-sparse-baseline','boost-dense-baseline'),
        default=['boost-sparse','boost-dense','root-sparse','coffea'])
    args=parser.parse_args()
    if args.entries<1 or args.repeats<1:parser.error('positive entries/repeats required')
    if any(mode.endswith('-baseline') for mode in args.modes) and args.baseline_executable is None:parser.error('baseline modes require --baseline-executable')
    args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
    import numpy as np
    import uproot
    source=args.output/'synthetic.root'
    with uproot.recreate(source) as target:
        target.mktree('Events',{'entry':'uint64'})
        target['Events'].extend({'entry':np.arange(args.entries,dtype='uint64')})
    runtime=args.output/'runtime';runtime.mkdir()
    copy_verified(args.executable,runtime/'rdf-agc-hist-stress')
    if args.baseline_executable:copy_verified(args.baseline_executable,runtime/'rdf-agc-hist-stress-baseline')
    shutil.copytree(ANALYSIS/'stress',runtime/'stress',ignore=shutil.ignore_patterns('__pycache__'))
    helpers=runtime/'benchmarks';helpers.mkdir()
    for path in Path(__file__).parent.glob('*.py'):copy_verified(path,helpers/path.name)
    libraries=freeze_project_libraries(runtime,REPO,build_directory=args.core_build_directory)
    info={'complete':False,'scope':'synthetic CPU/storage diagnostic, not additional AGC physics events or HL-LHC pileup simulation',
        'input':{'path':str(source),'sha256':digest(source),'entries':args.entries},'cpu':args.cpu,
        'dynamic_runtime':libraries,'runtime_sha256':{str(path.relative_to(runtime)):digest(path) for path in runtime.rglob('*') if path.is_file()},
        'output_contract':'all occupied bins including cancelled contents with nonzero variance and observable flows; native additionally retains normal ROOT metadata/THnSparseF output',
        'strict_systematics':args.strict,'runs':[]}
    for case in args.cases:
        contract={**BASE,**CASES[case]};oracle=None
        for repeat in range(args.repeats):
            modes=args.modes[::1 if repeat%2==0 else -1]
            for mode in modes:
                directory=args.output/f'{case}-r{repeat}-{mode}';directory.mkdir();result=directory/'result.json'
                if mode=='coffea':
                    config=directory/'analysis.json';config.write_text(json.dumps({**contract,'file':str(source)},indent=2))
                    command=[str(args.python),str(runtime/'stress/array_histograms.py'),'--config',str(config),'--output',str(result)]
                else:
                    storage_mode=mode.removesuffix('-baseline')
                    keys={'bins':'stressBins','regions':'stressRegions','categories':'stressCategories','active':'stressActiveCells','weights':'stressWeights','shapes':'stressShapes'}
                    settings={keys[key]:str(value) for key,value in contract.items()}
                    settings.update(fileList=str(source),treeList='Events',saveTree='Events',saveFile=str(directory/'unused.root'),
                        metaFile=str(directory/'metadata.root'),enableSkim='false',enableSystematics='true',enableCounters='true',batch='true',threads='1',
                        histogramBackend='root' if storage_mode=='root-sparse' else 'boost',histogramBoostPrecision='float',histogramDenseLimitMiB='64' if storage_mode=='boost-dense' else '0')
                    if args.strict:settings['strictSystematics']='true'
                    config=directory/'analysis.yaml';write_config(settings, config)
                    binary='rdf-agc-hist-stress-baseline' if mode.endswith('-baseline') else 'rdf-agc-hist-stress'
                    command=[str(runtime/binary),str(config),str(result)]
                command=['taskset','-c',args.cpu,*command]
                env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',RDF_HISTOGRAM_PROFILE='1')
                if mode!='coffea':env=rdf_runtime_environment(runtime,env)
                measured=run_monitored(command,directory,env,1800,cpu_list=args.cpu,library_directory=runtime/'lib' if mode!='coffea' else None)
                run={**json.loads(result.read_text()),**measured,'case':case,'mode':mode,'repeat':repeat,'command':command,'contract':contract}
                if oracle is None:oracle=run
                compare_cells(oracle,run)
                if run['input']!=args.entries or run.get('event_loops',1)!=1:raise RuntimeError('input count or event loop mismatch')
                run.update(throughput_khz=args.entries/run['wall_s']/1000,execute_throughput_khz=args.entries/run['execute_s']/1000)
                # Cell values live in each worker JSON; keep the summary bounded.
                run['occupied_cells']=len(run.pop('cells'));run['result_path']=str(result)
                run['storage_profile']=[line for line in (directory/'stderr.log').read_text().splitlines()
                                        if line.startswith(('histogram summary:', 'histogram profile:'))]
                # The oracle must survive removal from this summary record.
                if oracle is run:oracle=json.loads(result.read_text())
                info['runs'].append(run);(args.output/'results.json').write_text(json.dumps(info,indent=2))
                print(f'{case} r{repeat} {mode}: {run["throughput_khz"]:.2f} inputkHz, {run["occupied_cells"]} cells match',flush=True)
    info['medians']={case:{mode:{key:statistics.median(run[key] for run in info['runs'] if run['case']==case and run['mode']==mode) for key in ('throughput_khz','execute_throughput_khz','sampled_tree_peak_rss_mib','wall_s')} for mode in args.modes} for case in args.cases}
    info['complete']=True;(args.output/'results.json').write_text(json.dumps(info,indent=2))


if __name__=='__main__':main()
