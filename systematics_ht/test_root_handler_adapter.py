"""Stdlib fake artifacts + strict saved protocol parser; no native/event work."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import principal_block
import root_handler_adapter as adapter
import sustained_campaign as campaign


class HandlerAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.target = self.root / 'native';self.target.write_text('fake executable, never run')
        self.library = self.root / 'libCore.so';self.library.write_text('fake library, never loaded')
        self.shim = self.root / 'shim.so';self.shim.write_text('fake shim, never loaded')
        self.plan = self.root / 'plan.json';self.plan.write_text('{}')
        def entry(path):return dict(path=str(path), sha256=campaign.digest(path))
        parser = Path(__file__).parent / 'test_fixtures' / 'handler_clock.py'
        self.record = dict(schema='rdf-root-phase-activation-profile-v1', accepted_for_tiny_controls=True,
            accepted_for_timing=False, root_version='6.40.04', timed_workers_ld_debug=False,
            parser=dict(**entry(parser), schema='rdf-root-rlogentry-loop-clock-v1'),
            source_plan=entry(self.plan), shim=entry(self.shim), libraries=dict(core=entry(self.library)),
            accepted_native_targets=dict(core=entry(self.target)), correctness_proofs={})
        for name in ('fixture-core', 'replay-core'):
            path = self.root / (name + '.json')
            path.write_text(campaign.json_text(dict(accepted=True, comparison=dict(equal=True), event_loops=1)))
            self.record['correctness_proofs'][name] = entry(path)
        self.profile = self.root / 'profile.json'
        self.profile.write_text(campaign.json_text(self.record))
        self.phase = adapter.make_handler_adapter(campaign.digest(self.profile), profile_path=self.profile)
        self.stdout = self.root / 'stdout.log';self.stdout.write_text('')
        self.stderr = self.root / 'stderr.log'
        self.stderr.write_text('RDF_BENCH_ROOT_PHASE_V1\t123\tROOT.RDF\tRLoopManager::Run(bool)\tStarting event loop number 0.\n'
            'RDF_BENCH_ROOT_PHASE_V1\t123\tROOT.RDF\tRLoopManager::Run(bool)\tFinished event loop number 0 (7s CPU, 7.1s elapsed).\n')
        self.row = dict(backend='core', result=str(self.root / 'result.json'))
        self.identity = dict(sha256='a' * 64, entries=15)
        self.result = dict(counts=dict(input=15), event_loops=1)
        self.evidence = dict(accepted=True, selected_mappings_seen=[dict(pid=123, executable=str(self.target),
            paths=[str(self.library), str(self.shim)])])

    def test_late_env_activation_preserves_entire_target_argument_tail(self):
        original = ['bash', '/wrapper/with_env.sh', 'nice', '-n', '19', 'taskset', '-c', '82', str(self.target), 'a b', '--arg', '$literal']
        actual = self.phase.prepare_command(original, 'core')
        self.assertEqual(actual[:8], original[:8])
        self.assertEqual(actual[8:11], ['env', 'LD_PRELOAD=' + str(self.shim), 'RDF_BENCH_ROOT_PHASE_EXE=' + str(self.target)])
        self.assertEqual(actual[11:], original[8:])
        self.assertEqual(original[8], str(self.target))
        with self.assertRaises(ValueError):self.phase.prepare_command(original, 'numba')
        with self.assertRaises(ValueError):self.phase.prepare_command(original + [str(self.target)], 'core')
        with self.assertRaises(ValueError):self.phase.prepare_command(['env', 'LD_PRELOAD=bad'] + original, 'core')
        self.shim.write_text('changed')
        with self.assertRaisesRegex(ValueError, 'bytes differ'):self.phase.prepare_command(original, 'core')

    def test_protocol_uses_actual_owned_target_pid_and_selected_maps(self):
        proof = principal_block.parse_phase(self.phase, self.result, self.row, self.root, self.identity, self.evidence)
        self.assertEqual(proof['native_pid'], 123)
        self.assertEqual(proof['clock_source'], 'public-root-rlogentry-benchmark-handler')
        self.assertEqual(campaign.qualified_root_clock(proof, self.identity, 8., 5.)['event_loop_s'], 7.1)
        for observed in (dict(accepted=True), dict(accepted=True, selected_mappings_seen=[dict(pid=99,
                executable=str(self.target), paths=[str(self.library), str(self.shim)])]),
                dict(accepted=True, selected_mappings_seen=[dict(pid=123, executable='/launcher', paths=[str(self.library), str(self.shim)])])):
            with self.assertRaises(ValueError):self.phase(self.result, self.row, self.stdout, self.stderr, self.identity, observed)

    def test_extra_stream_or_wrong_control_profile_and_metadata_drift_rejected(self):
        self.stdout.write_text(self.stderr.read_text())
        with self.assertRaisesRegex(ValueError, 'outside'):self.phase(self.result, self.row, self.stdout, self.stderr, self.identity, self.evidence)
        with self.assertRaises(ValueError):adapter.make_handler_adapter('0' * 64, profile_path=self.profile)
        self.plan.write_text('changed')
        with self.assertRaisesRegex(ValueError, 'metadata drift'):self.phase.native_requirement('core')

    def test_activation_mapping_identity_must_match_backend_controls(self):
        mapping = self.phase.native_requirement('core')
        principal_block.validate_phase_target(self.phase, 'core', mapping)
        mapping['artifacts_sha256'].pop(str(self.shim))
        with self.assertRaisesRegex(ValueError, 'identity'):principal_block.validate_phase_target(self.phase, 'core', mapping)
        with self.assertRaisesRegex(ValueError, 'no accepted'):principal_block.validate_phase_target(self.phase, 'bamboo', {})

    def test_explicit_venv_command_token_preserves_alias_and_actual_executable(self):
        alias = self.root / 'venv-python';alias.symlink_to(self.target)
        self.record['accepted_native_targets']['core']['command_token'] = str(alias)
        self.profile.write_text(campaign.json_text(self.record))
        phase = adapter.make_handler_adapter(campaign.digest(self.profile), profile_path=self.profile)
        command = ['bash', '/wrapper/with_env.sh', str(alias), '-B', '/frozen/analysis.py']
        activated = phase.prepare_command(command, 'core')
        self.assertEqual(activated[-3:], command[-3:])
        self.assertIn('RDF_BENCH_ROOT_PHASE_EXE=' + str(self.target), activated)
        self.assertNotIn(str(self.target), activated)
        alias.unlink();other = self.root / 'other-python';other.write_text('different runtime');alias.symlink_to(other)
        with self.assertRaisesRegex(ValueError, 'command token'):phase.prepare_command(command, 'core')

    def test_native_analysis_row_aliases_still_activate_the_original_command(self):
        calls = []
        def phase(*arguments):pass
        phase.prepare_command = lambda command, backend: calls.append(backend) or ['activated'] + command
        for backend in ('bare', 'core', 'numba', 'bamboo', 'bamboo-compiled'):
            self.assertEqual(principal_block.activated_command(phase, dict(backend=backend, command=['original'])), ['activated', 'original'])
        for backend in ('coffea', 'columnflow'):
            self.assertEqual(principal_block.activated_command(phase, dict(backend=backend, command=['original'])), ['original'])
        self.assertEqual(calls, ['bare', 'core', 'numba', 'bamboo', 'bamboo-compiled'])

    def test_accepted_replay_helper_appends_preserving_original_frontend_and_runtime(self):
        helper = self.root / 'replay-helpers';helper.mkdir()
        source = helper / 'replay_inputs.py';source.write_text('fake companion, never imported')
        self.record['accepted_native_targets']['core'].update(pythonpath_append=[str(helper)], extra_source_sha256={str(source): campaign.digest(source)})
        self.profile.write_text(campaign.json_text(self.record))
        phase = adapter.make_handler_adapter(campaign.digest(self.profile), profile_path=self.profile)
        command = ['bash', '/wrapper', 'env', 'PYTHONPATH=/original/frontend:/original/root', str(self.target), '--kernel', '/frozen/kernel']
        result = phase.prepare_command(command, 'core')
        self.assertIn('PYTHONPATH=/original/frontend:/original/root:' + str(helper), result)
        self.assertEqual(result[-3:], command[-3:])
        self.assertIn(str(source), phase.phase_parser_dependencies)
        with self.assertRaisesRegex(ValueError, 'PYTHONPATH'):phase.validate_command([str(self.target)], 'core')
        source.write_text('changed companion')
        with self.assertRaisesRegex(ValueError, 'metadata drift'):phase.prepare_command(command, 'core')

    def test_compiled_child_mode_rejects_direct_prefix_and_parses_actual_child_stream(self):
        target = self.record['accepted_native_targets'].pop('core')
        target['activation_mode'] = 'compiled-bamboo-late-child-driver-v1'
        self.record['accepted_native_targets']['bamboo-compiled'] = target
        for name in ('fixture-', 'replay-'):
            self.record['correctness_proofs'][name + 'bamboo-compiled'] = self.record['correctness_proofs'].pop(name + 'core')
        self.profile.write_text(campaign.json_text(self.record))
        phase = adapter.make_handler_adapter(campaign.digest(self.profile), profile_path=self.profile)
        with self.assertRaisesRegex(ValueError, 'distinct late-child'):phase.prepare_command([str(self.target)], 'bamboo-compiled')
        self.row['backend'] = 'bamboo-compiled'
        native = Path(self.row['result']).with_suffix('.native.log');native.write_text(self.stderr.read_text())
        self.stderr.write_text('parent stderr, no native phase entries')
        proof = phase(self.result, self.row, self.stdout, self.stderr, self.identity, self.evidence)
        self.assertEqual(set(proof['log_sha256']), {str(native)})

    def test_wrong_large_metadata_reference_fails_at_read_bound(self):
        path = self.root / 'not-json';path.write_bytes(b'x' * 128)
        with patch.object(adapter, 'METADATA_LIMIT', 64):
            with self.assertRaisesRegex(ValueError, 'size bound exceeded'):adapter.metadata_sha(path)


if __name__ == '__main__':
    unittest.main()
