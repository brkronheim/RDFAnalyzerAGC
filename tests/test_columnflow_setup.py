"""The ColumnFlow installer owns and rolls back only its fresh destination."""
import hashlib
import importlib.util
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "columnflow/setup_environment.py"
spec = importlib.util.spec_from_file_location("agc_columnflow_setup", SCRIPT)
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class SetupEnvironmentTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.output = self.root / "env"
        self.archive = self.root / "coffea.tar.gz"
        self.archive.write_bytes(b"source fixture")
        (self.root / "manifest.json").write_text("{}")
        self.argv = [str(SCRIPT), "--lock", str(self.root), "--output", str(self.output),
                     "--coffea-archive", str(self.archive)]
        for patcher in (
            patch.object(setup.sys, "argv", self.argv),
            patch.object(setup.sys, "version_info", (3, 11)),
            patch.object(setup, "COFFEA_SHA256", hashlib.sha256(self.archive.read_bytes()).hexdigest()),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_venv(self, path, **kwargs):
        if path == self.output:
            self.assertTrue(path.is_dir())
            (path / "pyvenv.cfg").write_text("partial runtime")
        else:
            path.mkdir()

    def fake_command(self, command, **kwargs):
        if "--wheel-dir" in command:
            wheels = Path(command[command.index("--wheel-dir") + 1])
            wheels.mkdir(exist_ok=True)
            if command[-1] == str(self.archive):
                (wheels / f"coffea-{setup.COFFEA_VERSION}-py3-none-any.whl").touch()

    def test_runtime_pip_failure_cleans_the_partial_venv_and_allows_retry(self):
        sibling = self.root / "unrelated"
        sibling.mkdir()
        (sibling / "marker").touch()

        def fail_install(command, **kwargs):
            if command[:4] == [str(self.output / "bin/python"), "-m", "pip", "install"]:
                self.assertTrue((self.output / "pyvenv.cfg").is_file())
                raise subprocess.CalledProcessError(7, command)
            self.fake_command(command, **kwargs)

        with patch.object(setup.venv, "create", side_effect=self.fake_venv):
            with patch.object(setup.subprocess, "run", side_effect=fail_install):
                with self.assertRaises(subprocess.CalledProcessError) as failure:
                    setup.main()
            self.assertEqual(failure.exception.returncode, 7)
            self.assertFalse(self.output.exists())
            self.assertTrue((sibling / "marker").is_file())
            with patch.object(setup.subprocess, "run", side_effect=self.fake_command):
                self.assertEqual(setup.main(), 0)
            self.assertTrue((self.output / "columnflow-source-lock.json").is_file())

    def test_existing_destination_is_refused_without_build_or_cleanup(self):
        self.output.mkdir()
        marker = self.output / "marker"
        marker.touch()
        with patch.object(setup.subprocess, "run") as run, patch("sys.stderr", new=io.StringIO()) as errors:
            with self.assertRaises(SystemExit) as failure:
                setup.main()
        self.assertEqual(failure.exception.code, 2)
        self.assertIn("choose a fresh output directory", errors.getvalue())
        self.assertTrue(marker.is_file())
        run.assert_not_called()

    def test_replacement_destination_is_preserved_on_failure(self):
        original = self.root / "original"

        def replace_destination(command, **kwargs):
            self.output.rename(original)
            self.output.mkdir()
            (self.output / "marker").touch()
            raise subprocess.CalledProcessError(7, command)

        with patch.object(setup.subprocess, "run", side_effect=replace_destination):
            with self.assertRaises(subprocess.CalledProcessError):
                setup.main()
        self.assertTrue((self.output / "marker").is_file())
