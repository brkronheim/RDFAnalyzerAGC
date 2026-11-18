"""Compose accepted direct handlers with a distinct compiled late-child driver.

No profile is inferred from a source candidate. A matching actual-controller
correctness profile and fresh external replay proof are required before argv
dispatch. The controller receives no LD_PRELOAD; it instruments only its child.
"""
from pathlib import Path
import hashlib
import json

import sustained_campaign as campaign

MODE = 'compiled-bamboo-external-replay-proof-late-child-v1'
METADATA_LIMIT = 2 * 1024 * 1024
MANIFEST_LIMIT = 128 * 1024 * 1024


def metadata_bytes(path, limit=None):
    limit = METADATA_LIMIT if limit is None else limit
    with Path(path).open('rb') as stream:
        value = stream.read(limit + 1)
    if len(value) > limit:
        raise ValueError('compiled adapter JSON/source metadata bound exceeded')
    return value


def metadata_sha(path, limit=None):
    return hashlib.sha256(metadata_bytes(path, limit)).hexdigest()


def read_metadata(path):
    return json.loads(metadata_bytes(path))


def make_composite(direct, expected_sha256, *, profile_path):
    path = Path(profile_path).resolve()
    if metadata_sha(path) != expected_sha256:
        raise ValueError('reviewed compiled-window controller profile changed')
    record = read_metadata(path)
    if (record.get('schema') != 'rdf-compiled-bamboo-window-activation-profile-v1'
            or record.get('activation_mode') != MODE or record.get('accepted_for_tiny_controls') is not True
            or record.get('accepted_for_timing') is not False):
        raise ValueError('actual accepted distinct compiled controller controls required')
    dependencies = dict(direct.phase_parser_dependencies)
    dependencies[str(Path(__file__).resolve())] = metadata_sha(__file__)
    dependencies[str(path)] = expected_sha256
    for item in [record['controller'], record['source_inventory'], record['base_activation_profile'],
            *record['correctness_proofs'].values()]:
        if not Path(item['path']).is_absolute() or metadata_sha(item['path']) != item['sha256']:
            raise ValueError('compiled controller/source/control metadata drift')
        dependencies[item['path']] = item['sha256']
    if set(record['correctness_proofs']) != {'fixture', 'replay'}:
        raise ValueError('both actual distinct-controller correctness controls required')
    for item in record['correctness_proofs'].values():
        proof = read_metadata(item['path'])
        if proof.get('accepted') is not True or proof.get('comparison', {}).get('equal') is not True or proof.get('event_loops') != 1:
            raise ValueError('complete one-loop compiled controller oracle proof required')
    for item, sha in record.get('extra_source_sha256', {}).items():
        if not Path(item).is_absolute() or metadata_sha(item) != sha:
            raise ValueError('compiled controller companion source changed')
        dependencies[item] = sha
    original = direct.native_requirement('bamboo-compiled')
    if record['native_target'] != dict(path=original['executable'], sha256=original['executable_sha256']):
        raise ValueError('compiled controller must reuse exact accepted native executable')
    interpreter = record['controller_interpreter']
    selected = dict(original)
    selected.update(activation_mode=MODE, command_token=interpreter['command_token'],
        command_token_sha256=interpreter['sha256'],
        source_artifacts_sha256={**original.get('source_artifacts_sha256', {}), **record.get('extra_source_sha256', {}),
            record['controller']['path']: record['controller']['sha256'], interpreter['command_token']: interpreter['sha256']})
    external = None

    def assets():
        if any(metadata_sha(item) != sha for item, sha in dependencies.items()):
            raise ValueError('compiled window adapter/profile/source/control changed')
        if (not Path(interpreter['command_token']).is_absolute()
                or str(Path(interpreter['command_token']).resolve(strict=True)) != interpreter['path']
                or campaign.digest(interpreter['command_token']) != interpreter['sha256']):
            raise ValueError('original compiled controller interpreter identity changed')

    def requirement(backend):
        assets()
        return dict(selected) if backend == 'bamboo-compiled' else direct.native_requirement(backend)

    def shape(command, backend):
        if backend != 'bamboo-compiled':
            return direct.validate_command(command, backend)
        assets()
        command = list(command)
        token = interpreter['command_token']
        if (token not in command or '--manifest' not in command or '--build-dir' not in command
                or command[command.index('--manifest') + 1] != record['source_inventory']['path']
                or command[command.index('--build-dir') + 1] != record['build_dir']
                or any(value.startswith(('LD_PRELOAD=', 'LD_DEBUG=', 'RDF_BENCH_ROOT_PHASE_EXE=')) for value in command)):
            raise ValueError('accepted original compiled wrapper/resource/build envelope required')
        return selected, command.index(token)

    def bind_replay(proof):
        nonlocal external
        assets()
        actual = read_metadata(proof['proof_path'])
        if (proof.get('accepted') is not True or metadata_sha(proof['proof_path']) != proof.get('proof_sha256')
                or actual.get('schema') != 'agc-ht10-tagged-replay-proof-v1' or actual.get('accepted') is not True
                or actual.get('identity_sha256') != proof.get('identity_sha256')
                or actual.get('manifest_sha256') != proof.get('manifest_sha256')
                or actual.get('actual_aliases_verified') is not True or actual.get('physical_bytes_verified') is not True):
            raise ValueError('fresh immutable bounded external replay proof required')
        external = dict(path=proof['proof_path'], sha256=proof['proof_sha256'], identity=proof['identity_sha256'],
            manifest_path=actual['manifest_path'], manifest_sha256=actual['manifest_sha256'])

    def activate(command, backend):
        if backend != 'bamboo-compiled':
            return direct.prepare_command(command, backend)
        _, position = shape(command, backend)
        if not external or metadata_sha(external['path']) != external['sha256']:
            raise ValueError('accepted bounded replay proof must precede compiled dispatch')
        command = list(command)
        def option(name):
            if command.count(name) != 1:
                raise ValueError('exact original compiled option required: ' + name)
            return command[command.index(name) + 1]
        if option('--input-list') != external['manifest_path'] or metadata_sha(external['manifest_path'], MANIFEST_LIMIT) != external['manifest_sha256']:
            raise ValueError('compiled worker replay manifest differs from bounded proof')
        return command[:position] + ['env', 'RDF_AGC_HT10_GUARDED_STEP=true', interpreter['command_token'], '-B', record['controller']['path'],
            '--source-inventory', record['source_inventory']['path'], '--source-inventory-sha256', record['source_inventory']['sha256'],
            '--profile', record['base_activation_profile']['path'], '--profile-sha256', record['base_activation_profile']['sha256'],
            '--build-dir', record['build_dir'], '--input-list', external['manifest_path'], '--output', option('--output'),
            '--input-proof', external['path'], '--input-proof-sha256', external['sha256'], '--input-identity-sha256', external['identity'],
            '--timeout', '7200', '--execute']

    def phase(result, row, stdout, stderr, identity, owned_evidence):
        assets()
        parsed = direct(result, row, stdout, stderr, identity, owned_evidence)
        if row['backend'] == 'bamboo-compiled':
            if (not external or result.get('input_proof_sha256') != external['sha256']
                    or result.get('input_identity_sha256') != external['identity']
                    or result.get('original_base_runtime_closure_unchanged') is not True
                    or result.get('instrumentation_native_pid') != parsed['native_pid']
                    or result.get('instrumentation_profile_sha256') != record['base_activation_profile']['sha256']
                    or result.get('instrumentation_native_log_sha256') not in parsed['log_sha256'].values()):
                raise ValueError('actual compiled result lacks the accepted external proof/base-closure lifecycle')
            parsed['compiled_controller_profile_sha256'] = expected_sha256
            parsed['setup_scope'] = 'distinct stdlib controller prelaunch; original Python setup comparison unavailable'
        return parsed
    phase.phase_root_libraries = direct.phase_root_libraries
    phase.phase_parser_dependencies = dependencies
    phase.requires_owned_evidence = True
    phase.native_requirement = requirement
    phase.prepare_command = activate
    phase.validate_command = shape
    phase.bind_replay_proof = bind_replay
    return phase
