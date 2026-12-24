#!/usr/bin/env python3
"""Matched sustained local core cache/prefetch controls using one frozen binary."""
import argparse
from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import time
from zoneinfo import ZoneInfo

from framework_compare import THREAD_ENV, host_metadata, snapshot_hashes, validate_payload, oracle_from
from parallel_compare import input_identities, save
from process_metrics import run_monitored
from worker_config import write_config
from replay_inputs import create_replay_inputs, scale_payload
from benchmark_inputs import load_inputs
from runtime_artifacts import rdf_runtime_environment

PROFILES = ('baseline', 'cache_sync', 'cache_async')


def cache_settings(profile):
    if profile not in PROFILES:
        raise ValueError('unknown cache profile')
    return {'rootInputBackend': 'root', 'treeCacheStats': '1', 'treeCacheVerbosity': '1',
            'treeCacheEnabled': str(int(profile != 'baseline')),
            'treeCacheAsyncPrefetch': str(int(profile == 'cache_async')),
            'treeCacheAsyncOpenNext': str(int(profile == 'cache_async')),
            'treeCachePrefetchNextFile': '0',
            **({'treeCacheSizeMB': '32', 'treeCacheExplicitBranches': '1'}
               if profile != 'baseline' else {})}


def validate_cache(log, aliases, profile):
    reports = re.findall(r'\[InputCache\] reading statistics [^\n]*file_index=(\d+) file=(.*?) backend=', log)
    seen = set()
    for index, name in reports:
        index = int(index)
        if index >= len(aliases) or name != aliases[index]:
            raise ValueError('file-occurrence report differs from ordered inputs')
        seen.add(index)
    if seen != set(range(len(aliases))):
        raise ValueError('missing file-occurrence reports')
    states = re.findall(r'\[InputCache\] file=(.*?) bytes=(\d+) async=([01]) legacy_async_reading=([01]) async_open_next_file=([01])', log)
    if not states:
        raise ValueError('no observed cache states')
    expected_async = int(profile == 'cache_async')
    if any(int(row[2]) != expected_async for row in states):
        raise ValueError('observed asynchronous prefetch differs from requested mode')
    if profile != 'baseline' and any(int(row[1]) != 32*1024*1024 for row in states):
        raise ValueError('observed cache size differs from requested 32 MiB')
    if 'fallback: asynchronous prefetch unavailable' in log:
        raise ValueError('requested asynchronous API unavailable')
    skips = log.count('async next-file open skipped: unsupported URL')
    if expected_async and len(aliases) > 1 and not skips:
        raise ValueError('local next-file async-open skip was not observed')
    process = re.findall(r'process_ROOT_bytes_read=(\d+) process_ROOT_read_calls=(\d+)', log)
    waits = re.findall(r'prefetch_wait_lifetime_s=([0-9.eE+-]+)', log)
    return {'reported_occurrences': len(seen), 'observed_cache_sizes': sorted({int(row[1]) for row in states}),
            'observed_async': sorted({int(row[2]) for row in states}),
            'observed_legacy_async_reading': sorted({int(row[3]) for row in states}),
            'next_file_async_open_exercised': False, 'next_file_async_open_local_skips': skips,
            'next_file_data_warmup_exercised': False,
            'scope': 'local/NFS basket prefetch; XRootD next-file opens and adaptor warmup are not exercised',
            'last_process_ROOT_bytes_read': int(process[-1][0]) if process else None,
            'last_process_ROOT_read_calls': int(process[-1][1]) if process else None,
            'max_prefetch_wait_lifetime_snapshot_s': max(map(float, waits), default=0.),
            'wait_scope': 'maximum cache-lifetime snapshot, not a sum or independent wall-time component'}


