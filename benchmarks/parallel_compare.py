#!/usr/bin/env python3
"""NUMA/core-pinned sustained comparisons with one monitor process per worker.

Independent monitor processes keep RUSAGE_CHILDREN accounting separate. No
physics threads or application workers are added inside an individual analysis.
"""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time

from framework_compare import (ANALYSIS, ARRAY, BACKENDS, BRANCHES, NATIVE, REPO,
    THREAD_ENV, command_for, environment, freeze_runtime, host_metadata, native_config,
    oracle_from, preflight, runtime_metadata, schedule, snapshot_hashes, validate_payload)
from benchmark_inputs import inspect_inputs, load_inputs
from replay_inputs import create_replay_inputs, replay_coverage, scale_payload
from process_metrics import _cpu_ids, run_monitored
from agc_compare import digest


def save(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix+'.tmp')
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False)+'\n')
    temporary.replace(path)


def topology(cpus, reserved=()):
    allowed = os.sched_getaffinity(0)
    selected = set(cpus)
    if len(cpus) != len(selected) or not selected or not selected <= allowed:
        raise ValueError('unique allowed CPU IDs required')
    if selected & set(reserved):
        raise ValueError('reserved CPU cannot be assigned to a new worker')
    result = {}
    for cpu in (*cpus, *reserved):
        root = Path(f'/sys/devices/system/cpu/cpu{cpu}')
        siblings = _cpu_ids((root/'topology/thread_siblings_list').read_text().strip())
        if cpu in selected and (siblings-{cpu}) & (selected | set(reserved)):
            raise ValueError('selected workers must not share an SMT core or a reserved core')
        if cpu in selected:
            node = next(root.glob('node[0-9]*'), None)
            result[cpu] = {'cpu': cpu, 'numa_node': int(node.name[4:]) if node else None,
                           'smt_siblings': sorted(siblings-{cpu})}
    return result


def make_jobs(backends, chunksizes, repeats, cpus, directory, topo):
    jobs = []
    for index, (repeat, backend, chunk) in enumerate(schedule(backends, chunksizes, repeats)):
        # Adjacent IDs in the supplied lane list alternate NUMA nodes. Each
        # backend moves across lanes/nodes between repetitions.
        cpu = cpus[(backends.index(backend)+repeat) % len(cpus)]
        jobs.append({'index': index, 'repeat': repeat, 'backend': backend, 'chunk': chunk,
                     'cpu': cpu, 'numa_node': topo[cpu]['numa_node'], 'status': 'queued',
                     'directory': str(directory/f'{index:03d}-r{repeat}-{backend}-cpu{cpu}')})
    return jobs


def input_identities(files):
    result = {}
    for item in files:
        stat = Path(item['url']).stat()
        result[item['url']] = [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns]
    return result


