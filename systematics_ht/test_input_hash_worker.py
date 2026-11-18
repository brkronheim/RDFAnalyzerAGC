"""Actual tiny filesystem checks; no ROOT, datasets, network or event worker."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import input_hash_worker as worker


class InputHashWorkerTests(unittest.TestCase):
    def files(self, root):
        files = []
        for index in range(6):
            path = root / str(index)
            path.write_bytes(bytes([index]))
            files.append(dict(url=str(path), bytes=1, entries=0,
                              sha256=hashlib.sha256(bytes([index])).hexdigest()))
        return files

    def test_distinct_physical_files_and_detached_stat_proofs(self):
        with tempfile.TemporaryDirectory() as temporary:
            files = self.files(Path(temporary))
            gates = []
            rows = worker.check(files, lambda observe: gates.append(observe) or {'ready': True})
            self.assertEqual(gates, [True] * 6)
            self.assertEqual(len({(row['before']['dev'], row['before']['ino']) for row in rows}), 6)
            for row in rows:
                self.assertEqual(row['before'], row['after'])
                self.assertNotIn('atime_ns', row['before'])
                self.assertIn('ctime_ns', row['before'])

    def test_hardlink_alias_rejected_even_with_distinct_paths_and_correct_sha(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            files = self.files(root)
            Path(files[1]['url']).unlink()
            os.link(files[0]['url'], files[1]['url'])
            files[1]['sha256'] = files[0]['sha256']
            with self.assertRaisesRegex(ValueError, 'distinct physical dev/inode'):
                worker.check(files, lambda _: {'ready': True})

    def test_symlink_alias_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            files = self.files(root)
            Path(files[1]['url']).unlink()
            Path(files[1]['url']).symlink_to(files[0]['url'])
            with self.assertRaisesRegex(ValueError, 'distinct physical'):
                worker.check(files, lambda _: {'ready': True})

    def test_open_descriptor_identity_checked_before_read(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'file'
            path.write_bytes(b'A')
            expected = worker.identity(path.stat())
            replacement = path.with_name('replacement')
            replacement.write_bytes(b'A')
            os.replace(replacement, path)
            with self.assertRaisesRegex(ValueError, 'opened input identity changed'):
                worker.digest(path, expected)

    def test_descriptor_ctime_drift_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'file'
            path.write_bytes(b'A')
            expected = worker.identity(path.stat())
            actual_identity = worker.identity
            def drift(value):
                record = actual_identity(value)
                if drift.calls:
                    record['ctime_ns'] += 1
                drift.calls += 1
                return record
            drift.calls = 0
            with patch.object(worker, 'identity', side_effect=drift):
                with self.assertRaisesRegex(ValueError, 'opened input changed during'):
                    worker.digest(path, expected)

    def test_regular_file_required_before_open(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            files = self.files(root)
            path = Path(files[0]['url'])
            path.unlink()
            path.mkdir()
            with patch.object(worker, 'digest', side_effect=AssertionError('must not hash directory')):
                with self.assertRaisesRegex(ValueError, 'type/size differs'):
                    worker.check(files, lambda _: {'ready': True})

    def test_copied_stdlib_child_cli_proves_six_files_without_checkout_imports(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            files = self.files(root)
            manifest = root / 'inputs.json'
            manifest.write_text(json.dumps({'files': files}))
            script = root / 'input_hash_worker.py'
            shutil.copyfile(worker.__file__, script)
            gate = root / 'gate.py'
            gate.write_text("def require_ready(observe):\n    assert observe is True\n    return {'ready':True,'host':{'accepted':True}}\n")
            output = root / 'proof.json'
            result = subprocess.run([sys.executable, '-B', '-S', str(script),
                '--input-list', str(manifest), '--manifest-sha256', worker.digest(manifest),
                '--gate-helper', str(gate), '--output', str(output), '--run'],
                cwd=root, capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            proof = json.loads(output.read_text())
            self.assertIs(proof['accepted'], True)
            self.assertEqual(len(proof['files']), 6)
            for row, source in zip(proof['files'], files):
                self.assertEqual(row['url'], source['url'])
                self.assertEqual(row['sha256'], source['sha256'])
                self.assertEqual(row['before'], row['after'])
            self.assertEqual(script.read_bytes(), Path(worker.__file__).read_bytes())


if __name__ == '__main__':
    unittest.main()
