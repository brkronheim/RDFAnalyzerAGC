#!/usr/bin/env python3
"""Pair live Git discovery with an explicit caller-owned frozen Git snapshot."""
import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess

from agc_compare import REPO,compare,digest
from process_metrics import run_monitored
from runtime_artifacts import rdf_runtime_environment


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--pairs',type=int,default=3)
    parser.add_argument('--backends',nargs='+',choices=('core','python'),default=['core','python'])
    args=parser.parse_args()
    if args.pairs<1:parser.error('positive pairs required')
    suite=json.loads(args.reference.read_text());runtime=args.reference.absolute().parent/'runtime'
    if not suite['complete'] or suite['audit_rows']:raise ValueError('completed integrated histogram comparison required')
    for name,expected in suite['runtime_sha256'].items():
        if '__pycache__' not in name and not name.endswith('.pyc') and digest(runtime/name)!=expected:raise ValueError('frozen artifact changed: '+name)
    args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
    git_hash=subprocess.check_output(['git','rev-parse','HEAD'],cwd=REPO,text=True).strip()
    git_dirty=bool(subprocess.check_output(['git','status','--porcelain'],cwd=REPO,text=True).strip())
    snapshot={'metadataAnalysisGitHash':git_hash,'metadataAnalysisGitDirty':str(git_dirty).lower()}
    info={'complete':False,'reference':str(args.reference.absolute()),'reference_sha256':digest(args.reference),
        'source_sha256':digest(Path(__file__)),'snapshot':snapshot,'runs':[],
        'scope':'identical frozen physics and inputs; live discovery versus explicit once-per-campaign Git state; source/artifact hashes retained; no process-global library cache'}
    for pair in range(args.pairs):
        for mode in (('live','snapshot') if pair%2==0 else ('snapshot','live')):
            for backend in (args.backends if pair%2==0 else args.backends[::-1]):
                original=next(run for run in suite['runs'] if run['backend']==backend and run['repeat']==0)
                directory=args.output/f'pair{pair}-{mode}-{backend}';directory.mkdir()
                command=original['command'].copy();output=directory/'result.json'
                if backend=='core':
                    config=directory/'analysis.txt'
                    settings=dict(line.split('=',1) for line in Path(command[-2]).read_text().splitlines() if '=' in line)
                    settings.update(metaFile=str(directory/'metadata.root'),saveFile=str(directory/'unused.root'))
                    for key in snapshot:settings.pop(key,None)
                    if mode=='snapshot':settings.update(snapshot)
                    config.write_text(''.join(f'{key}={value}\n' for key,value in settings.items()));command[-2:]=[str(config),str(output)]
                else:
                    index=command.index('--config')+1;settings=json.loads(Path(command[index]).read_text())
                    config=directory/'analysis.json';settings['output']=str(directory/'unused.root')
                    settings['options']['metaFile']=str(directory/'metadata.root')
                    for key in snapshot:settings['options'].pop(key,None)
                    if mode=='snapshot':settings['options'].update(snapshot)
                    config.write_text(json.dumps(settings));command[index]=str(config);command[command.index('--output')+1]=str(output)
                env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',
                    RDF_AGC_REPO_ROOT=str(REPO),RDF_AGC_ANALYSIS_DIR=str(runtime/'agc'),
                    RDF_AGC_PYTHON_MODULE_DIR=str(runtime/'python'),RDF_AGC_FRONTEND_DIR=str(runtime/'frontend'))
                measured=run_monitored(command,directory,rdf_runtime_environment(runtime,env),1200,cpu_list=suite['cpu'],library_directory=runtime/'lib')
                result=json.loads(output.read_text());check=compare(original,result)
                if not check['equal']:raise ValueError('provenance mode changed physics: '+str(check))
                import uproot
                with uproot.open(directory/'metadata.root',handler=uproot.source.file.MultithreadedFileSource,num_workers=1) as source:
                    provenance=json.loads(str(source['__rdf_job_metadata_v1']))['provenance']
                expected='configured-snapshot' if mode=='snapshot' else 'live-current-working-directory'
                if provenance['analysis.git_source']!=expected:raise ValueError('actual provenance mode differs')
                record={'backend':backend,'pair':pair,'mode':mode,**measured,'setup_s':result['setup_s'],
                    'execute_s':result['execute_s'],'comparison':check,
                    'throughput_khz':suite['input']['total_entries']/measured['wall_s']/1000}
                info['runs'].append(record);(args.output/'results.json').write_text(json.dumps(info,indent=2))
                print(f'{pair} {mode} {backend}: {record["throughput_khz"]:.3f}inputkHz',flush=True)
    info['medians']={backend:{mode:{key:statistics.median(run[key] for run in info['runs'] if run['backend']==backend and run['mode']==mode)
        for key in ('throughput_khz','wall_s','setup_s','execute_s')} for mode in ('live','snapshot')} for backend in args.backends}
    info['complete']=True;(args.output/'results.json').write_text(json.dumps(info,indent=2))


if __name__=='__main__':main()
