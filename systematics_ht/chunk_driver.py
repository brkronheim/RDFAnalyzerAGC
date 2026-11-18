#!/usr/bin/env python3
"""Explicit one array-chunk-paired-block driver; metadata planning is the default.

The separate calibration and warm pilot must already be accepted. Only one
12row chunk pair is supported; no full78row executor is provided. Array workers
require their labelled full processing windows to reach the saved minimum;
setup is never their duration denominator. No isolated array-kernel clock is
claimed. No analysis package is imported.
"""
import argparse
import inspect
from pathlib import Path
import time
import os

import compiled_window_adapter
import owned_process
import chunk_block
import chunk_report
import root_handler_adapter
import sustained_campaign as campaign
import warm_driver
import principal_owned
import principal_report


def sources():
    return dict(warm_driver.sources(), **{str(Path(path).resolve()): campaign.digest(path)
        for path in (__file__, chunk_report.__file__, principal_owned.__file__, chunk_block.__file__,
            principal_report.__file__, principal_report.principal_block.__file__)})


def evidence_path(inventory, basename):
    matches = [path for path in inventory if Path(path).name == basename]
    if not matches and basename == 'warm-pilot.json':
        matches = [path for path in inventory if campaign.read(path).get('schema') == 'agc-ht10-warm-pilot-v1']
    if len(matches) != 1:
        raise ValueError('unique accepted evidence reference required: ' + basename)
    return matches[0]


def phase_for(plan):
    profile = plan['activation_profile']
    phase = root_handler_adapter.make_handler_adapter(profile['sha256'], profile_path=profile['path'])
    controller = plan['compiled_controller_profile']
    return compiled_window_adapter.make_composite(phase, controller['sha256'], profile_path=controller['path'])


