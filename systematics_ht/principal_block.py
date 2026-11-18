"""Private optional14worker principal paired-block controller source API.

No CLI execution mode is shipped: real finite/warm evidence, reviewed readiness,
replay preparation and a validated ROOT phase parser are mandatory dependencies.
The full78worker launcher, chunk-study execution and warm-pilot producer remain
unsupported. Calibration remains the separate finite11point coordinator.
"""
import argparse
import hashlib
import inspect
import json
import os
from pathlib import Path
import subprocess

import owned_process
import sustained_campaign as campaign


def sha(path):
    return campaign.digest(path)


def adapter_sources():
    return {str(Path(path).resolve()): sha(path) for path in
            (__file__, owned_process.__file__, campaign.__file__)}


def policy():
    if os.sched_getaffinity(0) != {82} or os.getpriority(os.PRIO_PROCESS, 0) < 19:
        raise RuntimeError('principal controller requires CPU82/nice19')
    observed = subprocess.run(['ionice', '-p', str(os.getpid())], capture_output=True, text=True, check=True, timeout=10)
    if observed.stdout.strip() != 'idle':
        raise RuntimeError('principal controller requires idle I/O priority')


def selected_jobs(plan, block):
    if block not in ('principal-pair0', 'principal-pair1', 'principal-pair2'):
        raise ValueError('only one principal paired block is supported; chunk execution is absent')
    pair = int(block[-1])
    jobs = [job for job in plan.get('jobs', []) if job['study'] == 'principal' and job['pair'] == pair]
    expected = [order for order in campaign.paired_orders(campaign.PRINCIPAL) if order['pair'] == pair]
    if len(jobs) != 14 or [job['variant'] for job in jobs] != expected[0]['names'] + expected[1]['names']:
        raise ValueError('complete canonical14worker forward/reverse principal block required')
    return jobs


def write_once(path, text):
    path = Path(path)
    if path.exists():
        if path.read_text() != text:
            raise ValueError('generated job input drift: ' + str(path))
    else:
        with path.open('x') as stream:
            stream.write(text)


def native_inputs(job, plan):
    directory = Path(job['result']).parent
    directory.mkdir(parents=True, exist_ok=True)
    urls = [item['url'] for item in plan['replay_manifest']['files']]
    if job['backend'] == 'bare':
        write_once(directory / 'inputs.txt', ''.join(url + '\n' for url in urls))
    elif job['backend'] == 'core':
        options = dict(fileList=','.join(urls), treeList='Events', saveTree='Events', threads='1',
            enableSystematics='true', enableSkim='false', enableCounters='true', batch='true',
            saveFile=str(directory / 'unused.root'), metaFile=str(directory / 'metadata.root'))
        write_once(directory / 'analysis.txt', ''.join(key + '=' + value + '\n' for key, value in options.items()))


def validate_ready(plan, reviewed_hash, readiness, phase_parser):
    body = {key: value for key, value in plan.items() if key != 'plan_sha256'}
    if campaign.finite.canonical_hash(body) != plan.get('plan_sha256') or reviewed_hash != plan['plan_sha256']:
        raise ValueError('current canonical whole-plan drift hash required')
    allowed = {'separate HT10 owned sustained executor/whole-process clock/RSS/resume implementation is intentionally absent',
               'native independently verified ROOT loop phase clocks are required; existing calibration windows are provisional'}
    if any(reason not in allowed for reason in plan.get('blockers', [])):
        raise ValueError('unresolved workload/source/timeout blocker')
    if plan.get('phase') != 'source-plan-ready' or not plan.get('warm_pilot_measurements'):
        raise ValueError('real finite calibration and explicit accepted warm pilot required')
    if (readiness.get('schema') != 'agc-ht10-principal-adapter-readiness-v1' or readiness.get('accepted') is not True
            or readiness.get('plan_sha256') != plan['plan_sha256'] or readiness.get('adapter_source_sha256') != adapter_sources()):
        raise ValueError('matching source-reviewed principal adapter readiness required')
    parser_path = inspect.getsourcefile(phase_parser) if callable(phase_parser) else None
    if (not parser_path or readiness.get('phase_parser_source') != str(Path(parser_path).resolve())
            or readiness.get('phase_parser_sha256') != sha(parser_path)):
        raise ValueError('reviewed concrete ROOT phase parser source required')
    if any(sha(path) != expected for path, expected in plan.get('source_sha256', {}).items()):
        raise ValueError('planned controller/helper source drift')
    dependencies = getattr(phase_parser, 'phase_parser_dependencies', {})
    if readiness.get('phase_parser_dependencies', {}) != dependencies or any(sha(path) != expected for path, expected in dependencies.items()):
        raise ValueError('validated ROOT parser dependency inventory differs')
    root_libraries = getattr(phase_parser, 'phase_root_libraries', {})
    for backend in ('bare', 'core', 'numba', 'bamboo', 'bamboo-compiled'):
        mapping = readiness.get('mapping_requirements', {}).get(backend, {})
        selected = mapping.get('artifacts_sha256', {})
        if any(selected.get(path) != expected for path, expected in root_libraries.items()):
            raise ValueError('native mapped ROOT libraries differ from validated clock-format runtime')
        validate_phase_target(phase_parser, backend, mapping)
    if plan.get('accepted_for_timing') is not False:
        raise ValueError('source proposal cannot already claim actual timing acceptance')


