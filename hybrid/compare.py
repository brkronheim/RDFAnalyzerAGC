#!/usr/bin/env python3
"""Direct native versus fresh lightweight Python controller, identical binary."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from process_metrics import run_monitored
from runtime_artifacts import rdf_runtime_environment


def digest(path):
    result=hashlib.sha256()
    with Path(path).open('rb') as source:
        for chunk in iter(lambda:source.read(1024*1024),b''):result.update(chunk)
    return result.hexdigest()


def physics(result):
    return {name:result[name] for name in ('counts','histograms','bookkeeping','event_loops')}


def same(first,second):
    if isinstance(first,dict):
        return isinstance(second,dict) and first.keys()==second.keys() and all(same(value,second[name]) for name,value in first.items())
    if isinstance(first,list):
        return isinstance(second,list) and len(first)==len(second) and all(same(a,b) for a,b in zip(first,second))
    return math.isclose(first,second,rel_tol=1e-10,abs_tol=1e-8)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference',type=Path,required=True,help='completed five-way simple comparison results.json')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--python',type=Path,default=Path(sys.executable))
    parser.add_argument('--frontend',type=Path,required=True,help='installed Python directory containing rdfworkflow')
    parser.add_argument('--pairs',type=int,default=3)
    parser.add_argument('--cpu',default=str(min(os.sched_getaffinity(0))))
    args=parser.parse_args()
    if args.pairs<1:parser.error('positive pairs required')
    source=json.loads(args.reference.read_text())
    if not source['complete']:raise ValueError('completed reference required')
    original=args.reference.absolute().parent/'runtime'
    args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
    runtime=args.output/'runtime'
    shutil.copytree(original,runtime,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for name,expected in source['runtime_sha256'].items():
        if '__pycache__' not in name and not name.endswith('.pyc'):
            if digest(runtime/name)!=expected:raise ValueError('frozen reference changed: '+name)
    # Keep the controller source used by timed workers independent of later edits.
    frontend=args.output/'controller';frontend.mkdir()
    for name in ('rdfworkflow.py','run_bundle.py'):
        shutil.copy2(args.frontend/name,frontend/name)
    support=args.output/'driver-support';support.mkdir()
    for function in (run_monitored,rdf_runtime_environment):
        path=Path(function.__code__.co_filename)
        shutil.copy2(path,support/path.name)
    shutil.copy2(__file__,args.output/'driver-compare.py')
    inputs=source['input']['files']
    for item in inputs:
        if digest(item['url'])!=item['sha256']:raise ValueError('input changed: '+item['url'])
    core=next(run for run in source['runs'] if run['backend']=='core')
    oracle=physics(core)
    info={'complete':False,'scope':'same frozen native executable; fresh Python controller adds artifact verification and file-backed run record; no build in worker timing; reference physics validated across original frontends; shared-host/NFS cache uncontrolled',
        'driver_command':sys.argv,
        'reference_sha256':digest(args.reference),'driver_sha256':digest(Path(__file__)),
        'controller_sha256':{name:digest(frontend/name) for name in ('rdfworkflow.py','run_bundle.py')},
        'support_sha256':{path.name:digest(path) for path in support.iterdir()},
        'executable_sha256':digest(runtime/'rdf-agc-simple'),'input':source['input'],'cpu':args.cpu,'runs':[]}
    for pair in range(args.pairs):
        for mode in (('direct','hybrid') if pair%2==0 else ('hybrid','direct')):
            directory=args.output/f'pair{pair}-{mode}';directory.mkdir()
            config=directory/'analysis.txt';output=directory/'summary.json'
            settings={'fileList':','.join(item['url'] for item in inputs),'treeList':'Events','saveTree':'Events',
                'saveFile':str(directory/'unused.root'),'metaFile':str(directory/'metadata.root'),
                'threads':'1','enableSkim':'false','enableSystematics':'false','enableCounters':'true','batch':'true',
                'metadataAnalysisGitHash':'unknown','metadataAnalysisGitDirty':'unknown'}
            config.write_text(''.join(f'{name}={value}\n' for name,value in settings.items()))
            native=[str(runtime/'rdf-agc-simple'),str(config),str(output)]
            environment=dict(os.environ,PYTHONPATH=str(frontend),PYTHONNOUSERSITE='1',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
            native_environment=rdf_runtime_environment(runtime,environment)
            if mode=='direct':command=native
            else:
                spec=directory/'spec.json'
                spec.write_text(json.dumps({'executable':native[0],'arguments':['{asset:config}','{output:summary}'],
                    'assets':{'config':str(config)},'outputs':{'summary':str(output)},
                    'environment':{key:native_environment[key] for key in ('LD_LIBRARY_PATH','LD_PRELOAD') if key in native_environment},
                    'working_directory':str(directory),'libraries':{f'lib{i}':str(path) for i,path in enumerate(sorted((runtime/'lib').glob('*.so*')))}}))
                command=[str(args.python.absolute()),'-S','-m','rdfworkflow','run',str(spec),'--directory',str(directory/'controller')]
            command=['taskset','-c',args.cpu,*command]
            measured=run_monitored(command,directory,native_environment if mode=='direct' else environment,1200,
                cpu_list=args.cpu,library_directory=runtime/'lib')
            result=json.loads(output.read_text())
            if not same(oracle,physics(result)):raise ValueError('physics differs: '+str(directory))
            if result['event_loops']!=1:raise ValueError('one event loop required')
            run={'pair':pair,'mode':mode,'command':command,**measured,'setup_s':result['setup_s'],'execute_s':result['execute_s'],
                'physics_equal':True,'throughput_khz':source['input']['total_entries']/measured['wall_s']/1000}
            info['runs'].append(run)
            (args.output/'results.json').write_text(json.dumps(info,indent=2))
            print(f'pair{pair} {mode}: {run["throughput_khz"]:.2f}inputkHz; physics matches',flush=True)
    info['medians']={mode:{key:statistics.median(run[key] for run in info['runs'] if run['mode']==mode)
        for key in ('throughput_khz','wall_s','aggregate_cpu_s','sampled_tree_peak_rss_mib','setup_s','execute_s')}
        for mode in ('direct','hybrid')}
    info['complete']=True;(args.output/'results.json').write_text(json.dumps(info,indent=2))


if __name__=='__main__':main()
