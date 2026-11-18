"""Actual tiny stdlib process tests; no ROOT, event files or CPU82 workers."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import owned_process as owned


def quiet():
    return dict(ready=True, host=dict(accepted=True))


def stable():
    return {'guard': 'test-only'}


@unittest.skipUnless(os.name == 'posix', 'owned POSIX sessions required')
class OwnedProcessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_actual_success_clock_logs_and_group_scoped_rss(self):
        command = [sys.executable, '-B', '-c', 'import time; a=bytearray(1024*1024); print("owned dummy"); time.sleep(.15)']
        record = owned.run_owned(command, self.root / 'success', 2, gate=quiet, verify=stable, interval=.02)
        self.assertTrue(record['accepted']);self.assertFalse(record['semantic_acceptance'])
        self.assertGreaterEqual(record['process_wall_s'], .15)
        self.assertEqual(record['returncode'], 0)
        self.assertIn('owned dummy', (self.root / 'success/stdout.log').read_text())
        if Path('/proc/self/status').exists():
            self.assertTrue(record['rss_observed']);self.assertGreater(record['peak_observed_tree_rss_kib'], 0)
        with self.assertRaises(FileExistsError):
            owned.run_owned(command, self.root / 'success', 2, gate=quiet, verify=stable)

    def test_postlaunch_state_write_failure_still_reaps_owned_child(self):
        original_save = owned.save
        children = []
        original_popen = subprocess.Popen
        def spawn(*arguments, **options):
            child = original_popen(*arguments, **options);children.append(child);return child
        def fail_running(path, record):
            if record['phase'] == 'running':
                raise OSError('injected durable state failure after spawn')
            original_save(path, record)
        with patch.object(owned, 'save', side_effect=fail_running), patch.object(owned.subprocess, 'Popen', side_effect=spawn):
            with self.assertRaisesRegex(OSError, 'after spawn'):
                owned.run_owned([sys.executable, '-B', '-c', 'import time; time.sleep(10)'],
                    self.root / 'disk-failure', 2, gate=quiet, verify=stable, interval=.02)
        self.assertEqual(len(children), 1);self.assertIsNotNone(children[0].poll())
        with self.assertRaises(ProcessLookupError):os.kill(children[0].pid, 0)
        record = json.loads((self.root / 'disk-failure/state.json').read_text())
        self.assertFalse(record['accepted']);self.assertTrue(record['cleanup']['sigterm_sent'])
        self.assertIsNotNone(record['returncode']);self.assertEqual(record['phase'], 'failed')

    @unittest.skipUnless(Path('/proc/self/maps').exists(), 'Linux procfs mapping evidence')
    def test_selected_mappings_are_observed_for_owned_executable(self):
        paths = []
        for line in Path('/proc/self/maps').read_text().splitlines():
            fields = line.split(None, 5)
            if len(fields) == 6 and 'libc.so' in fields[5]:
                paths.append(fields[5])
        self.assertTrue(paths)
        record = owned.run_owned([sys.executable, '-B', '-c', 'import time; time.sleep(.15)'],
            self.root / 'maps', 2, gate=quiet, verify=stable, interval=.02, sampler=owned.map_sampler(paths))
        observed = record['selected_mappings_seen']
        self.assertTrue(any(row['executable'] == str(Path(sys.executable).resolve()) and row['paths'] for row in observed))
        self.assertTrue(all(set(row['paths']).issubset(set(paths)) for row in observed))

    def test_actual_timeout_preserves_failure_and_does_not_touch_unowned_process(self):
        sentinel = subprocess.Popen([sys.executable, '-B', '-c', 'import time; time.sleep(10)'], start_new_session=True)
        try:
            with self.assertRaises(subprocess.TimeoutExpired):
                owned.run_owned([sys.executable, '-B', '-c', 'import time; time.sleep(10)'],
                    self.root / 'timeout', .12, gate=quiet, verify=stable, interval=.02)
            record = json.loads((self.root / 'timeout/state.json').read_text())
            self.assertFalse(record['accepted']);self.assertEqual(record['phase'], 'failed')
            self.assertTrue(record['cleanup']['sigterm_sent'])
            self.assertIsNotNone(record['returncode'])
            self.assertIsNone(sentinel.poll())
        finally:
            os.killpg(sentinel.pid, signal.SIGTERM);sentinel.wait(timeout=2)

    def test_timeout_terminates_and_reaps_cooperative_owned_descendant(self):
        marker = self.root / 'descendant.pid'
        code = ('import subprocess,sys,time,signal; '
                'child=subprocess.Popen([sys.executable,"-B","-c","import time; time.sleep(10)"]); '
                'open(sys.argv[1],"w").write(str(child.pid)); '
                'signal.signal(signal.SIGTERM,lambda *_:(child.wait(timeout=1),sys.exit(0))); '
                'time.sleep(10)')
        with self.assertRaises(subprocess.TimeoutExpired):
            owned.run_owned([sys.executable, '-B', '-c', code, str(marker)], self.root / 'tree', .25,
                gate=quiet, verify=stable, interval=.02)
        descendant = int(marker.read_text())
        record = json.loads((self.root / 'tree/state.json').read_text())
        self.assertTrue(record['cleanup']['sigterm_sent'])
        self.assertIsNotNone(record['returncode'])
        with self.assertRaises(ProcessLookupError):os.kill(descendant, 0)

    def test_guard_deferral_and_postexit_drift_never_accept(self):
        command = [sys.executable, '-B', '-c', 'print("finished")']
        with self.assertRaisesRegex(RuntimeError, 'deferred'):
            owned.run_owned(command, self.root / 'deferred', 2, gate=lambda: dict(ready=False), verify=stable)
        self.assertFalse((self.root / 'deferred').exists())
        guards = iter(({'source': 'before'}, {'source': 'after'}))
        with self.assertRaisesRegex(ValueError, 'guard changed'):
            owned.run_owned(command, self.root / 'drift', 2, gate=quiet, verify=lambda: next(guards))
        record = json.loads((self.root / 'drift/state.json').read_text())
        self.assertFalse(record['accepted']);self.assertEqual(record['returncode'], 0)

    def test_actual_cancel_reaps_owned_child(self):
        driver = self.root / 'driver.py'
        # Independent controller receives TERM while its private child runs.
        driver.write_text('import sys\nsys.path.insert(0,' + repr(str(Path(owned.__file__).parent)) + ')\n'
            'import owned_process as o\n'
            'o.run_owned([sys.executable,"-B","-c","import time; time.sleep(10)"],sys.argv[1],5,'
            'gate=lambda:{"ready":True,"host":{"accepted":True}},verify=lambda:{"v":1},interval=.02)\n')
        controller = subprocess.Popen([sys.executable, '-B', str(driver), str(self.root / 'cancel')],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 2
            state = None
            while time.monotonic() < deadline:
                path = self.root / 'cancel/state.json'
                if path.exists():
                    state = json.loads(path.read_text())
                    if state.get('phase') == 'running':
                        break
                time.sleep(.02)
            self.assertIsNotNone(state);self.assertEqual(state['phase'], 'running')
            controller.send_signal(signal.SIGTERM);self.assertNotEqual(controller.wait(timeout=3), 0)
            record = json.loads((self.root / 'cancel/state.json').read_text())
            self.assertFalse(record['accepted']);self.assertIn('InterruptedError', record['error'])
            self.assertIsNotNone(record['returncode']);self.assertTrue(record['cleanup']['sigterm_sent'])
            with self.assertRaises(ProcessLookupError):os.kill(record['pid'], 0)
        finally:
            if controller.poll() is None:
                controller.kill();controller.wait(timeout=2)


if __name__ == '__main__':
    unittest.main()
