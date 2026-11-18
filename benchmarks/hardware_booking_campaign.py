#!/usr/bin/env python3
"""Sustained native PMU comparison of frozen old/ordinary/batched Python graphs."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import resource
import shutil
import statistics
import sys
import time

HERE=Path(__file__).resolve().parent
sys.path.insert(0,os.environ.get('RDF_AGC_HARDWARE_HELPERS',str(HERE)))
from hardware_counters import ThreadHardwareCounters
from runtime_artifacts import runtime_matches,rdf_runtime_environment
from process_metrics import run_monitored
from replay_inputs import create_replay_inputs,scale_payload
from agc_compare import compare

_OUTPUT=None


def write_state(output,state):
    state['updated_unix_s']=time.time()
    temporary=output/'state.tmp'
    temporary.write_text(json.dumps(state,indent=2)+'\n');temporary.replace(output/'campaign.json')
    lines=['# Native hardware-counter comparison','',f"Status: **{state['status']}**.",
           f"CPU {state['cpu']}; {state['input_passes']} common passes; minimum {state.get('minimum_execute_seconds',300)} execute seconds/worker.",
           'Frozen weight-only integrated ML/reconstruction; no instrumentation or kernel policy changes.',
           'Raw grouped PMU counts observe the worker main thread in user space only.','',
           '| Repeat | Profile | Execute kHz | CPI | Cycles / reference cycle |',
           '|---:|---|---:|---:|---:|']
    for row in state['runs']:
        h=row['hardware']['raw_counts']
        lines.append(f"| {row['repeat']} | {row['backend']} | {row['execute_throughput_khz']:.2f} | {h['cycles']/h['instructions']:.4f} | {h['cycles']/h['reference_cycles']:.4f} |")
    if state.get('active'):lines+=['',f"Active: {state['active']}."]
    if state.get('readiness_only'):lines+=['','Readiness only; these short timings are excluded from sustained performance claims.']
    if state.get('error'):lines+=['',state['error']]
    (output/'PROGRESS.md').write_text('\n'.join(lines)+'\n')


def worker(args):
    runtime=args.runtime.resolve()
    sys.path.insert(0,str(runtime/'analysis'));sys.path.insert(0,str(runtime/'frontend'))
    modules=runtime/('python-before' if args.backend=='python-old' else 'python')
    sys.path.insert(0,str(modules))
    started=time.perf_counter()
    from rdfanalysis import Analysis,AnalysisConfig
    specification=importlib.util.spec_from_file_location('pmu_agc_analysis',runtime/'analysis/analysis.py')
    module=importlib.util.module_from_spec(specification);specification.loader.exec_module(module)
    analysis=Analysis(AnalysisConfig.from_file(args.config));_,labels=module.build(analysis)
    assert analysis.native.event_loops==0
    ready=time.perf_counter()
    with ThreadHardwareCounters() as counters:
        before=resource.getrusage(resource.RUSAGE_THREAD)
        counters.start();begin=time.perf_counter()
        analysis.run()
        end=time.perf_counter();hardware=counters.stop()
        after=resource.getrusage(resource.RUSAGE_THREAD)
    first=json.loads((runtime/'analysis/config/contract.json').read_text())['feature_names'][0]
    counts={'input':analysis.counts['input'],'selected':analysis.counts[first],
            'permutation_rows':int(analysis.sums['permutation_rows'])}
    counts.update({'selected/'+label:analysis.counts[first if label=='Nominal' else label+'/'+first] for label in labels})
    result=dict(backend=args.backend,counts=counts,histograms=analysis.histograms,
        setup_s=ready-started,execute_s=end-begin,event_loops=analysis.native.event_loops,
        hardware=hardware,execute_thread_user_s=after.ru_utime-before.ru_utime,
        execute_thread_system_s=after.ru_stime-before.ru_stime,
        binding_module=sys.modules['rdfanalyzer'].__file__,
        histogram_booking=analysis.config.options.get('agcHistogramBooking','single'))
    args.result.write_text(json.dumps(result,indent=2)+'\n')


def main():
    global _OUTPUT
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--source',type=Path);parser.add_argument('--output',type=Path)
    parser.add_argument('--cpu',type=int,default=81);parser.add_argument('--input-passes',type=int,default=11)
    parser.add_argument('--readiness',action='store_true',help='one six-file pass/profile for correctness and PMU readiness; excluded from sustained claims')
    parser.add_argument('--worker',action='store_true');parser.add_argument('--runtime',type=Path)
    parser.add_argument('--backend');parser.add_argument('--config',type=Path);parser.add_argument('--result',type=Path)
    args=parser.parse_args()
    if args.worker:worker(args);return
    if args.readiness:args.input_passes=1
    if args.source is None or args.output is None or args.input_passes<1:parser.error('source/output and positive passes required')
    source=args.source.resolve();record=json.loads((source/'results.json').read_text());runtime=source/'runtime'
    if not record.get('performance_accepted') or record.get('input_passes',1)!=1:raise ValueError('accepted one-pass calibration required')
    if record.get('systematic_mode')!='weights' or not record.get('reconstruction_histograms'):raise ValueError('weight/reconstruction calibration required')
    if not runtime_matches(runtime,record['runtime_sha256']):raise ValueError('runtime differs')
    args.output=args.output.resolve();args.output.mkdir(parents=True,exist_ok=False);_OUTPUT=args.output
    archived=args.output/'worker-driver.py';shutil.copy2(__file__,archived)
    shutil.copy2(HERE/'hardware_counters.py',args.output/'hardware_counters.py')
    physical=record['physical_input']
    def identity():return {item['url']:(Path(item['url']).stat().st_ino,Path(item['url']).stat().st_size,Path(item['url']).stat().st_mtime_ns) for item in physical['files']}
    original_identity=identity()
    replay=create_replay_inputs(physical,args.input_passes,args.output/'replay') if args.input_passes>1 else physical
    reference=record['runs'][0]
    oracle=scale_payload({**reference,'bookkeeping':reference.get('bookkeeping',{})},args.input_passes)
    minimum=0 if args.readiness else 300
    state=dict(schema='agc-hardware-booking-campaign-v1',status='running',cpu=args.cpu,
        input_passes=args.input_passes,input=replay,minimum_execute_seconds=minimum,readiness_only=args.readiness,runs=[],active=None,
        source=str(source),source_sha256=hashlib.sha256((source/'results.json').read_bytes()).hexdigest(),
        driver_sha256=hashlib.sha256(archived.read_bytes()).hexdigest(),
        counter_source_sha256=hashlib.sha256((args.output/'hardware_counters.py').read_bytes()).hexdigest(),
        scope='same frozen weighted ML/reconstruction graphs; own-thread user PMU counters; shared host; no default promotion')
    write_state(args.output,state)
    with ThreadHardwareCounters() as counters:
        counters.start();sum(i*i for i in range(10000));probe=counters.stop()
    (args.output/'counter-probe.json').write_text(json.dumps(probe,indent=2)+'\n')
    profiles=['python-old','python','python-batch']
    for repeat in range(1 if args.readiness else 3):
        for backend in profiles[repeat:]+profiles[:repeat]:
            directory=args.output/f'r{repeat}-{backend}';directory.mkdir()
            config=json.loads((source/'r0-python/analysis.json').read_text())
            config.update(files=[item['url'] for item in replay['files']],output=str(directory/'unused.root'))
            config['options'].update(metaFile=str(directory/'metadata.root'),agcHistogramBooking='batch' if backend=='python-batch' else 'single')
            config_path=directory/'analysis.json';config_path.write_text(json.dumps(config,indent=2)+'\n')
            result=directory/'result.json'
            command=['taskset','-c',str(args.cpu),sys.executable,str(archived),'--worker','--runtime',str(runtime),
                     '--backend',backend,'--config',str(config_path),'--result',str(result)]
            state['active']={'repeat':repeat,'backend':backend};write_state(args.output,state)
            environment=rdf_runtime_environment(runtime,dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',
                MKL_NUM_THREADS='1',RDF_AGC_ANALYSIS_DIR=str(runtime/'agc'),RDF_AGC_HARDWARE_HELPERS=str(runtime/'agc/benchmarks')))
            measured=run_monitored(command,directory,environment,timeout=1800,cpu_list=str(args.cpu),
                sample_interval_s=1,sample_log=True,library_directory=runtime/'lib')
            row={**json.loads(result.read_text()),**measured,'repeat':repeat,'command':command}
            expected_module=runtime/('python-before' if backend=='python-old' else 'python')
            if Path(row['binding_module']).resolve().parent!=expected_module.resolve():raise ValueError('native module differs')
            if row['histogram_booking']!=('batch' if backend=='python-batch' else 'single'):raise ValueError('histogram booking differs')
            row['comparison']=compare(oracle,row)
            row['duration_qualified']=row['execute_s']>=minimum
            row.update(execute_throughput_khz=replay['total_entries']/row['execute_s']/1000,
                       throughput_khz=replay['total_entries']/row['wall_s']/1000)
            state['runs'].append(row);write_state(args.output,state)
            if not row['comparison']['equal'] or row['event_loops']!=1 or not row['duration_qualified']:
                raise ValueError('physics, single-loop or duration gate failed')
            if row['hardware']['coverage_fraction']<.99:raise ValueError('hardware group coverage below 99%; no extrapolation')
            if not runtime_matches(runtime,record['runtime_sha256']) or identity()!=original_identity:
                raise ValueError('runtime/input identity changed')
    state.update(status='complete',active=None,performance_accepted=True)
    state['medians']={backend:{key:statistics.median(row[key] for row in state['runs'] if row['backend']==backend)
                              for key in ('execute_throughput_khz','throughput_khz','sampled_tree_peak_rss_mib')}
                      for backend in profiles}
    write_state(args.output,state)


if __name__=='__main__':
    try:main()
    except BaseException as error:
        if _OUTPUT is not None:
            path=_OUTPUT/'campaign.json'
            try:state=json.loads(path.read_text()) if path.exists() else dict(runs=[],cpu=None,input_passes=None)
            except (OSError,ValueError):state=dict(runs=[],cpu=None,input_passes=None)
            state.update(status='failed',error=repr(error))
            try:write_state(_OUTPUT,state)
            except OSError:pass
        raise