def reuse_accepted(source, state, info, oracle):
    """Import validated repetitions into a fresh continuation, retaining evidence.

    Only the diagnosed PocketCoffea precision fix and this scheduler may differ.
    Native libraries, all other adapters, inputs, placement and work must match.
    PocketCoffea itself always reruns after the precision correction.
    """
    source = Path(source).absolute()
    old = json.loads((source/'results.json').read_text())
    previous = json.loads((source/'state.json').read_text())
    if previous.get('status') not in ('failed', 'accepted') or any(
            job['status'] == 'running' for job in previous['jobs']):
        raise ValueError('reuse requires a terminal source campaign with no running jobs')
    if old.get('readiness_only') or old.get('input_passes') != info['input_passes']:
        raise ValueError('reuse requires the same production-duration workload')
    if (old['unique_input']['files'] != info['unique_input']['files']
            or old['input']['total_entries'] != info['input']['total_entries']
            or old['cpus'] != info['cpus']
            or old['topology'] != json.loads(json.dumps(info['topology']))
            or old['thread_environment'] != info['thread_environment']):
        raise ValueError('reuse inputs, placement or thread budget differ')
    if snapshot_hashes(source/'runtime') != old['runtime_sha256']:
        raise ValueError('source frozen runtime changed')
    allowed = {'simple/array_analysis.py', 'benchmarks/parallel_compare.py'}
    changed = {name for name in old['runtime_sha256'].keys() | info['runtime_sha256'].keys()
               if old['runtime_sha256'].get(name) != info['runtime_sha256'].get(name)}
    if changed - allowed:
        raise ValueError('reuse runtime changed outside the precision/scheduler fix: '+str(sorted(changed-allowed)))
    if (snapshot_hashes(source/'build-bamboo') != old['compiled_bamboo_sha256']
            or old['compiled_bamboo_sha256'] != info['compiled_bamboo_sha256']):
        raise ValueError('reuse compiled Bamboo runtime differs')
    items = load_inputs(manifest=source/'inputs.json')
    old_jobs = {(job['backend'], job['repeat'], job['chunk']): job for job in previous['jobs']}
    old_rows = {(row['backend'], row['repeat'], row['requested_chunksize']): row for row in old['runs']}
    imported = []
    for job in state['jobs']:
        key = job['backend'], job['repeat'], job['chunk']
        prior = old_jobs.get(key, {})
        if job['backend'] == 'pocket' or prior.get('status') != 'accepted':
            continue
        row = old_rows[key]
        evidence = Path(prior['directory'])/'worker-result.json'
        if json.loads(evidence.read_text()) != row:
            raise ValueError('source worker evidence differs from aggregate')
        if (row['cpu'] != job['cpu'] or row['numa_node'] != job['numa_node']
                or row['execute_s'] < info['minimum_execute_seconds']
                or row['counts'] != oracle['counts'] or not validate_payload(oracle, row)['equal']):
            raise ValueError('reused worker fails placement, duration or physics checks')
        if job['backend'] in NATIVE and row.get('event_loops') != 1:
            raise ValueError('reused native worker must have one event loop')
        if job['backend'] in ARRAY:
            chunks = row['actual_chunks']
            if job['backend'] == 'columnflow-workflow':
                chunks = [chunk for chunk in chunks if chunk.get('family', '').split('.')[-1] == 'CalibrateEvents']
            replay_coverage(items, chunks)
        directory = Path(job['directory'])
        directory.mkdir()
        imported_row = dict(row, reused=True, source_campaign=str(source),
                            source_worker_sha256=digest(evidence))
        save(directory/'worker-result.json', imported_row)
        job.update(status='accepted', reused_from=str(evidence))
        info['runs'].append(imported_row)
        imported.append(job['index'])
    info['continuation'] = {'source': str(source), 'results_sha256': digest(source/'results.json'),
                            'reused_job_indices': imported, 'runtime_changes': sorted(changed),
                            'scope': 'retained prior accepted repetitions; later jobs share the same four-core protocol but run at a different time without the completed clock A/B'}
    return len(imported)


