#!/usr/bin/env python3
"""Concrete warm-pilot wiring. Default prints metadata; execution is explicit.

No event/ROOT/array imports occur in this driver. Native activation controls,
reviewed source/whole-plan drift guards and bounded replay preparation remain
mandatory. This launches only the11point warm pilot, never a sustained block.
"""
import argparse
import importlib.util
import inspect
from pathlib import Path
import sys
import os
import shutil

import owned_process
import principal_block
import root_handler_adapter
import sustained_campaign as campaign
import warm_pilot
import compiled_window_adapter

HERE = Path(__file__).resolve().parent
NATIVE = ('bare', 'core', 'numba', 'bamboo', 'bamboo-compiled')
GATE_DIRECTORY = HERE.parent / 'results/20261107-ht-systematics-preparation/private-v5/source/analyses/AGC/results/20261107-ht-systematics-preparation'
GATE_HELPER = GATE_DIRECTORY / 'check_gates.py'


def program_resolution(runtime_inventory):
    programs = {}
    for token in ('python3', 'env', 'bash', 'taskset', 'nice', 'ionice'):
        path = shutil.which(token)
        if not path:
            raise ValueError('required parent-PATH executable is missing: ' + token)
        observed = dict(path=str(Path(path).absolute()), resolved_target=str(Path(path).resolve(strict=True)), sha256=campaign.digest(path))
        matches = [name for name,item in runtime_inventory.items() if item.get('resolved_target') == observed['resolved_target'] and item.get('sha256') == observed['sha256']]
        observed['matching_finite_inventory_paths'] = matches
        programs[token] = observed
    return dict(path_environment=os.environ.get('PATH', ''), programs=programs,
        scope='current parent PATH lookup/bytes only; finite inventory match listed when captured; backend with_env may alter its internal PATH, so this is not proof of every nested exec')


def sources():
    paths = [Path(module.__file__) for module in (owned_process, principal_block, root_handler_adapter,
        campaign, warm_pilot, campaign.finite, compiled_window_adapter)]
    paths += [Path(__file__), HERE / 'input_hash_worker.py', HERE / 'coffea_coverage.py', HERE / 'contract.json',
        HERE.parent / 'benchmarks/replay_inputs.py', GATE_HELPER, GATE_DIRECTORY / 'guarded_run.py']
    if (HERE / 'replay_guard.py').exists():
        paths.append(HERE / 'replay_guard.py')
    return {str(path.resolve()): campaign.digest(path) for path in paths}


def build_plan(input_list, output, calibration, activation_profile, passes=2, timeout=7200, compiled_controller_profile=None):
    warm = warm_pilot.build_pilot_plan(input_list, output, calibration, passes, timeout)
    calibrated = campaign.calibration_record(calibration, input_list)
    profile_path = Path(activation_profile).resolve()
    profile_sha = root_handler_adapter.metadata_sha(profile_path)
    phase = root_handler_adapter.make_handler_adapter(profile_sha, profile_path=profile_path)
    compiled_profile = None
    if compiled_controller_profile:
        compiled_profile = dict(path=str(Path(compiled_controller_profile).resolve()), sha256=compiled_window_adapter.metadata_sha(compiled_controller_profile))
        phase = compiled_window_adapter.make_composite(phase, compiled_profile['sha256'], profile_path=compiled_profile['path'])
    mappings, blockers = {}, []
    for backend in NATIVE:
        try:
            mappings[backend] = phase.native_requirement(backend)
            validator = getattr(phase, 'validate_command', None)
            if validator:
                for job in warm['jobs']:
                    if job['backend'] == backend:
                        validator(job['command'], backend)
        except ValueError as error:
            blockers.append(str(error))
    if not (HERE / 'replay_guard.py').is_file():
        blockers.append('bounded replay guard implementation is not yet present')
    result = dict(schema='agc-ht10-warm-driver-plan-v1', scope='11point tagged warm logical-event pilot only; no reported/sustained block',
        warm_plan=warm, finite_plan=calibrated['plan'], activation_profile=dict(path=str(profile_path), sha256=profile_sha),
        compiled_controller_profile=compiled_profile,
        phase_parser_dependencies=phase.phase_parser_dependencies, mapping_requirements=mappings,
        replay_interpreter=dict(path=str(Path(sys.executable).absolute()), resolved_target=str(Path(sys.executable).resolve(strict=True)),
            sha256=campaign.digest(sys.executable)),
        program_resolution=program_resolution(calibrated['runtime_inventory']),
        source_sha256=sources(), blockers=blockers, launch_supported=not blockers,
        accepted_for_timing=False, runtime_closure='selected calibration artifacts plus explicit handler/ROOT mappings; not all loaded objects')
    result['plan_sha256'] = campaign.finite.canonical_hash(result)
    return result


def verify_plan(plan, reviewed_hash, readiness):
    if (campaign.finite.canonical_hash({key: value for key, value in plan.items() if key != 'plan_sha256'}) != reviewed_hash
            or plan.get('plan_sha256') != reviewed_hash or plan.get('source_sha256') != sources()
            or plan.get('blockers') or plan.get('launch_supported') is not True):
        raise ValueError('complete current source/plan without missing native activation controls required')
    if (readiness.get('schema') != 'agc-ht10-warm-driver-readiness-v1' or readiness.get('accepted') is not True
            or readiness.get('plan_sha256') != reviewed_hash or readiness.get('source_sha256') != sources()
            or readiness.get('scope') != '11point warm pilot only; no sustained launch'):
        raise ValueError('matching internal source-review readiness required; no implicit production promotion')


