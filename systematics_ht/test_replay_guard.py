"""Tiny one-byte fixtures and fake owned children; no ROOT/events/datasets."""
import copy
import hashlib
import json
import os
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import input_hash_worker
import replay_guard as replay
import sustained_campaign


class ReplayGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        files = []
        for index in range(6):
            path = self.root / ('physical-%d.root' % index);path.write_bytes(bytes([index]))
            files.append(dict(url=str(path), bytes=1, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                              entries=1, staging_source_url='original-metadata-only-%d' % index))
        output = self.root / 'campaign'
        document = sustained_campaign.planned_replay(files, 2, output / 'replay-aliases')
        self.plan = dict(output=str(output), physical_files=files, logical_events=12,
                         replay_manifest=document, replay_manifest_path=str(output / 'replay-inputs.json'),
                         replay_manifest_sha256=hashlib.sha256(replay.text(document).encode()).hexdigest())
        self.gate_path = self.root / 'gate.py';self.gate_path.write_text('def require_ready(observe_host=False):\n return {"ready":True,"host":{"accepted":True}}\n')
        self.sources = {path: replay.metadata_sha(path) for path in replay.required_sources(self.gate_path)}
        self.interpreter = dict(path=sys.executable, resolved_target=str(Path(sys.executable).resolve()),
                                sha256=replay.interpreter_sha(sys.executable))
        self.calls = [];self.guard_value = dict(runtime='tiny-mock-only')

    def gate(self, *args):
        return dict(ready=True, host=dict(accepted=True))

    def process(self, command, work, timeout, *, gate, verify, cleanup=None):
        """Execute only the accepted hash function on six tiny test files."""
        self.calls.append(command);gate();before = verify()
        manifest = Path(command[command.index('--input-list') + 1])
        self.assertEqual(hashlib.sha256(manifest.read_bytes()).hexdigest(), command[command.index('--manifest-sha256') + 1])
        files = json.loads(manifest.read_text())['files']
        rows = input_hash_worker.check(files, self.gate)
        report = Path(command[command.index('--output') + 1])
        report.write_text(replay.text(dict(accepted=True, files=rows)))
        work.mkdir();(work / 'stdout.log').write_text('mocked child only\n');(work / 'stderr.log').write_text('')
        state = dict(accepted=True, phase='complete', returncode=0, cleanup=dict(scope='mock-owned-child-reaped'),
                     guard_before=before, guard_after=verify())
        (work / 'state.json').write_text(replay.text(state))
        return state

    def callback(self, **changes):
        arguments = dict(gate=self.gate, verify=lambda: dict(self.guard_value), gate_helper=self.gate_path,
                         source_sha256=self.sources, python=sys.executable, process_runner=self.process,
                         interpreter_identity=self.interpreter,
                         execution_policy=lambda: None)
        arguments.update(changes)
        return replay.make_replay_guard(self.plan, **arguments)

    def test_factory_has_no_data_stat_read_or_filesystem_effects(self):
        with patch.object(Path, 'stat', side_effect=AssertionError('factory stat')), \
             patch.object(Path, 'open', side_effect=AssertionError('factory read')):
            callback = self.callback()
        self.assertTrue(callable(callback));self.assertFalse(Path(self.plan['output']).exists());self.assertEqual(self.calls, [])

    def test_exact_two_pass_aliases_and_repeated_callback_hash_six_only(self):
        callback = self.callback();before = callback();after = callback()
        self.assertEqual(len(self.calls), 2)
        for proof in (before, after):
            self.assertTrue(proof['accepted']);self.assertEqual(proof['physical_files_hashed'], 6)
            self.assertEqual(proof['manifest_sha256'], self.plan['replay_manifest_sha256'])
            self.assertEqual(proof['identity_sha256'], replay.canonical(dict(physical_files=self.plan['physical_files'], replay_manifest=self.plan['replay_manifest'])))
            published = json.loads(Path(proof['proof_path']).read_text())
            self.assertEqual(published['schema'], 'agc-ht10-tagged-replay-proof-v1')
            self.assertEqual(replay.metadata_sha(proof['proof_path']), proof['proof_sha256'])
            self.assertEqual(len(json.loads(Path(proof['report']).read_text())['files']), 6)
        self.assertEqual(before['identity_sha256'], after['identity_sha256'])
        self.assertEqual(Path(self.plan['replay_manifest_path']).read_text(), replay.text(self.plan['replay_manifest']))
        self.assertEqual(len(list((Path(self.plan['output']) / 'replay-aliases').rglob('*.root'))), 12)

    def test_mutated_helper_rejects_before_child_or_alias_creation(self):
        callback = self.callback();self.gate_path.write_text('raise RuntimeError("must not import")')
        with self.assertRaisesRegex(ValueError, 'source changed'):callback()
        self.assertEqual(self.calls, []);self.assertFalse(Path(self.plan['output']).exists())

    def test_raw_manifest_and_plan_mutation_fail_without_second_child(self):
        callback = self.callback();callback()
        manifest = Path(self.plan['replay_manifest_path']);manifest.write_text(manifest.read_text() + ' ')
        with self.assertRaises(ValueError):callback()
        self.assertEqual(len(self.calls), 1)
        other = self.callback();self.plan['logical_events'] = 999
        with self.assertRaisesRegex(ValueError, 'plan changed'):other()

    def test_alias_escape_reorder_and_stat_replacement_reject(self):
        for change in ('escape', 'order', 'replace'):
            with self.subTest(change=change):
                # Each mutation has fresh preparation, and no child after it.
                self.plan['output'] = str(self.root / ('campaign-' + change))
                output = Path(self.plan['output']);doc = sustained_campaign.planned_replay(self.plan['physical_files'], 2, output / 'replay-aliases')
                self.plan.update(replay_manifest=doc, replay_manifest_path=str(output / 'replay-inputs.json'),
                    replay_manifest_sha256=hashlib.sha256(replay.text(doc).encode()).hexdigest())
                callback = self.callback();callback();calls = len(self.calls)
                alias = Path(doc['files'][0]['url'])
                if change == 'escape':
                    parent = alias.parent;escaped = self.root / 'outside';parent.rename(escaped);parent.symlink_to(escaped, target_is_directory=True)
                elif change == 'order':
                    other = Path(doc['files'][1]['url']);left = alias.readlink();right = other.readlink()
                    alias.unlink();other.unlink();alias.symlink_to(right);other.symlink_to(left)
                else:
                    target = alias.readlink();alias.unlink();alias.symlink_to(target)
                with self.assertRaises(ValueError):callback()
                self.assertEqual(len(self.calls), calls)

    def test_duplicate_physical_hardlinks_fail_before_publishing_manifest(self):
        path = Path(self.plan['physical_files'][1]['url']);path.unlink();os.link(self.plan['physical_files'][0]['url'], path)
        # Keep declared checksum identical so the dev/inode check is the guard.
        self.plan['physical_files'][1]['sha256'] = self.plan['physical_files'][0]['sha256']
        doc = sustained_campaign.planned_replay(self.plan['physical_files'], 2, Path(self.plan['output']) / 'replay-aliases')
        self.plan.update(replay_manifest=doc, replay_manifest_sha256=hashlib.sha256(replay.text(doc).encode()).hexdigest())
        with self.assertRaisesRegex(ValueError, 'dev/inode'):self.callback()()
        self.assertFalse(Path(self.plan['replay_manifest_path']).exists())

    def test_source_mutation_and_failed_ownership_are_not_accepted(self):
        callback = self.callback();callback()
        Path(self.plan['physical_files'][0]['url']).write_bytes(b'x')
        with self.assertRaisesRegex(ValueError, 'SHA'):callback()
        state = json.loads((Path(self.plan['output']) / 'replay-guard/STATE.json').read_text())
        self.assertFalse(state['accepted']);self.assertEqual(state['phase'], 'failed')
        with self.assertRaisesRegex(ValueError, 'failed/incomplete'):callback()

    def test_busy_gate_has_no_child_alias_or_state(self):
        callback = self.callback(gate=lambda: dict(ready=False, host=dict(accepted=False)))
        with self.assertRaises(replay.owned_process.HostDeferred):callback()
        self.assertEqual(self.calls, []);self.assertFalse(Path(self.plan['output']).exists())

    def test_failed_durable_save_before_spawn_does_not_call_runner(self):
        callback = self.callback()
        with patch.object(replay.owned_process, 'save', side_effect=OSError('state save failed')):
            with self.assertRaises(OSError):callback()
        self.assertEqual(self.calls, []);self.assertFalse(Path(self.plan['replay_manifest_path']).exists())

    def test_failed_final_save_follows_reaped_child_and_never_returns_proof(self):
        callback = self.callback();save = replay.owned_process.save
        def broken(path, state):
            if state.get('phase') == 'complete':raise OSError('final state save failed')
            return save(path, state)
        with patch.object(replay.owned_process, 'save', side_effect=broken):
            with self.assertRaises(OSError):callback()
        self.assertEqual(len(self.calls), 1)
        child = Path(self.plan['output']) / 'replay-guard/check-0000/state.json'
        self.assertTrue(json.loads(child.read_text())['cleanup'])
        self.assertFalse(json.loads((child.parent.parent / 'STATE.json').read_text())['accepted'])

    def test_original_source_manifest_hash_and_order_are_bound(self):
        manifest = self.root / 'source-inputs.json'
        manifest.write_text(replay.text(dict(files=self.plan['physical_files'])))
        self.plan.update(source_input_manifest=str(manifest), source_input_manifest_sha256=replay.metadata_sha(manifest))
        callback = self.callback();manifest.write_text(replay.text(dict(files=list(reversed(self.plan['physical_files'])))))
        with self.assertRaisesRegex(ValueError, 'source input manifest'):callback()
        self.assertEqual(self.calls, []);self.assertFalse(Path(self.plan['output']).exists())

    def test_unsuccessful_owned_child_cannot_publish_replay(self):
        callback = self.callback(process_runner=lambda *args, **kwargs: dict(accepted=False))
        with self.assertRaisesRegex(ValueError, 'did not complete/reap'):callback()
        self.assertFalse(Path(self.plan['replay_manifest_path']).exists())
        state = json.loads((Path(self.plan['output']) / 'replay-guard/STATE.json').read_text())
        self.assertFalse(state['accepted'])

    def test_metadata_read_size_is_bounded(self):
        path = self.root / 'metadata.json';path.write_bytes(b'abcde')
        with self.assertRaisesRegex(ValueError, 'size bound'):replay.read_metadata(path, 4)

    def test_explicit_interpreter_token_target_and_hash_are_checked(self):
        with self.assertRaisesRegex(ValueError, 'interpreter token'):
            self.callback(interpreter_identity=dict(self.interpreter, path='/different/python'))
        callback = self.callback(interpreter_identity=dict(self.interpreter, sha256='0' * 64))
        with self.assertRaisesRegex(ValueError, 'interpreter identity changed'):callback()
        self.assertEqual(self.calls, []);self.assertFalse(Path(self.plan['output']).exists())


if __name__ == '__main__':
    unittest.main()
