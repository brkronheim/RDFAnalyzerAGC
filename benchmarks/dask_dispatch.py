"""Actual local Dask distributed scheduler over the validated range worker.

Uses spawn processes, one task thread per worker and explicit affinity. A local
cluster exercises protocol/retry/nanny behavior, not multi-node network scaling.
"""
import json
import hashlib
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import uuid
import time

import dask
from distributed import Client,LocalCluster,Nanny,WorkerPlugin,get_task_stream,get_worker

from partition_compare import worker as run_range,reduce_results
from runtime_artifacts import rdf_runtime_environment


def json_safe(value):
    if isinstance(value,bytes):return {'bytes_sha256':hashlib.sha256(value).hexdigest(),'length':len(value)}
    if isinstance(value,dict):return {key:json_safe(item) for key,item in value.items()}
    if isinstance(value,(tuple,list)):return [json_safe(item) for item in value]
    return value


class RangeNanny(Nanny):
    async def kill(self,timeout=30,reason='agc-worker-recycle'):
        # Scheduler.restart_workers does not forward its outer timeout and
        # the stock nanny defaults to5s, including a short post-kill join.
        started=time.monotonic();event={'timeout_s':max(30,timeout),'reason':reason}
        try:
            result=await super().kill(timeout=max(30,timeout),reason=reason)
            event['success']=True
            return result
        except BaseException as error:
            event.update(success=False,error=repr(error),error_type=type(error).__name__)
            raise
        finally:
            event['elapsed_s']=time.monotonic()-started
            root=os.environ.get('RDF_AGC_NANNY_DIAGNOSTICS')
            if root:
                with (Path(root)/f'nanny-{self.name}.jsonl').open('a') as target:target.write(json.dumps(event)+'\n')


class RangePlugin(WorkerPlugin):
    def __init__(self,cpus):self.cpus=cpus
    def setup(self,worker):
        self.context=SimpleNamespace()
        cpu=self.cpus[int(worker.name)]
        # Include already-started worker service threads; future threads inherit.
        for thread in Path('/proc/self/task').iterdir():
            try:os.sched_setaffinity(int(thread.name),{cpu})
            except ProcessLookupError:pass
        self.cpu=cpu
    def teardown(self,worker):
        session=getattr(self.context,'session',None)
        if session is not None:session.close()


def execute_range(job,configuration):
    worker=get_worker();plugin=worker.plugins['agc-range']
    root=Path(configuration['output']);directory=root/f'task{job["id"]}-{uuid.uuid4().hex}'
    directory.mkdir()
    manifest=directory/'jobs.json';manifest.write_text(json.dumps([job]))
    output=directory/'result.json'
    args=SimpleNamespace(runtime=Path(configuration['runtime']),backend=configuration['backend'],
        jobs=manifest,output=output,models_config=Path(configuration['models_config']),
        reference=Path(configuration['reference']),fail_partition=configuration['fail_partition'],
        scheduler_retry_marker=root/'injected-failure.marker',worker_context=plugin.context,max_jobs=configuration['max_jobs'],
        range_mode=configuration['range_mode'],strict=configuration.get('strict',False),persist_histograms=configuration['persist_histograms'],
        native_memory_limit_mib=configuration['memory_limit_bytes']/1024/1024)
    run_range(args)
    result=json.loads(output.read_text())
    result['worker_pid']=os.getpid()
    if hasattr(plugin.context,'session'):result['session_cache']=plugin.context.session.cache_info
    if configuration['backend'] in ('core','python'):
        libraries=sorted({line.split()[-1] for line in Path('/proc/self/maps').read_text().splitlines()
                          if 'libRDFXrdAdaptor.so' in line or 'libonnxruntime.so' in line})
        if any(not path.startswith(str(Path(configuration['runtime'])/'lib')+'/') for path in libraries):
            raise RuntimeError('Dask worker loaded a project library outside the frozen runtime: '+str(libraries))
        result['observed_project_libraries']=libraries
    result.update(worker_address=worker.address,worker_name=str(worker.name),cpu=plugin.cpu,
        thread_affinities={thread.name:sorted(os.sched_getaffinity(int(thread.name))) for thread in Path('/proc/self/task').iterdir() if thread.exists()})
    return result