def mapping_requirement(readiness, backend):
    native = ('bare', 'core', 'numba', 'bamboo', 'bamboo-compiled')
    if backend not in native:
        return None
    item = readiness.get('mapping_requirements', {}).get(backend, {})
    if (not Path(item.get('executable', '')).is_absolute() or not item.get('executable_sha256')
            or not isinstance(item.get('artifacts_sha256'), dict) or not item['artifacts_sha256']):
        raise ValueError('selected native target executable/library mapping requirements missing')
    return item


def verify_mapping_assets(readiness):
    unique = {}
    for backend in ('bare', 'core', 'numba', 'bamboo', 'bamboo-compiled'):
        item = mapping_requirement(readiness, backend)
        expected = dict(item['artifacts_sha256'])
        expected[item['executable']] = item['executable_sha256']
        for path, value in expected.items():
            if path in unique and unique[path] != value:
                raise ValueError('conflicting selected mapping artifact identity')
            unique[path] = value
    for path, value in unique.items():
        if not Path(path).is_absolute() or sha(path) != value:
            raise ValueError('selected native mapping artifact hash drift')


def validate_phase_target(phase_parser, backend, mapping):
    """A profile applies only to targets with their own accepted controls."""
    requirement = getattr(phase_parser, 'native_requirement', None)
    if requirement is None:
        return
    expected = requirement(backend)
    if (mapping.get('executable') != expected['executable']
            or mapping.get('executable_sha256') != expected['executable_sha256']
            or any(mapping.get('artifacts_sha256', {}).get(path) != sha
                for path, sha in expected['artifacts_sha256'].items())):
        raise ValueError('target activation profile differs from selected native mapping identity')


def parse_phase(phase_parser, result, job, work, identity, measured):
    arguments = (result, job, work / 'stdout.log', work / 'stderr.log', identity)
    return phase_parser(*arguments, measured) if getattr(phase_parser, 'requires_owned_evidence', False) else phase_parser(*arguments)


def activated_command(phase_parser, job):
    activate = getattr(phase_parser, 'prepare_command', None)
    return activate(job['command'], job['backend']) if activate and job['backend'] in ('bare', 'core', 'numba', 'bamboo', 'bamboo-compiled') else job['command']


def validate_calibrated_inventory(plan, observed):
    runtime = plan.get('calibration_runtime_inventory')
    artifacts = plan.get('calibration_artifact_sha256')
    if (not runtime or not artifacts or observed.get('runtime_inventory') != runtime
            or any(observed.get('artifact_sha256', {}).get(path) != sha for path, sha in artifacts.items())):
        raise ValueError('actual selected runtime/artifact inventory differs from accepted calibration')


