#!/usr/bin/env python3
"""Local disjoint-range workers, bounded reuse, retry and numerical reduction.

This is a scheduler-independent worker experiment, not a Dask/HTCondor deployment
or a replacement for the framework's provenance-aware ROOT merge workflow.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time
from types import SimpleNamespace

from agc_compare import REPO,compare,digest
from worker_config import integrated_inputs, write_config, write_models
from benchmark_inputs import DEFAULT_CHUNKSIZE,load_inputs,inspect_inputs,uproot_options
from process_metrics import run_monitored
from runtime_artifacts import rdf_runtime_environment


def partition_inputs(files,chunksize):
    if type(chunksize) is not int or chunksize<1:raise ValueError('positive partition size required')
    jobs=[]
    for item in files:
        for start in range(0,item['entries'],chunksize):
            jobs.append({'id':len(jobs),'url':item['url'],'start':start,
                         'stop':min(start+chunksize,item['entries']),'input_sha256':item.get('sha256')})
    validate_coverage(files,jobs)
    return jobs


def validate_coverage(files,jobs):
    if len({job['id'] for job in jobs})!=len(jobs):raise ValueError('duplicate partition IDs')
    expected={item['url']:item['entries'] for item in files}
    if {job['url'] for job in jobs}!=set(expected):raise ValueError('partition input membership differs')
    for url,entries in expected.items():
        cursor=0
        for job in sorted((job for job in jobs if job['url']==url),key=lambda job:job['start']):
            if job['start']!=cursor or not job['start']<job['stop']<=entries:
                raise ValueError('partition gap, overlap or invalid range: '+url)
            cursor=job['stop']
        if cursor!=entries:raise ValueError('partitions do not cover complete input: '+url)


def reduce_results(results,jobs):
    import numpy as np
    expected={job['id'] for job in jobs}
    if len(results)!=len(expected) or {result['job']['id'] for result in results}!=expected:
        raise ValueError('exactly one committed result required per partition')
    aggregate={'counts':{},'histograms':{}}
    for result in sorted(results,key=lambda result:result['job']['id']):
        job=result['job']
        if job!=jobs[job['id']]:raise ValueError('result partition identity differs')
        payload=result['result']
        if payload['counts']['input']!=job['stop']-job['start']:raise ValueError('partition input count differs')
        for key,value in payload['counts'].items():aggregate['counts'][key]=aggregate['counts'].get(key,0)+value
        for name,histogram in payload['histograms'].items():
            target=aggregate['histograms'].setdefault(name,{field:np.zeros(len(values)) for field,values in histogram.items()})
            for field,values in histogram.items():target[field]+=np.asarray(values)
    aggregate['histograms']={name:{field:values.tolist() for field,values in histogram.items()} for name,histogram in aggregate['histograms'].items()}
    return aggregate


def worker(args):
    started=time.perf_counter()
    runtime=args.runtime
    sys.path.insert(0,str(runtime/'analysis'))
    sys.path.insert(0,str(runtime/'frontend'))
    sys.path.insert(0,str(runtime/'python'))
    jobs=json.loads(args.jobs.read_text());results=[];attempts=[]
    strict=getattr(args,'strict',False)
    external_context=getattr(args,'worker_context',None)
    context=external_context if external_context is not None else SimpleNamespace()
    options={'bdtConfig':str(args.models_config),'bdtInputLayout':'flatRows','bdtFlatRowsInputColumn':'agc_features',
             **integrated_inputs(runtime/'analysis'/'config'),'enableCounters':'true','batch':'true'}
    if args.backend=='python':
        from rdfanalysis import AnalysisConfig,AnalysisSession
        from analysis import build
        # Retry also consumes a graph/lifetime budget; native generated code
        # cannot be unloaded safely. The process exits after this finite group.
        if not hasattr(context,'session'):
            context.session=AnalysisSession(max_jobs=getattr(args,'max_jobs',len(jobs)+1),max_numba_signatures=64)
        session=context.session
    elif args.backend=='coffea':
        from coffea.nanoevents import NanoEventsFactory,NanoAODSchema
        from coffea_analysis import create_processor
        NanoAODSchema.warn_missing_crossrefs=False
        settings=SimpleNamespace(reference=args.reference,models=runtime/'models',systematics=False,
            precision='common64',audit_output=None,prune_records=True,book_genweights=False)
        if not hasattr(context,'implementation'):
            context.implementation=create_processor(settings,[{'url':job['url'],'entries':job['stop']} for job in jobs])
        implementation=context.implementation
    for job in jobs:
        for attempt in range(2):
            directory=args.output.parent/f'job{job["id"]}-attempt{attempt}';directory.mkdir()
            before=time.perf_counter();payload=None
            try:
                identity=hashlib.sha256(json.dumps({'input':job.get('input_sha256') or job['url'],
                    'start':job['start'],'stop':job['stop']},sort_keys=True).encode()).hexdigest()
                job_options={**options,'entryRangeMode':getattr(args,'range_mode','filter'),
                    'metadataJobId':identity,'metadataAttemptId':directory.parent.name+':'+str(attempt)}
                if args.backend=='python':
                    graph_options=dict(job_options)
                    typed={}
                    if strict:
                        typed=dict(strict_systematics=True,entry_range=(job['start'],job['stop']),
                                   range_mode=graph_options.pop('entryRangeMode'))
                    else:
                        graph_options.update(firstEntry=str(job['start']),lastEntry=str(job['stop']))
                    config=AnalysisConfig(files=[job['url']],output=str(directory/'unused.root'),skim=False,systematics=False,
                        persist_histograms=getattr(args,'persist_histograms',False),options=graph_options,**typed)
                    detached=session.run(config,build).as_dict()
                    payload={'counts':{**{name:detached['counts'][name] for name in ('input','selected')},'permutation_rows':int(detached['sums']['permutation_rows'])},
                             'histograms':detached['histograms'],'compilation':detached['compilation'],
                             'timing':detached['timing'],'event_loops':detached['event_loops'],'metadata':detached['metadata']}
                elif args.backend=='core':
                    config=directory/'analysis.yaml';output=directory/'result.json'
                    native={**job_options,'fileList':job['url'],'firstEntry':str(job['start']),'lastEntry':str(job['stop']),
                        'metaFile':str(directory/'metadata.root'),'saveFile':str(directory/'unused.root'),
                        'saveTree':'Events','treeList':'Events','threads':'1','enableSystematics':'false','enableSkim':'false'}
                    if strict:native['strictSystematics']='true'
                    write_config(native, config)
                    command=[str(runtime/'rdf-agc-integrated'),str(config),str(output)]
                    native_resources=None
                    if getattr(args,'native_memory_limit_mib',None) is not None:
                        native_resources=run_monitored(command,directory,os.environ.copy(),1800,max_rss_mib=args.native_memory_limit_mib,library_directory=runtime/'lib')
                    else:
                        with (directory/'stdout.log').open('w') as out,(directory/'stderr.log').open('w') as err:
                            subprocess.run(command,stdout=out,stderr=err,check=True)
                    payload=json.loads(output.read_text())
                    if native_resources is not None:payload['subprocess_resources']=native_resources
                else:
                    events=NanoEventsFactory.from_root({job['url']:'Events'},entry_start=job['start'],entry_stop=job['stop'],
                        mode='virtual',schemaclass=NanoAODSchema,uproot_options=uproot_options(job['url']),
                        metadata={'dataset':'agc','filename':job['url'],'entrystart':job['start'],'entrystop':job['stop']}).events()
                    payload=implementation.process(events)
                    payload['histograms']={name:{field:values.tolist() for field,values in hist.items()} for name,hist in payload['histograms'].items()}
                    del events
                if payload.get('event_loops',1)!=1:raise ValueError('one loop required per RDF partition')
                # Fault occurs after computation but before the commit. Retry
                # outputs have distinct paths and only the committed payload
                # enters reduction, preventing accidental double counting.
                if job['id']==args.fail_partition and attempt==0:
                    marker=getattr(args,'scheduler_retry_marker',None)
                    if marker is None:
                        raise RuntimeError('injected post-compute/pre-commit failure')
                    try:
                        with Path(marker).open('x') as target:target.write(str(job['id']))
                    except FileExistsError:pass
                    else:raise RuntimeError('injected scheduler-visible post-compute/pre-commit failure')
                committed={'job':job,'attempt':attempt,'result':payload}
                temporary=directory/'committed.json.tmp';temporary.write_text(json.dumps(committed,indent=2))
                temporary.replace(directory/'committed.json')
                results.append(committed)
                attempts.append({'job':job['id'],'attempt':attempt,'success':True,'seconds':time.perf_counter()-before})
                break
            except Exception as error:
                attempts.append({'job':job['id'],'attempt':attempt,'success':False,'error':str(error),'seconds':time.perf_counter()-before})
                if payload is not None:
                    diagnostic=directory/'uncommitted-result.json'
                    diagnostic.write_text(json.dumps(payload,indent=2))
                    attempts[-1]['uncommitted_result']=str(diagnostic)
                    attempts[-1]['compilation']=payload.get('compilation',{})
                    attempts[-1]['timing']=payload.get('timing',{})
                (directory/'failure.json').write_text(json.dumps(attempts[-1],indent=2))
                if attempt==1 or getattr(args,'scheduler_retry_marker',None) is not None:raise
    if args.backend=='python' and external_context is None:session.close()
    args.output.write_text(json.dumps({'results':results,'attempts':attempts,'total_s':time.perf_counter()-started},indent=2))


def dispatch(args):
    if args.executor=='dask':
        from dask_dispatch import dispatch as distributed_dispatch
        return distributed_dispatch(args)
    jobs=json.loads(args.jobs.read_text());cpus=args.cpu.split(',')[:args.workers]
    processes=[];logs=[]
    try:
        for index,cpu in enumerate(cpus):
            directory=args.output.parent/f'worker{index}';directory.mkdir()
            manifest=directory/'jobs.json';manifest.write_text(json.dumps(jobs[index::len(cpus)]))
            command=['taskset','-c',cpu,sys.executable,str(Path(__file__).resolve()),'worker',
                '--jobs',str(manifest),'--runtime',str(args.runtime),'--output',str(directory/'result.json'),
                '--backend',args.backend,'--reference',str(args.reference),'--models-config',str(args.models_config),
                '--fail-partition',str(args.fail_partition),'--range-mode',args.range_mode]
            if args.persist_histograms:command.append('--persist-histograms')
            if getattr(args,'strict',False):command.append('--strict')
            out=(directory/'stdout.log').open('w');err=(directory/'stderr.log').open('w');logs.extend([out,err])
            env=os.environ.copy()
            if args.backend in ('core','python'):env=rdf_runtime_environment(args.runtime,env)
            processes.append(subprocess.Popen(command,stdout=out,stderr=err,env=env))
        failures=[process.wait() for process in processes]
        if any(failures):raise RuntimeError('worker group failed: '+str(failures))
    finally:
        for process in processes:
            if process.poll() is None:process.terminate()
        for log in logs:log.close()
    workers=[json.loads((args.output.parent/f'worker{index}/result.json').read_text()) for index in range(len(cpus))]
    results=[item for group in workers for item in group['results']]
    args.output.write_text(json.dumps({**reduce_results(results,jobs),'workers':workers,'committed_partition_ids':sorted(result['job']['id'] for result in results)},indent=2))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=('run','dispatch','worker'))
    parser.add_argument('--input-list',type=Path)
    parser.add_argument('--runtime',type=Path,required=True)
    parser.add_argument('--validation-source',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--reference',type=Path,required=True)
    parser.add_argument('--python',type=Path,default=Path(sys.executable))
    parser.add_argument('--cpu',default=','.join(map(str, sorted(os.sched_getaffinity(0))[:4])))
    parser.add_argument('--worker-counts',nargs='+',type=int,default=[1,2,4])
    parser.add_argument('--backends',nargs='+',choices=('core','python','coffea'),default=['core','python','coffea'])
    parser.add_argument('--chunksize',type=int,default=DEFAULT_CHUNKSIZE)
    parser.add_argument('--repeats',type=int,default=3)
    parser.add_argument('--fail-partition',type=int,default=-1)
    parser.add_argument('--diagnostic-small-partitions',action='store_true')
    parser.add_argument('--executor',choices=('local','dask'),default='local')
    parser.add_argument('--memory-limit',default='2GiB',help='Dask worker RSS nanny limit; native child tree additionally sampled against the same numerical limit')
    parser.add_argument('--max-jobs-per-worker',type=int,default=64,help='Dask attempt budget; coordinator recycles bounded batches, reserving one retry')
    parser.add_argument('--strict',action='store_true')
    parser.add_argument('--range-mode',choices=('filter','source'),default='filter')
    parser.add_argument('--persist-histograms',action='store_true',help='Python-only persistent ROOT outputs for canonical merge checks; a separate output contract')
    parser.add_argument('--backend',choices=('core','python','coffea'))
    parser.add_argument('--jobs',type=Path)
    parser.add_argument('--workers',type=int)
    parser.add_argument('--models-config',type=Path)
    args=parser.parse_args()
    if args.command=='worker':return worker(args)
    if args.command=='dispatch':return dispatch(args)
    if args.max_jobs_per_worker<2:parser.error('worker attempt budget must allow at least one job and one retry')
    if args.persist_histograms and args.backends!=['python']:parser.error('persistent-output contract currently requires --backends python')
    if args.input_list is None or args.validation_source is None:parser.error('run requires input-list and validation-source')
    if args.chunksize<DEFAULT_CHUNKSIZE and not args.diagnostic_small_partitions:parser.error('timed partitions require at least500k; small diagnostics need explicit override')
    cpus=args.cpu.split(',')
    if args.repeats<1 or len(set(cpus))!=len(cpus) or any(not cpu.isdigit() for cpu in cpus):parser.error('positive repeats and unique CPU IDs required')
    if any(count<1 or count>len(cpus) for count in args.worker_counts):parser.error('worker counts must fit explicit CPU list')
    args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(args.runtime/'analysis'))
    from common import BRANCHES
    validated=inspect_inputs(load_inputs(manifest=args.input_list),BRANCHES)
    reference=json.loads(args.validation_source.read_text());source=json.loads((args.runtime.parent/'results.json').read_text())
    if not reference['complete'] or not source['complete']:raise ValueError('completed validated source runtimes/results required')
    for first,second in zip(validated['files'],reference['input']['files'],strict=True):
        for key in ('url','sha256','entries','bytes'):
            if first.get(key)!=second.get(key):raise ValueError('reference inputs differ: '+key)
    runtime=args.output/'runtime';shutil.copytree(args.runtime,runtime,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for name,expected in source['runtime_sha256'].items():
        if '__pycache__' not in name and not name.endswith('.pyc') and digest(runtime/name)!=expected:raise ValueError('runtime artifact changed: '+name)
    if not (runtime/'lib').is_dir():raise ValueError('use a runtime with frozen project libraries')
    if args.range_mode=='source':
        artifacts=[]
        if 'core' in args.backends:artifacts.append(runtime/'rdf-agc-integrated')
        if 'python' in args.backends:artifacts.extend((runtime/'python').glob('rdfanalyzer*.so'))
        for artifact in artifacts:
            if b'entryRangeMode=source requires firstEntry and lastEntry' not in artifact.read_bytes():
                raise ValueError('frozen artifact does not support source entry ranges: '+str(artifact))
    driver=runtime/'driver';driver.mkdir()
    for helper in Path(__file__).parent.glob('*.py'):shutil.copy2(helper,driver/helper.name)
    for fold in ('even','odd'):
        for extension in ('txt','json'):
            key=f'models/model_{fold}.{extension}'
            if digest(runtime/key)!=reference['runtime_sha256'][key]:raise ValueError('validation model differs')
    jobs=partition_inputs(validated['files'],args.chunksize)
    if max(args.worker_counts)>len(jobs):raise ValueError('more workers than partitions')
    manifest=args.output/'jobs.json';manifest.write_text(json.dumps(jobs,indent=2))
    models=args.output/'models.yaml';write_models(models, runtime/'models')
    scope=('actual Dask LocalCluster with spawn workers and loopback scheduling/retries; JSON reduction; excludes multi-node network scaling and provenance-aware ROOT merging'
           if args.executor=='dask' else 'local serial/persistent workers over disjoint ranges; JSON histogram reduction; excludes distributed service/network scheduler and provenance-aware ROOT merging')
    info={'complete':False,'input':validated,'jobs':jobs,'cpu':args.cpu,'requested_partition_entries':args.chunksize,
        'runtime_sha256':{str(path.relative_to(runtime)):digest(path) for path in runtime.rglob('*') if path.is_file()},'scope':scope,
        'failure_injection':{'partition':args.fail_partition,'stage':'after compute before atomic result commit'},'executor':args.executor,
        'max_jobs_per_worker':args.max_jobs_per_worker,'strict_systematics':args.strict,'range_mode':args.range_mode,'persist_histograms':args.persist_histograms,'runs':[]}
    oracle=next((run for run in reference['runs'] if run['backend']=='coffea'),reference['runs'][0])
    for repeat in range(args.repeats):
        for count in args.worker_counts[::1 if repeat%2==0 else -1]:
            for backend in args.backends[::1 if repeat%2==0 else -1]:
                directory=args.output/f'r{repeat}-{count}-{backend}';directory.mkdir()
                command=['taskset','-c',','.join(cpus[:count]),str(args.python),str(driver/'partition_compare.py'),'dispatch','--jobs',str(manifest),
                    '--runtime',str(runtime),'--output',str(directory/'result.json'),'--backend',backend,
                    '--reference',str(args.reference.absolute()),'--models-config',str(models),'--cpu',args.cpu,
                    '--workers',str(count),'--fail-partition',str(args.fail_partition),'--executor',args.executor,'--memory-limit',args.memory_limit,
                    '--max-jobs-per-worker',str(args.max_jobs_per_worker)]
                command+=['--range-mode',args.range_mode]
                if args.strict:command.append('--strict')
                if args.persist_histograms:command.append('--persist-histograms')
                env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',
                    RDF_AGC_ANALYSIS_DIR=str(runtime/'agc'),RDF_AGC_REPO_ROOT=str(REPO))
                measured=run_monitored(command,directory,env,3600,cpu_list=','.join(cpus[:count]))
                result={**json.loads((directory/'result.json').read_text()),**measured,'backend':backend,'workers_requested':count,'repeat':repeat,'command':command}
                result['comparison']=compare(oracle,result)
                if not result['comparison']['equal']:raise RuntimeError('partition reduction differs: '+str(result['comparison']))
                attempts=[attempt for group in result['workers'] for attempt in group['attempts']]
                failed=[attempt for attempt in attempts if not attempt['success']]
                if args.fail_partition>=0 and len(failed)!=1:raise RuntimeError('expected exactly one injected failure/retry')
                result['throughput_khz']=validated['total_entries']/result['wall_s']/1000
                result['retry_attempts']=len(failed)
                info['runs'].append(result);(args.output/'results.json').write_text(json.dumps(info,indent=2))
                print(f'r{repeat} {count}workers {backend}: {result["throughput_khz"]:.2f} inputkHz, {len(failed)} retries, outputs match',flush=True)
    info['medians']={str(count):{backend:{metric:statistics.median(run[metric] for run in info['runs'] if run['workers_requested']==count and run['backend']==backend) for metric in ('throughput_khz','wall_s','sampled_tree_peak_rss_mib','aggregate_cpu_s')} for backend in args.backends} for count in args.worker_counts}
    info['complete']=True;(args.output/'results.json').write_text(json.dumps(info,indent=2))


if __name__=='__main__':main()
