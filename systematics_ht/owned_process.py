"""Private stdlib process instrumentation for a future HT10 executor.

This module has no command-line launch mode and does not run an analysis. Its
explicit API records whole-process wall time, sampled RSS and bounded cleanup.
Callers supply the accepted frozen host/source/runtime guards and may reuse the
existing guarded runner's reap_owned_group callback. Semantic HT10 acceptance
and ROOT phase qualification remain separate required steps.
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import time


class HostDeferred(RuntimeError):
    """No child was launched because the prelaunch host gate deferred."""


def save(path, document):
    path = Path(path)
    pending = path.with_name(path.name + '.pending')
    with pending.open('w') as stream:
        json.dump(document, stream, indent=2, allow_nan=False)
        stream.write('\n');stream.flush();os.fsync(stream.fileno())
    os.replace(pending, path)


def sample_tree(root_pid, known=None):
    """Linux procfs sampled live RSS, scoped to the owned process group only.

    This is an observed sampled maximum, not an exact continuous-time maximum.
    Missing procfs is explicit and prevents an eventual metrics-qualified HT10
    acceptance; portable dummy process tests may inject another observer.
    """
    pending = [root_pid, *(known or ())]
    seen = set()
    resident_kib = 0
    observed = []
    while pending:
        pid = pending.pop()
        if pid in seen:
            continue
        seen.add(pid)
        try:
            if os.getpgid(pid) != root_pid:
                continue
            root = Path('/proc') / str(pid)
            status = root.joinpath('status').read_text()
            children = root.joinpath('task', str(pid), 'children').read_text().split()
            pending.extend(int(value) for value in children)
            rss = next((line.split()[1] for line in status.splitlines() if line.startswith('VmRSS:')), None)
            if rss is not None:
                resident_kib += int(rss);observed.append(pid)
        except (FileNotFoundError, ProcessLookupError, PermissionError, StopIteration):
            continue
    return dict(available=bool(observed), resident_kib=resident_kib, pids=observed,
        scope='sum of observed live owned-group RSS at sample; not continuous maximum or PSS')


def map_sampler(selected_paths):
    """Optionally observe selected mapped artifacts per owned PID/executable.

    Hashes belong in separate pre/post asset guards; none are read during work.
    This proves observed mappings only, not every loaded library or all instants.
    """
    selected = {str(Path(path).resolve()) for path in selected_paths}
    if not selected or any(not Path(path).is_absolute() for path in selected_paths):
        raise ValueError('explicit absolute selected mapping paths required')
    seen = {}
    def observe(pid, known):
        result = sample_tree(pid, known)
        for child in result['pids']:
            try:
                directory = Path('/proc') / str(child)
                executable = str(directory.joinpath('exe').resolve(strict=True))
                key = str(child) + ':' + executable
                record = seen.setdefault(key, dict(pid=child, executable=executable, paths=[]))
                if selected.issubset(record['paths']):
                    continue
                paths = set(record['paths'])
                for line in directory.joinpath('maps').read_text().splitlines():
                    fields = line.split(None, 5)
                    if len(fields) == 6 and fields[5] in selected:
                        paths.add(fields[5])
                record['paths'] = sorted(paths)
            except (FileNotFoundError, ProcessLookupError, PermissionError):
                continue
        result['selected_mappings_seen'] = list(seen.values())
        return result
    return observe


def reap_group(child, grace=1.):
    """Terminate only the child's private group and reap its session leader."""
    record = dict(scope='owned session only', process_group=child.pid, sigterm_sent=False, sigkill_sent=False)
    try:
        os.killpg(child.pid, signal.SIGTERM);record['sigterm_sent'] = True
    except ProcessLookupError:
        child.wait();return record
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline:
        child.poll()
        try:
            os.killpg(child.pid, 0)
        except ProcessLookupError:
            break
        time.sleep(.02)
    try:
        os.killpg(child.pid, signal.SIGKILL);record['sigkill_sent'] = True
    except ProcessLookupError:
        pass
    child.wait(timeout=grace)
    return record


