#!/usr/bin/env python3
"""Finite read-only campaign watcher; publish tables after acceptance only."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import math
from pathlib import Path
import shutil
import statistics
import time
from runtime_artifacts import runtime_matches


def accepted_record(path):
    record=json.loads(path.read_text())
    for flag in ('complete','performance_accepted','duration_qualified','runtime_verified_unchanged','physical_input_stat_identity_unchanged'):
        if record.get(flag) is not True:raise ValueError('unaccepted record: '+flag)
    if not runtime_matches(path.parent/'runtime',record['runtime_sha256']):
        raise ValueError('current frozen runtime inventory/content differs')
    for row in record['runs']:
        if row['counts']['input']!=record['input']['total_entries']:raise ValueError('input denominator differs')
        if not math.isfinite(row['execute_s']) or row['execute_s']<300:raise ValueError('worker below duration gate')
        if (row['backend']=='core' or row['backend'].startswith('python')) and row.get('event_loops')!=1:
            raise ValueError('native worker did not report one event loop')
    return record


def metrics(rows):
    return {'samples':len(rows),'execute_khz':statistics.median(r['execute_throughput_khz'] for r in rows),
            'worker_khz':statistics.median(r['throughput_khz'] for r in rows),
            'peak_tree_rss_mib':statistics.median(r['sampled_tree_peak_rss_mib'] for r in rows)}


def paired_times(rows,baseline,candidate):
    base={r['repeat']:r for r in rows if r['backend']==baseline}
    other={r['repeat']:r for r in rows if r['backend']==candidate}
    if len(base)!=len([r for r in rows if r['backend']==baseline]) or len(other)!=len([r for r in rows if r['backend']==candidate]):
        raise ValueError('duplicate repetitions')
    if not base or base.keys()!=other.keys():raise ValueError('unpaired repetitions')
    values=[other[index]['execute_s']/base[index]['execute_s'] for index in sorted(base)]
    direction='all observed faster' if max(values)<1 else 'all observed slower' if min(values)>1 else 'direction varies'
    return {'baseline':baseline,'candidate':candidate,'execute_time_ratios':values,
            'median_time_ratio':statistics.median(values),'observation':direction}


def report_campaign(root,state):
    authoring='modes' not in state
    paths=[root/'sustained/results.json'] if authoring else [root/('sustained-'+mode)/'results.json' for mode in state['modes']]
    summary={'schema':'agc-accepted-comparison-report-v1','complete':True,'sources':{},'cases':{},
             'scope':'repeated local input; shared host/caches; execution scopes follow each adapter; no automatic default changes'}
    text=['# Accepted sustained comparison','',
          'All recorded acceptance gates and current frozen runtime inventories pass.',
          'Repeated observations remain workload-specific; no default is changed.','',
          '| Case | Backend | N | Execute kHz | Worker kHz | Peak tree RSS MiB |',
          '|---|---|---:|---:|---:|---:|']
    for path in paths:
        record=accepted_record(path)
        if authoring:
            if not all(row.get('comparison',{}).get('equal') is True for row in record['runs']):raise ValueError('numerical mismatch')
        elif (len(record.get('comparisons',[]))!=len(record['runs']) or not all(row['equal'] for row in record['comparisons'])):
            raise ValueError('missing/failed numerical comparisons')
        name=path.parent.name
        summary['sources'][name]={'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
        backends=list(dict.fromkeys(row['backend'] for row in record['runs']))
        grouped={backend:metrics([r for r in record['runs'] if r['backend']==backend]) for backend in backends}
        summary['cases'][name]={'medians':grouped,'events_per_worker':record['input']['total_entries'],'input_passes':record['input_passes']}
        for backend,values in grouped.items():
            text.append(f"| {name} | {backend} | {values['samples']} | {values['execute_khz']:.2f} | {values['worker_khz']:.2f} | {values['peak_tree_rss_mib']:.1f} |")
        if 'python-batch' in backends:
            pairs=[paired_times(record['runs'],'python', 'python-batch')]
            if 'python-old' in backends:pairs += [paired_times(record['runs'],'python-old',item) for item in ('python','python-batch')]
            summary['cases'][name]['paired_comparisons']=pairs
            text += ['', 'Paired execute-time ratios (candidate / baseline):','']
            for pair in pairs:
                text.append(f"- {name}: {pair['candidate']} / {pair['baseline']}: median **{pair['median_time_ratio']:.6f}**; {pair['observation']}; raw {pair['execute_time_ratios']}.")
        if authoring:
            baseline='python-old' if 'python-old' in backends else 'python'
            pairs=[paired_times(record['runs'],baseline,backend) for backend in backends if backend!=baseline]
            if 'python-old' in backends and 'python-column' in backends:pairs.append(paired_times(record['runs'],'python','python-column'))
            summary['paired_comparisons']=pairs
            text += ['', 'Paired execute-time ratios (candidate / baseline; below one is faster):','']
            for pair in pairs:
                text.append(f"- {pair['candidate']} / {pair['baseline']}: median **{pair['median_time_ratio']:.6f}**; {pair['observation']}; raw {pair['execute_time_ratios']}.")
    text += ['', 'Rates use every logical input event; histogram values, variances and flows were checked.',
             'Setup and worker clocks remain distinct. RSS sums shared pages across processes.',
             'Timing direction is descriptive, not a statistical or universal backend ranking.',
             'Review full source records before promoting any optional path.']
    (root/'accepted-summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    (root/'SUMMARY.md').write_text('\n'.join(text)+'\n')
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--campaigns',type=Path,nargs='+',required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=False)
    shutil.copy2(__file__,args.output/'watcher.py')
    roots=[root.resolve() for root in args.campaigns]
    status={str(root):{'status':'watching'} for root in roots}
    for root in roots:
        path=root/'SUMMARY.md'
        if path.exists():raise ValueError('refusing to replace an existing summary: '+str(path))
        path.write_text('# Sustained comparison pending\n\nAwaiting campaign completion and acceptance.\n')
    deadline=time.monotonic()+43200
    while any(row['status']=='watching' for row in status.values()):
        for root in roots:
            row=status[str(root)]
            if row['status']!='watching':continue
            try:state=json.loads((root/'campaign.json').read_text())
            except (OSError,ValueError):continue
            if not isinstance(state,dict):continue
            if state.get('status')=='complete':
                try:
                    report_campaign(root,state);row['status']='reported'
                    print('Accepted report: '+str(root/'SUMMARY.md'),flush=True)
                except Exception as error:
                    row.update(status='report_failed',error=repr(error))
                    (root/'SUMMARY.md').write_text('# Comparison not accepted by reporter\n\n'+repr(error)+'\n')
            elif state.get('status') in ('failed','cancelled'):
                row.update(status='campaign_failed',error=state.get('error','inspect campaign logs'))
                (root/'SUMMARY.md').write_text('# Campaign failed\n\nNo accepted comparison. Inspect campaign.json and worker logs.\n')
        document={'updated_utc':datetime.now(timezone.utc).isoformat(),'campaigns':status,'scope':'reporting only; no workers launched, controlled or signalled'}
        (args.output/'status.json').write_text(json.dumps(document,indent=2)+'\n')
        if time.monotonic()>deadline:
            (args.output/'timed_out.json').write_text(json.dumps(document,indent=2)+'\n');break
        if any(row['status']=='watching' for row in status.values()):time.sleep(30)


if __name__=='__main__':main()
