"""Private composite dispatch mock metadata/logs only; no native/controller run."""
from pathlib import Path
import unittest
from unittest.mock import patch

import compiled_window_adapter as adapter
import root_handler_adapter
import sustained_campaign as campaign
import test_root_handler_adapter as handler_fixtures


class CompiledAdapterTests(unittest.TestCase):
    def setUp(self):
        helper = handler_fixtures.HandlerAdapterTests(methodName='test_late_env_activation_preserves_entire_target_argument_tail')
        helper.setUp();self.addCleanup(helper.doCleanups);self.helper = helper;self.root = helper.root
        target = helper.record['accepted_native_targets'].pop('core');target['activation_mode'] = 'compiled-bamboo-late-child-driver-v1'
        helper.record['accepted_native_targets']['bamboo-compiled'] = target
        for name in ('fixture-', 'replay-'):
            helper.record['correctness_proofs'][name + 'bamboo-compiled'] = helper.record['correctness_proofs'].pop(name + 'core')
        helper.profile.write_text(campaign.json_text(helper.record))
        self.direct = root_handler_adapter.make_handler_adapter(campaign.digest(helper.profile), profile_path=helper.profile)
        self.controller = self.root / 'controller.py';self.controller.write_text('fake, never run')
        self.source = self.root / 'sources.json';self.source.write_text('{}')
        self.python = self.root / 'fake-python';self.python.write_text('fake, never executed')
        self.manifest = self.root / 'replay.json';self.manifest.write_text('{}')
        self.proof = self.root / 'proof.json';self.proof.write_text(campaign.json_text(dict(
            schema='agc-ht10-tagged-replay-proof-v1', accepted=True, actual_aliases_verified=True, physical_bytes_verified=True,
            identity_sha256='a' * 64, manifest_sha256=campaign.digest(self.manifest), manifest_path=str(self.manifest))))
        self.external = dict(campaign.read(self.proof), proof_path=str(self.proof), proof_sha256=campaign.digest(self.proof))
        def entry(path):return dict(path=str(path), sha256=campaign.digest(path))
        self.record = dict(schema='rdf-compiled-bamboo-window-activation-profile-v1', activation_mode=adapter.MODE,
            accepted_for_tiny_controls=True, accepted_for_timing=False, controller=entry(self.controller),
            source_inventory=entry(self.source), base_activation_profile=entry(helper.profile),
            correctness_proofs={name: entry(Path(value['path'])) for name, value in zip(('fixture', 'replay'), helper.record['correctness_proofs'].values())},
            native_target=entry(helper.target), build_dir=str(self.root / 'build'),
            controller_interpreter=dict(command_token=str(self.python), path=str(self.python), sha256=campaign.digest(self.python)))
        self.profile = self.root / 'window-profile.json';self.profile.write_text(campaign.json_text(self.record))
        self.phase = adapter.make_composite(self.direct, campaign.digest(self.profile), profile_path=self.profile)
        self.command = ['ionice', '-c', '3', 'bash', '/wrapper', str(self.python), '-B', '/old/run_frozen.py',
            '--manifest', str(self.source), '--record', '/old/guard.json', '--', str(self.python), '-B', '/old/compiled.py',
            '--build-dir', self.record['build_dir'], '--input-list', str(self.manifest), '--output', str(self.root / 'result.json')]

    def test_exact_original_prefix_and_venv_remain_driver_local_guard_flag_no_preload(self):
        with self.assertRaisesRegex(ValueError, 'proof must precede'):self.phase.prepare_command(self.command, 'bamboo-compiled')
        self.phase.bind_replay_proof(self.external)
        command = self.phase.prepare_command(self.command, 'bamboo-compiled')
        self.assertEqual(command[:5], self.command[:5])
        self.assertEqual(command[5:9], ['env', 'RDF_AGC_HT10_GUARDED_STEP=true', str(self.python), '-B'])
        self.assertIn(str(self.controller), command);self.assertNotIn('/old/compiled.py', command)
        self.assertIn(str(self.proof), command);self.assertNotIn('LD_PRELOAD', ' '.join(command))
        self.assertEqual(command.count(str(self.python)), 1)

    def test_unaccepted_controller_or_original_envelope_and_proof_drift_rejected(self):
        bad = list(self.command);bad[bad.index('--build-dir') + 1] = '/other/build'
        with self.assertRaisesRegex(ValueError, 'envelope'):self.phase.validate_command(bad, 'bamboo-compiled')
        self.phase.bind_replay_proof(self.external);self.proof.write_text('{}')
        with self.assertRaisesRegex(ValueError, 'proof must precede'):self.phase.prepare_command(self.command, 'bamboo-compiled')
        self.record['accepted_for_tiny_controls'] = False;self.profile.write_text(campaign.json_text(self.record))
        with self.assertRaisesRegex(ValueError, 'actual accepted'):adapter.make_composite(self.direct, campaign.digest(self.profile), profile_path=self.profile)

    def test_actual_owned_child_stream_and_full_external_lifecycle_fields_required(self):
        self.phase.bind_replay_proof(self.external)
        helper = self.helper;helper.row['backend'] = 'bamboo-compiled'
        Path(helper.row['result']).with_suffix('.native.log').write_text(helper.stderr.read_text());helper.stderr.write_text('parent only')
        result = dict(helper.result, input_proof_sha256=self.external['proof_sha256'], input_identity_sha256='a' * 64,
            original_base_runtime_closure_unchanged=True, instrumentation_native_pid=123,
            instrumentation_profile_sha256=self.record['base_activation_profile']['sha256'],
            instrumentation_native_log_sha256=campaign.digest(Path(helper.row['result']).with_suffix('.native.log')))
        clock = self.phase(result, helper.row, helper.stdout, helper.stderr, helper.identity, helper.evidence)
        self.assertEqual(clock['native_pid'], 123);self.assertIn('compiled_controller_profile_sha256', clock)
        result['original_base_runtime_closure_unchanged'] = False
        with self.assertRaisesRegex(ValueError, 'lifecycle'):self.phase(result, helper.row, helper.stdout, helper.stderr, helper.identity, helper.evidence)

    def test_metadata_reads_fail_at_size_bound(self):
        path = self.root / 'not-json';path.write_bytes(b'x' * 128)
        with patch.object(adapter, 'METADATA_LIMIT', 64):
            with self.assertRaisesRegex(ValueError, 'bound exceeded'):adapter.metadata_sha(path)


if __name__ == '__main__':
    unittest.main()
