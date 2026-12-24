"""Stdlib-only owned-child contracts for sustained benchmark monitoring."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'benchmarks'))
import process_metrics


class ProcessMetricsTests(unittest.TestCase):
    def run_child(self, directory, **options):
        return process_metrics.run_monitored(
            [sys.executable, '-c', 'import time; print("owned child"); time.sleep(.22)'],
            directory, os.environ.copy(), 5, **options)

    def test_default_retains_interval_and_has_no_trace(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            result = self.run_child(directory)
            self.assertEqual(result['sample_interval_s'], .05)
            self.assertEqual(result['memory_definition'], '50 ms sampled sum of worker and descendant RSS; shared pages counted per process')
            self.assertIsNone(result['resource_sample_log'])
            self.assertFalse((directory / 'resource-samples.jsonl').exists())
            self.assertGreater(result['sample_count'], 0)
            self.assertGreaterEqual(result['aggregate_cpu_s'], 0)
            self.assertGreaterEqual(result['monitor_cpu_s'], 0)
            self.assertEqual((directory / 'stdout.log').read_text().strip(), 'owned child')

    def test_concurrent_launches_account_for_cpu_of_their_own_child(self):
        with tempfile.TemporaryDirectory() as temporary, ThreadPoolExecutor(max_workers=2) as pool:
            idle_dir = Path(temporary) / "idle"
            busy_dir = Path(temporary) / "busy"
            idle_dir.mkdir()
            busy_dir.mkdir()
            started = idle_dir / "started"
            stop = idle_dir / "stop"
            idle_code = (
                "import sys,time; from pathlib import Path; Path(sys.argv[1]).touch();"
                "\nwhile not Path(sys.argv[2]).exists(): time.sleep(.03)"
            )
            busy_code = "import time; end=time.process_time()+.3\nwhile time.process_time()<end: pass"
            idle = pool.submit(process_metrics.run_monitored,
                               [sys.executable, "-c", idle_code, str(started), str(stop)],
                               idle_dir, os.environ.copy(), 10)
            deadline = time.monotonic() + 5
            while not started.exists() and time.monotonic() < deadline:
                time.sleep(.02)
            try:
                self.assertTrue(started.exists())
                busy = pool.submit(process_metrics.run_monitored,
                                   [sys.executable, "-c", busy_code], busy_dir, os.environ.copy(), 5)
                self.assertGreaterEqual(busy.result()["aggregate_cpu_s"], .25)
            finally:
                stop.touch()
            self.assertLess(idle.result()["aggregate_cpu_s"], .15)

    def test_reaped_nested_threads_and_failed_workers_retain_cpu_usage(self):
        child = "import time; end=time.thread_time()+.18\nwhile time.thread_time()<end: pass"
        threaded = (
            "from concurrent.futures import ThreadPoolExecutor; "
            f"burn=lambda:exec({child!r}); "
            "pool=ThreadPoolExecutor(2); a=pool.submit(burn); b=pool.submit(burn); a.result(); b.result()"
        )
        nested = f"import subprocess,sys; subprocess.run([sys.executable,'-c',{threaded!r}],check=True); sys.exit(7)"
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(subprocess.CalledProcessError) as err:
                process_metrics.run_monitored([sys.executable,"-c",nested],temporary,os.environ.copy(),5)
            self.assertEqual(err.exception.returncode,7)
            self.assertGreaterEqual(err.exception.aggregate_cpu_s,.34)
        with tempfile.TemporaryDirectory() as temporary:
            command=[sys.executable,"-c","while True: pass"]
            with self.assertRaises(subprocess.TimeoutExpired) as err:
                process_metrics.run_monitored(command,temporary,os.environ.copy(),.4)
            self.assertGreater(err.exception.aggregate_cpu_s,.01)
            self.assertGreaterEqual(err.exception.worker_wall_s,.4)

    def test_invalid_controls_fail_before_launch(self):
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(process_metrics.subprocess, 'Popen') as launch:
            for interval in (None, True, '1', 0, .049, 10.01, float('nan'), float('inf')):
                with self.subTest(interval=interval), self.assertRaisesRegex(ValueError, 'sample interval'):
                    self.run_child(Path(temporary), sample_interval_s=interval)
            for enabled in (0, 1, None, 'yes'):
                with self.subTest(sample_log=enabled), self.assertRaisesRegex(ValueError, 'sample_log'):
                    self.run_child(Path(temporary), sample_log=enabled)
            launch.assert_not_called()

    def test_trace_streams_bounded_records_and_separate_monitor_cpu(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            cpu = min(os.sched_getaffinity(0))
            result = self.run_child(directory, sample_interval_s=.1, sample_log=True, cpu_list=str(cpu))
            path = Path(result['resource_sample_log'])
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(len(rows), result['sample_count'])
            self.assertGreater(len(rows), 1)
            self.assertEqual(result['sample_interval_s'], .1)
            self.assertIn(cpu, result['host_cpu_observation']['requested'])
            for row in rows:
                self.assertEqual(set(row), {'elapsed_s', 'tree_rss_mib', 'process_count', 'loadavg', 'host_cpu_ticks'})
                self.assertIn(str(cpu), row['host_cpu_ticks'])
                self.assertLess(len(json.dumps(row)), 4096)
            self.assertEqual(sorted(row['elapsed_s'] for row in rows), [row['elapsed_s'] for row in rows])
            self.assertGreaterEqual(result['monitor_cpu_s'], 0)
            self.assertGreaterEqual(result['aggregate_cpu_s'], 0)

    def test_existing_trace_is_not_overwritten_or_launched(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            path = directory / 'resource-samples.jsonl'
            path.write_text('retained evidence\n')
            with mock.patch.object(process_metrics.subprocess, 'Popen') as launch, self.assertRaises(FileExistsError):
                self.run_child(directory, sample_log=True)
            launch.assert_not_called()
            self.assertEqual(path.read_text(), 'retained evidence\n')

    def test_trace_cap_does_not_stop_monitoring(self):
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(process_metrics, '_MAX_RESOURCE_SAMPLES', 2):
            directory = Path(temporary)
            result = self.run_child(directory, sample_log=True)
            rows = (directory / 'resource-samples.jsonl').read_text().splitlines()
            self.assertEqual(len(rows), 2)
            self.assertEqual(result['resource_sample_log_records'], 2)
            self.assertTrue(result['resource_sample_log_truncated'])
            self.assertGreater(result['sample_count'], 2)

    def test_slow_sampling_has_initial_final_library_checks_and_guard(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            library = directory / 'frozen'
            expected = str(library / 'libRDFXrdAdaptor.so')
            with mock.patch.object(process_metrics, 'process_tree_libraries', return_value={expected}) as observe:
                result = self.run_child(directory, sample_interval_s=.1, library_directory=library)
            self.assertEqual(observe.call_count, 2)
            self.assertEqual(result['observed_project_libraries'], [expected])
            self.assertEqual(result['library_sample_interval_s'], 1.)
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            with mock.patch.object(process_metrics, 'process_tree_libraries', return_value={'/outside/libonnxruntime.so'}):
                with self.assertRaisesRegex(RuntimeError, 'outside the frozen runtime'):
                    self.run_child(directory, sample_interval_s=.1, library_directory=directory / 'frozen')

    def test_timeout_preserves_trace_and_cleans_separately_sessioned_child(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            pidfile = directory / 'child.pid'
            code = '''import signal,subprocess,sys,time
from pathlib import Path
child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(20)'], start_new_session=True)
def stop(signum,frame):
    child.wait(timeout=2)
    sys.exit(0)
signal.signal(signal.SIGTERM,stop)
Path(sys.argv[1]).write_text(str(child.pid))
time.sleep(20)
'''
            child_pid = None
            try:
                with self.assertRaises(subprocess.TimeoutExpired):
                    process_metrics.run_monitored([sys.executable, '-c', code, str(pidfile)], directory,
                        os.environ.copy(), .3, sample_interval_s=1, sample_log=True)
                child_pid = int(pidfile.read_text())
                with self.assertRaises(ProcessLookupError):
                    os.kill(child_pid, 0)
                rows = [json.loads(line) for line in (directory / 'resource-samples.jsonl').read_text().splitlines()]
                self.assertTrue(rows)
            finally:
                if child_pid is None and pidfile.exists():
                    child_pid = int(pidfile.read_text())
                if child_pid is not None:
                    try:
                        os.kill(child_pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass

    def test_cleanup_rejects_reused_descendant_pid(self):
        status = '123 (child) S ' + ' '.join(['0'] * 18 + ['changed-start-token'])
        with mock.patch.object(Path, 'read_text', return_value=status), mock.patch.object(os, 'kill') as signal_pid:
            process_metrics._signal_descendants({123: 'original-start-token'}, signal.SIGTERM)
            signal_pid.assert_not_called()

    def test_library_observation_failure_still_reaps_child(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            actual = process_metrics.process_tree_libraries
            observed_pids = []

            def observe(pid, names):
                observed_pids.append(pid)
                if len(observed_pids) > 1:
                    raise OSError('probe failed')
                return actual(pid, names)

            # Popen supplies the PID to the observer before the child has to run.
            with mock.patch.object(process_metrics, 'process_tree_libraries', side_effect=observe):
                with self.assertRaisesRegex(OSError, 'probe failed'):
                    process_metrics.run_monitored(
                        [sys.executable, '-c', 'import time; time.sleep(20)'],
                        directory, os.environ.copy(), 5, library_directory=directory,
                    )
            self.assertGreaterEqual(len(observed_pids), 2)
            self.assertEqual(len(set(observed_pids)), 1)
            pid = observed_pids[0]
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)


if __name__ == '__main__':
    unittest.main()
