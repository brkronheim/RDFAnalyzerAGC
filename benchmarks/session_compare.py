#!/usr/bin/env python3
"""Validate session reuse on disjoint file partitions, not repeated input passes."""
import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time

from agc_compare import REPO,ANALYSIS,BRANCHES,compare,digest
from benchmark_inputs import load_inputs,inspect_inputs
from process_metrics import run_monitored
from runtime_artifacts import copy_verified,freeze_project_libraries,rdf_runtime_environment,freeze_python_frontend


def aggregate_results(results,groups,started,cache):
    import numpy as np
    aggregate={'counts':{},'histograms':{}}
    for result in results:
        for key,value in result['counts'].items():
            if key=='input' or key.endswith(('/nominal','/pt_scale_up')):
                aggregate['counts'][key]=aggregate['counts'].get(key,0)+value
        for name,hist in result['histograms'].items():
            target=aggregate['histograms'].setdefault(name,{'sumw':np.zeros(len(hist['sumw'])),'sumw2':np.zeros(len(hist['sumw2']))})
            for field in ('sumw','sumw2'):target[field]+=np.asarray(hist[field])
    aggregate['histograms']={name:{field:values.tolist() for field,values in hist.items()} for name,hist in aggregate['histograms'].items()}
    aggregate.update(jobs=results,cache=cache,total_s=time.perf_counter()-started,
                     partition_files=[[i['url'] for i in g] for g in groups],all_inputs_disjoint=True)
    return aggregate


