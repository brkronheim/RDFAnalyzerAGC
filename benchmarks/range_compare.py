#!/usr/bin/env python3
"""Counterbalanced source/filter range comparison using one frozen runtime."""
import argparse
import os
import json
from pathlib import Path
import statistics
import subprocess
import sys

from agc_compare import digest
from benchmark_inputs import DEFAULT_CHUNKSIZE


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('input-list','runtime','validation-source','reference','output'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--python',type=Path,default=Path(sys.executable))
    parser.add_argument('--cpu',default=','.join(map(str, sorted(os.sched_getaffinity(0))[:4])))
    parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--pairs',type=int,default=3)
    parser.add_argument('--chunksize',type=int,default=DEFAULT_CHUNKSIZE)
    parser.add_argument('--backends',nargs='+',choices=('core','python'),default=['core','python'])
    args=parser.parse_args()
    if args.pairs<1 or args.chunksize<DEFAULT_CHUNKSIZE:parser.error('positive pairs and >=500k partitions required')
    args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
    driver=Path(__file__).with_name('partition_compare.py')
    info={'complete':False,'source_sha256':digest(Path(__file__)),'runs':[],
          'scope':'same frozen runtime and exact ranges; alternating range modes and backend order; startup included; no retry injection'}
    report=args.output/'results.json'
    for pair in range(args.pairs):
        for mode in (('filter','source') if pair%2==0 else ('source','filter')):
            target=args.output/f'pair{pair}-{mode}'
            command=[str(args.python.absolute()),str(driver),'run','--input-list',str(args.input_list.absolute()),
                '--runtime',str(args.runtime.absolute()),'--reference',str(args.reference.absolute()),'--validation-source',str(args.validation_source.absolute()),
                '--output',str(target),'--python',str(args.python.absolute()),'--cpu',args.cpu,
                '--worker-counts',str(args.workers),'--repeats','1','--chunksize',str(args.chunksize),
                '--range-mode',mode,'--backends',*(args.backends if pair%2==0 else args.backends[::-1])]
            with (args.output/f'pair{pair}-{mode}.log').open('w') as log:
                subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,check=True)
            suite=json.loads((target/'results.json').read_text())
            if not suite['complete']:raise ValueError('incomplete partition suite')
            for run in suite['runs']:
                info['runs'].append({'pair':pair,'mode':mode,'backend':run['backend'],
                    **{key:run[key] for key in ('throughput_khz','wall_s','aggregate_cpu_s','sampled_tree_peak_rss_mib','comparison')},
                    'result':str(target/'results.json'),'command':command})
                print(f'pair{pair} {mode} {run["backend"]}: {run["throughput_khz"]:.2f} inputkHz',flush=True)
            report.write_text(json.dumps(info,indent=2))
    info['medians']={backend:{mode:{key:statistics.median(run[key] for run in info['runs']
        if run['backend']==backend and run['mode']==mode) for key in ('throughput_khz','wall_s','aggregate_cpu_s')}
        for mode in ('filter','source')} for backend in args.backends}
    info['paired_throughput_ratios']={backend:[next(run['throughput_khz'] for run in info['runs']
        if run['pair']==pair and run['backend']==backend and run['mode']=='source')/
        next(run['throughput_khz'] for run in info['runs']
        if run['pair']==pair and run['backend']==backend and run['mode']=='filter')
        for pair in range(args.pairs)] for backend in args.backends}
    info['complete']=True;report.write_text(json.dumps(info,indent=2))


if __name__=='__main__':main()
