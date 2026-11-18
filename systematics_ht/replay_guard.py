"""Bounded physical-byte checks and tagged replay preparation; no event reader.

The factory has no filesystem effects or data stat/read. Only its explicit
callback may create aliases or launch the six-physical-file hashing child.
No CLI execution path is provided. ROOT/array backends are never imported.
"""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

import owned_process

HERE = Path(__file__).resolve().parent


def text(value):
    return json.dumps(value, indent=2, allow_nan=False) + '\n'


def canonical(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def read_metadata(path, limit=2097152):
    with Path(path).open('rb') as stream:
        value = stream.read(limit + 1)
    if len(value) > limit:
        raise ValueError('reviewed metadata size bound exceeded: ' + str(path))
    return value


def metadata_sha(path, limit=2097152):
    """Only small reviewed source/JSON metadata belongs in this parent helper."""
    return hashlib.sha256(read_metadata(path, limit)).hexdigest()


def interpreter_sha(path):
    """Selected interpreter binary, not event data; do not apply JSON size caps."""
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1048576), b''):
            result.update(block)
    return result.hexdigest()


def required_sources(gate_helper, replay_helper=None, hash_worker=None):
    return tuple(str(Path(path).absolute()) for path in
        (__file__, owned_process.__file__, gate_helper,
         replay_helper or HERE.parent / 'benchmarks/replay_inputs.py', hash_worker or HERE / 'input_hash_worker.py'))


def policy():
    if os.sched_getaffinity(0) != {82} or os.getpriority(os.PRIO_PROCESS, 0) < 19:
        raise RuntimeError('replay preparation requires CPU82/nice19')
    observed = subprocess.run(['ionice', '-p', str(os.getpid())], capture_output=True, text=True, check=True, timeout=10)
    if observed.stdout.strip() != 'idle':
        raise RuntimeError('replay preparation requires idle I/O priority')


def identity(value):
    return {name: getattr(value, 'st_' + name) for name in ('dev', 'ino', 'mode', 'size', 'mtime_ns', 'ctime_ns')}


