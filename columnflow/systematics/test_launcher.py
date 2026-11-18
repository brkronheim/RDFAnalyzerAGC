"""Stdlib launcher guard tests. Every child-process call is mocked."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import run_array_tests


class LauncherTest(unittest.TestCase):
    def invoke(self, temporary, *, child_returncode=0, write_runtime=True):
        root = Path(temporary)
        base = root / "base-python"
        base.write_text("not executed")
        interpreter = root / "venv/bin/python"
        interpreter.parent.mkdir(parents=True)
        interpreter.symlink_to(base)
        work = root / "work"

        def environment(reference, target):
            target.mkdir()
            return {"CF_BASE": str(reference / "modules/columnflow")}

        def child(command, **kwargs):
            kwargs["stdout"].write("mocked child output\n")
            if write_runtime:
                Path(kwargs["env"]["CF_HT_ARRAY_EVIDENCE"]).write_text(json.dumps(dict(
                    tests_run=3, passed=child_returncode == 0,
                )))
            return subprocess.CompletedProcess(command, child_returncode)

        argv = ["run_array_tests.py", "--reference", str(root / "reference"),
                "--python", str(interpreter), "--work", str(work)]
        with patch.object(sys, "argv", argv), patch.object(sys, "path", list(sys.path)), patch.dict(sys.modules, {
            "offline_audit": SimpleNamespace(audit=lambda *args: ({"accepted_offline": True}, {})),
            "run_local": SimpleNamespace(environment=environment),
        }), patch.object(run_array_tests.subprocess, "run", side_effect=child) as launched:
            code = run_array_tests.main()
        return code, json.loads((work / "ARRAY_READINESS.json").read_text()), launched.call_args, interpreter

    def test_preserves_virtualenv_interpreter_and_scoped_success(self):
        with tempfile.TemporaryDirectory() as temporary:
            code, record, call, interpreter = self.invoke(temporary)
            self.assertEqual(code, 0)
            self.assertEqual(call.args[0][0], str(interpreter.absolute()))
            self.assertNotEqual(call.args[0][0], str(interpreter.resolve()))
            self.assertEqual(call.kwargs["timeout"], 300)
            self.assertTrue(record["array_tests_passed"])
            self.assertFalse(record["native_oracle_accepted"])
            self.assertFalse(record["timing_ready"])

    def test_zero_exit_without_runtime_evidence_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            code, record, _, _ = self.invoke(temporary, write_runtime=False)
            self.assertEqual(code, 1)
            self.assertFalse(record["array_tests_passed"])
            self.assertIsNone(record["loaded_runtime"])

    def test_child_failure_is_preserved(self):
        with tempfile.TemporaryDirectory() as temporary:
            code, record, _, _ = self.invoke(temporary, child_returncode=2)
            self.assertEqual(code, 2)
            self.assertEqual(record["returncode"], 2)
            self.assertFalse(record["array_tests_passed"])

    def test_existing_work_is_rejected_before_launch(self):
        with tempfile.TemporaryDirectory() as temporary:
            argv = ["run_array_tests.py", "--reference", temporary, "--python", "/unused/python",
                    "--work", temporary]
            with patch.object(sys, "argv", argv), patch.object(run_array_tests.subprocess, "run") as launched:
                with self.assertRaises(SystemExit) as error:
                    run_array_tests.main()
                self.assertEqual(error.exception.code, 2)
                launched.assert_not_called()


if __name__ == "__main__":
    unittest.main()
