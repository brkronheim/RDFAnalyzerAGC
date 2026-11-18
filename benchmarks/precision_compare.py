#!/usr/bin/env python3
"""Compare upstream float32/common64 Coffea cost, validating each own contract."""
import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import sys

from agc_compare import REPO,compare,digest
from benchmark_inputs import inspect_inputs,DEFAULT_CHUNKSIZE
from process_metrics import run_monitored


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference',type=Path,required=True,help='completed integrated comparison with original32 histogram audit')
    parser.add_argument('--runtime',type=Path,required=True,help='completed integrated comparison runtime')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--python',type=Path,default=Path(sys.executable))
    parser.add_argument('--upstream',type=Path, required=True)
    parser.add_argument('--pairs',type=int,default=3)
    parser.add_argument('--cpu',default=str(min(os.sched_getaffinity(0))))
    parser.add_argument('--chunksize',type=int,default=DEFAULT_CHUNKSIZE)
    args=parser.parse_args()
    if args.pairs<1 or args.chunksize<DEFAULT_CHUNKSIZE:parser.error('positive pairs and >=500k chunks required')
    reference=json.loads(args.reference.read_text());source=json.loads((args.runtime.parent/'results.json').read_text())
    if not reference['complete'] or not source['complete'] or 'original32_histogram_audit' not in reference:
        raise ValueError('completed source runtime and both original32/common64 reference outputs required')
    sys.path.insert(0,str(args.runtime/'analysis'))
    from common import BRANCHES
    validated=inspect_inputs(reference['input']['files'],BRANCHES)
    for first,second in zip(validated['files'],reference['input']['files'],strict=True):
        for key in ('url','sha256','entries','bytes'):
            if first.get(key)!=second.get(key):raise ValueError('reference input changed: '+key)
    args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
    runtime=args.output/'runtime';shutil.copytree(args.runtime,runtime,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for name,expected in source['runtime_sha256'].items():
        if '__pycache__' not in name and not name.endswith('.pyc') and digest(runtime/name)!=expected:raise ValueError('runtime artifact changed: '+name)
    manifest=args.output/'inputs.json';manifest.write_text(json.dumps(validated['files'],indent=2))
    oracles={'common64':next(run for run in reference['runs'] if run['backend']=='coffea'),
        'original32':json.loads((args.reference.parent/'original32/result.json').read_text())}
    info={'complete':False,'input':validated,'reference':{'path':str(args.reference.absolute()),'sha256':digest(args.reference)},
        'source_sha256':digest(Path(__file__)),'runtime_sha256':{str(path.relative_to(runtime)):digest(path) for path in runtime.rglob('*') if path.is_file()},
        'scope':'Coffea-only arithmetic-cost control; each mode validates its own declared physics contract; not cross-contract equivalence; histogram-only, no row snapshots',
        'cpu':args.cpu,'chunksize':args.chunksize,'pruned_records':True,'runs':[]}
    for pair in range(args.pairs):
        for precision in (('common64','original32') if pair%2==0 else ('original32','common64')):
            directory=args.output/f'pair{pair}-{precision}';directory.mkdir();output=directory/'result.json'
            command=['taskset','-c',args.cpu,str(args.python.absolute()),str(runtime/'analysis/coffea_analysis.py'),
                '--input-list',str(manifest),'--reference',str(args.upstream.absolute()),'--models',str(runtime/'models'),
                '--output',str(output),'--chunksize',str(args.chunksize),'--precision',precision,'--prune-records']
            env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',
                RDF_AGC_REPO_ROOT=str(REPO),RDF_AGC_ANALYSIS_DIR=str(runtime/'agc'))
            measured=run_monitored(command,directory,env,1800,cpu_list=args.cpu)
            result=json.loads(output.read_text());check=compare(oracles[precision],result)
            if not check['equal']:raise ValueError(precision+' differs from its own physics oracle: '+str(check))
            run={'pair':pair,'precision':precision,**result,**measured,'comparison':check,'command':command,
                 'throughput_khz':validated['total_entries']/measured['wall_s']/1000}
            info['runs'].append(run);(args.output/'results.json').write_text(json.dumps(info,indent=2))
            print(f'pair{pair} {precision}: {run["throughput_khz"]:.2f}inputkHz',flush=True)
    info['medians']={precision:{key:statistics.median(run[key] for run in info['runs'] if run['precision']==precision)
        for key in ('throughput_khz','wall_s','sampled_tree_peak_rss_mib','aggregate_cpu_s')} for precision in oracles}
    info['complete']=True;(args.output/'results.json').write_text(json.dumps(info,indent=2))


if __name__=='__main__':main()