def make_replay_guard(plan, *, gate, verify, gate_helper, source_sha256, interpreter_identity,
                      python=sys.executable, timeout=3600, cleanup=None,
                      process_runner=owned_process.run_owned, execution_policy=policy,
                      replay_helper=None, hash_worker=None):
    """Return the no-argument verify_replay callback for warm/principal APIs.

    First call hashes six physical files in a bounded child, then creates fresh
    exact planned aliases/manifest. Later calls preserve them and launch a fresh
    bounded physical-byte check. Failure never retries or resumes itself.
    The reviewed source map must cover exactly required_sources(); the caller's
    verify() additionally owns its selected runtime/toolchain inventory.
    """
    declaration = copy.deepcopy(plan)
    frozen_plan = canonical(declaration)
    root = Path(declaration['output'])
    manifest_path = Path(declaration['replay_manifest_path'])
    document = declaration['replay_manifest']
    files = declaration['physical_files']
    alias_root = Path(document['replay']['alias_directory'])
    if (not root.is_absolute() or root == Path('/') or manifest_path != root / 'replay-inputs.json'
            or alias_root != root / 'replay-aliases' or len(files) != 6
            or len({row['url'] for row in files}) != 6
            or any(not Path(row['url']).is_absolute() or '://' in row['url'] for row in files)):
        raise ValueError('exact six-local-file campaign-owned replay declaration required')
    raw = text(document).encode()
    manifest_sha = hashlib.sha256(raw).hexdigest()
    if manifest_sha != declaration['replay_manifest_sha256']:
        raise ValueError('planned replay raw serialization SHA differs')
    if document['total_entries'] != declaration['logical_events']:
        raise ValueError('logical replay denominator differs')
    paths = required_sources(gate_helper, replay_helper, hash_worker)
    sources = dict(source_sha256)
    if set(sources) != set(paths) or any(not Path(path).is_absolute() for path in sources):
        raise ValueError('exact explicit reviewed replay/helper source inventory required')
    gate_helper = Path(paths[2]); replay_helper = Path(paths[3]); hash_worker = Path(paths[4])
    if (not Path(python).is_absolute() or type(timeout) is not int or not 1 <= timeout <= 7200):
        raise ValueError('absolute interpreter and bounded1..7200second child timeout required')
    interpreter = copy.deepcopy(interpreter_identity)
    if (set(interpreter) != {'path', 'resolved_target', 'sha256'} or interpreter['path'] != str(python)
            or not Path(interpreter['resolved_target']).is_absolute()
            or not isinstance(interpreter['sha256'], str) or len(interpreter['sha256']) != 64):
        raise ValueError('reviewed interpreter token/resolved target/SHA identity required')
    expected_identity = canonical(dict(physical_files=files, replay_manifest=document))
    control = root / 'replay-guard'
    state_path = control / 'STATE.json'
    source_manifest = control / 'physical-inputs.json'
    physical_raw = text(dict(files=files)).encode()
    physical_sha = hashlib.sha256(physical_raw).hexdigest()
    baseline = None

    def checked_assets():
        if canonical(plan) != frozen_plan:
            raise ValueError('replay plan changed after factory creation')
        for path, sha in sources.items():
            if metadata_sha(path) != sha:
                raise ValueError('replay helper/source changed before import or child: ' + path)
        if (str(Path(python).resolve(strict=True)) != interpreter['resolved_target']
                or interpreter_sha(python) != interpreter['sha256']):
            raise ValueError('selected replay interpreter identity changed')
        if declaration.get('source_input_manifest'):
            source = Path(declaration['source_input_manifest'])
            source_raw = read_metadata(source)
            if (hashlib.sha256(source_raw).hexdigest() != declaration['source_input_manifest_sha256']
                    or json.loads(source_raw)['files'] != files):
                raise ValueError('source input manifest raw JSON/order differs')
        if source_manifest.exists() and metadata_sha(source_manifest) != physical_sha:
            raise ValueError('physical manifest raw JSON changed')
        if manifest_path.exists() and metadata_sha(manifest_path, len(raw)) != manifest_sha:
            raise ValueError('replay raw JSON changed')
        return dict(selected=verify(), replay_source_sha256=sources,
                    replay_identity_sha256=expected_identity, physical_manifest_sha256=physical_sha,
                    interpreter_identity=interpreter)

    def alias_inventory(helper):
        if root.resolve() != root or alias_root.resolve() != alias_root or alias_root.is_symlink():
            raise ValueError('campaign or alias directory escaped through symlink')
        if read_metadata(manifest_path, len(raw)) != raw:
            raise ValueError('prepared replay differs from exact planned raw JSON')
        items = helper.load_replay_items(document)
        passes = document['replay']['passes']
        expected_dirs = {'pass-%06d' % index for index in range(passes)}
        if {path.name for path in alias_root.iterdir()} != expected_dirs:
            raise ValueError('actual replay pass directory inventory differs')
        expected_names = {'input-%04d.root' % index for index in range(6)}
        for name in expected_dirs:
            directory = alias_root / name
            if directory.is_symlink() or directory.resolve() != directory or not directory.is_dir():
                raise ValueError('replay pass directory escaped through symlink')
            if {path.name for path in directory.iterdir()} != expected_names:
                raise ValueError('actual alias inventory differs')
        return [dict(url=item['url'], stat=identity(Path(item['url']).lstat())) for item in items]

    def callback():
        nonlocal baseline
        execution_policy()
        before_guard = checked_assets()
        host = gate()
        if host.get('ready') is not True or host.get('host', {}).get('accepted') is not True:
            raise owned_process.HostDeferred('replay preparation host deferred before filesystem effects')
        if root.resolve() != root:
            raise ValueError('campaign directory escaped through symlink')
        existing = state_path.exists()
        if existing:
            state = json.loads(read_metadata(state_path, 1048576 + 512 * len(document['files'])))
            if (state.get('phase') != 'complete' or state.get('accepted') is not True
                    or state.get('identity_sha256') != expected_identity or state.get('source_sha256') != sources):
                raise ValueError('existing replay guard is failed/incomplete/different; choose fresh preparation')
            if baseline is None:
                baseline = state['baseline']
        else:
            if manifest_path.exists() or alias_root.exists() or control.exists():
                raise FileExistsError('unowned preexisting replay preparation; choose fresh output')
            root.mkdir(parents=True, exist_ok=True)
            control.mkdir(exist_ok=False)
            with source_manifest.open('xb') as stream:
                stream.write(physical_raw);stream.flush();os.fsync(stream.fileno())
            state = dict(schema='agc-ht10-replay-guard-state-v1', accepted=False, phase='ready',
                         identity_sha256=expected_identity, source_sha256=sources, checks=[])
        index = len(state['checks'])
        step = control / ('check-%04d' % index)
        report_path = control / ('physical-%04d.json' % index)
        def save():
            owned_process.save(state_path, state)
        try:
            checked_assets()
            spec = importlib.util.spec_from_file_location('guarded_ht10_tagged_replay', replay_helper)
            helper = importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
            if existing:
                if alias_inventory(helper) != baseline['aliases']:
                    raise ValueError('alias stat identities changed since preparation')
            state.update(phase='hashing', accepted=False);save()
            command = ['ionice', '-c', '3', 'nice', '-n', '19', 'taskset', '-c', '82', str(python),
                       '-B', str(hash_worker), '--input-list', str(source_manifest),
                       '--manifest-sha256', physical_sha, '--gate-helper', str(gate_helper),
                       '--output', str(report_path), '--run']
            options = dict(gate=gate, verify=checked_assets)
            if cleanup is not None:
                options['cleanup'] = cleanup
            measured = process_runner(command, step, timeout, **options)
            if (measured.get('accepted') is not True or measured.get('phase') != 'complete'
                    or measured.get('returncode') != 0 or not measured.get('cleanup')):
                raise ValueError('owned bounded physical hash child did not complete/reap')
            report = json.loads(read_metadata(report_path))
            if report.get('accepted') is not True or len(report.get('files', [])) != 6:
                raise ValueError('six actual physical byte proofs required')
            physical = []
            seen = set()
            for row, declared in zip(report['files'], files):
                if (any(row.get(key) != declared[key] for key in ('url', 'bytes', 'sha256'))
                        or row.get('entries_declared') != declared['entries'] or row.get('before') != row.get('after')):
                    raise ValueError('physical hash result differs from declaration')
                observed = identity(Path(row['url']).stat())
                key = observed['dev'], observed['ino']
                if (observed != row['after'] or not stat.S_ISREG(observed['mode']) or key in seen
                        or str(Path(row['url']).resolve()) != row['url']):
                    raise ValueError('physical source identity/uniqueness/canonical path differs')
                seen.add(key);physical.append(dict(url=row['url'], stat=observed))
            if existing and physical != baseline['physical']:
                raise ValueError('physical source stat identities changed since preparation')
            if not existing:
                actual = helper.create_replay_inputs(dict(files=files), document['replay']['passes'], alias_root)
                if actual != document or text(actual).encode() != raw:
                    raise ValueError('created replay differs from exact planned declaration/order')
                with manifest_path.open('xb') as stream:
                    stream.write(raw);stream.flush();os.fsync(stream.fileno())
            aliases = alias_inventory(helper)
            if existing and aliases != baseline['aliases']:
                raise ValueError('alias identities changed during physical check')
            baseline = dict(physical=physical, aliases=aliases)
            if checked_assets() != before_guard:
                raise ValueError('selected source/runtime guard changed during replay preparation')
            proof = dict(schema='agc-ht10-tagged-replay-proof-v1', accepted=True,
                manifest_path=str(manifest_path), manifest_sha256=manifest_sha, actual_aliases_verified=True,
                physical_bytes_verified=True, identity_sha256=expected_identity,
                report=str(report_path), report_sha256=metadata_sha(report_path),
                owned_step=str(step / 'state.json'), owned_step_sha256=metadata_sha(step / 'state.json'),
                physical_manifest_sha256=physical_sha, physical_files_hashed=6,
                interpreter_identity=interpreter,
                scope='six physical files hashed in owned bounded child; alias/stat checks outside timing; declared entries not ROOT inspected')
            proof_path = control / ('proof-%04d.json' % index)
            with proof_path.open('x') as stream:
                stream.write(text(proof));stream.flush();os.fsync(stream.fileno())
            proof.update(proof_path=str(proof_path), proof_sha256=metadata_sha(proof_path))
            state['checks'].append(proof)
            state.update(phase='complete', accepted=True, baseline=baseline);save()
            return proof
        except BaseException as error:
            state.update(phase='failed', accepted=False, error=repr(error));save()
            raise

    return callback
