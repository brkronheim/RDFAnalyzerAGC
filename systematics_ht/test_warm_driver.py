"""Mock concrete wiring and tiny selected artifacts; never launches analysis."""
from contextlib import redirect_stderr
import io
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import sustained_campaign as campaign
import test_sustained_campaign as fixtures
import warm_driver as driver


def fake_phase(*arguments):
    raise AssertionError('mock phase must not be executed')


class WarmDriverTests(unittest.TestCase):
    def setUp(self):
        self.helper = fixtures.SustainedTests(methodName='test_default_metadata_plan_opens_no_datasets_or_output')
        self.helper.setUp();self.addCleanup(self.helper.doCleanups)
        fixtures.use_test_gate_sources(self, driver, self.helper.root)
        self.output = self.helper.root / 'driver-proposal'

    @unittest.skipUnless(driver.root_handler_adapter.PROFILE.is_file(), "requires the historical ROOT activation profile")
    def test_metadata_default_records_missing_native_controls_without_output(self):
        plan = driver.build_plan(self.helper.manifest, self.output, self.helper.calibration, driver.root_handler_adapter.PROFILE)
        self.assertFalse(self.output.exists());self.assertFalse(plan['launch_supported'])
        self.assertIn('bare', plan['mapping_requirements']);self.assertIn('core', plan['mapping_requirements'])
        self.assertTrue(any('numba' in item for item in plan['blockers']))
        self.assertEqual(plan['warm_plan']['logical_events'], 1200000)
        self.assertEqual(plan['replay_interpreter']['resolved_target'], str(Path(plan['replay_interpreter']['path']).resolve()))
        with patch.object(driver.principal_block, 'policy') as policy:
            with self.assertRaisesRegex(ValueError, 'without missing'):driver.execute(plan, plan['plan_sha256'], {})
            policy.assert_not_called()

    def test_actual_runtime_guard_rehashes_selected_closure_and_resolved_alias(self):
        path = self.helper.root / 'fake-runtime';path.write_text('selected runtime, not loaded')
        item = dict(executable=str(path), command_token=str(path), executable_sha256=campaign.digest(path), artifacts_sha256={str(path): campaign.digest(path)})
        inventory = {str(path): dict(sha256=campaign.digest(path), resolved_target=str(path.resolve()))}
        plan = dict(warm_plan=dict(artifact_sha256={str(path): campaign.digest(path)}, calibration_metadata_sha256={}, calibration_runtime_inventory=inventory),
            source_sha256={}, mapping_requirements=dict(core=item), finite_plan=dict(source_manifests=[dict(path='manifest')]))
        phase = Mock();phase.phase_parser_dependencies={};phase.native_requirement=lambda backend: item
        runner = Mock();verify = driver.runtime_guard(plan, phase, runner)
        self.assertEqual(verify()['runtime_inventory'], inventory);runner.verify_sources.assert_called_once_with('manifest')
        path.write_text('changed selected runtime')
        with self.assertRaisesRegex(ValueError, 'drift'):verify()

    def test_concrete_execute_passes_replay_profile_and_owned_guards_to_private_producer(self):
        target = self.helper.root / 'fake-target';target.write_text('fake, not executed')
        item = dict(executable=str(target), command_token=str(target), executable_sha256=campaign.digest(target), artifacts_sha256={str(target): campaign.digest(target)})
        profile = self.helper.root / "profile.json"
        profile.write_text("{}")
        with patch.object(fake_phase, 'native_requirement', lambda backend: item, create=True), patch.object(fake_phase, 'phase_parser_dependencies', {}, create=True), \
                patch.object(driver.root_handler_adapter, 'make_handler_adapter', return_value=fake_phase), patch.object(Path, 'is_file', return_value=True):
            plan = driver.build_plan(self.helper.manifest, self.output, self.helper.calibration, profile)
        self.assertFalse(plan['blockers']);self.assertTrue(plan['launch_supported'])
        ready = dict(schema='agc-ht10-warm-driver-readiness-v1', accepted=True, plan_sha256=plan['plan_sha256'],
            source_sha256=driver.sources(), scope='11point warm pilot only; no sustained launch')
        runner = Mock();runner.require_ready.return_value=dict(ready=True, host=dict(accepted=True))
        verify = Mock(return_value={'runtime': 'mocked'})
        callback = Mock();replay = SimpleNamespace(make_replay_guard=Mock(return_value=callback), required_sources=lambda path: [str(driver.GATE_HELPER)])
        with patch.object(fake_phase, 'phase_parser_dependencies', {}, create=True), patch.object(driver.principal_block, 'policy'), patch.object(driver.root_handler_adapter, 'make_handler_adapter', return_value=fake_phase), \
                patch.object(driver.campaign.finite, '_load_step_runner', return_value=runner), patch.object(driver, 'runtime_guard', return_value=verify), \
                patch.object(driver, 'load_replay_module', return_value=replay), patch.object(driver.warm_pilot, 'run_pilot', return_value={'accepted': 'mocked'}) as produce:
            self.assertEqual(driver.execute(plan, plan['plan_sha256'], ready), {'accepted': 'mocked'})
        self.assertIs(produce.call_args.kwargs['verify_replay'], callback)
        self.assertIs(produce.call_args.kwargs['phase_parser'], fake_phase)
        self.assertEqual(replay.make_replay_guard.call_args.kwargs['gate_helper'], driver.GATE_HELPER)
        self.assertEqual(replay.make_replay_guard.call_args.kwargs['interpreter_identity'], plan['replay_interpreter'])
        self.assertEqual(replay.make_replay_guard.call_args.kwargs['python'], plan['replay_interpreter']['path'])
        self.assertFalse(self.output.exists())

    def test_explicit_cli_cannot_infer_execution_readiness(self):
        with patch('sys.argv', ['warm_driver.py', '--run']), redirect_stderr(io.StringIO()), patch.object(driver, 'execute') as execute:
            with self.assertRaises(SystemExit):driver.main()
            execute.assert_not_called()

    def test_hash_child_interpreter_is_bound_separately_from_analysis_runtime(self):
        first = self.helper.root / 'first-python';first.write_text('same fake interpreter bytes')
        second = self.helper.root / 'second-python';second.write_bytes(first.read_bytes())
        token = self.helper.root / 'selected-python';token.symlink_to(first)
        plan = dict(warm_plan=dict(artifact_sha256={}, calibration_metadata_sha256={}, calibration_runtime_inventory={}),
            source_sha256={}, mapping_requirements={}, finite_plan=dict(source_manifests=[]),
            replay_interpreter=dict(path=str(token), resolved_target=str(first), sha256=campaign.digest(token)))
        phase = SimpleNamespace(phase_parser_dependencies={})
        verify = driver.runtime_guard(plan, phase, Mock())
        self.assertEqual(verify()['artifact_sha256'][str(token)], campaign.digest(first))
        token.unlink();token.symlink_to(second)
        with self.assertRaisesRegex(ValueError, 'interpreter resolved target'):verify()

    def test_compiled_controller_token_keeps_its_own_hash_separate_from_native_binary(self):
        binary = self.helper.root / 'fake-native';binary.write_text('native executable')
        python = self.helper.root / 'fake-controller';python.write_text('different Python executable')
        mapping = dict(executable=str(binary), executable_sha256=campaign.digest(binary), command_token=str(python),
            command_token_sha256=campaign.digest(python), artifacts_sha256={str(binary): campaign.digest(binary)},
            source_artifacts_sha256={str(python): campaign.digest(python)})
        plan = dict(warm_plan=dict(artifact_sha256={}, calibration_metadata_sha256={}, calibration_runtime_inventory={}),
            source_sha256={}, mapping_requirements={'bamboo-compiled': mapping}, finite_plan=dict(source_manifests=[]))
        phase = SimpleNamespace(phase_parser_dependencies={}, native_requirement=lambda backend: mapping)
        observed = driver.runtime_guard(plan, phase, Mock())()
        self.assertEqual(observed['artifact_sha256'][str(python)], campaign.digest(python))
        self.assertNotEqual(observed['artifact_sha256'][str(python)], observed['artifact_sha256'][str(binary)])

    def test_parent_path_selection_is_explicit_and_does_not_claim_nested_exec_proof(self):
        observed = driver.program_resolution({})
        self.assertTrue(Path(observed['programs']['python3']['path']).is_absolute())
        self.assertIn('not proof of every nested exec', observed['scope'])
        plan = dict(warm_plan=dict(artifact_sha256={}, calibration_metadata_sha256={}, calibration_runtime_inventory={}),
            source_sha256={}, mapping_requirements={}, finite_plan=dict(source_manifests=[]), program_resolution=observed)
        verify = driver.runtime_guard(plan, SimpleNamespace(phase_parser_dependencies={}), Mock())
        verify()
        with patch.object(driver, 'program_resolution', return_value={}):
            with self.assertRaisesRegex(ValueError, 'PATH selection'):verify()


if __name__ == '__main__':
    unittest.main()
