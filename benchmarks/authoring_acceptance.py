#!/usr/bin/env python3
"""Finite, frozen-source acceptance of the combined Python authoring candidate.

Observe an explicitly named predecessor; never signal, replace or submit work.
"""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from runtime_artifacts import copy_verified,runtime_hashes,runtime_matches
from systematic_campaign import plan_passes,failure_details
from watch_authoring_reports import accepted_record,metrics,paired_times

PROFILES=(('control','baseline','python','single'),
          ('ordinary','candidate','python','single'),
          ('corrections','candidate','python','batch'),
          ('both-batches','candidate','python-batch','batch'))


def predecessor_ready(directory):
    state=json.loads((Path(directory)/'campaign.json').read_text())
    if state.get('status') in ('failed','cancelled','timed_out'):
        raise RuntimeError('predecessor stopped unsuccessfully; inspect its preserved logs')
    if state.get('status')!='complete':return False
    if state.get('performance_accepted') is not True:raise ValueError('predecessor is complete but unaccepted')
    return True


def validate_source(directory):
    directory=Path(directory);record=json.loads((directory/'results.json').read_text())
    if not all(record.get(key) is True for key in ('complete','runtime_verified_unchanged','physical_input_stat_identity_unchanged')) or not runtime_matches(directory/'runtime',record['runtime_sha256']):
        raise ValueError('source is incomplete or its frozen inventory/content changed: '+str(directory))
    if record.get('input_passes',1)!=1:raise ValueError('single-pass source required')
    if record.get('systematic_mode')!='all' or not record.get('reconstruction_histograms'):
        raise ValueError('combined systematics and reconstruction source required')
    return record


def write_state(root,state):
    state['updated_utc']=datetime.now(timezone.utc).isoformat()
    temporary=root/'state.tmp'
    temporary.write_text(json.dumps(state,indent=2)+'\n');temporary.replace(root/'campaign.json')
    lines=['# Combined authoring candidate acceptance','',f"Status: **{state['status']}**.",
        'Four profiles: preceding module, current ordinary, current correction batch, current both batches.',
        'Same repeated local six-file workload; no default promotion or shared build replacement.',
        'Calibration is numerical readiness, excluded from sustained rates.',
        f"Minimum execution: {state['minimum_execute_seconds']} s/worker; CPU {state['cpu']}.",
        f"Updated {state['updated_utc']}.",'']
    if state.get('input_passes'):lines.append(f"Common file passes: {state['input_passes']}.")
    for row in state['steps']:lines.append(f"- {row['phase']} / {row['profile']}: {row['status']} ({row['directory']}).")
    if state.get('error'):lines+=['','Failure: '+state['error']]
    (root/'PROGRESS.md').write_text('\n'.join(lines)+'\n')