def build_plan(sustained_plan, activation_profile, compiled_profile, block='chunk-pair0', deadline_s=21600, principal_plan=None):
    path = Path(sustained_plan).resolve()
    plan = campaign.read(path)
    if type(deadline_s) is not int or not 4200 <= deadline_s <= 86400:
        raise ValueError('global deadline must be4200..86400seconds')
    if campaign.finite.canonical_hash({key: value for key, value in plan.items() if key != 'plan_sha256'}) != plan.get('plan_sha256'):
        raise ValueError('saved sustained whole-plan hash differs')
    calibration = evidence_path(plan.get('calibration_metadata_sha256', {}), 'CAMPAIGN.json')
    pilot = evidence_path(plan.get('warm_pilot_metadata_sha256', {}), 'warm-pilot.json')
    fresh = campaign.build_plan(plan['source_input_manifest'], Path(plan['replay_manifest_path']).parent,
        calibration, pilot, plan['minimum_execute_s'], plan['headroom'], plan['worker_timeout_s'])
    if fresh != plan:
        raise ValueError('saved plan no longer matches exact accepted calibration/warm/source conditions')
    jobs = chunk_block.selected_jobs(plan, block)
    if deadline_s < len(jobs)*plan['minimum_execute_s']+120:
        raise ValueError('global deadline is below the block processing floor plus guard grace')
    principal_path = Path(principal_plan).resolve() if principal_plan else path.parent/'PRINCIPAL_PAIR0_PLAN.json'
    prior = campaign.read(principal_path)
    if (prior.get('block') != 'principal-pair0' or prior.get('sustained_plan') != plan
            or campaign.finite.canonical_hash({key:value for key,value in prior.items() if key != 'plan_sha256'}) != prior.get('plan_sha256')):
        raise ValueError('matching first principal-pair0 saved plan required')
    checkpoint = Path(plan['replay_manifest_path']).parent/'blocks/principal-pair0/CHECKPOINT.json'
    condition = dict(path=str(principal_path), sha256=campaign.digest(principal_path),
        plan_sha256=prior['plan_sha256'], checkpoint=str(checkpoint),
        requirement='complete accepted first14 checkpoint and freshly revalidated immutable principal report before chunk execution',
        planning_status='awaiting-execution-validation')
    result = dict(schema='agc-ht10-chunk-driver-plan-v1', sustained_plan=plan, sustained_plan_path=str(path),
        sustained_plan_sha256=campaign.digest(path), block=block, deadline_s=deadline_s,
        activation_profile=dict(path=str(Path(activation_profile).resolve()), sha256=root_handler_adapter.metadata_sha(activation_profile)),
        compiled_controller_profile=dict(path=str(Path(compiled_profile).resolve()), sha256=compiled_window_adapter.metadata_sha(compiled_profile)),
        source_sha256=sources(), reporter_sha256=campaign.digest(chunk_report.__file__), principal_prerequisite=condition,
        replay_interpreter=dict(path=warm_driver.sys.executable, resolved_target=str(Path(warm_driver.sys.executable).resolve()),
            sha256=campaign.digest(warm_driver.sys.executable)), accepted_for_timing=False,
        program_resolution=warm_driver.program_resolution(plan['calibration_runtime_inventory']),
        benchmark_library_env=dict(OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1'),
        cost=dict(block_workers=12, block_processing_floor_h=12 * plan['minimum_execute_s'] / 3600,
            block_fast_observation_projection_h=sum(row['duration_projection']['fast_processing_s'] for row in jobs) / 3600,
            block_slow_observation_projection_h=sum(row['duration_projection']['slow_processing_s'] for row in jobs) / 3600,
            full_campaign_floor=plan['lower_bound_cost'], full_fast_projection_h=plan['estimated_processing_h'],
            full_slow_projection_h=plan['estimated_slow_processing_h'],
            scope='observed processing projections, excluding guards/hash/setup/export; not duration guarantees'),
        scope='one12worker chunk-study forward/reverse pair; full78/all3chunkpairs orchestration remains unsupported')
    phase = phase_for(result)
    result['mapping_requirements'] = {backend: phase.native_requirement(backend) for backend in warm_driver.NATIVE}
    result['phase_parser_dependencies'] = phase.phase_parser_dependencies
    for job in jobs:
        if job['backend'] in warm_driver.NATIVE:
            phase.validate_command(job['command'], job['backend'])
    result['plan_sha256'] = campaign.finite.canonical_hash(result)
    return result


def accepted_principal(plan):
    """Metadata-only report revalidation; a missing/partial first block defers chunks."""
    return chunk_report.principal_evidence(plan)


def execute(plan, reviewed_hash, readiness):
    if (campaign.finite.canonical_hash({key: value for key, value in plan.items() if key != 'plan_sha256'}) != reviewed_hash
            or plan.get('plan_sha256') != reviewed_hash or plan.get('source_sha256') != sources()
            or readiness != dict(schema='agc-ht10-chunk-driver-readiness-v1', accepted=True,
                plan_sha256=reviewed_hash, source_sha256=sources(), scope='one reviewed chunk paired block only')):
        raise ValueError('matching saved source/whole-plan/internal-readiness guards required')
    checkpoint=Path(plan['sustained_plan']['replay_manifest_path']).parent/'blocks'/plan['block']/'CHECKPOINT.json'
    if checkpoint.exists():
        state=campaign.read(checkpoint)
        if (state.get('phase') not in ('ready','boundary','deferred','complete')
                or state.get('plan_sha256')!=plan['sustained_plan']['plan_sha256']
                or state.get('adapter_source_sha256')!=chunk_block.adapter_sources()):
            raise ValueError('known failed/interrupted/different checkpoint cannot resume; no input scan performed')
    prior_report=accepted_principal(plan)
    chunk_block.policy()
    started = time.monotonic();deadline = started + plan['deadline_s']
    sustained = plan['sustained_plan']
    for path, sha in {**sustained['calibration_metadata_sha256'], **sustained['warm_pilot_metadata_sha256'],
            plan['sustained_plan_path']: plan['sustained_plan_sha256']}.items():
        if campaign.digest(path) != sha:
            raise ValueError('accepted calibration/warm/planned evidence changed')
    phase = phase_for(plan)
    calibration_path = evidence_path(sustained['calibration_metadata_sha256'], 'CAMPAIGN.json')
    finite = campaign.read(calibration_path)['plan']
    runner = campaign.finite._load_step_runner(finite)
    envelope = dict(warm_plan=dict(artifact_sha256=sustained['calibration_artifact_sha256'],
        calibration_metadata_sha256={**sustained['calibration_metadata_sha256'], **sustained['warm_pilot_metadata_sha256']},
        calibration_runtime_inventory=sustained['calibration_runtime_inventory']), finite_plan=finite,
        source_sha256=plan['source_sha256'], mapping_requirements=plan['mapping_requirements'],
        replay_interpreter=plan['replay_interpreter'],program_resolution=plan['program_resolution'])
    envelope['warm_plan']['calibration_metadata_sha256'][plan['sustained_plan_path']]=plan['sustained_plan_sha256']
    envelope['warm_plan']['calibration_metadata_sha256'].update(prior_report['artifact_sha256'])
    envelope['warm_plan']['calibration_metadata_sha256'][plan['principal_prerequisite']['path']]=plan['principal_prerequisite']['sha256']
    verify = warm_driver.runtime_guard(envelope, phase, runner)
    def gate():
        if time.monotonic() >= deadline:
            raise owned_process.HostDeferred('global chunk deadline reached before effects/child')
        return runner.require_ready(True)
    def bounded(command, work, timeout, **options):
        remaining = deadline - time.monotonic()
        hashing = any(Path(token).name == 'input_hash_worker.py' for token in command)
        if remaining < (1 if hashing else sustained['minimum_execute_s'] + 30):
            raise owned_process.HostDeferred('global deadline leaves insufficient processing headroom; no child launched')
        return principal_owned.run_owned(command, work, min(timeout, remaining), absolute_deadline=deadline,
            minimum_remaining_s=1 if hashing else sustained['minimum_execute_s']+30,
            env=dict(os.environ,**plan['benchmark_library_env']),**options)
    replay = warm_driver.load_replay_module(envelope)
    replay_plan = dict(sustained, output=str(Path(sustained['replay_manifest_path']).parent))
    subset = {path: plan['source_sha256'][path] for path in replay.required_sources(warm_driver.GATE_HELPER)}
    callback = replay.make_replay_guard(replay_plan, gate=gate, verify=verify, gate_helper=warm_driver.GATE_HELPER,
        source_sha256=subset, python=plan['replay_interpreter']['path'], interpreter_identity=plan['replay_interpreter'],
        process_runner=bounded)
    source = str(Path(inspect.getsourcefile(phase)).resolve())
    ready = dict(schema='agc-ht10-chunk-adapter-readiness-v1', accepted=True,
        plan_sha256=sustained['plan_sha256'], adapter_source_sha256=chunk_block.adapter_sources(),
        phase_parser_source=source, phase_parser_sha256=campaign.digest(source),
        phase_parser_dependencies=phase.phase_parser_dependencies, mapping_requirements=plan['mapping_requirements'])
    chunk_block.validate_ready(sustained,sustained['plan_sha256'],ready,phase)
    prepared=callback()
    first=True
    def prepared_then_postflight():
        nonlocal first
        if first:
            first=False;return prepared
        return callback()
    return chunk_block.run_block(sustained, plan['block'], sustained['plan_sha256'], ready,
        gate=gate, verify=verify, verify_replay=prepared_then_postflight, phase_parser=phase, process_runner=bounded)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--sustained-plan', type=Path)
    parser.add_argument('--activation-profile', type=Path)
    parser.add_argument('--compiled-controller-profile', type=Path)
    parser.add_argument('--principal-plan', type=Path,help='matching first14 saved plan; defaults to sustained-plan sibling PRINCIPAL_PAIR0_PLAN.json')
    parser.add_argument('--block', choices=['chunk-pair0','chunk-pair1','chunk-pair2'], default='chunk-pair0')
    parser.add_argument('--deadline', type=int, default=21600)
    parser.add_argument('--plan', type=Path)
    parser.add_argument('--readiness', type=Path)
    parser.add_argument('--reviewed-plan-sha256')
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    if args.run:
        if not (args.plan and args.readiness and args.reviewed_plan_sha256):
            parser.error('explicit saved plan/readiness/whole-plan hash required')
        execute(campaign.read(args.plan), args.reviewed_plan_sha256, campaign.read(args.readiness))
    else:
        if not (args.sustained_plan and args.activation_profile and args.compiled_controller_profile):
            parser.error('planning requires sustained plan and both accepted activation profiles')
        print(campaign.json_text(build_plan(args.sustained_plan, args.activation_profile, args.compiled_controller_profile, args.block, args.deadline,args.principal_plan)), end='')


if __name__ == '__main__':main()
