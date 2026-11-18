#!/usr/bin/env python3
"""Finite read-only PMU reporting; no launches, signals or default changes."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import time

from runtime_artifacts import runtime_matches
from watch_authoring_reports import paired_times


def metrics(row):
    hardware=row['hardware'];counts=hardware['raw_counts'];events=row['counts']['input']
    if hardware['coverage_fraction']<.99 or any(counts[name]<=0 for name in ('cycles','instructions','reference_cycles','branches')):
        raise ValueError('insufficient grouped PMU coverage/counts')
    if row['execute_thread_user_s']<=0:raise ValueError('invalid user CPU time')
    return dict(execute_khz=row['execute_throughput_khz'],worker_khz=row['throughput_khz'],
        instructions_per_input=counts['instructions']/events,cycles_per_input=counts['cycles']/events,
        cpi=counts['cycles']/counts['instructions'],cycles_per_reference_cycle=counts['cycles']/counts['reference_cycles'],
        cycles_per_accounted_user_ns=counts['cycles']/row['execute_thread_user_s']/1e9,
        user_cpu_fraction=row['execute_thread_user_s']/row['execute_s'],
        system_cpu_fraction=row['execute_thread_system_s']/row['execute_s'],
        branch_miss_fraction=counts['branch_misses']/counts['branches'],cache_misses_per_input=counts['cache_misses']/events,
        coverage_fraction=hardware['coverage_fraction'])


def report(root):
    root=Path(root);path=root/'campaign.json';state=json.loads(path.read_text())
    if state.get('status')!='complete' or not state.get('performance_accepted') or state.get('readiness_only'):
        raise ValueError('completed sustained campaign required; readiness is excluded')
    if state.get('minimum_execute_seconds',0)<300 or len(state['runs'])!=9:raise ValueError('missing sustained duration/repetition contract')
    source=Path(state['source'])/'results.json'
    if hashlib.sha256(source.read_bytes()).hexdigest()!=state['source_sha256']:raise ValueError('calibration source changed')
    original=json.loads(source.read_text())
    if not runtime_matches(source.parent/'runtime',original['runtime_sha256']):raise ValueError('frozen runtime changed')
    for name,key in [('worker-driver.py','driver_sha256'),('hardware_counters.py','counter_source_sha256')]:
        if hashlib.sha256((root/name).read_bytes()).hexdigest()!=state[key]:raise ValueError('counter driver changed')
    derived=[]
    for row in state['runs']:
        if not row['comparison']['equal'] or row['event_loops']!=1 or row['execute_s']<300 or row['counts']['input']!=state['input']['total_entries']:
            raise ValueError('physics, loop, duration or denominator gate failed')
        derived.append(dict(backend=row['backend'],repeat=row['repeat'],**metrics(row)))
    names=('python-old','python','python-batch')
    medians={}
    for name in names:
        rows=[row for row in derived if row['backend']==name]
        if len(rows)!=3 or {row['repeat'] for row in rows}!={0,1,2}:raise ValueError('missing/duplicate repetitions')
        medians[name]={key:statistics.median(row[key] for row in rows) for key in rows[0] if key not in ('backend','repeat')}
    pairs=[paired_times(state['runs'],base,candidate) for base,candidate in
           [('python-old','python'),('python-old','python-batch'),('python','python-batch')]]
    result=dict(schema='agc-hardware-booking-report-v1',accepted=True,medians=medians,runs=derived,paired_times=pairs,
        source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        reporter_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        scope='calling thread in user space; raw grouped counts; shared host; no kernel policy changes, extrapolation or automatic promotion')
    lines=['# Accepted sustained native hardware-counter comparison','',
        'Nine workers pass physics/loop/duration/source gates; each executes >=300 s.',
        f"Each processes {state['input']['total_entries']:,} logical input events.",
        'Counters observe only the main worker thread in user space, outside setup.','',
        '| Profile | Execute kHz | Instructions/input | CPI | Cycles/reference cycle | Group coverage |',
        '|---|---:|---:|---:|---:|---:|']
    for name,m in medians.items():lines.append(f"| {name} | {m['execute_khz']:.2f} | {m['instructions_per_input']:.2f} | {m['cpi']:.4f} | {m['cycles_per_reference_cycle']:.4f} | {m['coverage_fraction']:.6f} |")
    lines+=['','Paired execute-time ratios (candidate/baseline):','']
    for pair in pairs:lines.append(f"- {pair['candidate']} / {pair['baseline']}: {pair['execute_time_ratios']}; median {pair['median_time_ratio']:.6f}; {pair['observation']}.")
    lines+=['','Use instructions/input, CPI and cycles/reference together to separate work,',
        'execution efficiency and clock-related effects. Reference-cycle ratios alone',
        'do not certify a governor setting or a cause of another campaign. Counters',
        'exclude kernel/hypervisor and other threads; worker time includes them.',
        'Small raw-count differences can include group scheduling coverage. No',
        'universal speedup, significance claim or automatic default change follows.']
    (root/'accepted-hardware-summary.json').write_text(json.dumps(result,indent=2)+'\n')
    (root/'SUMMARY.md').write_text('\n'.join(lines)+'\n')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('campaign',type=Path);parser.add_argument('--wait',action='store_true')
    args=parser.parse_args();deadline=time.monotonic()+43200
    def status(value,error=None):
        if args.campaign.is_dir():(args.campaign/'REPORT_STATUS.json').write_text(json.dumps(
            dict(status=value,error=error,updated_unix_s=time.time(),scope='reporting only; no worker control'),indent=2)+'\n')
    if args.campaign.is_dir() and not (args.campaign/'SUMMARY.md').exists():
        (args.campaign/'SUMMARY.md').write_text('# Hardware comparison pending\n\nAwaiting all nine sustained workers and acceptance gates.\n')
    try:
        while True:
            status('waiting')
            try:state=json.loads((args.campaign/'campaign.json').read_text())
            except (OSError,ValueError):state={}
            if state.get('status')=='complete':report(args.campaign);status('reported');return
            if state.get('status')=='failed':raise RuntimeError('hardware campaign failed: '+state.get('error','inspect logs'))
            if not args.wait:raise ValueError('hardware campaign is incomplete')
            if time.monotonic()>deadline:raise TimeoutError('hardware reporting wait exceeded twelve hours')
            time.sleep(30)
    except BaseException as error:
        status('failed',repr(error));raise


if __name__=='__main__':main()
