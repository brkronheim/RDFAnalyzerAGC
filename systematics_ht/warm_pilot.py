"""Explicit logical-event HT10 warm-pilot source API; no production CLI launch.

Uses one accepted finite11point calibration and one matched tagged replay. It
never reruns calibration. Native pilot rates require independent ROOT clocks.
Concrete logger activation and bounded replay readiness are caller prerequisites.
"""
import argparse
import hashlib
import inspect
from pathlib import Path

import owned_process
import principal_block
import sustained_campaign as campaign


def sources():
    return {str(Path(path).resolve()): campaign.digest(path) for path in
            (__file__, campaign.__file__, principal_block.__file__, owned_process.__file__)}


def artifact_inventory(calibration):
    return campaign.calibration_artifacts(calibration['plan'])


def build_pilot_plan(input_list, output, calibration_path, passes=2, timeout=7200):
    if type(timeout) is not int or not 30 <= timeout <= 7200:
        raise ValueError('bounded30..7200second pilot worker timeout required')
    calibrated = campaign.calibration_record(calibration_path, input_list)
    output = Path(output).absolute()
    replay = campaign.planned_replay(calibrated['files'], passes, output / 'replay-aliases')
    manifest = output / 'replay-inputs.json'
    manifest_sha = hashlib.sha256(campaign.json_text(replay).encode()).hexdigest()
    identity = dict(sha256=manifest_sha, urls=[item['url'] for item in replay['files']], entries=replay['total_entries'])
    jobs = []
    for row in calibrated['plan']['rows']:
        directory = output / 'workers' / row['name']
        jobs.append(dict(id=row['name'], variant=row['name'], backend=row['backend'], chunksize=row['chunksize'],
            result=str(directory / 'result.json'), command=campaign.worker_command(row, directory, manifest, manifest_sha)))
    plan = dict(schema='agc-ht10-warm-pilot-source-plan-v1', launch_supported=False, output=str(output),
        source_input_manifest=str(Path(input_list).absolute()), source_input_manifest_sha256=calibrated['identity']['sha256'],
        calibration_metadata_sha256=calibrated['metadata_sha256'], calibration_runtime_inventory=calibrated['runtime_inventory'],
        artifact_sha256=artifact_inventory(calibrated), physical_files=calibrated['files'], physical_events=calibrated['identity']['entries'],
        passes=passes, logical_events=identity['entries'], minimum_pilot_processing_s=5.,
        denominator_scope='logical events across explicitly tagged multipass replay, never a single physical pass',
        replay_manifest=replay, replay_manifest_path=str(manifest), replay_manifest_sha256=manifest_sha,
        oracle=campaign.scaled_oracle(calibrated['oracle'], passes, identity), jobs=jobs,
        worker_timeout_s=timeout, source_sha256=sources(), accepted_for_timing=False,
        blockers=['concrete reviewed logger activation and actual target mapping proof required',
                  'separate bounded byte/alias preparation and host/runtime/source guards required',
                  'production CLI is intentionally not wired; private source API only'])
    plan['plan_sha256'] = campaign.finite.canonical_hash(plan)
    return plan


