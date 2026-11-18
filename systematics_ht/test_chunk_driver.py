"""Chunk wiring mocks; never launches a backend, reader, hash child or ROOT."""
from contextlib import redirect_stderr
import io
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

import chunk_driver as driver
import sustained_campaign as campaign
import test_sustained_campaign as fixtures


def fake_phase(*args):raise AssertionError('mock phase must not execute')


class DriverTests(unittest.TestCase):
    def setUp(self):
        self.helper=fixtures.SustainedTests(methodName='test_default_metadata_plan_opens_no_datasets_or_output')
        self.helper.setUp();self.addCleanup(self.helper.doCleanups)
        fixtures.use_test_gate_sources(self, driver.warm_driver, self.helper.root)
        self.root=self.helper.root;self.output=self.root/'chunk-proposal'
        source=campaign.build_plan(self.helper.manifest,self.output,self.helper.calibration,self.helper.make_pilot())
        self.source=self.root/'sustained-plan.json';self.source.write_text(campaign.json_text(source))
        prior=dict(block='principal-pair0',sustained_plan=source)
        prior['plan_sha256']=campaign.finite.canonical_hash(prior)
        (self.root/'PRINCIPAL_PAIR0_PLAN.json').write_text(campaign.json_text(prior))
        self.profile=self.root/'profile.json';self.profile.write_text('{}')
        self.mapping=dict(executable='/mock/native',executable_sha256='0'*64,command_token='/mock/python',artifacts_sha256={'/mock/lib':'1'*64})
        with patch.object(fake_phase,'native_requirement',lambda backend:self.mapping,create=True),patch.object(fake_phase,'validate_command',lambda *args:None,create=True),patch.object(fake_phase,'phase_parser_dependencies',{},create=True),patch.object(driver,'phase_for',return_value=fake_phase):
            self.plan=driver.build_plan(self.source,self.profile,self.profile)

    def readiness(self):
        return dict(schema='agc-ht10-chunk-driver-readiness-v1',accepted=True,
            plan_sha256=self.plan['plan_sha256'],source_sha256=driver.sources(),scope='one reviewed chunk paired block only')

    def test_default_plan_binds_exact_calibration_warm_sources_and_cost_without_output(self):
        self.assertFalse(self.output.exists());self.assertEqual(self.plan['cost']['block_workers'],12)
        self.assertAlmostEqual(self.plan['cost']['block_processing_floor_h'],12*300/3600)
        self.assertEqual(self.plan['cost']['full_campaign_floor']['total_workers'],78)
        self.assertEqual(self.plan['benchmark_library_env'],dict(OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1'))
        self.assertEqual(self.plan['principal_prerequisite']['planning_status'],'awaiting-execution-validation')

    def test_first_principal_checkpoint_report_required_before_policy_or_input_scan(self):
        with patch.object(driver.chunk_block,'policy') as policy,patch.object(driver.principal_report,'report',side_effect=FileNotFoundError):
            with self.assertRaisesRegex(ValueError,'complete accepted first14'):driver.execute(self.plan,self.plan['plan_sha256'],self.readiness())
            policy.assert_not_called()
        with patch.object(driver.principal_report,'report',return_value=dict(accepted=True,workers=[{}]*14,artifact_sha256={})):
            self.assertTrue(driver.accepted_principal(self.plan)['accepted'])

    def test_saved_drift_or_missing_readiness_reject_before_policy_or_launch(self):
        with patch.object(driver.chunk_block,'policy') as policy:
            with self.assertRaisesRegex(ValueError,'readiness'):driver.execute(self.plan,self.plan['plan_sha256'],{})
            policy.assert_not_called()
        source=campaign.read(self.source);source['common_passes']+=1;self.source.write_text(campaign.json_text(source))
        with self.assertRaisesRegex(ValueError,'whole-plan hash'):driver.build_plan(self.source,self.profile,self.profile)

    def test_concrete_wiring_propagates_child_deadline_and_matched_library_environment(self):
        runner=Mock();preflight={'accepted':'mocked-preflight'};postflight={'accepted':'mocked-postflight'}
        def prepare():
            path=Path(self.plan['sustained_plan']['replay_manifest_path']);path.parent.mkdir(exist_ok=True)
            path.write_text(campaign.json_text(self.plan['sustained_plan']['replay_manifest']))
            return preflight
        callback=Mock()
        replay=SimpleNamespace(required_sources=lambda _: [str(driver.warm_driver.GATE_HELPER)],make_replay_guard=Mock(return_value=callback))
        observed=[]
        def block(*args,**options):
            self.assertTrue(Path(self.plan['sustained_plan']['replay_manifest_path']).exists())
            self.assertEqual(options['verify_replay'](),preflight)
            self.assertEqual(options['verify_replay'](),postflight)
            options['process_runner'](['not-executed'],self.root/'not-created',7200)
            observed.append(options)
            return dict(accepted='mocked')
        with patch.object(driver.chunk_block,'policy'),patch.object(driver,'phase_for',return_value=fake_phase),patch.object(fake_phase,'phase_parser_dependencies',{},create=True), \
                patch.object(driver,'accepted_principal',return_value=dict(artifact_sha256={})), \
                patch.object(driver.campaign.finite,'_load_step_runner',return_value=runner),patch.object(driver.warm_driver,'runtime_guard',return_value=Mock()), \
                patch.object(driver.warm_driver,'load_replay_module',return_value=replay),patch.object(driver.chunk_block,'run_block',side_effect=block), \
                patch.object(driver.chunk_block,'validate_ready'),patch.object(driver.principal_owned,'run_owned',return_value={'mocked':True}) as child:
            callback.side_effect=lambda:prepare() if callback.call_count==1 else postflight
            self.assertEqual(driver.execute(self.plan,self.plan['plan_sha256'],self.readiness()),{'accepted':'mocked'})
        self.assertEqual(callback.call_count,2)
        self.assertTrue(child.call_args.kwargs['absolute_deadline'])
        for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):self.assertEqual(child.call_args.kwargs['env'][key],'1')
        self.assertEqual(child.call_args.kwargs['minimum_remaining_s'],330)

    def test_explicit_cli_has_no_inferred_readiness(self):
        with patch('sys.argv',['chunk_driver.py','--run']),redirect_stderr(io.StringIO()),patch.object(driver,'execute') as execute:
            with self.assertRaises(SystemExit):driver.main()
            execute.assert_not_called()

    def test_known_failed_checkpoint_is_rejected_before_policy_or_input_scan(self):
        path=self.output/'blocks/chunk-pair0/CHECKPOINT.json';path.parent.mkdir(parents=True)
        path.write_text(campaign.json_text(dict(phase='failed')))
        with patch.object(driver.chunk_block,'policy') as policy,patch.object(driver.warm_driver,'load_replay_module') as replay:
            with self.assertRaisesRegex(ValueError,'no input scan'):driver.execute(self.plan,self.plan['plan_sha256'],self.readiness())
            policy.assert_not_called();replay.assert_not_called()


if __name__=='__main__':unittest.main()
