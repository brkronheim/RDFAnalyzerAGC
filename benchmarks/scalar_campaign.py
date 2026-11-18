#!/usr/bin/env python3
"""Sustained opt-in Numba vector/scalar/split minimal-HT authoring experiment."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from systematic_campaign import plan_passes,failure_details

AGC=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--cpu',type=int,default=80)
    parser.add_argument('--experiment',choices=('layouts','column-filter'),default='layouts')
    parser.add_argument('--initial-runtime',type=Path,help='accepted readiness runtime to freeze future setup/worker code')
    parser.add_argument('--wait-for',type=Path,help='wait for another local campaign.json to complete before using its CPU')
    args=parser.parse_args()
    output=args.output.resolve();output.mkdir(parents=True,exist_ok=False)
    shutil.copy2(__file__,output/'campaign-driver.py')
    state={'schema':'agc-numba-layout-campaign-v1','status':'running','cpu':args.cpu,
           'minimum_execute_seconds':300,'steps':[],'experiment':args.experiment,
           'scope':'nominal minimal HT; same physics; explicit opt-in comparison; defaults unchanged'}
    def publish():
        state['updated_utc']=datetime.now(timezone.utc).isoformat()
        (output/'campaign.json').write_text(json.dumps(state,indent=2)+'\n')
        text=['# Numba return-layout campaign','',f"Status: **{state['status']}**.",
              f"CPU {args.cpu}; 300 s execute minimum; three fresh repetitions per layout.",'',
              'Profiles: '+('vector, scalar, split.' if args.experiment=='layouts' else 'before-change module, candidate expression, candidate bool-column filter.'),
              'No optimization is promoted before duration and numerical acceptance.','']
        if state.get('input_passes'):text += [f"Common passes: {state['input_passes']}.",'']
        for step in state['steps']:text.append(f"- {step['phase']}: {step['status']} (`{step['phase']}/results.json`).")
        if state.get('error'):text += ['',state['error']]
        (output/'PROGRESS.md').write_text('\n'.join(text)+'\n')
    publish()
    phase='waiting'
    try:
        if args.wait_for:
            state['status']='waiting';state['wait_for']=str(args.wait_for.resolve());publish()
            deadline=time.monotonic()+10800
            while True:
                if time.monotonic()>deadline:raise TimeoutError('dependency wait exceeded three hours')
                try:
                    dependency=json.loads(args.wait_for.read_text())
                    status=dependency.get('status') if isinstance(dependency,dict) else None
                except (OSError,ValueError):status=None
                if status=='complete':break
                if status in ('failed','cancelled'):raise RuntimeError('dependency campaign did not complete successfully')
                time.sleep(30)
            state['status']='running';publish()
        for phase in ('calibration','sustained'):
            step={'phase':phase,'status':'running'};state['steps'].append(step);publish()
            runtime_source=output/'calibration/runtime' if phase=='sustained' else args.initial_runtime
            compare=runtime_source/'benchmarks/simple_compare.py' if runtime_source else AGC/'benchmarks/simple_compare.py'
            backends=['python','python-scalar','python-split'] if args.experiment=='layouts' else ['python-old','python','python-column']
            command=[sys.executable,str(compare),
                '--input-list',str(AGC/'results/20261105-integrated-systematics-six-nfs/inputs.json'),
                '--validation-source',str(AGC/'results/20261104-ttbar-six-local-repeated/six-local/results.json'),
                '--output',str(output/phase),'--cpu',str(args.cpu),'--chunksize','1000000',
                '--backends',*backends,'--repeats','1' if phase=='calibration' else '3']
            if runtime_source:command+=['--runtime-source',str(runtime_source.resolve())]
            if args.experiment=='column-filter':command+=['--rotate-order']
            if phase=='sustained':command += ['--input-passes',str(state['input_passes']),'--minimum-execute-seconds','300']
            step['command']=command;publish()
            with (output/(phase+'.log')).open('x') as log:
                subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,check=True)
            record=json.loads((output/phase/'results.json').read_text())
            if not record['performance_accepted']:raise RuntimeError('unaccepted layout case')
            step['status']='accepted'
            if phase=='calibration':
                state['input_passes']=plan_passes([record],300,1.3)
                state['estimated_sustained_execute_hours']=sum(r['execute_s'] for r in record['runs'])*state['input_passes']*3/3600
            publish()
        state['status']='complete'
    except BaseException as error:
        state.update(status='failed',error=repr(error))
        if state['steps']:state['steps'][-1]['status']='failed'
        if phase!='waiting':state['failure_diagnostics']=failure_details(output/phase,output/(phase+'.log'))
        publish();raise
    publish()


if __name__=='__main__':main()
