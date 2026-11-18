#!/usr/bin/env python3
"""Bounded diagnostic: witness a nanny RSS kill, restart and task recovery.

No physics input is read. Allocation is limited to320MiB and touches every page;
one worker has a256MiB nanny limit. This is not a throughput benchmark.
"""
import argparse
import json
import os
from pathlib import Path
import time

import dask
from distributed import Client,LocalCluster


def allocate_once(marker):
    marker=Path(marker)
    try:
        with marker.open('x') as target:target.write(str(os.getpid()))
    except FileExistsError:
        return {'pid':os.getpid(),'first_attempt_pid':int(marker.read_text()),'recovered':True}
    allocation=bytearray(320*1024*1024)
    for offset in range(0,len(allocation),4096):allocation[offset]=1
    time.sleep(5)
    raise RuntimeError('nanny did not terminate the over-limit worker within5seconds')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
    with dask.config.set({'distributed.worker.multiprocessing-method':'spawn'}):
        with LocalCluster(n_workers=1,threads_per_worker=1,processes=True,host='127.0.0.1',
            dashboard_address=None,worker_dashboard_address=None,memory_limit=256*1024*1024,
            scheduler_kwargs={'dashboard':False,'dashboard_address':'127.0.0.1:0'},
            silence_logs=40,local_directory=str(args.output/'scratch')) as cluster:
            with Client(cluster) as client:
                before=client.run(os.getpid)
                result=client.submit(allocate_once,str(args.output/'first-attempt.marker'),pure=False,retries=1).result(timeout=120)
                after=client.run(os.getpid)
                if result['pid']==result['first_attempt_pid'] or set(before.values()).intersection(after.values()):
                    raise RuntimeError('worker process replacement was not established')
                limits={address:value['memory_limit'] for address,value in client.scheduler_info()['workers'].items()}
    record={'complete':True,'scope':'actual local Dask nanny memory enforcement/restart/recovery; no input physics or event-rate claim',
        'worker_limit_bytes':256*1024*1024,'touched_allocation_bytes':320*1024*1024,
        'before_pids':before,'after_pids':after,'result':result,'observed_worker_limits':limits,
        'driver_affinity':sorted(os.sched_getaffinity(0)),'dask':dask.__version__}
    (args.output/'results.json').write_text(json.dumps(record,indent=2))
    print(json.dumps(record,indent=2))


if __name__=='__main__':main()
