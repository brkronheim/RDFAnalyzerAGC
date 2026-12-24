"""Serial worker launcher with sampled Linux process-tree RSS and reaped CPU.

RSS sums include shared pages in each process; this is not unique physical memory.
The default 50 ms samples can miss short peaks. Long runs can request slower
sampling and a streamed JSONL trace; no samples accumulate in memory. No
system-wide resource settings change.
"""
from contextlib import ExitStack
import json
import os
import math
from pathlib import Path
import signal
import subprocess
import time

# A one-second trace covers over a day before this cap. RSS/CPU monitoring
# continues after the trace fills; the returned diagnostics expose truncation.
_MAX_RESOURCE_SAMPLES = 100_000


def process_tree_rss(pid):
    pending, visited, rss, processes = [pid], set(), 0, 0
    while pending:
        current = pending.pop()
        if current in visited:
            continue
        visited.add(current)
        try:
            status = Path(f"/proc/{current}/status").read_text().splitlines()
            for line in status:
                if line.startswith("VmRSS:"):
                    rss += int(line.split()[1]) * 1024
                    processes += 1
            # A process can launch children from a non-main thread.
            for thread in Path(f"/proc/{current}/task").iterdir():
                pending.extend(map(int, (thread / "children").read_text().split()))
        except (FileNotFoundError, ProcessLookupError):
            continue
    return rss, processes


def process_tree_libraries(pid, names):
    """Observe named loaded libraries in the worker and all current descendants.

    This includes a native child of a Python orchestration worker. It remains a
    sampled observation and cannot establish libraries of already exited helpers.
    """
    pending, visited, result = [pid], set(), set()
    while pending:
        current = pending.pop()
        if current in visited:
            continue
        visited.add(current)
        try:
            for line in Path(f'/proc/{current}/maps').read_text().splitlines():
                fields = line.split()
                if len(fields) >= 6 and any(name in fields[-1] for name in names):
                    result.add(fields[-1])
            for thread in Path(f'/proc/{current}/task').iterdir():
                pending.extend(map(int, (thread/'children').read_text().split()))
        except (FileNotFoundError, ProcessLookupError):
            continue
    return result


def _cpu_ids(value):
    result=set()
    for item in value.split(','):
        if '-' in item:
            low,high=map(int,item.split('-'));result.update(range(low,high+1))
        else:result.add(int(item))
    return result


def _cpu_snapshot(cpus):
    result={}
    for line in Path('/proc/stat').read_text().splitlines():
        fields=line.split()
        if fields[0].startswith('cpu') and fields[0]!='cpu':
            cpu=int(fields[0][3:])
            if cpu in cpus:result[cpu]=list(map(int,fields[1:9]))
    return result


def _cpu_context(cpu_list):
    if cpu_list is None:return None
    try:
        requested=_cpu_ids(cpu_list);siblings={}
        for cpu in requested:
            path=Path(f'/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list')
            siblings[cpu]=sorted(_cpu_ids(path.read_text().strip())-requested) if path.exists() else []
        observed=requested|{cpu for values in siblings.values() for cpu in values}
        return {'requested':sorted(requested),'smt_siblings':siblings,'before':_cpu_snapshot(observed),'observed':observed}
    except (OSError,ValueError):return None


def _descendant_identities(pid):
    """Snapshot current owned descendants before terminating their parent.

    A native child may have created its own session. Start tokens prevent a
    subsequently reused PID from being signalled during bounded cleanup.
    """
    pending, result, visited = [pid], {}, set()
    while pending:
        current = pending.pop()
        if current in visited:
            continue
        visited.add(current)
        try:
            fields = Path(f'/proc/{current}/stat').read_text().rsplit(')', 1)[1].split()
            if current != pid:
                result[current] = fields[19]
            for thread in Path(f'/proc/{current}/task').iterdir():
                pending.extend(map(int, (thread/'children').read_text().split()))
        except (FileNotFoundError, ProcessLookupError):
            continue
    return result


def _signal_descendants(identities, requested_signal):
    for pid, start_token in identities.items():
        try:
            fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
            if fields[19] == start_token and fields[0] != 'Z':
                os.kill(pid, requested_signal)
        except (FileNotFoundError, ProcessLookupError):
            pass



def _reap_after_signal(process, timeout):
    """Retain this worker's wait4 usage even when cleanup follows a timeout."""
    deadline = time.monotonic() + timeout
    while True:
        pid, status, usage = os.wait4(process.pid, os.WNOHANG)
        if pid:
            process.returncode = os.waitstatus_to_exitcode(status)
            return usage
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(.05, remaining))
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    _, status, usage = os.wait4(process.pid, 0)
    process.returncode = os.waitstatus_to_exitcode(status)
    return usage


