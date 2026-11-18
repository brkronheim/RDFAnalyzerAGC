"""Portable metadata/mocked dispatch tests; no backend, dataset or child imports."""
import os
import fcntl
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

import followup_driver as driver
import sustained_campaign as campaign


class ContinuationTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.rows=[]
        self.actual_first_report=driver.first_report
        first=self.root/'first.json';first.write_text(campaign.json_text(dict(sustained_plan=dict(replay_manifest_path=str(self.root/'replay.json')))))
        for block in driver.ORDER:
            path=self.root/(block+'.json');ready=self.root/(block+'-ready.json')
            path.write_text(campaign.json_text(dict(block=block,plan_sha256='unused')));ready.write_text('{}')
            self.rows.append(dict(block=block,plan=str(path),readiness=str(ready),plan_sha256='unused',deadline_s=9900))
        self.plan=dict(schema='mock',output=str(self.root/'output'),deadline_s=64560,rows=self.rows,
            source_sha256={},metadata_sha256={},maximum_first_wait_s=9900,first_principal_plan=str(first))
        self.plan['plan_sha256']=campaign.finite.canonical_hash(self.plan)
        self.ready=dict(schema='agc-ht10-followup-readiness-v1',accepted=True,plan_sha256=self.plan['plan_sha256'],source_sha256={},scope='five explicitly reviewed remaining paired blocks')
        self.backend=Mock();self.backend.execute.return_value=dict(accepted=True)
        self.patchers=[patch.object(driver,'sources',return_value={}),patch.object(driver,'checked_plan',side_effect=lambda p:campaign.read(p)),
            patch.object(driver,'transition_worker_affinity',return_value=dict(before=[81],after=[82],scope='mock only')),
            patch.object(driver,'module_for',return_value=(self.backend,Mock())),
            patch.object(driver,'first_report',return_value=dict(accepted=True,workers=['first14'])),
            patch.object(driver,'accepted_report',side_effect=lambda plan,row:dict(accepted=True,block=row['block'])),
            patch.dict(os.environ,driver.LIBRARY_ENV)]
        for item in self.patchers:item.start();self.addCleanup(item.stop)
        for key in ('LD_PRELOAD','LD_DEBUG','RDF_BENCH_ROOT_PHASE_EXE'):
            patcher=patch.dict(os.environ,{key:''});patcher.start();self.addCleanup(patcher.stop)

    def run_plan(self,**options):
        return driver.run(self.plan,self.plan['plan_sha256'],self.ready,clock=lambda:0,**options)

    def test_sequential_five_reports_and_complete_resume_do_not_repeat_workers(self):
        state=self.run_plan();self.assertTrue(state['accepted']);self.assertEqual(state['phase'],'complete')
        self.assertEqual([row['block'] for row in state['rows']],list(driver.ORDER))
        self.assertEqual(self.backend.execute.call_count,5)
        self.run_plan();self.assertEqual(self.backend.execute.call_count,5)

    def test_missing_first_report_defers_without_output_or_workers(self):
        with patch.object(driver,'first_report',side_effect=FileNotFoundError):
            state=self.run_plan()
        self.assertEqual(state['phase'],'deferred');self.assertTrue((Path(self.plan['output'])/'STATE.json').exists())
        self.backend.execute.assert_not_called()

    def test_source_and_readiness_drift_fail_before_workers(self):
        with patch.object(driver,'sources',return_value={'drift':'bad'}):
            with self.assertRaisesRegex(ValueError,'source drift'):self.run_plan()
        with self.assertRaisesRegex(ValueError,'readiness'):driver.run(self.plan,self.plan['plan_sha256'],{})
        self.backend.execute.assert_not_called()

    def test_host_deferral_stops_and_resumes_only_suffix(self):
        self.backend.execute.side_effect=[dict(accepted=True),dict(accepted=False,phase='deferred')]
        state=self.run_plan();self.assertEqual(state['phase'],'deferred');self.assertEqual(len(state['rows']),1)
        self.backend.execute.side_effect=None;self.backend.execute.return_value=dict(accepted=True)
        state=self.run_plan();self.assertTrue(state['accepted']);self.assertEqual(self.backend.execute.call_count,6)

    def test_failure_has_no_skip_or_implicit_retry(self):
        self.backend.execute.side_effect=RuntimeError('fixture failure')
        with self.assertRaises(RuntimeError):self.run_plan()
        with self.assertRaisesRegex(ValueError,'cannot implicitly resume'):self.run_plan()
        self.assertEqual(self.backend.execute.call_count,1)

    def test_missing_global_headroom_defers_without_worker(self):
        state=driver.run(self.plan,self.plan['plan_sha256'],self.ready,clock=Mock(side_effect=[0,60000,60000]))
        self.assertEqual(state['phase'],'deferred');self.backend.execute.assert_not_called()

    def test_bounded_metadata_wait_precedes_all_workers(self):
        now=[0];calls=[0]
        def report(plan):
            calls[0]+=1
            if calls[0]==1:
                self.backend.execute.assert_not_called();raise FileNotFoundError
            return dict(accepted=True)
        def sleep(seconds):self.assertEqual(seconds,30);now[0]+=seconds
        with patch.object(driver,'first_report',side_effect=report):
            state=driver.run(self.plan,self.plan['plan_sha256'],self.ready,clock=lambda:now[0],sleep=sleep,wait_first_s=60)
        self.assertTrue(state['accepted']);self.assertEqual(now[0],30)

    def test_changed_saved_report_or_incomplete_complete_state_rejects(self):
        state=self.run_plan();Path(state['rows'][0]['report']).write_text('{}')
        with self.assertRaisesRegex(ValueError,'report evidence drift'):self.run_plan()

    def test_queue_reporting_remains_pending_even_when_block_checkpoint_is_complete(self):
        queue=self.root/'first-queue';queue.mkdir()
        (queue/'STATE.json').write_text(campaign.json_text(dict(phase='reporting',accepted=False)))
        with self.assertRaises(driver.FirstPending):self.actual_first_report(dict(first_queue=str(queue)))
        (queue/'STATE.json').write_text(campaign.json_text(dict(phase='complete',accepted=True)))
        with self.assertRaisesRegex(ValueError,'missing or malformed'):self.actual_first_report(dict(first_queue=str(queue)))

    def test_kernel_lock_rejects_second_controller_without_dispatch(self):
        output=Path(self.plan['output']);output.mkdir()
        with (output/'LOCK').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaisesRegex(ValueError,'already owned'):self.run_plan()
        self.backend.execute.assert_not_called()

    def test_foreign_state_rejection_preserves_bytes(self):
        output=Path(self.plan['output']);output.mkdir()
        path=output/'STATE.json';before=b'{"plan_sha256":"other-owner","phase":"complete","accepted":true}\n'
        path.write_bytes(before)
        with self.assertRaisesRegex(ValueError,'different continuation'):self.run_plan()
        self.assertEqual(path.read_bytes(),before);self.backend.execute.assert_not_called()

    def test_completed_first_queue_binds_saved_report_review_capture_and_absent_groups(self):
        queue=self.root/'accepted-queue';queue.mkdir()
        def write(name,value):(queue/name).write_text(campaign.json_text(value))
        report=dict(accepted=True,workers=[{}]*14)
        write('REPORT.json',report);write('CAPTURE.json',dict(sha256={}))
        write('ROOT_REVIEW.json',dict(accepted_for_launch=True,capture_sha256=campaign.digest(queue/'CAPTURE.json'),plan_sha256='first'))
        write('HOST_CONTEXT.json',dict(pid_namespace='test-namespace'))
        state=dict(phase='complete',accepted=True,report_sha256=campaign.digest(queue/'REPORT.json'),
            owned_groups_now={str(30000+i):dict(absent=True) for i in range(16)},process_group=50000,reporter_pid=50001)
        for kind in ('coordinator','reporter'):
            state[kind+'_returncode']=0;state[kind+'_final_cleanup']=dict(sigkill_sent=False)
        write('STATE.json',state)
        first=self.root/'accepted-first.json';first.write_text(campaign.json_text(dict(plan_sha256='first')))
        plan=dict(first_queue=str(queue),first_principal_plan=str(first),first_principal_plan_sha256='first')
        with patch.object(driver.principal_report,'report',return_value=report),patch.object(driver.os,'readlink',return_value='test-namespace'), \
                patch.object(driver.os,'killpg',side_effect=ProcessLookupError) as groups:
            self.assertEqual(self.actual_first_report(plan),report)
            self.assertEqual(len(groups.call_args_list),18)
            self.assertTrue(all(args.args[1]==0 for args in groups.call_args_list))
            (queue/'REPORT.json').write_text('{}')
            with self.assertRaisesRegex(ValueError,'saved report differs'):self.actual_first_report(plan)


if __name__=='__main__':unittest.main()