def publish(output, state):
    save(output/'results.json', state)
    lines = ['# Core cache/prefetch comparison', '',
             f"Updated {datetime.now(ZoneInfo('Europe/Zurich')).isoformat(timespec='seconds')}.", '',
             f"Status: **{state['status']}**; {len(state['runs'])}/{state['planned_workers']} workers accepted.",
             f"CPU {state['cpu']}; {state['input_passes']} passes; minimum execute {state['minimum_execute_seconds']:g} s per worker.", '',
             'One frozen compiled core binary, physics graph, counters and metadata configuration for all profiles.',
             'Sequential workers on the same CPU; the separate framework matrix may coexist on other cores.',
             'Shared caches/NFS remain uncontrolled. Local inputs exercise basket prefetch; next-file XRootD opens are skipped.', '']
    if state.get('active'):
        lines += [f"Active: repetition {state['active']['repeat']}, **{state['active']['profile']}**; started {state['active']['started']}", '']
    if state.get('failure'):
        lines += ['Failure: '+state['failure'], '']
    lines += ['| Profile | Accepted | Execute kHz median | Worker kHz median | Peak tree RSS MiB median |',
              '|---|---:|---:|---:|---:|']
    for profile in PROFILES:
        rows = [row for row in state['runs'] if row['profile'] == profile]
        if rows:
            med = lambda key: statistics.median(row[key] for row in rows)
            lines += [f"| {profile} | {len(rows)} | {med('execute_khz'):.2f} | {med('worker_khz'):.2f} | {med('sampled_tree_peak_rss_mib'):.1f} |"]
    lines += ['', 'Partial rates are provisional. Full logs, config, one-second resource samples and results live in each worker directory.', '']
    temp = output/'PROGRESS.md.tmp';temp.write_text('\n'.join(lines));temp.replace(output/'PROGRESS.md')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--reference', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--input-passes', type=int, default=40)
    parser.add_argument('--minimum-execute-seconds', type=float, default=300.)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--cpu', type=int, default=97)
    parser.add_argument('--readiness-only', action='store_true')
    args = parser.parse_args(argv)
    if not args.execute or args.cpu not in os.sched_getaffinity(0):
        parser.error('explicit --execute and an allowed CPU are required')
    if (args.input_passes < 2 or args.repeats < (1 if args.readiness_only else 3)
            or not math.isfinite(args.minimum_execute_seconds) or args.minimum_execute_seconds < (0 if args.readiness_only else 300)):
        parser.error('require replay>=2, repetitions>=3 and minimum>=300s, or explicit readiness-only')
    reference = args.reference.absolute()
    inherited = json.loads((reference/'results.json').read_text())
    if not any(row['backend'] == 'core' and row.get('comparison', {}).get('equal')
               and row.get('duration_qualified') for row in inherited['runs']):
        raise ValueError('a duration-qualified accepted core reference is required')
    if snapshot_hashes(reference/'runtime') != inherited['runtime_sha256']:
        raise ValueError('reference frozen runtime changed')
    unique = inherited['unique_input']
    before = input_identities(unique['files'])
    source_spec = json.loads(next(reference.glob('*-core-*/spec.json')).read_text())
    if before != source_spec['physical_stat_identity']:
        raise ValueError('reference physical input identity changed')
    output = args.output.absolute();output.mkdir(parents=True, exist_ok=False)
    shutil.copy2(__file__, output/'driver.py')
    runtime = output/'runtime';shutil.copytree(reference/'runtime', runtime)
    hashes = snapshot_hashes(runtime)
    if hashes != inherited['runtime_sha256']:
        raise ValueError('copied runtime identity differs')
    save(output/'reference-results.json', inherited)
    replay = create_replay_inputs(unique, args.input_passes, output/'replay-inputs')
    save(output/'inputs.json', replay)
    oracle = scale_payload(oracle_from(Path(inherited['source_reference']), unique), args.input_passes)
    save(output/'oracle.json', oracle)
    aliases = [row['url'] for row in replay['files']]
    state = {'schema': 'agc-core-io-v1', 'status': 'running', 'complete': False, 'performance_accepted': False,
             'driver_pid': os.getpid(), 'driver_start_ticks': Path('/proc/self/stat').read_text().rsplit(')',1)[1].split()[19],
             'started_unix': time.time(), 'reference': str(reference), 'runtime_sha256': hashes,
             'physical_identity': before, 'cpu': args.cpu, 'input_passes': args.input_passes,
             'minimum_execute_seconds': args.minimum_execute_seconds, 'readiness_only': args.readiness_only,
             'planned_workers': len(PROFILES)*args.repeats, 'host_start': host_metadata(args.cpu), 'runs': []}
    publish(output, state)
    physics_reference = None
    try:
        for repeat in range(args.repeats):
            order = PROFILES[repeat % len(PROFILES):]+PROFILES[:repeat % len(PROFILES)]
            for profile in order:
                if input_identities(unique['files']) != before:
                    raise ValueError('physical source changed before worker')
                directory = output/f'r{repeat}-{profile}';directory.mkdir()
                settings = {'fileList': ','.join(aliases), 'saveFile': str(directory/'unused.root'),
                            'metaFile': str(directory/'metadata.root'), 'saveTree': 'Events', 'treeList': 'Events',
                            'threads': '1', 'enableSkim': 'false', 'enableSystematics': 'false',
                            'enableCounters': 'true', 'batch': 'true', **cache_settings(profile)}
                config = directory/'analysis.yaml';write_config(settings, config)
                state['active'] = {'repeat': repeat, 'profile': profile, 'started': datetime.now(ZoneInfo('Europe/Zurich')).isoformat()}
                publish(output, state)
                env = rdf_runtime_environment(runtime, dict(os.environ, **THREAD_ENV))
                command = ['taskset','-c',str(args.cpu),str(runtime/'rdf-agc-simple'),str(config),str(directory/'result.json')]
                print('START', repeat, profile, flush=True)
                measured = run_monitored(command, directory, env, 3600., cpu_list=str(args.cpu),
                                         library_directory=runtime/'lib', sample_interval_s=1., sample_log=True)
                payload = json.loads((directory/'result.json').read_text())
                if (not validate_payload(oracle, payload)['equal'] or payload['counts'] != oracle['counts']
                        or payload.get('event_loops') != 1 or not math.isfinite(payload['execute_s'])
                        or payload['execute_s'] <= 0 or payload['execute_s'] < args.minimum_execute_seconds):
                    raise ValueError('physics, event-loop or per-worker duration gate failed')
                if physics_reference is not None and payload['histograms'] != physics_reference:
                    raise ValueError('histograms differ between profiles')
                physics_reference = payload['histograms']
                observation = validate_cache((directory/'stdout.log').read_text(), aliases, profile)
                names = json.loads((runtime/'lib/runtime-libraries.json').read_text())['required_sonames']
                if set(names)-{Path(name).name for name in measured['observed_project_libraries']}:
                    raise ValueError('frozen project libraries not observed')
                if not (directory/'metadata.root').is_file() or input_identities(unique['files']) != before:
                    raise ValueError('metadata missing or physical input changed')
                load_inputs(manifest=output/'inputs.json')
                row = {**measured, 'repeat': repeat, 'profile': profile, 'payload': payload,
                       'command': command, 'cache_observation': observation,
                       'execute_khz': replay['total_entries']/payload['execute_s']/1000.,
                       'worker_khz': replay['total_entries']/measured['wall_s']/1000.}
                state['runs'].append(row);state.pop('active');publish(output, state)
                print('PASS', repeat, profile, f"{row['execute_khz']:.2f} execute kHz", flush=True)
        if snapshot_hashes(runtime) != hashes:
            raise ValueError('frozen runtime changed')
        ratios = {}
        for numerator, denominator in (('cache_sync','baseline'),('cache_async','baseline'),('cache_async','cache_sync')):
            pairs = []
            for repeat in range(args.repeats):
                rows = {row['profile']:row for row in state['runs'] if row['repeat'] == repeat}
                pairs.append(rows[numerator]['payload']['execute_s']/rows[denominator]['payload']['execute_s'])
            ratios[numerator+'/'+denominator] = {'execute_time_ratios':pairs, 'median':statistics.median(pairs)}
        state.update(status='accepted', complete=True, performance_accepted=not args.readiness_only,
                     runtime_verified_unchanged=True, physical_input_stat_identity_unchanged=True,
                     finished_unix=time.time(), paired_ratios=ratios, host_end=host_metadata(args.cpu))
        publish(output, state)
    except BaseException as error:
        state.update(status='failed', failure=repr(error), finished_unix=time.time());publish(output,state)
        raise


if __name__ == '__main__':
    main()