def report(root,state):
    rows=[];source_hashes={}
    for step in state['steps']:
        if step['phase']!='sustained':continue
        record=accepted_record(root/step['directory']/'results.json')
        source_hashes[str(Path(step['directory'])/'results.json')]=hashlib.sha256((root/step['directory']/'results.json').read_bytes()).hexdigest()
        if len(record['comparisons'])!=1 or not record['comparisons'][0]['equal'] or len(record['runs'])!=1:
            raise ValueError('missing/failed numerical acceptance')
        rows.append({**record['runs'][0],'worker_backend':record['runs'][0]['backend'],
                     'backend':step['profile'],'repeat':step['repeat']})
    if len(rows)!=4*state['repeats']:raise ValueError('missing sustained workers')
    medians={name:metrics([r for r in rows if r['backend']==name]) for name,*_ in PROFILES}
    pairs=[paired_times(rows,base,candidate) for base,candidate in
        [('control','ordinary'),('ordinary','corrections'),('ordinary','both-batches'),('corrections','both-batches')]]
    result={'schema':'agc-authoring-candidate-acceptance-v1','accepted':True,
        'medians':medians,'paired_times':pairs,'sources':state['sources'],
        'worker_results_sha256':source_hashes,
        'scope':'local repeated workload on a shared host; paired observations, no automatic promotion'}
    (root/'accepted-summary.json').write_text(json.dumps(result,indent=2)+'\n')
    lines=['# Accepted combined authoring candidate comparison','',
        'Every sustained worker passes >=300 s execution, physics, single-loop, frozen-runtime and input-identity gates.',
        '| Profile | Execute kHz | Worker kHz | Peak tree RSS MiB |','|---|---:|---:|---:|']
    for name,m in medians.items():lines.append(f"| {name} | {m['execute_khz']:.2f} | {m['worker_khz']:.2f} | {m['peak_tree_rss_mib']:.1f} |")
    lines+=['','Paired execution time ratios (candidate / baseline):','']
    for pair in pairs:lines.append(f"- {pair['candidate']} / {pair['baseline']}: {pair['execute_time_ratios']}; median {pair['median_time_ratio']:.6f}; {pair['observation']}.")
    lines+=['','Ordinary/control diagnoses the combined module before optional graph changes.',
        'Correction-only and both-batch profiles separate the opt-in changes.',
        'Variable-width axes are numerically tested elsewhere; this gate uses unchanged regular AGC bins.',
        'No universal speedup, significance claim, default promotion or shared-build deployment follows.']
    (root/'SUMMARY.md').write_text('\n'.join(lines)+'\n')


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--baseline-source',type=Path,required=True)
    parser.add_argument('--candidate-source',type=Path,required=True)
    parser.add_argument('--oracle-source',type=Path,required=True)
    parser.add_argument('--wait-for',type=Path,required=True)
    parser.add_argument('--cpu',type=int,default=81)
    parser.add_argument('--repeats',type=int,default=3)
    args=parser.parse_args()
    if args.repeats<3 or args.cpu not in os.sched_getaffinity(0):parser.error('>=3 repeats and available CPU required')
    root=args.output.resolve();root.mkdir(parents=True,exist_ok=False)
    sources={name:path.resolve() for name,path in [('baseline',args.baseline_source),('candidate',args.candidate_source),('oracle',args.oracle_source)]}
    records={name:validate_source(path) for name,path in sources.items()}
    # All preparation uses immutable, verified copies before waiting on the predecessor.
    agc=Path(__file__).resolve().parents[1];driver=root/'driver';(driver/'agc/benchmarks').mkdir(parents=True)
    (driver/'analysis').mkdir()
    for path in (agc/'integrated').iterdir():
        if path.is_file():copy_verified(path,driver/'analysis'/path.name)
    for path in (agc/'benchmarks').glob('*.py'):copy_verified(path,driver/'agc/benchmarks'/path.name)
    copy_verified(agc/'agc-reference.json',driver/'agc/agc-reference.json')
    copy_verified(Path(__file__),root/'campaign-driver.py')
    hashes=runtime_hashes(driver)
    state={'status':'waiting','cpu':args.cpu,'minimum_execute_seconds':300,'repeats':args.repeats,'steps':[],
        'sources':{name:{'path':str(path),'sha256':hashlib.sha256((path/'results.json').read_bytes()).hexdigest()} for name,path in sources.items()},
        'driver_runtime_sha256':hashes,'predecessor':str(args.wait_for.resolve()),'argv':sys.argv}
    write_state(root,state);(root/'SUMMARY.md').write_text('# Candidate comparison pending\n\nWaiting for the predecessor and all acceptance gates.\n')
    environment={**os.environ,'RDF_AGC_ANALYSIS_DIR':str(driver/'agc'),'RDF_AGC_REPO_ROOT':str(agc.parents[1])}
    deadline=time.monotonic()+43200
    try:
        while not predecessor_ready(args.wait_for):
            if time.monotonic()>deadline:raise TimeoutError('predecessor wait exceeded twelve hours')
            time.sleep(30)
        calibrations=[];state['status']='running';write_state(root,state)
        for phase in ('calibration','sustained'):
            if phase=='sustained':state['input_passes']=plan_passes(calibrations,300,1.3)
            for repeat in range(1 if phase=='calibration' else args.repeats):
                order=PROFILES[repeat%4:]+PROFILES[:repeat%4]
                for profile,source,backend,booking in order:
                    if not runtime_matches(driver,hashes):raise ValueError('archived comparison driver changed')
                    for key,path in sources.items():
                        if hashlib.sha256((path/'results.json').read_bytes()).hexdigest()!=state['sources'][key]['sha256']:
                            raise ValueError('source record changed: '+key)
                    directory=Path(phase)/f'r{repeat}-{profile}'
                    step={'phase':phase,'profile':profile,'repeat':repeat,'directory':str(directory),'status':'running'}
                    state['steps'].append(step);write_state(root,state)
                    case=root/directory;case.parent.mkdir(exist_ok=True)
                    command=[sys.executable,str(driver/'analysis/compare.py'),
                        '--input-list',str(sources['oracle']/'inputs.json'),'--output',str(case),
                        '--runtime-source',str(sources[source]/'runtime'),'--validation-source',str(sources['oracle']/'results.json'),
                        '--python',sys.executable,'--backends',backend,'--systematics','--systematic-mode','all','--reconstruction',
                        '--python-correction-booking',booking,'--chunksize','1000000','--cpu',str(args.cpu),'--repeats','1','--timeout','7200']
                    if phase=='sustained':command+=['--input-passes',str(state['input_passes']),'--minimum-execute-seconds','300']
                    step['command']=command;write_state(root,state)
                    log=root/(phase+f'-r{repeat}-{profile}.log')
                    with log.open('x') as stream:subprocess.run(command,env=environment,stdout=stream,stderr=subprocess.STDOUT,check=True)
                    record=json.loads((case/'results.json').read_text())
                    if not record['performance_accepted']:raise ValueError('child comparison unaccepted')
                    if phase=='calibration':calibrations.append(record)
                    else:accepted_record(case/'results.json')
                    step['status']='accepted';write_state(root,state)
        state['status']='reporting';write_state(root,state);report(root,state)
        state['status']='complete';write_state(root,state)
    except BaseException as error:
        state.update(status='failed',error=repr(error))
        if state['steps']:
            last=state['steps'][-1];state['failure']=failure_details(root/last['directory'],root/(last['phase']+f"-r{last['repeat']}-{last['profile']}.log"))
        write_state(root,state);raise


if __name__=='__main__':main()
