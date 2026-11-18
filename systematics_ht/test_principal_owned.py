"""Actual tiny stdlib child deadlines; no native analysis or event inputs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

import principal_owned as owned


class DeadlineTests(unittest.TestCase):
    def test_global_deadline_reaps_child_before_longer_worker_timeout(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'step'
            with self.assertRaises(subprocess.TimeoutExpired):
                owned.run_owned([sys.executable,'-B','-c','import time;time.sleep(5)'],root,4,
                    absolute_deadline=time.monotonic()+.15,gate=lambda:dict(ready=True,host=dict(accepted=True)),verify=lambda:{'v':1},interval=.02)
            result=json.loads((root/'state.json').read_text())
            self.assertFalse(result['accepted']);self.assertLess(result['process_wall_s'],2)
            self.assertIsNotNone(result['returncode']);self.assertTrue(result['cleanup']['sigterm_sent'])
            with self.assertRaises(ProcessLookupError):os.kill(result['pid'],0)

    def test_deadline_expiring_in_guard_launches_no_child_or_work_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'step'
            def gate():
                time.sleep(.04);return dict(ready=True,host=dict(accepted=True))
            with self.assertRaises(owned.HostDeferred):
                owned.run_owned([sys.executable,'-B','-c','raise RuntimeError("must not run")'],root,4,
                    absolute_deadline=time.monotonic()+.01,gate=gate,verify=lambda:{'v':1})
            self.assertFalse(root.exists())

    def test_guard_cannot_consume_required_worker_headroom_then_launch(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'step'
            def verify():time.sleep(.04);return {'v':1}
            with self.assertRaises(owned.HostDeferred):
                owned.run_owned([sys.executable,'-B','-c','raise RuntimeError("must not run")'],root,4,
                    absolute_deadline=time.monotonic()+.15,minimum_remaining_s=.13,
                    gate=lambda:dict(ready=True,host=dict(accepted=True)),verify=verify)
            self.assertFalse(root.exists())

    def test_postexit_guard_crossing_deadline_does_not_mark_success(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'step';calls=[]
            def verify():
                calls.append(1)
                if len(calls)==2:time.sleep(.10)
                return {'v':1}
            with self.assertRaises(subprocess.TimeoutExpired):
                owned.run_owned([sys.executable,'-B','-c','print("completed child")'],root,4,
                    absolute_deadline=time.monotonic()+.08,gate=lambda:dict(ready=True,host=dict(accepted=True)),verify=verify,interval=.01)
            record=json.loads((root/'state.json').read_text())
            self.assertFalse(record['accepted']);self.assertEqual(record['returncode'],0)


if __name__=='__main__':unittest.main()