def worker(args):
    started=time.perf_counter()
    items=load_inputs(manifest=args.input_list)
    groups=[items[i::args.partitions] for i in range(args.partitions)]
    if any(not group for group in groups):raise ValueError('more partitions than files')
    if args.mode=='fresh':
        # Each job uses the identical graph builder and artifacts, in its own
        # interpreter. This parent only launches/collects; it imports no ROOT.
        results=[]
        for index,group in enumerate(groups):
            directory=args.output.parent/f'fresh{index}';directory.mkdir()
            manifest=directory/'inputs.json';manifest.write_text(json.dumps(group))
            output=directory/'result.json'
            command=[sys.executable,str(Path(__file__).resolve()),'worker','--input-list',str(manifest),
                     '--output',str(output),'--partitions','1','--runtime',str(args.runtime),'--mode','session']
            if args.strict:command.append('--strict')
            with (directory/'stdout.log').open('w') as out,(directory/'stderr.log').open('w') as err:
                subprocess.run(command,stdout=out,stderr=err,check=True)
            results.extend(json.loads(output.read_text())['jobs'])
        aggregate=aggregate_results(results,groups,started,{'scope':'one fresh process per job'})
        args.output.write_text(json.dumps(aggregate,indent=2))
        return
    sys.path.insert(0,str(args.runtime/'frontend'))
    sys.path.insert(0,str(args.runtime/'python'))
    sys.path.insert(0,os.environ.get("RDF_AGC_SESSION_PACKAGE",str(REPO)))
    from rdfanalysis import AnalysisConfig,AnalysisSession
    from analyses.AGC.python.analysis import build
    results=[]
    with AnalysisSession(max_jobs=args.partitions,max_numba_signatures=64) as session:
        for index,group in enumerate(groups):
            output=args.output.parent/f'partition{index}.root'
            config=AnalysisConfig(files=[i['url'] for i in group],output=str(output),skim=False,
                options={'batch':'true','enableCounters':'true'},**({'strict_systematics':True} if args.strict else {}))
            result=session.run(config,build)
            results.append(result.as_dict())
        cache=session.cache_info
    aggregate=aggregate_results(results,groups,started,cache)
    args.output.write_text(json.dumps(aggregate,indent=2))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=('run','worker'))
    parser.add_argument('--input-list',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--reference',type=Path)
    parser.add_argument('--runtime',type=Path)
    parser.add_argument('--core-source',type=Path,default=REPO)
    parser.add_argument('--core-build-directory',type=Path)
    parser.add_argument('--module-dir',type=Path)
    parser.add_argument('--strict',action='store_true')
    parser.add_argument('--mode',choices=('session','fresh'),default='session',help='internal worker mode')
    parser.add_argument('--modes',nargs='+',choices=('session','fresh'),default=['session','fresh'])
    parser.add_argument('--partitions',type=int,default=3)
    parser.add_argument('--repeats',type=int,default=3)
    parser.add_argument('--cpu',default=str(min(os.sched_getaffinity(0))))
    parser.add_argument('--python',type=Path,default=Path(sys.executable))
    args=parser.parse_args()
    if args.partitions<1 or args.repeats<1:parser.error('positive partitions/repetitions required')
    if args.command=='worker':return worker(args)
    if args.reference is None:parser.error('run requires --reference results.json')
    args.output=args.output.resolve();args.output.mkdir(parents=True,exist_ok=False)
    items=load_inputs(manifest=args.input_list);validated=inspect_inputs(items,BRANCHES)
    ref=json.loads(args.reference.read_text())
    checks=ref.get('comparisons',[])
    if ref.get('complete') is False or not checks or len(checks)!=len(ref['runs']) or not all(row['equal'] for row in checks):
        raise ValueError('completed numerically validated reference required')
    identity=ref['input']
    reference_files=identity.get('files')
    if reference_files is None:
        # Early accepted AGC records used a single-file identity, not files[].
        reference_files=[{'url':identity.get('path'),'sha256':identity.get('sha256'),
                          'bytes':identity.get('bytes'),'entries':ref['runs'][0]['counts']['input']}]
    for a,b in zip(reference_files,validated['files'],strict=True):
        for key in ('url','sha256','entries','bytes'):
            if a.get(key)!=b.get(key):raise ValueError('reference input changed: '+key)
    runtime=args.output/'runtime';runtime.mkdir()
    (runtime/'python').mkdir();(runtime/'frontend').mkdir()
    for p in (args.module_dir or args.core_source/'build/python').glob('rdfanalyzer*.so'):
        copy_verified(p,runtime/'python'/p.name)
    freeze_python_frontend(args.core_source,runtime/'frontend')
    # Freeze the analysis package too, preserving normal relative kernel imports.
    package=runtime/'package/analyses/AGC/python';package.mkdir(parents=True)
    for p in (ANALYSIS/'python').glob('*.py'):shutil.copy2(p,package/p.name)
    for directory in (runtime/'package/analyses',runtime/'package/analyses/AGC',package):
        (directory/'__init__.py').touch()
    helpers=runtime/'benchmarks';helpers.mkdir()
    for source in Path(__file__).parent.glob('*.py'):shutil.copy2(source,helpers/source.name)
    # A private root namespace takes precedence in worker sys.path.
    libraries=freeze_project_libraries(runtime,args.core_source,build_directory=args.core_build_directory)
    info={'complete':False,'input':validated,'partitions':args.partitions,'cpu':args.cpu,'dynamic_runtime':libraries,
          'strict_systematics':args.strict,'scope':'identical disjoint input partitions; one total dataset pass per mode/repetition',
          'source_sha256':digest(Path(__file__)),'runtime_sha256':{str(p.relative_to(runtime)):digest(p) for p in runtime.rglob('*') if p.is_file()},'runs':[]}
    for repeat in range(args.repeats):
        for mode in args.modes[::1 if repeat%2==0 else -1]:
            directory=args.output/f'r{repeat}-{mode}';directory.mkdir()
            command=['taskset','-c',args.cpu,str(args.python),str(helpers/'session_compare.py'),'worker','--input-list',str(args.input_list.resolve()),
                     '--output',str(directory/'result.json'),'--partitions',str(args.partitions),'--runtime',str(runtime),'--mode',mode]
            if args.strict:command.append('--strict')
            env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',RDF_AGC_SESSION_PACKAGE=str(runtime/'package'))
            measured=run_monitored(command,directory,rdf_runtime_environment(runtime,env),1800,cpu_list=args.cpu,library_directory=runtime/'lib')
            result={**json.loads((directory/'result.json').read_text()),**measured,'command':command,'mode':mode,'repeat':repeat}
            result['comparison']=compare(ref['runs'][0],result)
            result['throughput_khz']=validated['total_entries']/result['wall_s']/1000
            if not result['comparison']['equal']:raise RuntimeError('outputs differ from one-pass reference')
            for job in result['jobs']:
                if job['event_loops']!=1:raise RuntimeError('expected one event loop per independent graph')
            if mode=='session' and any(job['compilation']['numba_kernels_compiled'] for job in result['jobs'][1:]):
                raise RuntimeError('later jobs recompiled a cached signature')
            info['runs'].append(result)
            (args.output/'results.json').write_text(json.dumps(info,indent=2))
            print(f'r{repeat}-{mode}: {result["throughput_khz"]:.2f} input kHz; disjoint outputs match',flush=True)
    info['complete']=True
    info['median_throughput_khz']={mode:statistics.median(r['throughput_khz'] for r in info['runs'] if r['mode']==mode) for mode in args.modes}
    (args.output/'results.json').write_text(json.dumps(info,indent=2))


if __name__=='__main__':main()