def dispatch(args):
    import distributed
    from dask.utils import parse_bytes
    jobs=json.loads(args.jobs.read_text());cpus=list(map(int,args.cpu.split(',')[:args.workers]))
    limit=parse_bytes(args.memory_limit)
    if limit<512*1024*1024:raise ValueError('use at least512MiB for these measured ROOT/Coffea workers')
    if args.backend in ('core','python'):
        # Set before spawn/exec, so DT_RPATH cannot bypass frozen SONAMEs.
        os.environ.update(rdf_runtime_environment(args.runtime,os.environ))
    os.environ['RDF_AGC_NANNY_DIAGNOSTICS']=str(args.output.parent)
    configuration={'output':str(args.output.parent),'runtime':str(args.runtime),'backend':args.backend,
        'models_config':str(args.models_config),'reference':str(args.reference),'fail_partition':args.fail_partition,
        'memory_limit_bytes':limit,'max_jobs':args.max_jobs_per_worker,'range_mode':args.range_mode,'strict':getattr(args,'strict',False),'persist_histograms':args.persist_histograms}
    # Spawn avoids forking ROOT/LLVM state. A completed batch is gathered to
    # the coordinator before its whole scheduler/worker context is retired.
    # This avoids depending on in-place Client.restart with native JIT state.
    results=[];task_stream=[];recycles=[];inventories=[];previous_pids=None
    balance=len(jobs)>args.max_jobs_per_worker-1
    batch_size=(args.max_jobs_per_worker-1)*args.workers if balance else len(jobs)
    with dask.config.set({'distributed.worker.multiprocessing-method':'spawn'}):
        for start in range(0,len(jobs),batch_size):
            with LocalCluster(n_workers=args.workers,threads_per_worker=1,processes=True,
                host='127.0.0.1',dashboard_address=None,worker_dashboard_address=None,
                worker_class=RangeNanny,scheduler_kwargs={'dashboard':False,'dashboard_address':'127.0.0.1:0'},
                memory_limit=limit,silence_logs=40,local_directory=str(args.output.parent/f'dask-scratch-{start}')) as cluster:
                with Client(cluster) as client:
                    client.register_plugin(RangePlugin(cpus),name='agc-range')
                    current_pids=client.run(os.getpid)
                    if previous_pids is not None:
                        if set(previous_pids.values()).intersection(current_pids.values()):
                            raise RuntimeError('bounded batch reused a retired worker process')
                        recycles.append({'after_committed_partitions':start,'before_pids':previous_pids,'after_pids':current_pids})
                        (args.output.parent/'recycles.json').write_text(json.dumps(recycles,indent=2))
                    workers=sorted(client.scheduler_info()['workers'].values(),key=lambda value:int(value['name']))
                    names=[worker['name'] for worker in workers]
                    with get_task_stream(client) as stream:
                        futures=[client.submit(execute_range,job,configuration,key=f'agc-{args.backend}-{job["id"]}',pure=False,retries=1,
                            **({'workers':[names[index%len(names)]],'allow_other_workers':False} if balance else {}))
                            for index,job in enumerate(jobs[start:start+batch_size])]
                        results.extend(client.gather(futures))
                    task_stream.extend(stream.data)
                    for future in futures:future.release()
                    scheduler=client.scheduler_info()
                    inventory={address:{key:value for key,value in worker.items() if key in ('name','nthreads','memory_limit','nanny','services')} for address,worker in scheduler['workers'].items()}
                    inventories.append(inventory)
                    previous_pids=client.run(os.getpid)
    committed=[item for result in results for item in result['results']]
    failures=[json.loads(path.read_text()) for path in args.output.parent.glob('task*/job*/failure.json')]
    # Parent comparison code counts retries from worker attempts. Failed attempts
    # remain diagnostics and never enter physics reduction a second time.
    if failures:results.append({'results':[],'attempts':failures,'scheduler_retry_diagnostics':True})
    payload={**reduce_results(committed,jobs),'workers':results,
        'committed_partition_ids':sorted(result['job']['id'] for result in committed),
        'distributed':{'dask':dask.__version__,'distributed':distributed.__version__,
            'scope':'actual local distributed scheduler and spawn workers; loopback transport, not multi-node network scaling',
            'workers':inventory,'worker_batches':inventories,'task_stream':task_stream,'memory_limit_bytes':limit,
            'max_attempts_per_worker':args.max_jobs_per_worker,'recycles':recycles,
            'nanny_shutdown_timeout_s':30,
            'recycling_policy':'when needed, balanced batches reserve one retry per worker; results gathered/released before retiring and replacing the complete local scheduler/worker context',
            'memory_policy':'Dask nanny RSS limit applies to worker processes; native child trees have an additional50ms sampled RSS guard, not one aggregate cgroup hard limit',
            'scheduler_affinity':sorted(os.sched_getaffinity(0))}}
    args.output.write_text(json.dumps(json_safe(payload),indent=2))
