#!/usr/bin/env python3
"""HT10 sustained campaign plan/calibration adapter; execution intentionally absent.

Default operation reads JSON/source metadata only. It never opens event files,
creates aliases/work directories, samples the host, imports ROOT/array packages,
or starts a child. --run fails closed until a separate owned executor exists.
"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import sys

import local_correctness as finite
from coffea_coverage import exact_coverage

HERE = Path(__file__).resolve().parent
ARRAY_CHUNKS = (500000, 1000000, 2000000)
PRINCIPAL = ('bare', 'core', 'numba', 'bamboo', 'bamboo-compiled', 'coffea-1000000', 'columnflow-1000000')
CHUNK_STUDY = ('coffea-500000', 'columnflow-500000', 'coffea-1000000', 'columnflow-1000000', 'coffea-2000000', 'columnflow-2000000')
MIN_SECONDS = 300
MAX_OCCURRENCES = 100000

# Existing frozen clocks are intervals around backend processing entry points.
# They are not all isolated ROOT event-loop clocks.
EXECUTE_SCOPES = {
    "bare": "native RDF processing/action interval; deferred ROOT JIT/finalization may be included",
    "core": "Analyzer processing/action interval; deferred ROOT JIT/finalization may be included",
    "python-numba": "Analysis.run interval; deferred ROOT JIT and save/finalization may be included",
    "bamboo-dataframe": "Bamboo RDF action interval; deferred ROOT JIT/finalization may be included",
    "bamboo-compiled": "generated native execution interval; requires independent ROOT phase clock for loop-duration qualification",
    "coffea": "whole Runner processing interval, including opening/schema/chunk work/reduction",
    "columnflow": "ChunkedIO open/read/close plus TAF selection/features/histograms/coverage processing interval",
}
NATIVE = {"bare", "core", "python-numba", "bamboo-dataframe", "bamboo-compiled"}


def json_text(value):
    return json.dumps(value, indent=2, allow_nan=False) + '\n'


def digest(path):
    return finite.digest(path)


def read(path):
    return finite.read_json(path)


def number(value, name, minimum=0, strict=False):
    if type(value) not in (int, float) or not math.isfinite(value) or (value <= minimum if strict else value < minimum):
        raise ValueError('invalid ' + name)
    return value


def target_seconds(value):
    return number(value, 'minimum processing duration', MIN_SECONDS)


def scaled_oracle(reference, passes, identity):
    if type(passes) is not int or passes < 1:
        raise ValueError('positive integral occurrence factor required')
    result = copy.deepcopy(reference)
    result['counts'] = {key: value * passes for key, value in result['counts'].items()}
    for hist in result['histograms'].values():
        for field in ('sumw', 'sumw2'):
            hist[field] = [value * passes for value in hist[field]]
    result['bookkeeping'] = {key: value * passes for key, value in result['bookkeeping'].items()}
    result.update(input_manifest_sha256=identity['sha256'], input_urls=identity['urls'])
    return result


def validate_coverage(result, row, items):
    if result.get('backend') != finite.BACKENDS[row['backend']]:
        raise ValueError('actual implementation identity differs')
    if row['chunksize'] is None:
        if type(result.get('event_loops')) is not int or result['event_loops'] != 1:
            raise ValueError('one ROOT loop required for the whole replay')
        return dict(scope='observed input count, ordered manifest, one ROOT loop')
    if result.get('requested_chunksize') != row['chunksize']:
        raise ValueError('requested chunk point differs')
    chunks = result.get('actual_chunks', [])
    if row['backend'] == 'columnflow':
        if result.get('complete') is not True or result.get('input_passes') != 1:
            raise ValueError('one complete ChunkedIO manifest pass required')
        chunks = [dict(filename=c['file'], start=c['start'], stop=c['stop'], entries=c['entries']) for c in chunks]
    return exact_coverage(items, chunks)


def timing(result):
    elapsed = number(result.get('execute_s'), 'event execution seconds', 0, strict=True)
    setup = number(result.get('setup_s'), 'setup seconds')
    native_setup = result.get('native_setup_s')
    if native_setup is not None:
        number(native_setup, 'separate compiled native setup seconds')
    backend = result.get('backend')
    if backend not in EXECUTE_SCOPES:
        raise ValueError('unknown processing-window clock scope')
    return dict(execute_s=elapsed, setup_s=setup, native_setup_s=native_setup,
                execute_scope=EXECUTE_SCOPES[backend], clock_qualification='existing backend processing window; pure ROOT-loop duration not implied')


def owned_step(path):
    state = read(path)
    if (state.get('accepted') is not True or state.get('phase') != 'complete' or state.get('returncode') != 0
            or state.get('host_gate', {}).get('ready') is not True
            or state.get('host_gate', {}).get('host', {}).get('accepted') is not True
            or state.get('cleanup', {}).get('scope') != 'owned session only'):
        raise ValueError('accepted gated/owned/reaped worker step required')
    return state


def calibration_record(path, input_list):
    """Adapt an accepted finite11point campaign, using actual execution clocks."""
    path = Path(path).absolute()
    state = read(path)
    plan = state.get('plan', {})
    source_manifest = Path(input_list).absolute()
    files = finite.manifest_metadata(source_manifest)
    identity = dict(sha256=digest(source_manifest), urls=[item['url'] for item in files], entries=sum(item['entries'] for item in files))
    if identity['entries'] < 500000:
        raise ValueError('production calibration requires at least500k declared/observed events; tiny fixture clocks are not calibration')
    if (state.get('accepted') is not True or state.get('phase') != 'complete'
            or plan.get('schema') != 'agc-ht10-local-correctness-plan-v1'
            or plan.get('input_manifest_sha256') != identity['sha256']
            or plan.get('files') != files or plan.get('expected_entries') != identity['entries']
            or plan.get('blockers') or plan.get('chunk_points') != list(ARRAY_CHUNKS)
            or plan.get('optional_bamboo_compiled', {}).get('included') is not True):
        raise ValueError('accepted same-input full11point finite calibration required')
    if finite.canonical_hash({k: v for k, v in plan.items() if k != 'plan_sha256'}) != plan.get('plan_sha256'):
        raise ValueError('calibration plan canonical hash differs')
    expected = set(PRINCIPAL) | set(CHUNK_STUDY)
    rows = plan.get('rows', [])
    if len(rows) != 11 or {row['name'] for row in rows} != expected or len(state.get('rows', [])) != 11:
        raise ValueError('all7implementations/3arraypoints must be calibrated exactly once')
    accepted = {row['name']: row for row in state['rows']}
    if len(accepted) != 11:
        raise ValueError('duplicate calibration acceptance rows')
    bare = next(row for row in rows if row['name'] == 'bare')
    oracle = read(bare['result'])
    measurements = {}
    artifacts = {str(path): digest(path), str(source_manifest): identity['sha256']}
    for row in rows:
        result_path = Path(row['result'])
        result = read(result_path)
        comparison = finite.compare_complete(result, oracle, identity)
        saved = accepted[row['name']]
        if not comparison['equal'] or saved.get('comparison', {}).get('equal') is not True or saved.get('result_sha256') != digest(result_path):
            raise ValueError('full-output immutable calibration differs: ' + row['name'])
        validate_coverage(result, row, files)
        step_path = Path(plan['output']) / 'steps' / row['name'] / 'state.json'
        owned_step(step_path)
        clocks = timing(result)
        measurements[row['name']] = dict(**clocks, events=identity['entries'], events_per_s=identity['entries'] / clocks['execute_s'],
            denominator_scope='one complete physical six-file pass', result=str(result_path), result_sha256=digest(result_path))
        artifacts[str(result_path)] = digest(result_path)
        artifacts[str(step_path)] = digest(step_path)
    for phase in ('preflight', 'postflight'):
        report_path = Path(plan['output']) / ('input-' + phase + '.json')
        report = read(report_path)
        if report.get('accepted') is not True or len(report.get('files', [])) != 6:
            raise ValueError('calibration actual input byte proof missing')
        for checked, source in zip(report['files'], files):
            if any(checked.get(key) != source[key] for key in ('url', 'bytes', 'sha256')):
                raise ValueError('calibration input byte identities differ')
        step_path = Path(plan['output']) / 'steps' / ('hash-' + phase) / 'state.json'
        owned_step(step_path)
        artifacts[str(report_path)] = digest(report_path)
        artifacts[str(step_path)] = digest(step_path)
    if not state.get('runtime_inventory'):
        raise ValueError('calibration selected runtime inventory missing')
    return dict(plan=plan, identity=identity, files=files, oracle=oracle, measurements=measurements,
                metadata_sha256=artifacts, runtime_inventory=state['runtime_inventory'])


def planned_replay(files, passes, directory):
    """Deterministic manifest declaration only; creates no alias and stats no data."""
    if type(passes) is not int or passes < 2 or len(files) * passes > MAX_OCCURRENCES:
        raise ValueError('common replay factor outside bounded occurrence inventory')
    directory = Path(directory).absolute()
    if any(c in str(directory) for c in ',\n\r\0'):
        raise ValueError('unrepresentable replay directory')
    items = []
    for repetition in range(passes):
        for index, source in enumerate(files):
            items.append(dict(source, url=str(directory / f'pass-{repetition:06d}' / f'input-{index:04d}.root'),
                              replay_source=source['url'], replay_pass=repetition, replay_file_index=index))
    return dict(files=items, total_entries=sum(item['entries'] for item in files) * passes,
        total_bytes=sum(item['bytes'] for item in files) * passes, validation_outside_timing=True,
        replay=dict(schema='agc-file-replay-v1', passes=passes, source_files=copy.deepcopy(files), alias_directory=str(directory),
            physical_files=len(files), physical_bytes=sum(item['bytes'] for item in files),
            cache_scope='same physical files revisited; page/server caches uncontrolled; not unique-data ingestion'))


def pilot_record(path, calibration):
    """Warm multipass input has a logical-event denominator, never single-pass."""
    path = Path(path).absolute()
    record = read(path)
    if (record.get('schema') != 'agc-ht10-warm-pilot-v1' or record.get('accepted') is not True
            or record.get('runtime_verified_unchanged') is not True
            or record.get('source_input_manifest_sha256') != calibration['identity']['sha256']):
        raise ValueError('accepted same-source warm logical-event pilot required')
    manifest_path = Path(record['input_manifest'])
    document = read(manifest_path)
    passes = document.get('replay', {}).get('passes')
    if type(passes) is not int or passes < 2:
        raise ValueError('warm pilot must declare actual multiple passes')
    expected = planned_replay(calibration['files'], passes, document['replay']['alias_directory'])
    if document != expected or digest(manifest_path) != record.get('input_manifest_sha256'):
        raise ValueError('warm replay declaration/order/raw identity differs')
    identity = dict(sha256=digest(manifest_path), urls=[item['url'] for item in document['files']], entries=document['total_entries'])
    if record.get('logical_events') != identity['entries'] or record.get('actual_alias_identities_verified') is not True:
        raise ValueError('pilot logical-event/alias proof differs')
    if record.get('runtime_inventory') != calibration['runtime_inventory']:
        raise ValueError('warm pilot selected runtime inventory differs from calibration')
    expected_artifacts = calibration_artifacts(calibration['plan'])
    if any(record.get('artifact_sha256', {}).get(path) != sha for path, sha in expected_artifacts.items()):
        raise ValueError('warm pilot selected source/binary artifact inventory differs')
    rows = calibration['plan']['rows']
    runs = record.get('runs', [])
    if len(runs) != 11 or {run['name'] for run in runs} != {row['name'] for row in rows}:
        raise ValueError('warm pilot requires the same11calibration points')
    runs = {run['name']: run for run in runs}
    oracle = scaled_oracle(calibration['oracle'], passes, identity)
    measured = {}
    artifacts = {str(path): digest(path), str(manifest_path): digest(manifest_path)}
    for row in rows:
        saved = runs[row['name']]
        result_path = Path(saved['result'])
        result = read(result_path)
        if saved.get('accepted') is not True or saved.get('result_sha256') != digest(result_path):
            raise ValueError('immutable warm result guard differs')
        if not finite.compare_complete(result, oracle, identity)['equal']:
            raise ValueError('warm full scaled output differs')
        validate_coverage(result, row, document['files'])
        step_path = Path(saved['owned_step'])
        owned_step(step_path)
        clocks = timing(result)
        clock_s = clocks['execute_s']
        clock_scope = clocks['execute_scope']
        phase = None
        if result['backend'] in NATIVE:
            phase = qualified_root_clock(saved.get('phase_clock'), identity, clock_s, 5.)
            clock_s = phase['lower_bound_s']
            clock_scope = 'conservative verified ROOT event-loop lower bound, explicitly logical-event warm replay'
        elif clock_s < 5.:
            raise ValueError('warm processing-window pilot must reach5seconds for a stable rate')
        measured[row['name']] = dict(**clocks, events=identity['entries'], events_per_s=identity['entries'] / clock_s,
            passes=passes, denominator_scope='logical events across explicitly tagged warm multipass replay',
            calibration_clock_scope=clock_scope, phase_clock=phase)
        artifacts[str(result_path)] = digest(result_path)
        artifacts[str(step_path)] = digest(step_path)
    return dict(measurements=measured, metadata_sha256=artifacts, passes=passes, logical_events=identity['entries'])


def calibration_artifacts(plan):
    result = dict(plan['native_binary_sha256'])
    result.update({item['path']: item['sha256'] for item in plan['source_manifests']})
    result.update(plan['controller_dependency_sha256'])
    result[plan['coverage_worker']['path']] = plan['coverage_worker']['sha256']
    return result


def common_factor(measurements, entries, minimum_s=MIN_SECONDS, headroom=1.15):
    target_seconds(minimum_s)
    number(headroom, 'calibration headroom', 1)
    if type(entries) is not int or entries < 1 or not measurements:
        raise ValueError('nonempty calibrated physical denominator required')
    fastest = max(number(row['events_per_s'], 'measured event rate', 0, strict=True) for row in measurements)
    factor = max(2, math.ceil(minimum_s * fastest * headroom / entries))
    if factor * 6 > MAX_OCCURRENCES:
        raise ValueError('calibrated common workload exceeds bounded alias inventory')
    return factor


def duration_projection(measurements, logical_events):
    rates = [number(row['events_per_s'], 'measured rate', 0, strict=True) for row in measurements]
    known_setup = max(number(row['setup_s'], 'known setup') + number(row.get('native_setup_s') or 0, 'known native setup')
                      for row in measurements)
    return dict(fast_processing_s=logical_events / max(rates), slow_processing_s=logical_events / min(rates),
                known_setup_s=known_setup, known_timeout_projection_s=logical_events / min(rates) + known_setup)


def paired_orders(names):
    """Three rotations, each with its immediate reverse companion."""
    names = tuple(names)
    if not names or len(names) != len(set(names)):
        raise ValueError('unique comparison variants required')
    result = []
    for pair in range(3):
        offset = (pair * max(1, len(names) // 3)) % len(names)
        forward = names[offset:] + names[:offset]
        result.extend((dict(pair=pair, direction='forward', names=list(forward)),
                       dict(pair=pair, direction='reverse', names=list(reversed(forward)))))
    return result


def worker_command(row, output, manifest, manifest_sha):
    output = Path(output)
    result = str(output / 'result.json')
    command = list(row['command'])
    if row['backend'] in ('bare', 'core'):
        if command[-2] != row['result']:
            raise ValueError('native accepted argv envelope differs')
        command[-3] = '@' + str(output / 'inputs.txt') if row['backend'] == 'bare' else str(output / 'analysis.yaml')
        command[-2], command[-1] = result, manifest_sha
    else:
        command = finite.replace_option(command, '--input-list', manifest)
        command = finite.replace_option(command, '--output', result)
        if row['backend'] == 'columnflow':
            command = finite.replace_option(command, '--work', output / 'reader')
        if row['backend'] == 'bamboo-compiled':
            command = finite.replace_option(command, '--record', output / 'source-guard.json')
    return command


def qualified_root_clock(phase_clock, identity, processing_s, minimum_s):
    """Validate a parser-produced native clock for pilot or reported duration."""
    number(minimum_s, 'qualified minimum loop duration')
    if (not isinstance(phase_clock, dict) or phase_clock.get('accepted') is not True
            or phase_clock.get('schema') != 'agc-ht10-root-loop-clock-v1'
            or phase_clock.get('input_manifest_sha256') != identity['sha256']
            or type(phase_clock.get('processed_entries')) is not int or phase_clock['processed_entries'] != identity['entries']
            or type(phase_clock.get('loop_count')) is not int or phase_clock['loop_count'] != 1
            or phase_clock.get('clock_source') not in ('public-root-info-log', 'validated-root-phase-hook', 'public-root-rlogentry-benchmark-handler')
            or not phase_clock.get('log_sha256')):
        raise ValueError('verified independent ROOT event-loop clock required; processing window alone is insufficient')
    logs = phase_clock['log_sha256']
    if not isinstance(logs, dict) or any(type(path) is not str or type(sha) is not str or len(sha) != 64
            or digest(path) != sha for path, sha in logs.items()):
        raise ValueError('independent ROOT phase log bytes differ')
    loop_seconds = number(phase_clock.get('event_loop_s'), 'verified ROOT event-loop seconds', 0, strict=True)
    lower = number(phase_clock.get('duration_guard_lower_bound_s'), 'conservative ROOT duration lower bound')
    if (phase_clock.get('duration_guard_margin_s') != .01
            or not math.isclose(lower, max(0., loop_seconds - .01), rel_tol=0, abs_tol=1e-12)):
        raise ValueError('validated ROOT clock rendering margin required')
    if lower < minimum_s or loop_seconds > processing_s + .01:
        raise ValueError('verified ROOT loop duration below minimum or inconsistent with enclosing window')
    return dict(event_loop_s=loop_seconds, lower_bound_s=lower)


def verify_sustained_result(result, row, oracle, identity, items, minimum_s, process_wall_s, phase_clock=None):
    """Pure full-output/duration/rate gate for a future owned executor."""
    target_seconds(minimum_s)
    comparison = finite.compare_complete(result, oracle, identity)
    if not comparison['equal']:
        raise ValueError('full matched replay result differs')
    coverage = validate_coverage(result, row, items)
    clocks = timing(result)
    if clocks['execute_s'] < minimum_s:
        raise ValueError('processing duration below minimum; increase common factor and rerun a fresh matched block')
    loop_seconds = None
    if result['backend'] in NATIVE:
        loop_seconds = qualified_root_clock(phase_clock, identity, clocks['execute_s'], minimum_s)['event_loop_s']
    wall = number(process_wall_s, 'externally measured process wall seconds', 0, strict=True)
    if wall < clocks['execute_s']:
        raise ValueError('whole-process clock cannot be smaller than event processing')
    return dict(comparison=comparison, coverage=coverage, **clocks, process_wall_s=wall,
                execute_khz=identity['entries'] / clocks['execute_s'] / 1000,
                process_khz=identity['entries'] / wall / 1000,
                verified_root_loop_s=loop_seconds,
                verified_root_loop_khz=identity['entries'] / loop_seconds / 1000 if loop_seconds else None,
                duration_qualification='verified ROOT event-loop interval' if loop_seconds else 'backend whole processing window; no isolated kernel clock')


def build_plan(input_list, output, calibration=None, warm_pilot=None, minimum_s=MIN_SECONDS, headroom=1.15, timeout=7200):
    target_seconds(minimum_s)
    number(headroom, 'calibration headroom', 1)
    if type(timeout) is not int or not 360 <= timeout <= 7200:
        raise ValueError('future owned worker timeout must be360..7200seconds')
    output = Path(output).absolute()
    finite_plan = finite.metadata_plan(input_list, output / 'calibration', chunksizes=ARRAY_CHUNKS, include_bamboo_compiled=True)
    lower = dict(principal_workers=42, chunk_study_workers=36, total_workers=78,
                 principal_h=42 * minimum_s / 3600, chunk_study_h=36 * minimum_s / 3600,
                 total_h=78 * minimum_s / 3600, excludes='calibration,warm pilot,setup,export,host gates,input verification,slower variants,optional controls')
    plan = dict(schema='agc-ht10-sustained-source-plan-v1', launch_supported=False,
        scope='source-only executable plan/calibration adapter; no sustained executor, data/alias creation or worker launch',
        minimum_execute_s=minimum_s, headroom=headroom, worker_timeout_s=timeout, cpu=82, sibling_cpu=26,
        host_policy='fresh CPU82/26 and physical NIC gates before every owned sequential child; no concurrent builds/hash/data workers',
        source_input_manifest=str(Path(input_list).absolute()), source_input_manifest_sha256=digest(input_list),
        physical_files=finite_plan['files'], physical_events=finite_plan['expected_entries'],
        principal_chunksize=1000000, chunk_points=list(ARRAY_CHUNKS), lower_bound_cost=lower,
        execute_scope_by_backend=EXECUTE_SCOPES,
        duration_gate_scope='native variants need independently verified ROOT loop>=target; array variants use labelled whole processing windows',
        order_policy='3rotated forward/reverse companion pairs in each separate study; balanced average positions/pair order, not full carryover balance',
        calibration_plan=finite_plan, phase='calibration-required', common_passes=None,
        source_sha256={str(path): digest(path) for path in (Path(__file__), HERE / 'local_correctness.py', HERE / 'coffea_coverage.py', HERE / 'contract.json', HERE / 'input_hash_worker.py')},
        selected_runtime_closure=finite_plan['runtime_closure'],
        blockers=[*finite_plan['blockers'], 'separate HT10 owned sustained executor/whole-process clock/RSS/resume implementation is intentionally absent',
                  'native independently verified ROOT loop phase clocks are required; existing calibration windows are provisional'],
        jobs=[], replay_manifest=None,
        executor_requirements=['review canonical plan drift hash before any effects', 'stage/check physical bytes separately, not concurrent with timing',
            'create and byte/target-validate campaign-owned tagged replay aliases once; preserve ordered identities',
            'capture/check selected frozen sources,binaries,compiled build/runtime and actual loaded paths before/after each child; no rebuild',
            'owned bounded process groups/logs/timeout/reaping; wall Popen-to-reaped excludes prelaunch host/source checks',
            'retain actual peak process-tree RSS and host/resource observations',
            'full scaled oracle/coverage and>=300execute seconds for every worker; no duration waiver',
            'stop and retain failure/defer at host boundary; resume only accepted immutable contiguous job prefix',
            'under-duration needs larger common factor and fresh matched block for all variants; do not pool incompatible workloads'],
        accepted_for_timing=False)
    if calibration is None:
        plan['blockers'].append('accepted same-input11point production calibration is required')
    else:
        calibrated = calibration_record(calibration, input_list)
        for key in ('native_binary_sha256', 'source_manifests', 'coverage_worker', 'contract_sha256'):
            if finite_plan[key] != calibrated['plan'][key]:
                raise ValueError('selected source/binary envelope differs from accepted calibration: ' + key)
        plan['calibration_runtime_inventory'] = calibrated['runtime_inventory']
        plan['calibration_artifact_sha256'] = calibration_artifacts(calibrated['plan'])
        plan['calibration_metadata_sha256'] = calibrated['metadata_sha256']
        plan['calibration_measurements'] = calibrated['measurements']
        observations = list(calibrated['measurements'].values())
        pilot = None
        if warm_pilot is not None:
            pilot = pilot_record(warm_pilot, calibrated)
            plan['warm_pilot_metadata_sha256'] = pilot['metadata_sha256']
            plan['warm_pilot_measurements'] = pilot['measurements']
            observations.extend(pilot['measurements'].values())
            plan['native_loop_calibration_qualified'] = True
            plan['blockers'].remove('native independently verified ROOT loop phase clocks are required; existing calibration windows are provisional')
        else:
            plan['blockers'].append('accepted11point explicitly multipass warm pilot is required; cold extrapolation remains provisional')
        factor = common_factor(observations, calibrated['identity']['entries'], minimum_s, headroom)
        replay = planned_replay(calibrated['files'], factor, output / 'replay-aliases')
        replay_sha = hashlib.sha256(json_text(replay).encode()).hexdigest()
        replay_path = output / 'replay-inputs.json'
        identity = dict(sha256=replay_sha, urls=[item['url'] for item in replay['files']], entries=replay['total_entries'])
        plan.update(phase='source-plan-ready' if pilot else 'warm-pilot-required', common_passes=factor,
            replay_manifest=replay, replay_manifest_path=str(replay_path), replay_manifest_sha256=replay_sha,
            replay_serialization='UTF8,json.dumps(indent=2,allow_nan=False)+newline; no sorted keys',
            logical_events=replay['total_entries'], physical_normalization='all histograms and generator bookkeeping scale by common occurrence count; no luminosity/genweight histogram normalization',
            oracle=scaled_oracle(calibrated['oracle'], factor, identity))
        templates = {row['name']: row for row in calibrated['plan']['rows']}
        estimated = 0.
        estimated_slow = 0.
        for study, names in (('principal', PRINCIPAL), ('chunks', CHUNK_STUDY)):
            for order in paired_orders(names):
                for position, name in enumerate(order['names']):
                    label = f"{study}-pair{order['pair']}-{order['direction']}-{position:02d}-{name}"
                    row = templates[name]
                    directory = output / 'workers' / label
                    measured = [calibrated['measurements'][name]]
                    if pilot:
                        measured.append(pilot['measurements'][name])
                    projection = duration_projection(measured, replay['total_entries'])
                    predicted = projection['fast_processing_s']
                    estimated += predicted
                    estimated_slow += projection['slow_processing_s']
                    if projection['known_timeout_projection_s'] >= timeout - 30:
                        plan['blockers'].append('slowest observed processing plus known setup exceeds timeout headroom: ' + label)
                    plan['jobs'].append(dict(id=label, study=study, pair=order['pair'], direction=order['direction'],
                        variant=name, backend=row['backend'], chunksize=row['chunksize'], result=str(directory / 'result.json'),
                        command=worker_command(row, directory, replay_path, replay_sha),
                        native_inputs=dict(required=row['backend'] in ('core', 'bare'), directory=str(directory),
                            render='ordered alias text for bare; core fileList plus accepted finite options and job-local sinks'),
                        logical_events=replay['total_entries'], estimated_execute_s=predicted, duration_projection=projection))
        plan['estimated_processing_h'] = estimated / 3600
        plan['estimated_slow_processing_h'] = estimated_slow / 3600
        plan['estimated_processing_scope'] = 'fast/slow brackets from observed cold/warm rates; known setup added separately for timeout risk, not an upper bound on unmeasured startup/export/host noise; no actual timing result'
    plan['plan_sha256'] = finite.canonical_hash(plan)
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--input-list', type=Path, default=finite.AGC / 'results/20261105-integrated-systematics-six-nfs/inputs.json')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--calibration-campaign', type=Path)
    parser.add_argument('--warm-pilot', type=Path)
    parser.add_argument('--minimum-execute-seconds', type=float, default=MIN_SECONDS)
    parser.add_argument('--headroom', type=float, default=1.15)
    parser.add_argument('--timeout', type=int, default=7200)
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--reviewed-plan-sha256')
    args = parser.parse_args()
    if args.run:
        parser.error('HT10 sustained executor is intentionally absent; this command supports plan/calibration adaptation only and launches nothing')
    if args.warm_pilot is not None and args.calibration_campaign is None:
        parser.error('--warm-pilot requires --calibration-campaign')
    plan = build_plan(args.input_list, args.output, args.calibration_campaign, args.warm_pilot,
                      args.minimum_execute_seconds, args.headroom, args.timeout)
    print(json_text(plan), end='')
    return 0


if __name__ == '__main__':
    sys.exit(main())
