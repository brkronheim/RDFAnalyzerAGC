#!/usr/bin/env python3
"""Untimed disjoint-range audit of complete systematic graph signature reuse."""
import argparse
import json
import os
from pathlib import Path
import shutil
import time
import resource
import sys

from agc_compare import REPO,compare,digest
from partition_compare import reduce_results
from process_metrics import run_monitored
from runtime_artifacts import rdf_runtime_environment


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference',type=Path,required=True,help='completed integrated histogram comparison results.json')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--partitions',type=int,default=3)
    parser.add_argument('--cpu',default=str(min(os.sched_getaffinity(0))))
    parser.add_argument('--worker',action='store_true')
    args=parser.parse_args()
    reference=json.loads(args.reference.read_text());runtime=args.reference.parent/'runtime'
    if not reference['complete'] or reference['audit_rows']:raise ValueError('completed histogram-only comparison required')
    if not 1<args.partitions<=16:raise ValueError('between2and16 partitions required')
    oracle=next(run for run in reference['runs'] if run['backend']=='coffea')
    if not args.worker:
        args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
        for name,expected in reference['runtime_sha256'].items():
            if '__pycache__' not in name and not name.endswith('.pyc') and digest(runtime/name)!=expected:
                raise ValueError('frozen runtime changed: '+name)
        helpers=args.output/'driver';helpers.mkdir()
        for path in Path(__file__).parent.glob('*.py'):shutil.copy2(path,helpers/path.name)
        command=['taskset','-c',args.cpu,sys.executable,str(helpers/Path(__file__).name),'--worker',
            '--reference',str(args.reference.absolute()),'--output',str(args.output),'--partitions',str(args.partitions)]
        env=dict(os.environ,RDF_AGC_REPO_ROOT=str(REPO),RDF_AGC_ANALYSIS_DIR=str(runtime.absolute()/'agc'))
        resources=run_monitored(command,args.output,rdf_runtime_environment(runtime.absolute(),env),1200,
            cpu_list=args.cpu,library_directory=runtime.absolute()/'lib')
        report=args.output/'results.json';info=json.loads(report.read_text());info['resources']=resources
        info['reference_sha256']=digest(args.reference);info['driver_sha256']=digest(Path(__file__))
        report.write_text(json.dumps(info,indent=2));print(json.dumps({'complete':info['complete'],'compilations':info['compilations'],'comparison':info['comparison']},indent=2))
        return
    sys.path[:0]=[str(runtime.absolute()/'analysis'),str(runtime.absolute()/'frontend'),str(runtime.absolute()/'python')]
    from rdfanalysis import AnalysisConfig,AnalysisSession
    from analysis import build
    total=reference['input']['total_entries'];files=[item['url'] for item in reference['input']['files']]
    jobs=[{'id':index,'start':total*index//args.partitions,'stop':total*(index+1)//args.partitions}
          for index in range(args.partitions)]
    if any(job['start']==job['stop'] for job in jobs):raise ValueError('empty diagnostic partition')
    python_run=next(run for run in reference['runs'] if run['backend'] in ('python','python-batch'))
    configuration=Path(python_run['command'][python_run['command'].index('--config')+1])
    settings=json.loads(configuration.read_text());options=dict(settings['options']);options.pop('metaFile',None)
    first=reference['contract']['feature_names'][0];results=[]
    with AnalysisSession(max_jobs=len(jobs),max_numba_signatures=64) as session:
        for job in jobs:
            destination=args.output/f'part{job["id"]}';destination.mkdir()
            config=AnalysisConfig(files=files,output=str(destination/'unused.root'),skim=False,systematics=settings['systematics'],
                strict_systematics=settings.get('strict_systematics',False),
                options={**options,'firstEntry':str(job['start']),'lastEntry':str(job['stop']),'entryRangeMode':'source'})
            start=time.monotonic()
            result=session.run(config,build).as_dict()
            job_wall=time.monotonic()-start
            counts={key:result['counts'][key] for key in ('input','selected')}
            counts['permutation_rows']=int(result['sums']['permutation_rows'])
            if settings['systematics']:
                counts['selected']=result['counts'][first]
                for key in oracle['counts']:
                    if key.startswith('selected/'):
                        label=key.split('/',1)[1];counts[key]=result['counts'][first if label=='Nominal' else label+'/'+first]
            results.append({'job':job,'result':{'counts':counts,'histograms':result['histograms'],
                'compilation':result['compilation'],'event_loops':result['event_loops'],
                'wall_s':job_wall,'process_peak_rss_mib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024}})
        cache=session.cache_info
    combined=reduce_results(results,jobs);check=compare(oracle,combined)
    compilations=[item['result']['compilation']['numba_kernels_compiled'] for item in results]
    if not check['equal'] or any(compilations[1:]) or any(item['result']['event_loops']!=1 for item in results):
        raise ValueError('complete graph range/cache audit failed: '+str(check)+str(compilations))
    (args.output/'results.json').write_text(json.dumps({'complete':True,'scope':'untimed full-graph disjoint-range correctness and process-local cache reuse; no fresh/persistent speedup claim',
        'comparison':check,'strict_systematics':settings.get('strict_systematics',False),
        'compilations':compilations,'cache':cache,'jobs':results},indent=2))


if __name__=='__main__':main()
