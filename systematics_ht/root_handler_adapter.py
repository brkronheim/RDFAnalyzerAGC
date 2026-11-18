"""Private exact-target activation/clock adapter for accepted RLogEntry controls.

Only stdlib metadata/log work occurs here. The profile currently accepts core
and bare tiny controls; it does not grant readiness to other native targets or
establish a zero-overhead/timing claim. Never set LD_PRELOAD on the launcher.
"""
import importlib.util
import os
import hashlib
import json
from pathlib import Path

import sustained_campaign as campaign

REPO = Path(os.environ.get('RDF_AGC_REPO_ROOT', Path(__file__).resolve().parents[3])).resolve()
PROFILE = REPO / 'benchmarks/ux_root_phase_logging_20261108/ACTIVATION_PROFILE.json'
PREFIX = 'RDF_BENCH_ROOT_PHASE_'
METADATA_LIMIT = 2 * 1024 * 1024


def metadata_bytes(path):
    with Path(path).open('rb') as stream:
        value = stream.read(METADATA_LIMIT + 1)
    if len(value) > METADATA_LIMIT:
        raise ValueError('handler JSON/source metadata size bound exceeded')
    return value


def metadata_sha(path):
    return hashlib.sha256(metadata_bytes(path)).hexdigest()


def read_metadata(path):
    return json.loads(metadata_bytes(path))