def run_monitored(command, directory, env, timeout, *, cpu_list=None, library_directory=None, max_rss_mib=None,
                  sample_interval_s=.05, sample_log=False):
    if isinstance(sample_interval_s, bool) or not isinstance(sample_interval_s, (int, float)) or not math.isfinite(sample_interval_s) or not .05 <= sample_interval_s <= 10:
        raise ValueError('sample interval must be finite and between 0.05 and 10 seconds')
    if type(sample_log) is not bool:
        raise ValueError('sample_log must be a boolean')
    if max_rss_mib is not None and (not math.isfinite(max_rss_mib) or max_rss_mib<=0):
        raise ValueError('RSS limit must be finite and positive')
    directory = Path(directory)
    monitor_started = time.thread_time()
    cpu_context=_cpu_context(cpu_list)
    started = time.perf_counter()
    peak, max_processes, sample_count, logged_samples = 0, 0, 0, 0
    loaded_libraries=set()
    sample_path = directory / 'resource-samples.jsonl' if sample_log else None
    # Preserve the default mapping scan cadence. Explicit slower sampling scans
    # libraries no more often than once per second, plus initial/final attempts.
    library_interval = .05 if sample_interval_s == .05 else max(1., sample_interval_s)
    last_library_scan = float('-inf')
    with ExitStack() as files:
        samples = files.enter_context(sample_path.open('x')) if sample_log else None
        stdout = files.enter_context((directory / "stdout.log").open("w"))
        stderr = files.enter_context((directory / "stderr.log").open("w"))
        process = subprocess.Popen(command, env=env, stdout=stdout, stderr=stderr, start_new_session=True)
        failure = None
        try:
            if library_directory is not None:
                loaded_libraries.update(process_tree_libraries(process.pid,
                    ('libRDFXrdAdaptor.so', 'libonnxruntime.so')))
                last_library_scan = time.perf_counter()
            while True:
                # Per-child usage remains attributable when several workers
                # are reaped concurrently by this Python process.
                pid, status, usage = os.wait4(process.pid, os.WNOHANG)
                if pid:
                    process.returncode = os.waitstatus_to_exitcode(status)
                    break
                rss, count = process_tree_rss(process.pid)
                sample_count += 1
                peak, max_processes = max(peak, rss), max(max_processes, count)
                now = time.perf_counter()
                if samples is not None and logged_samples < _MAX_RESOURCE_SAMPLES:
                    row = {'elapsed_s': now-started, 'tree_rss_mib': rss/(1024*1024), 'process_count': count,
                           'loadavg': list(os.getloadavg())}
                    if cpu_context:
                        row['host_cpu_ticks'] = _cpu_snapshot(cpu_context['observed'])
                    samples.write(json.dumps(row, separators=(',', ':'))+'\n')
                    samples.flush()
                    logged_samples += 1
                if max_rss_mib is not None and rss>max_rss_mib*1024*1024:
                    raise RuntimeError(f'worker process-tree RSS exceeded {max_rss_mib} MiB')
                if library_directory is not None and now-last_library_scan >= library_interval:
                    loaded_libraries.update(process_tree_libraries(process.pid,
                        ('libRDFXrdAdaptor.so', 'libonnxruntime.so')))
                    last_library_scan = now
                if time.perf_counter() - started > timeout:
                    raise subprocess.TimeoutExpired(command, timeout)
                # Retain the polling timing definition; slower sampling must
                # still observe the configured timeout promptly.
                remaining = timeout-(time.perf_counter()-started)
                time.sleep(min(sample_interval_s, max(0., remaining)))
            if process.returncode:
                raise subprocess.CalledProcessError(process.returncode, command)
        except BaseException as error:
            failure = error
            raise
        finally:
            try:
                if library_directory is not None:
                    loaded_libraries.update(process_tree_libraries(process.pid,
                        ('libRDFXrdAdaptor.so', 'libonnxruntime.so')))
            finally:
                descendants = _descendant_identities(process.pid)
                # Also clean up separately sessioned native children on timeout.
                _signal_descendants(descendants, signal.SIGTERM)
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                if process.returncode is None:
                    usage = _reap_after_signal(process, 5)
                _signal_descendants(descendants, signal.SIGKILL)
                if failure is not None:
                    failure.aggregate_cpu_s = usage.ru_utime + usage.ru_stime
                    failure.worker_wall_s = time.perf_counter() - started
    result={"wall_s": time.perf_counter() - started,
            "aggregate_cpu_s": usage.ru_utime + usage.ru_stime,
            "cpu_accounting": "wait4 for this worker and its reaped descendants",
            "voluntary_context_switches": usage.ru_nvcsw,
            "involuntary_context_switches": usage.ru_nivcsw,
            "sampled_tree_peak_rss_mib": peak / (1024 * 1024),
            "sampled_max_processes": max_processes,
            "memory_definition": f"{sample_interval_s*1000:g} ms sampled sum of worker and descendant RSS; shared pages counted per process",
            "sample_count": sample_count,
            "sample_interval_s": sample_interval_s,
            "resource_sample_log": str(sample_path.absolute()) if sample_path is not None else None,
            "resource_sample_log_records": logged_samples,
            "resource_sample_log_limit": _MAX_RESOURCE_SAMPLES if sample_log else None,
            "resource_sample_log_truncated": sample_log and sample_count > logged_samples,
            "library_sample_interval_s": library_interval if library_directory is not None else None}
    if library_directory is not None:
        result['observed_project_libraries']=sorted(loaded_libraries)
        root=str(Path(library_directory).absolute())+os.sep
        if any(not path.startswith(root) for path in loaded_libraries):
            raise RuntimeError('worker loaded a project library outside the frozen runtime: '+str(sorted(loaded_libraries)))
    if max_rss_mib is not None:result['rss_limit_mib']=max_rss_mib
    if cpu_context:
        after_cpu=_cpu_snapshot(cpu_context.pop('observed'));before_cpu=cpu_context.pop('before')
        busy={}
        for cpu,values in after_cpu.items():
            if cpu not in before_cpu:continue
            delta=[b-a for a,b in zip(before_cpu[cpu],values)]
            busy[str(cpu)]=100.*(sum(delta)-delta[3]-delta[4])/max(1,sum(delta))
        result['host_cpu_observation']={**cpu_context,'busy_percent':busy,
            'definition':'host /proc/stat busy fraction across the whole worker; sibling activity is not exclusive to this benchmark'}
    result['monitor_cpu_s'] = time.thread_time()-monitor_started
    return result
