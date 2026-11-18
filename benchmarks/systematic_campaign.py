#!/usr/bin/env python3
"""Calibrate and run sustained normalized AGC weight/shape/ML comparisons."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys

AGC=Path(__file__).resolve().parents[1]
REPO=AGC.parents[1]
MODES=('nominal','weights','shapes','all')


def failure_details(directory,case_log):
    """Find owned worker diagnostics; read bounded log tails only on failure."""
    paths={'case_log':Path(case_log)}
    try:
        record=json.loads((Path(directory)/'results.json').read_text())
        active=record.get('active',{}) if isinstance(record,dict) else {}
        if (isinstance(active,dict) and type(active.get('repeat')) is int and active['repeat']>=0
                and active.get('backend') in ('core','python','python-old','python-batch','coffea')):
            worker=Path(directory)/f"r{active['repeat']}-{active['backend']}"
            paths.update(worker_stderr=worker/'stderr.log',worker_stdout=worker/'stdout.log')
    except (OSError,ValueError,TypeError):
        pass
    details={'logs':{key:str(path) for key,path in paths.items() if path.is_file()}}
    preferred=paths.get('worker_stderr',paths['case_log'])
    if not preferred.is_file():preferred=paths['case_log']
    try:
        with preferred.open('rb') as stream:
            stream.seek(0,2);stream.seek(max(0,stream.tell()-8192))
            tail=stream.read(8192).decode('utf-8',errors='replace')
        details['tail']='\n'.join(tail.splitlines()[-24:])
    except OSError:
        details['tail']=''
    return details


def plan_passes(records,minimum,headroom):
    """Use the fastest observed worker and one identical replay across modes."""
    if not math.isfinite(minimum) or minimum<=0 or not math.isfinite(headroom) or headroom<1:
        raise ValueError('finite positive duration and headroom >= 1 required')
    times=[]
    for record in records:
        if not record.get('performance_accepted') or record.get('input_passes')!=1:
            raise ValueError('accepted single-pass calibration required')
        for row in record['runs']:
            value=row['execute_s']
            if not math.isfinite(value) or value<=0:raise ValueError('invalid calibration duration')
            times.append(value)
    if not times:raise ValueError('missing calibration workers')
    return max(2,math.ceil(minimum*headroom/min(times)))


def write_status(output,state):
    state['updated_utc']=datetime.now(timezone.utc).isoformat()
    (output/'campaign.json').write_text(json.dumps(state,indent=2)+'\n')
    lines=['# Sustained AGC systematics campaign','',f"Status: **{state['status']}**.",
           f"Updated {state['updated_utc']}.",'',
           'One CPU, sequential fresh workers; all rates use logical input events.',
           'Calibrations are excluded from sustained performance claims.',
           f"Minimum execute time: {state['minimum_execute_seconds']} s per worker.",'']
    if state.get('input_passes'):lines += [f"Common repeated-file passes: {state['input_passes']}.",'']
    for row in state['steps']:
        lines.append(f"- {row['phase']} / {row['mode']}: {row['status']} (`{row['directory']}/results.json`).")
    accepted=[row for row in state['steps'] if row['phase']=='sustained' and row['status']=='accepted']
    if accepted:
        lines += ['', '| Mode | Backend | Execute kHz | Worker kHz | Peak tree RSS MiB |',
                  '|---|---|---:|---:|---:|']
        for step in accepted:
            for backend,values in step['medians'].items():
                lines.append(f"| {step['mode']} | {backend} | {values['execute_throughput_khz']:.2f} | {values['throughput_khz']:.2f} | {values['sampled_tree_peak_rss_mib']:.1f} |")
    if state.get('error'):lines += ['', 'Failure: '+state['error']]
    (output/'PROGRESS.md').write_text('\n'.join(lines)+'\n')


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--output',type=Path,required=True,help='fresh campaign directory')
    parser.add_argument('--input-list',type=Path,required=True)
    parser.add_argument('--models',type=Path, required=True)
    parser.add_argument('--reference',type=Path, required=True)
    parser.add_argument('--modes',nargs='+',choices=MODES,default=list(MODES))
    parser.add_argument('--backends',nargs='+',choices=('core','python','python-old','python-batch','coffea'),default=['core','python','coffea'])
    parser.add_argument('--python-module-directory',type=Path)
    parser.add_argument('--baseline-python-directory',type=Path)
    parser.add_argument('--oracle-campaign',type=Path,help='completed campaign whose single-pass calibrations validate new profiles')
    parser.add_argument('--rotate-order',action='store_true')
    parser.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)))
    parser.add_argument('--repeats',type=int,default=3)
    parser.add_argument('--chunksize',type=int,default=1_000_000)
    parser.add_argument('--minimum-execute-seconds',type=float,default=300)
    parser.add_argument('--headroom',type=float,default=1.30)
    parser.add_argument('--timeout',type=float,default=7200)
    args=parser.parse_args()
    if args.repeats<1 or args.chunksize<500_000 or len(set(args.modes))!=len(args.modes) or len(set(args.backends))!=len(args.backends):
        parser.error('positive repeats, chunks >=500k and unique modes required')
    if args.cpu not in os.sched_getaffinity(0):parser.error('requested CPU is not available')
    if not math.isfinite(args.minimum_execute_seconds) or args.minimum_execute_seconds<300 or not math.isfinite(args.headroom) or args.headroom<1:
        parser.error('minimum >=300 finite seconds and headroom >=1 required')
    if not math.isfinite(args.timeout) or args.timeout<=args.minimum_execute_seconds:parser.error('invalid worker timeout')
    output=args.output.resolve();output.mkdir(parents=True,exist_ok=False)
    driver=Path(__file__).resolve()
    (output/'campaign-driver.py').write_bytes(driver.read_bytes())
    state={'status':'running','minimum_execute_seconds':args.minimum_execute_seconds,
           'cpu':args.cpu,'repeats':args.repeats,'chunksize':args.chunksize,
           'modes':args.modes,'backends':args.backends,'steps':[],'driver_sha256':hashlib.sha256(driver.read_bytes()).hexdigest(),
           'argv':sys.argv,'scope':'normalized ttbar; 20 ML features plus two reconstruction observables; no row snapshots'}
    print('Campaign directory: '+str(output),flush=True)
    compare=AGC/'integrated/compare.py'
    environment=dict(os.environ)
    runtime_source=None
    records=[]
    try:
        for phase in ('calibration','sustained'):
            if phase=='sustained':
                state['input_passes']=plan_passes(records,args.minimum_execute_seconds,args.headroom)
                state['estimated_sustained_worker_hours']=sum(row['execute_s'] for record in records for row in record['runs'])*state['input_passes']*args.repeats/3600
                print(f"Common passes: {state['input_passes']}; estimated sequential execute time: {state['estimated_sustained_worker_hours']:.2f} h (excludes startup)",flush=True)
            for mode in args.modes:
                directory=output/(phase+'-'+mode)
                step={'phase':phase,'mode':mode,'directory':directory.name,'status':'running'}
                state['steps'].append(step);write_status(output,state)
                command=[sys.executable,str(compare),'--input-list',str(args.input_list.resolve()),
                    '--output',str(directory),'--models',str(args.models.resolve()),'--reference',str(args.reference.resolve()),
                    '--python',sys.executable,'--backends',*args.backends,
                    '--systematics','--systematic-mode',mode,'--reconstruction',
                    '--chunksize',str(args.chunksize),'--cpu',str(args.cpu),'--timeout',str(args.timeout),
                    '--repeats',str(1 if phase=='calibration' else args.repeats)]
                if runtime_source:command += ['--runtime-source',str(runtime_source)]
                else:
                    if args.python_module_directory:command += ['--python-module-directory',str(args.python_module_directory.resolve())]
                    if args.baseline_python_directory:command += ['--baseline-python-directory',str(args.baseline_python_directory.resolve())]
                if args.rotate_order:command += ['--rotate-order']
                if phase=='calibration' and args.oracle_campaign:
                    command += ['--validation-source',str(args.oracle_campaign.resolve()/('calibration-'+mode)/'results.json')]
                if phase=='sustained':
                    command += ['--input-passes',str(state['input_passes']),
                        '--minimum-execute-seconds',str(args.minimum_execute_seconds),
                        '--validation-source',str(output/('calibration-'+mode)/'results.json')]
                step['command']=command;write_status(output,state)
                print(f"{datetime.now(timezone.utc).isoformat()} {phase} {mode}",flush=True)
                with (output/(phase+'-'+mode+'.log')).open('x') as log:
                    subprocess.run(command,env=environment,stdout=log,stderr=subprocess.STDOUT,check=True)
                record=json.loads((directory/'results.json').read_text())
                if not record['performance_accepted']:raise RuntimeError('unaccepted comparison: '+str(directory))
                if phase=='calibration':records.append(record)
                step.update(status='accepted',medians=record['medians'])
                if runtime_source is None:
                    runtime_source=directory/'runtime'
                    # Subsequent setup and worker code comes from this frozen
                    # copy, so concurrent framework development cannot replace it.
                    compare=runtime_source/'analysis/compare.py'
                    environment.update(RDF_AGC_ANALYSIS_DIR=str(runtime_source/'agc'),RDF_AGC_REPO_ROOT=str(REPO))
                write_status(output,state)
        state['status']='complete'
    except BaseException as error:
        if state['steps'] and state['steps'][-1]['status']=='running':
            state['steps'][-1]['status']='failed'
        state.update(status='failed',error=repr(error))
        if state['steps']:
            step=state['steps'][-1]
            log=output/(step['phase']+'-'+step['mode']+'.log')
            state['failure_diagnostics']=failure_details(output/step['directory'],log)
            print('Failed case log: '+str(log),file=sys.stderr,flush=True)
            for kind,path in state['failure_diagnostics']['logs'].items():
                print(kind+': '+path,file=sys.stderr,flush=True)
            if state['failure_diagnostics']['tail']:
                print('Failure log tail:\n'+state['failure_diagnostics']['tail'],file=sys.stderr,flush=True)
        write_status(output,state)
        raise
    write_status(output,state)
    print('Completed; see '+str(output/'PROGRESS.md'),flush=True)


if __name__=='__main__':main()
