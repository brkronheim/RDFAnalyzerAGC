#!/usr/bin/env python3
"""Plan/run validated AGC comparisons with one manifest and environment probes.

Run from the ROOT build environment. Existing case drivers own physics contracts,
artifact freezing, input checks, correctness checks and input-kHz measurements.
The suite's driver wall time includes validation and is not an event rate.
"""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
AGC=HERE.parent
REPO=AGC.parents[1]


def commands(args):
    """Pure command planning: no ROOT imports, input reads or subprocesses."""
    cases=[]
    output=args.output.resolve()
    common=['--input-list',str(args.cms_inputs.resolve()),'--reference',str(args.reference.resolve()),
            '--models',str(args.models.resolve()),'--python',str(args.python.absolute()),
            '--repeats',str(args.repeats),'--cpu',args.cpu] if {'integrated','systematics','pocket'}.intersection(args.cases) else []
    for case in args.cases:
        if case in ('integrated','systematics','pocket'):
            for chunk in args.chunksizes:
                name=f'{case}-chunk{chunk}'
                command=[str(args.python),str(AGC/'integrated/compare.py'),*common,
                         '--output',str(output/'cases'/name),'--chunksize',str(chunk)]
                if case=='systematics':command+=['--systematics']
                if args.live_provenance:command+=['--live-provenance']
                if case=='pocket':command+=['--pocket-python',str(args.pocket_python.absolute()),
                    '--backends','core','python','coffea','legacy-coffea','pocket']
                cases.append({'name':name,'command':command})
        elif case=='session':
            cases.append({'name':case,'command':[str(args.python),str(HERE/'session_compare.py'),'run',
                '--input-list',str(args.cms_inputs.resolve()),'--reference',str(args.session_reference.resolve()),
                '--output',str(output/'cases'/case),'--python',str(args.python.absolute()),
                '--cpu',args.cpu,'--repeats',str(args.repeats)]})
        elif case=='atlas':
            for chunk in args.chunksizes:
                name=f'atlas-chunk{chunk}'
                cases.append({'name':name,'command':[str(args.python),str(AGC/'atlas/compare.py'),
                    '--inputs',str(args.atlas_inputs.resolve()),'--reference',str(args.reference.resolve()),
                    '--output',str(output/'cases'/name),'--python',str(args.python.absolute()),
                    '--cpu',args.cpu,'--repeats',str(args.repeats),'--chunksize',str(chunk)]})
        elif case=='simple':
            for chunk in args.chunksizes:
                name=f'simple-chunk{chunk}'
                cases.append({'name':name,'command':[str(args.python),str(HERE/'simple_compare.py'),
                    '--input-list',str(args.cms_inputs.resolve()),'--validation-source',str(args.session_reference.resolve()),
                    '--pocket-python',str(args.pocket_python.absolute()),'--output',str(output/'cases'/name),
                    '--cpu',args.cpu,'--repeats',str(args.repeats),'--chunksize',str(chunk)]})
        elif case=='storage':
            cases.append({'name':case,'command':[str(args.python),str(HERE/'histogram_stress.py'),
                '--output',str(output/'cases'/case),'--cpu',args.cpu,'--repeats',str(args.repeats)]})
        elif case in ('partitions','distributed'):
            interpreter=args.dask_python if case=='distributed' else args.python
            cases.append({'name':case,'command':[str(interpreter),str(HERE/'partition_compare.py'),'run',
                '--input-list',str(args.cms_inputs.resolve()),'--runtime',str(args.partition_runtime.resolve()),
                '--reference',str(args.reference.resolve()),
                '--validation-source',str(args.partition_reference.resolve()),'--output',str(output/'cases'/case),
                '--cpu',args.partition_cpus,'--worker-counts',*map(str,args.partition_workers),'--repeats',str(args.repeats),
                '--chunksize',str(args.chunksizes[0]),'--executor','dask' if case=='distributed' else 'local',
                '--memory-limit',args.memory_limit,'--fail-partition','0',
                '--range-mode',args.range_mode,'--max-jobs-per-worker',str(args.max_jobs_per_worker)]})
            if args.persist_partition_histograms:
                cases[-1]['command']+=['--backends','python','--persist-histograms']
        elif case=='ranges':
            cases.append({'name':case,'command':[str(args.python),str(HERE/'range_compare.py'),
                '--input-list',str(args.cms_inputs.resolve()),'--runtime',str(args.partition_runtime.resolve()),
                '--reference',str(args.reference.resolve()),
                '--validation-source',str(args.partition_reference.resolve()),'--output',str(output/'cases'/case),
                '--cpu',args.partition_cpus,'--workers',str(max(args.partition_workers)),
                '--pairs',str(args.repeats),'--chunksize',str(args.chunksizes[0])]})
        elif case=='full':
            cases.append({'name':case,'command':[str(args.python),str(HERE/'full_compare.py'),
                '--inventory',str(args.full_inventory.resolve()),'--output',str(output/'cases'/case),
                '--python',str(args.python.absolute()),'--reference',str(args.reference.resolve()),'--models',str(args.models.resolve()),
                '--cpu',args.cpu,'--repeats',str(args.repeats),'--chunksize',str(args.chunksizes[0])]})
            if args.live_provenance:cases[-1]['command'].append('--live-provenance')
    return cases