def runtime_guard(plan, phase, runner):
    """Construct actual pre/post byte checks, outside measured owned work."""
    warm = plan['warm_plan']
    artifacts = dict(warm['artifact_sha256'])
    artifacts.update(plan['source_sha256'])
    artifacts.update(phase.phase_parser_dependencies)
    interpreter = plan.get('replay_interpreter')
    if interpreter:
        artifacts[interpreter['path']] = interpreter['sha256']
    for backend, item in plan['mapping_requirements'].items():
        principal_block.validate_phase_target(phase, backend, item)
        artifacts.update(item['artifacts_sha256']);artifacts[item['executable']] = item['executable_sha256']
        artifacts.update(item.get('source_artifacts_sha256', {}))
        artifacts[item['command_token']] = item.get('command_token_sha256',
            item.get('source_artifacts_sha256', {}).get(item['command_token'], item['executable_sha256']))
    def verify():
        if plan.get('program_resolution') and program_resolution(warm['calibration_runtime_inventory']) != plan['program_resolution']:
            raise ValueError('parent PATH selection or selected executable bytes changed')
        if interpreter and (not Path(interpreter['path']).is_absolute()
                or str(Path(interpreter['path']).resolve(strict=True)) != interpreter['resolved_target']):
            raise ValueError('selected replay-child interpreter resolved target changed')
        for path, sha in {**warm['calibration_metadata_sha256'], **artifacts}.items():
            if campaign.digest(path) != sha:
                raise ValueError('warm driver selected metadata/source/runtime artifact drift: ' + path)
        for item in plan['finite_plan']['source_manifests']:
            runner.verify_sources(item['path'])
        runtime = {path: dict(sha256=campaign.digest(path), resolved_target=str(Path(path).resolve(strict=True)))
            for path in warm['calibration_runtime_inventory']}
        if runtime != warm['calibration_runtime_inventory']:
            raise ValueError('actual selected runtime differs from accepted real calibration')
        return dict(runtime_inventory=runtime, artifact_sha256=artifacts)
    return verify


def load_replay_module(plan):
    replay_path = HERE / 'replay_guard.py'
    if plan['source_sha256'].get(str(replay_path)) != campaign.digest(replay_path):
        raise ValueError('bounded replay module changed before import')
    spec = importlib.util.spec_from_file_location('reviewed_ht10_warm_replay', replay_path)
    replay = importlib.util.module_from_spec(spec);spec.loader.exec_module(replay)
    return replay


def execute(plan, reviewed_hash, readiness):
    verify_plan(plan, reviewed_hash, readiness)
    principal_block.policy()
    profile = plan['activation_profile']
    phase = root_handler_adapter.make_handler_adapter(profile['sha256'], profile_path=profile['path'])
    if plan.get('compiled_controller_profile'):
        compiled_profile = plan['compiled_controller_profile']
        phase = compiled_window_adapter.make_composite(phase, compiled_profile['sha256'], profile_path=compiled_profile['path'])
    runner = campaign.finite._load_step_runner(plan['finite_plan'])
    verify = runtime_guard(plan, phase, runner)
    gate = lambda: runner.require_ready(True)
    gate();verify()
    replay = load_replay_module(plan)
    # A source-reviewed replay adapter owns all physical hashing/alias creation
    # in separately bounded children. No event bytes are read in this process.
    replay_sources = {path: plan['source_sha256'][path] for path in replay.required_sources(GATE_HELPER)}
    replay_callback = replay.make_replay_guard(plan['warm_plan'], gate=gate, verify=verify,
        gate_helper=GATE_HELPER, source_sha256=replay_sources,
        python=plan['replay_interpreter']['path'], interpreter_identity=plan['replay_interpreter'])
    parser_source = str(Path(inspect.getsourcefile(phase)).resolve())
    warm_ready = dict(schema='agc-ht10-warm-producer-readiness-v1', accepted=True,
        plan_sha256=plan['warm_plan']['plan_sha256'], source_sha256=warm_pilot.sources(),
        phase_parser_source=parser_source, phase_parser_sha256=campaign.digest(parser_source),
        phase_parser_dependencies=phase.phase_parser_dependencies, mapping_requirements=plan['mapping_requirements'])
    return warm_pilot.run_pilot(plan['warm_plan'], plan['warm_plan']['plan_sha256'], warm_ready,
        gate=gate, verify=verify, verify_replay=replay_callback, phase_parser=phase)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--input-list', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--calibration-campaign', type=Path)
    parser.add_argument('--activation-profile', type=Path, default=root_handler_adapter.PROFILE)
    parser.add_argument('--compiled-controller-profile', type=Path)
    parser.add_argument('--passes', type=int, default=2)
    parser.add_argument('--timeout', type=int, default=7200)
    parser.add_argument('--plan', type=Path)
    parser.add_argument('--readiness', type=Path)
    parser.add_argument('--reviewed-plan-sha256')
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    if args.run:
        if not (args.plan and args.readiness and args.reviewed_plan_sha256):
            parser.error('--run requires saved --plan --readiness --reviewed-plan-sha256; no inferred readiness')
        execute(campaign.read(args.plan), args.reviewed_plan_sha256, campaign.read(args.readiness))
    else:
        if not (args.input_list and args.output and args.calibration_campaign):
            parser.error('planning requires --input-list --output --calibration-campaign')
        print(campaign.json_text(build_plan(args.input_list, args.output, args.calibration_campaign,
            args.activation_profile, args.passes, args.timeout, args.compiled_controller_profile)), end='')
    return 0


if __name__ == '__main__':
    main()