def run_block(plan, block, reviewed_hash, readiness, *, gate, verify, verify_replay,
              phase_parser, cleanup=None, process_runner=owned_process.run_owned, execution_policy=policy):
    """Execute only an explicitly ready paired principal block, never all78rows.

    The caller must supply frozen validated gate/guard/parser components. Replay
    creation and physical-byte checks must already have separate bounded proof;
    their callback is outside timed children. Resume is boundary-only: accepted
    immutable prefixes after a host deferral, or a fully completed block. Failed
    or interrupted children require a fresh block, never an implicit rerun.
    """
    validate_ready(plan, reviewed_hash, readiness, phase_parser)
    jobs = selected_jobs(plan, block)
    execution_policy()
    verify_mapping_assets(readiness)
    root = Path(plan['replay_manifest_path']).parent
    directory = root / 'blocks' / block
    checkpoint = directory / 'CHECKPOINT.json'
    identity = dict(sha256=plan['replay_manifest_sha256'], urls=[item['url'] for item in plan['replay_manifest']['files']], entries=plan['logical_events'])
    if sha(plan['replay_manifest_path']) != identity['sha256']:
        raise ValueError('prepared exact replay manifest bytes differ')
    expected_replay_identity = campaign.finite.canonical_hash(dict(physical_files=plan['physical_files'], replay_manifest=plan['replay_manifest']))
    def replay_fingerprint(proof):
        if (proof.get('accepted') is not True or proof.get('manifest_sha256') != identity['sha256']
                or proof.get('actual_aliases_verified') is not True or proof.get('physical_bytes_verified') is not True
                or proof.get('identity_sha256') != expected_replay_identity):
            raise ValueError('bounded actual replay/source-byte readiness required')
        return proof['identity_sha256']
    replay_proof = verify_replay()
    replay_fingerprint(replay_proof)
    if hasattr(phase_parser, 'bind_replay_proof'):
        phase_parser.bind_replay_proof(replay_proof)
    initial_guard = verify()
    validate_calibrated_inventory(plan, initial_guard)
    if checkpoint.exists():
        state = campaign.read(checkpoint)
        if (state.get('plan_sha256') != plan['plan_sha256'] or state.get('adapter_source_sha256') != adapter_sources()
                or state.get('block') != block or state.get('guard') != initial_guard
                or state.get('phase') not in ('ready', 'boundary', 'deferred', 'complete')):
            raise ValueError('resume requires unchanged accepted boundary; failed/interrupted block is retained')
    else:
        directory.mkdir(parents=True, exist_ok=False)
        state = dict(schema='agc-ht10-principal-block-v1', phase='ready', accepted=False,
            plan_sha256=plan['plan_sha256'], adapter_source_sha256=adapter_sources(), block=block,
            guard=initial_guard, replay_proof=replay_proof, rows=[], semantic_acceptance=False)
    if len(state['rows']) > len(jobs) or [row['job'] for row in state['rows']] != [job['id'] for job in jobs[:len(state['rows'])]]:
        raise ValueError('resume rows must be a contiguous unique accepted prefix')
    def save():
        owned_process.save(checkpoint, state)
    # Revalidate every previously accepted immutable row; never rerun it.
    for saved, job in zip(state['rows'], jobs):
        path = Path(saved['acceptance'])
        accepted = campaign.read(path)
        if (sha(path) != saved['sha256'] or accepted.get('accepted') is not True
                or accepted.get('plan_sha256') != plan['plan_sha256'] or accepted.get('job') != job['id']
                or accepted.get('guard') != initial_guard or sha(job['result']) != accepted['result_sha256']
                or sha(accepted['step']) != accepted['step_sha256']):
            raise ValueError('previously accepted immutable worker drift')
        result = campaign.read(job['result'])
        campaign.verify_sustained_result(result, job, plan['oracle'], identity, plan['replay_manifest']['files'],
            plan['minimum_execute_s'], accepted['metrics']['process_wall_s'], accepted['phase_clock'])
    if state.get('phase') == 'complete':
        if len(state['rows']) != len(jobs) or state.get('accepted') is not True:
            raise ValueError('completed block lacks full accepted inventory')
        return state
    save()
    def guarded_assets():
        if adapter_sources() != readiness['adapter_source_sha256']:
            raise ValueError('adapter source changed')
        if sha(plan['replay_manifest_path']) != identity['sha256']:
            raise ValueError('replay raw manifest changed')
        verify_mapping_assets(readiness)
        if any(sha(path) != expected for path, expected in getattr(phase_parser, 'phase_parser_dependencies', {}).items()):
            raise ValueError('selected ROOT phase parser/activation dependency drift')
        current = verify()
        validate_calibrated_inventory(plan, current)
        if current != initial_guard:
            raise ValueError('selected source/runtime inventory drift')
        return current
    try:
        for job in jobs[len(state['rows']):]:
            native_inputs(job, plan)
            work = Path(job['result']).parent / 'step'
            state.update(phase='running', active=job['id']);save()
            try:
                kwargs = dict(gate=gate, verify=guarded_assets)
                mapping = mapping_requirement(readiness, job['backend'])
                if mapping is not None:
                    kwargs['sampler'] = owned_process.map_sampler(mapping['artifacts_sha256'])
                if cleanup is not None:
                    kwargs['cleanup'] = cleanup
                measured = process_runner(activated_command(phase_parser, job), work, plan['worker_timeout_s'], **kwargs)
            except owned_process.HostDeferred as error:
                state.update(phase='deferred', active=None, reason=repr(error));save()
                return state
            if (measured.get('accepted') is not True or not measured.get('rss_observed')
                    or measured.get('peak_observed_tree_rss_kib', 0) <= 0):
                raise ValueError('owned wall/RSS/cleanup evidence unavailable; no semantic acceptance')
            mapping = mapping_requirement(readiness, job['backend'])
            if mapping is not None and not any(
                    observed.get('executable') == mapping['executable']
                    and set(mapping['artifacts_sha256']).issubset(observed.get('paths', []))
                    for observed in measured.get('selected_mappings_seen', [])):
                raise ValueError('selected native target libraries/shim were not actually observed mapped')
            result = campaign.read(job['result'])
            phase = parse_phase(phase_parser, result, job, work, identity, measured) if result['backend'] in campaign.NATIVE else None
            metrics = campaign.verify_sustained_result(result, job, plan['oracle'], identity,
                plan['replay_manifest']['files'], plan['minimum_execute_s'], measured['process_wall_s'], phase)
            guarded_assets()
            accepted = dict(accepted=True, plan_sha256=plan['plan_sha256'], job=job['id'], guard=initial_guard,
                result_sha256=sha(job['result']), step=str(work / 'state.json'), step_sha256=sha(work / 'state.json'),
                phase_clock=phase, metrics=metrics, peak_observed_tree_rss_kib=measured['peak_observed_tree_rss_kib'],
                rss_scope=measured['rss_scope'], selected_mappings_seen=measured.get('selected_mappings_seen', []))
            path = Path(job['result']).parent / 'ACCEPTANCE.json'
            with path.open('x') as stream:
                json.dump(accepted, stream, indent=2, allow_nan=False);stream.write('\n')
            state['rows'].append(dict(job=job['id'], acceptance=str(path), sha256=sha(path)))
            state.update(phase='boundary', active=None);save()
        after = verify_replay()
        if replay_fingerprint(after) != replay_fingerprint(replay_proof):
            raise ValueError('post-block replay/source-byte readiness drift')
        state['replay_postflight'] = after
        guarded_assets()
        state.update(phase='complete', accepted=True, semantic_acceptance=True, active=None);save()
        return state
    except BaseException as error:
        state.update(phase='failed', accepted=False, error=repr(error));save()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--block', choices=('principal-pair0', 'principal-pair1', 'principal-pair2'), default='principal-pair0')
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    if args.run:
        parser.error('CLI execution is gated: real finite/warm/replay readiness and validated ROOT phase capture wiring are not yet supplied; source API only')
    plan = campaign.read(args.plan)
    print(campaign.json_text(dict(scope='principal paired-block source preview only', launch_supported=False,
        jobs=selected_jobs(plan, args.block), required='concrete readiness, frozen host/assets/replay guards and validated phase parser')))
    return 0


if __name__ == '__main__':
    main()
