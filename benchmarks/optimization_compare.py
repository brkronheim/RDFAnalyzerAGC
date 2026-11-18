#!/usr/bin/env python3
"""Paired frozen nominal-ML controls for geometry caching and matrix sharing."""
import argparse
import os
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
AGC=HERE.parent


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-list',type=Path,required=True)
    parser.add_argument('--baseline-runtime',type=Path,required=True)
    parser.add_argument('--candidate-runtime',type=Path,required=True)
    parser.add_argument('--validation-source',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--python',type=Path,default=Path(sys.executable))
    parser.add_argument('--cpu',default=str(min(os.sched_getaffinity(0))))
    parser.add_argument('--repeats',type=int,default=3)
    args=parser.parse_args()
    if args.repeats<1:parser.error('positive repeats required')
    args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
    info={'complete':False,'scope':'nominal unit-weight ML, histogram only, three frozen implementation/configuration variants',
          'background_load':'shared-host load and cache residency uncontrolled; each worker is pinned to the same requested CPU',
          'runs':[]}
    manifest=args.output/'results.json'
    for repeat in range(args.repeats):
        variants=['uncached','cached','cached-shared']
        if repeat%2:variants.reverse()
        for index,variant in enumerate(variants):
            directory=args.output/f'r{repeat}-{variant}'
            runtime=args.baseline_runtime if variant=='uncached' else args.candidate_runtime
            backends=['core','python'] if (repeat+index)%2==0 else ['python','core']
            command=[str(args.python),str(AGC/'integrated/compare.py'),'--input-list',str(args.input_list.absolute()),
                '--output',str(directory),'--runtime-source',str(runtime.absolute()),
                '--validation-source',str(args.validation_source.absolute()),'--python',str(args.python.absolute()),
                '--cpu',args.cpu,'--repeats','1','--backends',*backends]
            if variant=='cached-shared':command+=['--share-matrix']
            started=time.monotonic()
            with (args.output/f'r{repeat}-{variant}.log').open('w') as log:
                subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,check=True)
            result=json.loads((directory/'results.json').read_text())
            for run in result['runs']:info['runs'].append({**run,'variant':variant,'paired_repeat':repeat})
            info.setdefault('commands',[]).append({'command':command,'driver_wall_s':time.monotonic()-started})
            manifest.write_text(json.dumps(info,indent=2))
            print(f'r{repeat}-{variant}: '+', '.join(f'{r["backend"]} {r["throughput_khz"]:.2f} kHz' for r in result['runs']),flush=True)
    info['medians']={variant:{backend:{metric:statistics.median(r[metric] for r in info['runs'] if r['variant']==variant and r['backend']==backend)
        for metric in ('throughput_khz','execute_throughput_khz','wall_s','aggregate_cpu_s','sampled_tree_peak_rss_mib')}
        for backend in ('core','python')} for variant in ('uncached','cached','cached-shared')}
    info['complete']=True;manifest.write_text(json.dumps(info,indent=2))
    print(json.dumps(info['medians'],indent=2))


if __name__=='__main__':main()