def make_handler_adapter(expected_profile_sha256, *, profile_path=PROFILE):
    path = Path(profile_path).resolve()
    if metadata_sha(path) != expected_profile_sha256:
        raise ValueError('reviewed handler activation profile changed')
    record = read_metadata(path)
    if (record.get('schema') != 'rdf-root-phase-activation-profile-v1'
            or record.get('accepted_for_tiny_controls') is not True
            or record.get('root_version') != '6.40.04'
            or record.get('parser', {}).get('schema') != 'rdf-root-rlogentry-loop-clock-v1'
            or record.get('timed_workers_ld_debug') is not False):
        raise ValueError('accepted exact-version target handler profile required')
    dependencies = {str(path): expected_profile_sha256}
    for item in [record['parser'], record['source_plan'], *record['correctness_proofs'].values()]:
        if not Path(item['path']).is_absolute() or metadata_sha(item['path']) != item['sha256']:
            raise ValueError('handler parser/control/source-plan identity differs')
        dependencies[item['path']] = item['sha256']
    targets = record.get('accepted_native_targets', {})
    for backend, target in targets.items():
        controller = target.get('controller_profile')
        if controller:
            if not Path(controller['path']).is_absolute() or metadata_sha(controller['path']) != controller['sha256']:
                raise ValueError('accepted distinct controller profile identity differs')
            dependencies[controller['path']] = controller['sha256']
        extra = target.get('extra_source_sha256', {})
        for item, sha in extra.items():
            if not Path(item).is_absolute() or metadata_sha(item) != sha:
                raise ValueError('accepted target companion source identity differs')
            dependencies[item] = sha
        for directory in target.get('pythonpath_append', []):
            if (not Path(directory).is_absolute() or any(value in directory for value in (os.pathsep, '\n', '\r', '\0'))
                    or not any(str(Path(item).parent) == directory for item in extra)):
                raise ValueError('every accepted companion directory requires explicit source byte identities')
        for name in ('fixture-', 'replay-'):
            proof = read_metadata(record['correctness_proofs'][name + backend]['path'])
            if (proof.get('accepted') is not True or proof.get('comparison', {}).get('equal') is not True
                    or proof.get('event_loops') != 1 or not Path(target['path']).is_absolute()):
                raise ValueError('full fixture/replay correctness controls required for each native target')
    parser_path = Path(record['parser']['path'])
    spec = importlib.util.spec_from_file_location('frozen_ht10_root_handler_clock', parser_path)
    parser = importlib.util.module_from_spec(spec);spec.loader.exec_module(parser)
    libraries = {item['path']: item['sha256'] for item in record['libraries'].values()}
    selected = dict(libraries);selected[record['shim']['path']] = record['shim']['sha256']

    def metadata_guard():
        if any(metadata_sha(item) != sha for item, sha in dependencies.items()):
            raise ValueError('handler activation/parser/control metadata drift')

    def requirement(backend):
        metadata_guard()
        if backend not in targets:
            raise ValueError('handler profile has no accepted fixture/replay controls for ' + backend)
        target = targets[backend]
        return dict(executable=target['path'], executable_sha256=target['sha256'], artifacts_sha256=dict(selected),
            command_token=target.get('command_token', target['path']),
            command_token_sha256=target['sha256'],
            source_artifacts_sha256=target.get('extra_source_sha256', {}), pythonpath_append=target.get('pythonpath_append', []),
            activation_mode=target.get('activation_mode', 'direct-target-late-env-v1'))

    def command_shape(command, backend):
        target = requirement(backend)
        if target['activation_mode'] != 'direct-target-late-env-v1':
            raise ValueError('distinct late-child compiled controller required; generic direct activation is unsupported')
        command = list(command)
        executable = target['executable']
        token = target['command_token']
        if not Path(token).is_absolute() or command.count(token) != 1:
            raise ValueError('exact accepted final executable token required; no controller/global preload')
        position = command.index(token)
        if any('LD_PRELOAD=' in item or 'RDF_BENCH_ROOT_PHASE_EXE=' in item or 'LD_DEBUG=' in item for item in command):
            raise ValueError('existing preload/handler/debug activation is ambiguous')
        if command[0] in ('sh', 'bash') and len(command) > 1 and command[1] in ('-c', '-lc'):
            raise ValueError('shell source strings are unsupported')
        if target['pythonpath_append'] and len([item for item in command[:position] if item.startswith('PYTHONPATH=')]) != 1:
            raise ValueError('accepted replay companion requires exactly one existing PYTHONPATH prefix token')
        return target, position

    def activate(command, backend):
        target, position = command_shape(command, backend)
        command = list(command)
        executable, token = target['executable'], target['command_token']
        if (str(Path(token).resolve(strict=True)) != executable
                or campaign.digest(token) != target['executable_sha256']):
            raise ValueError('explicit original command token must resolve to the accepted actual executable identity')
        for item, sha in {**target['artifacts_sha256'], executable: target['executable_sha256']}.items():
            if campaign.digest(item) != sha:
                raise ValueError('handler/native selected artifact bytes differ')
        if target['pythonpath_append']:
            index = next(index for index, value in enumerate(command[:position]) if value.startswith('PYTHONPATH='))
            paths = command[index].split('=', 1)[1].split(os.pathsep)
            paths.extend(path for path in target['pythonpath_append'] if path not in paths)
            command[index] = 'PYTHONPATH=' + os.pathsep.join(paths)
        return command[:position] + ['env', 'LD_PRELOAD=' + record['shim']['path'],
            'RDF_BENCH_ROOT_PHASE_EXE=' + executable] + command[position:]

    def phase(result, row, stdout, stderr, identity, owned_evidence):
        target = requirement(row['backend'])
        if (result.get('counts', {}).get('input') != identity['entries']
                or type(result.get('event_loops')) is not int or result['event_loops'] != 1
                or owned_evidence.get('accepted') is not True):
            raise ValueError('owned full-input one-loop native proof required')
        pids = {item['pid'] for item in owned_evidence.get('selected_mappings_seen', [])
            if type(item.get('pid')) is int and item['pid'] > 0
            and item.get('executable') == target['executable']
            and set(target['artifacts_sha256']).issubset(item.get('paths', []))}
        if len(pids) != 1:
            raise ValueError('one actual owned accepted-target PID with shim/ROOT mappings required')
        log = Path(row['result']).with_suffix('.native.log') if target['activation_mode'] in (
            'compiled-bamboo-late-child-driver-v1', 'compiled-bamboo-external-replay-proof-late-child-v1') else Path(stderr)
        for other in (Path(stdout), Path(stderr)):
            if other != log and PREFIX in other.read_text():
                raise ValueError('handler phase record outside selected native stream')
        parsed = parser.parse_handler_log(log.read_text(), record['root_version'], pids.pop())
        return dict(schema='agc-ht10-root-loop-clock-v1', accepted=True,
            scope='accepted target/control and owned PID/map/log wrapper; full physics/window guards remain separate',
            input_manifest_sha256=identity['sha256'], processed_entries=identity['entries'], loop_count=parsed['loop_count'],
            native_pid=parsed['native_pid'], event_loop_s=parsed['event_loop_s'], event_loop_cpu_s=parsed['event_loop_cpu_s'],
            duration_guard_lower_bound_s=parsed['duration_guard_lower_bound_s'], duration_guard_margin_s=parsed['duration_guard_margin_s'],
            clock_source=parsed['clock_source'], root_version=record['root_version'], log_sha256={str(log): campaign.digest(log)},
            parser_dependencies_sha256=dependencies, parsed_clock=parsed,
            activation_profile_sha256=expected_profile_sha256, instrumentation='explicit target-scoped benchmark handler')
    phase.phase_root_libraries = libraries
    phase.phase_parser_dependencies = dependencies
    phase.requires_owned_evidence = True
    phase.native_requirement = requirement
    phase.prepare_command = activate
    phase.validate_command = command_shape
    return phase