def run_pilot(plan, reviewed_hash, readiness, *, gate, verify, verify_replay, phase_parser,
              cleanup=None, process_runner=owned_process.run_owned, execution_policy=principal_block.policy):
    """Private producer API; stops on first failure, retains every failed artifact.

    No automatic replay preparation, calibration rerun, retry or resume is done.
    The guards return actual stable selected runtime/artifact identities; physical
    data proof runs separately under an owned bounded preparation process.
    """
    if (campaign.finite.canonical_hash({key: value for key, value in plan.items() if key != 'plan_sha256'}) != reviewed_hash
            or plan.get('plan_sha256') != reviewed_hash or plan.get('source_sha256') != sources()):
        raise ValueError('current warm-pilot plan/source drift hash required')
    parser_path = inspect.getsourcefile(phase_parser) if callable(phase_parser) else None
    if (readiness.get('schema') != 'agc-ht10-warm-producer-readiness-v1' or readiness.get('accepted') is not True
            or readiness.get('plan_sha256') != reviewed_hash or readiness.get('source_sha256') != sources()
            or not parser_path or readiness.get('phase_parser_source') != str(Path(parser_path).resolve())
            or readiness.get('phase_parser_sha256') != campaign.digest(parser_path)
            or readiness.get('phase_parser_dependencies', {}) != getattr(phase_parser, 'phase_parser_dependencies', {})):
        raise ValueError('concrete source-reviewed warm producer/parser readiness required')
    execution_policy()
    directory = Path(plan['output'])
    state_path = directory / 'PILOT_STATE.json'
    if state_path.exists() or (directory / 'warm-pilot.json').exists():
        raise FileExistsError('warm pilot evidence must be fresh; no implicit retry or resume')
    identity = dict(sha256=plan['replay_manifest_sha256'], urls=[item['url'] for item in plan['replay_manifest']['files']], entries=plan['logical_events'])
    expected_identity = campaign.finite.canonical_hash(dict(physical_files=plan['physical_files'], replay_manifest=plan['replay_manifest']))
    def replay_guard():
        proof = verify_replay()
        if (proof.get('accepted') is not True or proof.get('manifest_sha256') != identity['sha256']
                or proof.get('identity_sha256') != expected_identity or proof.get('actual_aliases_verified') is not True
                or proof.get('physical_bytes_verified') is not True):
            raise ValueError('bounded actual warm replay/source-byte proof required')
        return proof
    def assets():
        if plan['source_sha256'] != sources():
            raise ValueError('warm producer source drift')
        if campaign.digest(plan['replay_manifest_path']) != identity['sha256']:
            raise ValueError('warm manifest changed')
        for path, expected in plan['calibration_metadata_sha256'].items():
            if campaign.digest(path) != expected:
                raise ValueError('accepted calibration metadata/result changed')
        principal_block.verify_mapping_assets(readiness)
        required_root = getattr(phase_parser, 'phase_root_libraries', {})
        for backend in ('bare', 'core', 'numba', 'bamboo', 'bamboo-compiled'):
            mapping = principal_block.mapping_requirement(readiness, backend)
            selected = mapping['artifacts_sha256']
            if any(selected.get(path) != value for path, value in required_root.items()):
                raise ValueError('warm target ROOT libraries differ from validated INFO format runtime')
            principal_block.validate_phase_target(phase_parser, backend, mapping)
        for path, expected in getattr(phase_parser, 'phase_parser_dependencies', {}).items():
            if campaign.digest(path) != expected:
                raise ValueError('warm phase-parser dependency drift')
        observed = verify()
        if observed.get('runtime_inventory') != plan['calibration_runtime_inventory'] or any(
                observed.get('artifact_sha256', {}).get(path) != value for path, value in plan['artifact_sha256'].items()):
            raise ValueError('warm selected runtime/artifact inventory differs from calibration')
        return observed
    # The first bounded guard creates fresh aliases/manifest as well as proving
    # bytes. Check its raw result afterwards, avoiding an extra full hash pass.
    preflight = replay_guard()
    if hasattr(phase_parser, 'bind_replay_proof'):
        phase_parser.bind_replay_proof(preflight)
    before = assets()
    # Replay preparation may have created the parent; this acceptance evidence is fresh.
    state = dict(phase='ready', accepted=False, plan_sha256=reviewed_hash, runs=[], replay_preflight=preflight)
    def save():
        owned_process.save(state_path, state)
    save()
    try:
        for job in plan['jobs']:
            principal_block.native_inputs(job, plan)
            work = Path(job['result']).parent / 'step'
            state.update(phase='running', active=job['id']);save()
            options = dict(gate=gate, verify=assets)
            mapping = principal_block.mapping_requirement(readiness, job['backend'])
            if mapping:
                options['sampler'] = owned_process.map_sampler(mapping['artifacts_sha256'])
            if cleanup is not None:
                options['cleanup'] = cleanup
            measured = process_runner(principal_block.activated_command(phase_parser, job), work, plan['worker_timeout_s'], **options)
            if (not measured.get('accepted') or not measured.get('rss_observed') or measured.get('peak_observed_tree_rss_kib', 0) <= 0):
                raise ValueError('actual warm owned wall/RSS/cleanup evidence missing')
            if mapping and not any(item.get('executable') == mapping['executable'] and set(mapping['artifacts_sha256']).issubset(item.get('paths', []))
                    for item in measured.get('selected_mappings_seen', [])):
                raise ValueError('actual warm native target mappings missing')
            result = campaign.read(job['result'])
            if not campaign.finite.compare_complete(result, plan['oracle'], identity)['equal']:
                raise ValueError('warm complete scaled oracle differs')
            campaign.validate_coverage(result, job, plan['replay_manifest']['files'])
            clocks = campaign.timing(result)
            if clocks['execute_s'] < plan['minimum_pilot_processing_s'] or measured['process_wall_s'] < clocks['execute_s']:
                raise ValueError('warm processing clock too short/inconsistent')
            phase = None
            if result['backend'] in campaign.NATIVE:
                phase = principal_block.parse_phase(phase_parser, result, job, work, identity, measured)
                campaign.qualified_root_clock(phase, identity, clocks['execute_s'], plan['minimum_pilot_processing_s'])
            after = assets()
            if after != before:
                raise ValueError('warm source/runtime identities changed')
            state['runs'].append(dict(name=job['id'], accepted=True, result=job['result'], result_sha256=campaign.digest(job['result']),
                owned_step=str(work / 'state.json'), phase_clock=phase, process_wall_s=measured['process_wall_s'],
                peak_observed_tree_rss_kib=measured['peak_observed_tree_rss_kib'], selected_mappings_seen=measured.get('selected_mappings_seen', [])))
            state.update(phase='boundary', active=None);save()
        postflight = replay_guard()
        record = dict(schema='agc-ht10-warm-pilot-v1', accepted=True, runtime_verified_unchanged=True,
            source_input_manifest_sha256=plan['source_input_manifest_sha256'], input_manifest=plan['replay_manifest_path'],
            input_manifest_sha256=identity['sha256'], logical_events=identity['entries'], actual_alias_identities_verified=True,
            runtime_inventory=before['runtime_inventory'], artifact_sha256=before['artifact_sha256'],
            runs=state['runs'], plan_sha256=reviewed_hash, accepted_for_timing=False,
            scope='explicit logical-event warm calibration only; not>=300second reported campaign acceptance')
        with (directory / 'warm-pilot.json').open('x') as stream:
            stream.write(campaign.json_text(record))
        state.update(phase='complete', accepted=True, replay_postflight=postflight, output=str(directory / 'warm-pilot.json'));save()
        return record
    except BaseException as error:
        state.update(phase='failed', accepted=False, error=repr(error));save()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--input-list', type=Path, required=True)
    parser.add_argument('--calibration-campaign', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--passes', type=int, default=2)
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    if args.run:
        parser.error('warm production CLI is gated pending concrete logger/replay/native readiness; source API only')
    print(campaign.json_text(build_pilot_plan(args.input_list, args.output, args.calibration_campaign, args.passes)), end='')
    return 0


if __name__ == '__main__':
    main()
