#!/usr/bin/env python3
"""Instrument validated integrated RDF workers without overwriting their outputs."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil

from agc_compare import compare,digest
from process_metrics import run_monitored
from runtime_artifacts import rdf_runtime_environment


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference',type=Path,required=True)
    parser.add_argument('--hooks',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--repeat',type=int,default=0)
    args=parser.parse_args()
    suite=json.loads(args.reference.read_text());runtime=args.reference.absolute().parent/'runtime'
    if not suite['complete'] or suite['audit_rows']:raise ValueError('completed integrated histogram comparison required')
    for name,expected in suite['runtime_sha256'].items():
        if '__pycache__' not in name and not name.endswith('.pyc') and digest(runtime/name)!=expected:raise ValueError('runtime artifact changed: '+name)
    args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
    hook=args.output/args.hooks.name;shutil.copy2(args.hooks,hook)
    shutil.copy2(Path(__file__),args.output/'replay-source.py')
    info={'complete':False,'source_reference':{'path':str(args.reference.absolute()),'sha256':digest(args.reference)},
        'hooks_sha256':digest(hook),'source_sha256':digest(Path(__file__)),
        'scope':'instrumented replay; phase attribution only, not a throughput optimization comparison','runs':[]}
    for backend in ('core','python'):
        original=next(run for run in suite['runs'] if run['backend']==backend and run['repeat']==args.repeat)
        directory=args.output/backend;directory.mkdir();command=original['command'].copy()
        config=directory/('analysis.txt' if backend=='core' else 'analysis.json');output=directory/'result.json'
        if backend=='core':
            settings=dict(line.split('=',1) for line in Path(command[-2]).read_text().splitlines() if '=' in line)
            settings.update(metaFile=str(directory/'metadata.root'),saveFile=str(directory/'unused.root'))
            config.write_text(''.join(f'{key}={value}\n' for key,value in settings.items()))
            command[-2:]=[str(config),str(output)]
        else:
            index=command.index('--config')+1;settings=json.loads(Path(command[index]).read_text())
            settings['output']=str(directory/'unused.root');settings['options']['metaFile']=str(directory/'metadata.root')
            config.write_text(json.dumps(settings));command[index]=str(config);command[command.index('--output')+1]=str(output)
        env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',
            RDF_AGC_REPO_ROOT=str(Path(__file__).resolve().parents[3]),RDF_AGC_ANALYSIS_DIR=str(runtime/'agc'),
            RDF_AGC_PYTHON_MODULE_DIR=str(runtime/'python'),RDF_AGC_FRONTEND_DIR=str(runtime/'frontend'),
            RDF_BENCH_DETAILED_PHASES='1',LD_PRELOAD=str(hook)+(':'+os.environ['LD_PRELOAD'] if os.environ.get('LD_PRELOAD') else ''))
        measured=run_monitored(command,directory,rdf_runtime_environment(runtime,env),1200,cpu_list=suite['cpu'],library_directory=runtime/'lib')
        result=json.loads(output.read_text());check=compare(original,result)
        if not check['equal']:raise ValueError('instrumented physics differs: '+str(check))
        phases={}
        for name,wall,cpu in re.findall(r'rdf phase: (\S+) wall_s=([0-9.]+) cpu_s=([0-9.]+)',(directory/'stderr.log').read_text()):
            item=phases.setdefault(name,{'wall_s':0.,'cpu_s':0.,'calls':0})
            item['wall_s']+=float(wall);item['cpu_s']+=float(cpu);item['calls']+=1
        if not {'run_including_jit','jit_during_run'}<=phases.keys():raise ValueError('ROOT phase interposition not observed')
        info['runs'].append({'backend':backend,'phases':phases,'physics_comparison':check,
            'setup_s':result['setup_s'],'execute_s':result['execute_s'],'compilation':result.get('compilation'),**measured})
    info['complete']=True;(args.output/'results.json').write_text(json.dumps(info,indent=2));print(json.dumps(info,indent=2))


if __name__=='__main__':main()
