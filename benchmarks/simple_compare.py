#!/usr/bin/env python3
"""Cold-worker minimal 4j1b HT comparison with a genuine Pocket workflow."""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import sys

from agc_compare import REPO,ANALYSIS,compare,digest
from benchmark_inputs import DEFAULT_CHUNKSIZE,load_inputs,inspect_inputs
from process_metrics import run_monitored
from runtime_artifacts import copy_verified,freeze_project_libraries,rdf_runtime_environment,freeze_python_frontend,runtime_hashes,runtime_matches
from replay_inputs import create_replay_inputs,scale_payload


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-list',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--validation-source',type=Path,required=True,help='completed original20-histogram comparison')
    parser.add_argument('--python',type=Path,default=Path(sys.executable))
    parser.add_argument('--pocket-python',type=Path)
    parser.add_argument('--repeats',type=int,default=3);parser.add_argument('--cpu',default=str(min(os.sched_getaffinity(0))))
    parser.add_argument('--chunksize',type=int,default=DEFAULT_CHUNKSIZE)
    parser.add_argument('--input-passes',type=int,default=1)
    parser.add_argument('--minimum-execute-seconds',type=float,default=0)
    parser.add_argument('--runtime-source',type=Path,help='reuse an accepted calibration runtime unchanged')
    parser.add_argument('--python-directory',type=Path,default=REPO/'build/python')
    parser.add_argument('--baseline-python-directory',type=Path)
    parser.add_argument('--rotate-order',action='store_true',help='rotate backend positions across repetitions')
    parser.add_argument('--backends',nargs='+',choices=('core','python','python-old','python-column','python-scalar','python-split','coffea','legacy-coffea','pocket'),default=['core','python','coffea','legacy-coffea','pocket'])
    args=parser.parse_args()
    if {'pocket', 'legacy-coffea'}.intersection(args.backends) and args.pocket_python is None:
        parser.error('--pocket-python is required for PocketCoffea and legacy Coffea')
    if args.repeats<1 or args.chunksize<DEFAULT_CHUNKSIZE:parser.error('positive repeats and at least500k requested chunks required')
    if args.input_passes<1 or not math.isfinite(args.minimum_execute_seconds) or not 0<=args.minimum_execute_seconds<1800:
        parser.error('positive input passes and finite minimum execute seconds <1800 required')
    if 'python-old' in args.backends and args.baseline_python_directory is None and args.runtime_source is None:
        parser.error('python-old requires --baseline-python-directory or a staged runtime')
    args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
    branches=['genWeight','Jet_pt','Jet_eta','Jet_btagCSVV2','Jet_jetId','Electron_pt','Electron_eta','Electron_cutBased','Electron_sip3d',
              'Muon_pt','Muon_eta','Muon_tightId','Muon_sip3d','Muon_pfRelIso04_all']
    validated=inspect_inputs(load_inputs(manifest=args.input_list),branches)
    source=json.loads(args.validation_source.read_text())
    comparisons=source.get('comparisons',[])
    if source.get('complete') is False or not comparisons or len(comparisons)!=len(source['runs']) or not all(item['equal'] for item in comparisons):
        raise ValueError('completed original subset reference required')
    identity=source['input']
    old_files=identity.get('files',[{'url':identity.get('path'),'sha256':identity.get('sha256'),
        'bytes':identity.get('bytes'),'entries':source['runs'][0]['counts']['input']}])
    for first,second in zip(validated['files'],old_files,strict=True):
        for key in ('url','sha256','entries','bytes'):
            if first.get(key)!=second.get(key):raise ValueError('validation input differs: '+key)
    reference=source['runs'][0]
    oracle={'counts':{'input':reference['counts']['input'],'selected':reference['counts']['4j1b/nominal']},
            'histograms':{'ht':reference['histograms']['4j1b/nominal']}}
    physical_input=validated
    physical_identity={i['url']:(Path(i['url']).stat().st_ino,Path(i['url']).stat().st_size,Path(i['url']).stat().st_mtime_ns)
                       for i in validated['files'] if '://' not in i['url']}
    if args.input_passes>1:
        validated=create_replay_inputs(validated,args.input_passes,args.output/'replay')
        oracle=scale_payload({**oracle,'bookkeeping':{}},args.input_passes)
    runtime=args.output/'runtime'
    if args.runtime_source:
        frozen=json.loads((args.runtime_source.parent/'results.json').read_text())
        if not frozen.get('performance_accepted'):raise ValueError('accepted runtime source required')
        shutil.copytree(args.runtime_source,runtime,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        if not runtime_matches(runtime,frozen['runtime_sha256']):
            raise ValueError('runtime source changed')
    else:
        runtime.mkdir()
        copy_verified(REPO/'build/analyses/AGC/rdf-agc-simple',runtime/'rdf-agc-simple')
        (runtime/'python').mkdir();(runtime/'frontend').mkdir()
        for module in args.python_directory.glob('rdfanalyzer*.so'):copy_verified(module,runtime/'python'/module.name)
        if args.baseline_python_directory:
            (runtime/'baseline/python').mkdir(parents=True)
            for module in args.baseline_python_directory.glob('rdfanalyzer*.so'):copy_verified(module,runtime/'baseline/python'/module.name)
        freeze_python_frontend(REPO,runtime/'frontend')
        shutil.copytree(ANALYSIS/'simple',runtime/'simple',ignore=shutil.ignore_patterns('__pycache__'))
        copy_verified(ANALYSIS/'python/kernels.py',runtime/'python/kernels.py')
        helpers=runtime/'benchmarks';helpers.mkdir()
        for helper in Path(__file__).parent.glob('*.py'):copy_verified(helper,helpers/helper.name)
    helpers=runtime/'benchmarks'
    libraries=freeze_project_libraries(runtime,REPO)
    manifest=args.output/'inputs.json';manifest.write_text(json.dumps(validated,indent=2))
    info={'complete':False,'input':validated,'contract':'nominal AGC4j1b HT25bins50-550GeV, unit weights, matched genWeight/sign sums; one histogram, no reconstruction/ML/shape/weight variations',
        'reference':str(args.validation_source.absolute()),'runtime_sha256':runtime_hashes(runtime),
        'dynamic_runtime':libraries,'requested_chunksize':args.chunksize,'cpu':args.cpu,'runs':[],
        'physical_input':physical_input,'input_passes':args.input_passes,'minimum_execute_seconds':args.minimum_execute_seconds}
    for repeat in range(args.repeats):
        order=args.backends[repeat%len(args.backends):]+args.backends[:repeat%len(args.backends)] if args.rotate_order else args.backends[::1 if repeat%2==0 else -1]
        for backend in order:
            info['active']={'repeat':repeat,'backend':backend}
            (args.output/'results.json').write_text(json.dumps(info,indent=2))
            directory=args.output/f'r{repeat}-{backend}';directory.mkdir();result=directory/'result.json'
            settings={'fileList':','.join(item['url'] for item in validated['files']),'saveFile':str(directory/'unused.root'),
                      'metaFile':str(directory/'metadata.root'),'saveTree':'Events','treeList':'Events','threads':'1',
                      'enableSkim':'false','enableSystematics':'false','enableCounters':'true','batch':'true'}
            if backend=='core':
                config=directory/'analysis.txt';config.write_text(''.join(f'{key}={value}\n' for key,value in settings.items()))
                command=[str(runtime/'rdf-agc-simple'),str(config),str(result)]
            elif backend.startswith('python'):
                config=directory/'analysis.json';config.write_text(json.dumps({'files':[item['url'] for item in validated['files']],
                    'output':str(directory/'unused.root'),'skim':False,'systematics':False,
                    'options':{key:settings[key] for key in ('metaFile','batch','enableCounters')}},indent=2))
                command=[str(args.python),str(runtime/'simple/analysis.py'),'--config',str(config),'--output',str(result)]
                if backend in ('python-scalar','python-split'):command+=['--summary-layout',backend.split('-',1)[1]]
                if backend=='python-column':command+=['--filter-layout','column']
            else:
                interpreter=args.pocket_python if backend in ('pocket','legacy-coffea') else args.python
                command=[str(interpreter),str(runtime/'simple/array_analysis.py'),'--input-list',str(manifest),'--output',str(result),'--chunksize',str(args.chunksize)]
                if backend=='pocket':command.append('--pocket')
            command=['taskset','-c',args.cpu,*command]
            env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',
                PYTHONPATH=os.pathsep.join(map(str,[runtime/'python',runtime/'frontend',helpers]))+os.pathsep+os.environ.get('PYTHONPATH',''))
            if backend.startswith('python'):
                env['RDF_AGC_PYTHON_MODULE_DIR']=str(runtime/('baseline/python' if backend=='python-old' else 'python'))
            native=backend=='core' or backend.startswith('python')
            if native:env=rdf_runtime_environment(runtime,env)
            measured=run_monitored(command,directory,env,1800,cpu_list=args.cpu,sample_interval_s=1,sample_log=True,
                                   library_directory=runtime/'lib' if native else None)
            run={**json.loads(result.read_text()),**measured,'backend':backend,'repeat':repeat,'command':command}
            if backend.startswith('python') and Path(run['binding_module']).parent!=Path(env['RDF_AGC_PYTHON_MODULE_DIR']):
                raise RuntimeError('worker loaded the wrong binding module')
            run['comparison']=compare(oracle,run)
            if not run['comparison']['equal']:raise RuntimeError('simple output differs from original subset: '+str(run['comparison']))
            if run.get('event_loops',1)!=1:raise RuntimeError('one RDF loop required')
            if info['runs']:
                import numpy as np
                for name,value in run['bookkeeping'].items():
                    if not np.isclose(value,info['runs'][0]['bookkeeping'][name],rtol=1e-10,atol=1e-8):raise RuntimeError('bookkeeping differs')
            run.update(throughput_khz=validated['total_entries']/run['wall_s']/1000,execute_throughput_khz=validated['total_entries']/run['execute_s']/1000)
            run['duration_qualified']=run['execute_s']>=args.minimum_execute_seconds
            info['runs'].append(run);(args.output/'results.json').write_text(json.dumps(info,indent=2))
            print(f'r{repeat} {backend}: {run["throughput_khz"]:.2f} inputkHz, outputs match',flush=True)
    info['medians']={backend:{key:statistics.median(run[key] for run in info['runs'] if run['backend']==backend) for key in ('throughput_khz','execute_throughput_khz','sampled_tree_peak_rss_mib','wall_s')} for backend in args.backends}
    info['complete']=True;info['active']=None
    info['duration_qualified']=all(row['duration_qualified'] for row in info['runs'])
    info['runtime_verified_unchanged']=runtime_matches(runtime,info['runtime_sha256'])
    info['physical_input_stat_identity_unchanged']=physical_identity=={i['url']:(Path(i['url']).stat().st_ino,Path(i['url']).stat().st_size,Path(i['url']).stat().st_mtime_ns) for i in physical_input['files'] if '://' not in i['url']}
    info['performance_accepted']=all(info[k] for k in ('complete','duration_qualified','runtime_verified_unchanged','physical_input_stat_identity_unchanged'))
    (args.output/'results.json').write_text(json.dumps(info,indent=2))
    if not info['performance_accepted']:raise RuntimeError('duration or immutable-artifact acceptance failed')


if __name__=='__main__':main()