def worker(spec_path):
    spec = json.loads(Path(spec_path).read_text())
    root, runtime = Path(spec['campaign']), Path(spec['runtime'])
    job = spec['job']
    directory = Path(job['directory'])
    cpu, backend, chunk = job['cpu'], job['backend'], job['chunk']
    manifest = root/'inputs.json'
    items = load_inputs(manifest=manifest)
    if input_identities(spec['unique_input']['files']) != spec['physical_stat_identity']:
        raise RuntimeError('physical input changed before worker')
    args = argparse.Namespace(**{name: Path(value) for name, value in spec['interpreters'].items()})
    args.validated, args.input_passes = spec['input'], spec['input_passes']
    command = ['taskset', '-c', str(cpu), *command_for(backend, chunk, args, runtime,
        manifest, root/'oracle.json', directory, root/'build-bamboo')]
    measured = run_monitored(command, directory, environment(runtime, backend, directory/'work'),
        spec['timeout'], cpu_list=str(cpu), sample_interval_s=1., sample_log=True,
        library_directory=runtime/'lib' if backend in ('core', 'python', 'hybrid') else None)
    if input_identities(spec['unique_input']['files']) != spec['physical_stat_identity']:
        raise RuntimeError('physical input changed during worker')
    load_inputs(manifest=manifest)
    payload = json.loads((directory/'result.json').read_text())
    oracle = json.loads((root/'oracle.json').read_text())
    comparison = validate_payload(oracle, payload)
    if not comparison['equal'] or payload['counts'] != oracle['counts']:
        raise RuntimeError('replayed physics output mismatch: '+str(comparison))
    if backend in NATIVE and payload.get('event_loops') != 1:
        raise RuntimeError('exactly one native event loop required')
    execute = payload.get('native_execute_s', payload.get('execute_s'))
    if not isinstance(execute, (int, float)) or not math.isfinite(execute) or execute <= 0:
        raise RuntimeError('positive finite execute timing required')
    run = {**payload, **measured, 'backend': backend, 'repeat': job['repeat'],
           'requested_chunksize': chunk, 'cpu': cpu, 'numa_node': job['numa_node'],
           'parallel_campaign': True, 'input_passes': spec['input_passes'], 'command': command,
           'directory': str(directory), 'comparison': comparison, 'execute_s': execute,
           'adapter_execute_s': payload.get('execute_s'),
           'execute_timing_scope': ('native compiled Bamboo graph trigger; process setup/export excluded'
               if 'native_execute_s' in payload else payload.get('timing_scope',
               'Analyzer.run including lifecycle/metadata' if backend in ('core', 'python', 'hybrid')
               else 'native lazy graph trigger' if backend in ('bare', 'bamboo-dataframe')
               else 'real Runner or persisted workflow execute interval')),
           'throughput_khz': spec['input']['total_entries']/measured['wall_s']/1000,
           'execute_throughput_khz': spec['input']['total_entries']/execute/1000,
           'duration_qualified': execute >= spec['minimum_execute_seconds'],
           'concurrency_scope': 'four pinned physical-core lanes sharing NUMA/memory/pagecache/NFS; clock A/B may coexist on CPU97',
           'io_scope': 'persisted multistage ROOT+Parquet workflow' if backend == 'columnflow-workflow' else 'explicit ROOT-input processing'}
    if backend in ARRAY:
        chunks = payload.get('actual_chunks', [])
        if backend == 'columnflow-workflow':
            chunks = [row for row in chunks if row.get('family', '').split('.')[-1] == 'CalibrateEvents']
        run['replay_coverage'] = replay_coverage(items, chunks)
    if backend in ('core', 'python', 'hybrid'):
        names = json.loads((runtime/'lib/runtime-libraries.json').read_text())['required_sonames']
        observed = {Path(path).name for path in measured['observed_project_libraries']}
        if set(names)-observed:
            raise RuntimeError('required frozen native libraries were not observed')
    save(directory/'worker-result.json', run)
    if not run['duration_qualified']:
        raise SystemExit('worker shorter than required execution duration')


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ['_worker']:
        return worker(argv[1])
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--input-list', type=Path, required=True)
    parser.add_argument('--validation-source', type=Path, required=True)
    parser.add_argument('--cpus', type=int, nargs='+', required=True)
    parser.add_argument('--reserved-cpus', type=int, nargs='*', default=[])
    parser.add_argument('--input-passes', type=int, default=40)
    parser.add_argument('--minimum-execute-seconds', type=float, default=300)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--chunksizes', type=int, nargs='+', default=[1_000_000])
    parser.add_argument('--backends', nargs='+', choices=BACKENDS, default=list(BACKENDS))
    parser.add_argument('--bamboo-build', type=Path, help='accepted compiled Bamboo build directory')
    parser.add_argument('--python', type=Path, default=Path(sys.executable))
    parser.add_argument('--legacy-python', type=Path)
    parser.add_argument('--bamboo-python', type=Path)
    parser.add_argument('--columnflow-python', type=Path)
    parser.add_argument('--columnflow-reference', type=Path)
    parser.add_argument('--bootstrap', type=Path, help='optional Python bootstrap directory to freeze')
    parser.add_argument('--build-directory', type=Path, default=REPO/'build',
                        help='configured build containing CMakeCache.txt and native runtime libraries')
    parser.add_argument('--native-directory', type=Path)
    parser.add_argument('--python-directory', type=Path)
    parser.add_argument('--timeout', type=float, default=7200)
    parser.add_argument('--readiness-only', action='store_true', help='allow short runs and fewer repetitions; never performance acceptance')
    parser.add_argument('--reuse-accepted-from', type=Path,
        help='retain verified non-PocketCoffea repetitions from a terminal matching campaign')
    args = parser.parse_args(argv)
    args.build_directory = args.build_directory.absolute()
    if args.native_directory is None:
        args.native_directory = args.build_directory/'analyses/AGC'
    if args.python_directory is None:
        args.python_directory = args.build_directory/'python'
    if not args.execute:
        parser.error('--execute required for explicit benchmark scheduling')
    if args.repeats < (1 if args.readiness_only else 3) or args.input_passes < 2:
        parser.error('replay>=2 and three repetitions required, or explicit readiness-only')
    if not math.isfinite(args.minimum_execute_seconds) or args.minimum_execute_seconds < 0 or (not args.readiness_only and args.minimum_execute_seconds < 300):
        parser.error('performance workers require at least300s each')
    if not math.isfinite(args.timeout) or args.timeout <= args.minimum_execute_seconds:
        parser.error('watchdog must exceed minimum execution duration')
    if (not args.chunksizes or min(args.chunksizes) < 500_000
            or len(set(args.chunksizes)) != len(args.chunksizes)
            or len(set(args.backends)) != len(args.backends)):
        parser.error('unique backends and chunk requests >=500k required')
    topo = topology(args.cpus, args.reserved_cpus)
    if 'bamboo-compiled' in args.backends and (args.bamboo_build is None or not args.bamboo_build.is_dir()):
        parser.error('bamboo-compiled requires --bamboo-build with an accepted build directory')
    preflight(args)
    args.output = args.output.absolute()
    args.output.mkdir(parents=True, exist_ok=False)
    state = {'schema': 'agc-parallel-sustained-v1', 'complete': False, 'status': 'preparing',
             'driver_pid': os.getpid(), 'driver_start_ticks': Path('/proc/self/stat').read_text().rsplit(')', 1)[1].split()[19],
             'started_unix': time.time(), 'cpus': args.cpus, 'topology': topo, 'jobs': [],
             'minimum_execute_seconds': args.minimum_execute_seconds, 'input_passes': args.input_passes,
             'memory_policy': 'CPU affinity with inherited/default memory policy; no forced memory binding',
             'scope': 'parallel same-host measurements; not serial-baseline or separate-machine results'}
    save(args.output/'state.json', state)
    unique = inspect_inputs(load_inputs(manifest=args.input_list), BRANCHES)
    identities = input_identities(unique['files'])
    base_oracle = oracle_from(args.validation_source, unique)
    runtime = args.output/'runtime'
    libraries = freeze_runtime(runtime, args.native_directory, args.python_directory,
        args.columnflow_reference if any(b.startswith('columnflow') for b in args.backends) else None,
        bootstrap=args.bootstrap, build_directory=args.build_directory)
    hashes = snapshot_hashes(runtime)
    inputs = create_replay_inputs(unique, args.input_passes, args.output/'replay-inputs')
    save(args.output/'inputs.json', inputs)
    save(args.output/'oracle.json', scale_payload(base_oracle, args.input_passes))
    if 'bamboo-compiled' in args.backends:
        shutil.copytree(args.bamboo_build, args.output/'build-bamboo')
    bamboo_hashes = snapshot_hashes(args.output/'build-bamboo') if 'bamboo-compiled' in args.backends else {}
    state['jobs'] = make_jobs(args.backends, args.chunksizes, args.repeats, args.cpus, args.output, topo)
    common = {'campaign': str(args.output), 'runtime': str(runtime), 'input': inputs,
              'unique_input': unique, 'physical_stat_identity': identities,
              'input_passes': args.input_passes, 'minimum_execute_seconds': args.minimum_execute_seconds,
              'timeout': args.timeout, 'interpreters': {name: str(getattr(args, name).absolute())
                  for name in ('python', 'legacy_python', 'bamboo_python', 'columnflow_python')
                  if getattr(args, name) is not None}}
    info = {'complete': False, 'performance_accepted': False, 'readiness_only': args.readiness_only,
            'input': inputs, 'unique_input': unique, 'input_passes': args.input_passes,
            'runtime_sha256': hashes, 'dynamic_runtime': libraries, 'cpus': args.cpus,
            'compiled_bamboo_sha256': bamboo_hashes,
            'topology': topo, 'thread_environment': THREAD_ENV, 'minimum_execute_seconds': args.minimum_execute_seconds,
            'parallel_campaign': True, 'started_unix': state['started_unix'], 'runs': [],
            'host_start': {str(cpu): host_metadata(cpu) for cpu in args.cpus},
            'accounting': 'one isolated Python monitor process per job; reaped child CPU never shared across concurrent jobs',
            'placement': state['memory_policy'], 'source_reference': str(args.validation_source.absolute())}
    if args.reuse_accepted_from:
        count = reuse_accepted(args.reuse_accepted_from, state, info,
                               json.loads((args.output/'oracle.json').read_text()))
        print('REUSED', count, 'validated repetitions; remaining jobs will execute', flush=True)
    save(args.output/'results.json', info)
    state['status'] = 'running'
    save(args.output/'state.json', state)
    running = {}
    while True:
        for cpu in args.cpus:
            if cpu in running:
                continue
            job = next((row for row in state['jobs'] if row['cpu'] == cpu and row['status'] == 'queued'), None)
            if job is None:
                continue
            directory = Path(job['directory'])
            directory.mkdir()
            save(directory/'spec.json', {**common, 'job': job})
            command = [str(args.python.absolute()), '-u', str(runtime/'benchmarks/parallel_compare.py'),
                       '_worker', str(directory/'spec.json')]
            log = (directory/'launcher.log').open('x')
            process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
            job.update(status='running', child_pid=process.pid, started_unix=time.time(), command=command)
            running[cpu] = (job, process, log)
            save(args.output/'state.json', state)
            print('START', job['index'], job['backend'], 'repeat', job['repeat'], 'cpu', cpu, flush=True)
        failure = False
        for cpu, (job, process, log) in list(running.items()):
            code = process.poll()
            if code is None:
                continue
            log.close()
            job.update(returncode=code, finished_unix=time.time())
            path = Path(job['directory'])/'worker-result.json'
            if code or not path.is_file():
                job.update(status='failed', error='worker exit or missing result: '+str(code))
                state['failure'] = 'One worker failed; queued jobs will not start. Already running jobs may finish.'
                failure = True
            else:
                run = json.loads(path.read_text())
                job['status'] = 'accepted'
                info['runs'].append(run)
                print('PASS', job['index'], job['backend'], 'cpu', cpu,
                      round(run['throughput_khz'], 2), 'kHz', flush=True)
                save(args.output/'results.json', info)
            del running[cpu]
            save(args.output/'state.json', state)
        if failure or state.get('failure'):
            # Let already-started owned workers finish; never silently discard
            # them or start fresh work after a failed gate.
            state['status'] = 'failed'
            save(args.output/'state.json', state)
            if not running:
                raise SystemExit(1)
        if not running and all(job['status'] == 'accepted' for job in state['jobs']):
            break
        if state.get('failure'):
            # Mark queued work blocked so the next scheduling iteration cannot
            # accidentally launch it while active workers drain.
            for job in state['jobs']:
                if job['status'] == 'queued':
                    job['status'] = 'blocked'
        time.sleep(1)
    if snapshot_hashes(runtime) != hashes or input_identities(unique['files']) != identities:
        raise RuntimeError('frozen runtime or physical input changed')
    if bamboo_hashes and snapshot_hashes(args.output/'build-bamboo') != bamboo_hashes:
        raise RuntimeError('frozen compiled Bamboo build changed')
    load_inputs(manifest=args.output/'inputs.json')
    info['medians'] = {}
    for backend in args.backends:
        for chunk in (args.chunksizes if backend in ARRAY else (None,)):
            rows = [row for row in info['runs'] if row['backend'] == backend and row['requested_chunksize'] == chunk]
            if len(rows) != args.repeats:
                raise RuntimeError('missing measured repetitions')
            label = backend+(f'/c{chunk}' if chunk else '')
            info['medians'][label] = {key: statistics.median(row[key] for row in rows) for key in
                ('throughput_khz', 'execute_throughput_khz', 'wall_s', 'aggregate_cpu_s', 'sampled_tree_peak_rss_mib')}
    info.update(complete=True, performance_accepted=not args.readiness_only,
                duration_qualified=all(row['duration_qualified'] for row in info['runs']),
                runtime_verified_unchanged=True, physical_input_stat_identity_unchanged=True,
                finished_unix=time.time())
    save(args.output/'results.json', info)
    state.update(complete=True, status='accepted', finished_unix=time.time())
    save(args.output/'state.json', state)


if __name__ == '__main__':
    try:
        main()
    except BaseException as error:
        # Preserve a terminal diagnostic if preparation/final validation fails
        # before the normal job-draining error path can publish it.
        if '_worker' not in sys.argv and '--output' in sys.argv:
            path = Path(sys.argv[sys.argv.index('--output')+1])/'state.json'
            if path.is_file():
                state = json.loads(path.read_text())
                if not state.get('complete'):
                    state.update(status='failed', failure=repr(error), finished_unix=time.time())
                    save(path, state)
        raise