def run_owned(command, work, timeout, *, gate, verify, cleanup=reap_group,
              sampler=sample_tree, interval=.1, env=None):
    """Run one explicit process behind supplied guards; never infer physics success.

    Timing starts immediately before Popen and stops after owned-group cleanup.
    Prelaunch host/assets and post-exit asset checks are outside that interval.
    The timeout bounds leader wait; cleanup has its own explicit bounded policy.
    On cancellation or failure state/logs survive and no process is retried.
    """
    if (type(timeout) not in (int, float) or not 0 < timeout <= 7200
            or type(interval) not in (int, float) or not .01 <= interval <= 1):
        raise ValueError('positive bounded timeout and10..1000ms observation interval required')
    if not command or not all(type(value) is str and value for value in command):
        raise ValueError('explicit nonempty argv list required')
    work = Path(work)
    if work.exists():
        raise FileExistsError('owned step evidence must be fresh')
    try:
        host = gate()
    except RuntimeError as error:
        raise HostDeferred('prelaunch host gate deferred: ' + repr(error)) from error
    if host.get('ready') is not True or host.get('host', {}).get('accepted') is not True:
        raise HostDeferred('host deferred before child launch')
    before = verify()
    work.mkdir(parents=True, exist_ok=False)
    record = dict(accepted=False, semantic_acceptance=False, phase='starting', command=command,
        host_gate=host, guard_before=before, timeout_s=timeout, sample_interval_s=interval,
        peak_observed_tree_rss_kib=0, rss_observed=False,
        clock_scope='Popen launch through owned group cleanup; excludes prelaunch guards and post-exit asset verification',
        rss_scope='observed sampled owned-group RSS maximum; not continuous maximum or PSS')
    path = work / 'state.json'
    save(path, record)
    child = None
    started = None
    known = set()
    def interrupted(signum, frame):
        raise InterruptedError('owned step interrupted by signal ' + str(signum))
    watched = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
    old = {name: signal.signal(name, interrupted) for name in watched}
    try:
        with (work / 'stdout.log').open('x') as stdout, (work / 'stderr.log').open('x') as stderr:
            started = time.monotonic()
            child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                start_new_session=True, env=env)
            try:
                # Any failure after successful Popen, including durable state
                # writes, must reach owned cleanup before leaving this scope.
                record.update(phase='running', pid=child.pid, process_group=child.pid)
                save(path, record)
                while True:
                    sample = sampler(child.pid, known)
                    if 'selected_mappings_seen' in sample:
                        record['selected_mappings_seen'] = sample['selected_mappings_seen']
                    if sample.get('available'):
                        record['rss_observed'] = True
                        record['peak_observed_tree_rss_kib'] = max(record['peak_observed_tree_rss_kib'], sample['resident_kib'])
                        known.update(sample.get('pids', ()))
                    remaining = timeout - (time.monotonic() - started)
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired(command, timeout)
                    try:
                        code = child.wait(timeout=min(interval, remaining))
                        break
                    except subprocess.TimeoutExpired:
                        continue
                if code != 0:
                    raise RuntimeError('owned process returned ' + str(code))
            finally:
                # A second signal cannot bypass the bounded owned cleanup.
                for name in watched:
                    signal.signal(name, signal.SIG_IGN)
                record['cleanup'] = cleanup(child)
                record['process_wall_s'] = time.monotonic() - started
                record['returncode'] = child.returncode
            after = verify()
            record['guard_after'] = after
            if before != after:
                raise ValueError('selected source/runtime guard changed during worker')
            record.update(phase='complete', accepted=True)
            return record
    except BaseException as error:
        record.update(phase='failed', error=repr(error))
        raise
    finally:
        try:
            save(path, record)
        finally:
            for name, handler in old.items():
                signal.signal(name, handler)