def probe(interpreter,profile):
    if profile=='rdf':
        code="from rdfanalysis import diagnose_runtime; import json; r=diagnose_runtime(numba=True); print('RDF_AGC_PROBE='+json.dumps(r)); raise SystemExit(0 if r['passed'] else 1)"
    else:
        code="""import json,sys,importlib.metadata as m
from coffea import processor
import awkward, numpy, xgboost
r={'passed':True,'python':sys.executable,'packages':{k:m.version(k) for k in ('coffea','awkward','numpy','vector')}}
r['packages']['xgboost']=xgboost.__version__
"""
        if profile=='pocket':code+="from pocket_coffea.workflows.base import BaseProcessorABC\nfrom pocket_coffea.utils.configurator import Configurator\nr['packages']['pocket-coffea']=m.version('pocket-coffea')\n"
        if profile=='dask':code+="import dask,distributed\nr['packages'].update(dask=dask.__version__,distributed=distributed.__version__)\n"
        code+="print('RDF_AGC_PROBE='+json.dumps(r))"
    env=dict(os.environ)
    env['PYTHONPATH']=os.pathsep.join(map(str,[REPO/'build/python',REPO/'core/python',REPO/'extensions/cms/python']))+os.pathsep+env.get('PYTHONPATH','')
    result=subprocess.run([str(interpreter),'-c',code],env=env,text=True,capture_output=True,timeout=120)
    lines=[line.removeprefix('RDF_AGC_PROBE=') for line in result.stdout.splitlines() if line.startswith('RDF_AGC_PROBE=')]
    report=json.loads(lines[-1]) if lines else {'passed':False,'error':result.stderr[-8000:]}
    return {**report,'profile':profile,'returncode':result.returncode,'stderr':result.stderr[-8000:],
            'passed':result.returncode==0 and report.get('passed',False)}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=('plan','run'))
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--cases',nargs='+',choices=('integrated','systematics','pocket','session','atlas','simple','storage','partitions','distributed','ranges','full'),default=['integrated','systematics'])
    parser.add_argument('--cms-inputs',type=Path)
    parser.add_argument('--atlas-inputs',type=Path)
    parser.add_argument('--session-reference',type=Path)
    parser.add_argument('--reference',type=Path)
    parser.add_argument('--models',type=Path)
    parser.add_argument('--python',type=Path,default=Path(sys.executable))
    parser.add_argument('--pocket-python',type=Path)
    parser.add_argument('--dask-python',type=Path)
    parser.add_argument('--partition-runtime',type=Path)
    parser.add_argument('--partition-reference',type=Path)
    parser.add_argument('--partition-cpus',default=','.join(map(str, sorted(os.sched_getaffinity(0))[:4])))
    parser.add_argument('--partition-workers',type=int,nargs='+',default=[1,2,4])
    parser.add_argument('--memory-limit',default='2GiB')
    parser.add_argument('--range-mode',choices=('filter','source'),default='filter')
    parser.add_argument('--max-jobs-per-worker',type=int,default=64)
    parser.add_argument('--persist-partition-histograms',action='store_true')
    parser.add_argument('--full-inventory',type=Path,default=AGC/'datasets/v2-starter-files.json')
    parser.add_argument('--live-provenance',action='store_true',help='restore per-worker Git discovery in integrated/full cases')
    parser.add_argument('--chunksizes',type=int,nargs='+',default=[500_000])
    parser.add_argument('--repeats',type=int,default=3)
    parser.add_argument('--cpu',default=str(min(os.sched_getaffinity(0))))
    args=parser.parse_args(argv)
    selected = set(args.cases)
    required_paths = {
        'atlas_inputs': {'atlas'},
        'reference': {'atlas', 'integrated', 'systematics', 'pocket', 'full', 'partitions', 'distributed', 'ranges'},
        'models': {'integrated', 'systematics', 'pocket', 'full'},
        'session_reference': {'session', 'simple'},
        'pocket_python': {'pocket', 'simple'},
    }
    for option, cases in required_paths.items():
        if selected & cases and getattr(args, option) is None:
            parser.error('--' + option.replace('_', '-') + ' required for ' + ', '.join(sorted(selected & cases)))
    if args.dask_python is None:args.dask_python=args.python
    if set(args.cases)-{'atlas','storage','full'} and args.cms_inputs is None:parser.error('--cms-inputs required for CMS/session cases')
    if {'partitions','distributed','ranges'}.intersection(args.cases) and (args.partition_runtime is None or args.partition_reference is None):
        parser.error('partition/distributed cases require --partition-runtime and --partition-reference')
    if args.repeats<1 or any(c<500_000 for c in args.chunksizes):parser.error('positive repetitions and chunk requests >=500,000 required')
    if len(args.cases)!=len(set(args.cases)) or len(args.chunksizes)!=len(set(args.chunksizes)):
        parser.error('unique cases/chunk requests required')
    cases=commands(args)
    args.output.mkdir(parents=True,exist_ok=False)
    info={'complete':False,'intent':args.command,'created_utc':datetime.now(timezone.utc).isoformat(),
        'host':platform.node(),'platform':platform.platform(),'cpu_affinity':sorted(os.sched_getaffinity(0)),
        'requested_cpu':args.cpu,'cases':cases,'environment':[],'outcomes':[],
        'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'timing_policy':'input kHz lives in case results; input hashing/preflight and driver time are excluded from worker rates'}
    manifest=args.output/'suite.json'
    def save():manifest.write_text(json.dumps(info,indent=2)+'\n')
    save()
    if args.command=='plan':
        print(str(manifest));return 0
    profiles=[(args.python,'rdf')]
    if set(args.cases)-{'session'}:profiles.append((args.python,'coffea'))
    if {'pocket','simple'}.intersection(args.cases):profiles.append((args.pocket_python,'pocket'))
    if 'distributed' in args.cases:profiles.append((args.dask_python,'dask'))
    try:
        for interpreter,profile in profiles:
            result=probe(interpreter,profile);info['environment'].append(result);save()
            if not result['passed']:raise RuntimeError('environment probe failed: '+profile+'; see suite.json')
        (args.output/'cases').mkdir();(args.output/'logs').mkdir()
        for case in cases:
            started=time.monotonic()
            print('Running '+case['name'],flush=True)
            with (args.output/'logs'/(case['name']+'.stdout.log')).open('w') as out,(args.output/'logs'/(case['name']+'.stderr.log')).open('w') as err:
                result=subprocess.run(case['command'],stdout=out,stderr=err)
            info['outcomes'].append({'name':case['name'],'returncode':result.returncode,
                'driver_wall_s':time.monotonic()-started,'results':str(args.output/'cases'/case['name']/'results.json')})
            save()
            if result.returncode:raise RuntimeError('case failed: '+case['name']+'; inspect its logs and partial results')
        info['complete']=True;save()
    except Exception as error:
        info['error']=str(error);save();raise
    print(str(manifest));return 0


if __name__=='__main__':raise SystemExit(main())
