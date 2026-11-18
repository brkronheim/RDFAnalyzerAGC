"""Tiny temporary-file staging only; no datasets, host gates or real waiting."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import subprocess
import unittest
from unittest.mock import patch

import stage_local_inputs as stage


class Clock:
    def __init__(self):self.now=0.;self.sleeps=[]
    def __call__(self):return self.now
    def sleep(self,seconds):self.sleeps.append(seconds);self.now+=seconds


class StagingTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(prefix='rdf-agc-stage-unit-')
        self.addCleanup(self.temporary.cleanup)
        self.root=Path(self.temporary.name)
        self.files=[]
        for index in range(6):
            path=self.root/f'source-{index}.root';payload=bytes([index])*8;path.write_bytes(payload)
            self.files.append(dict(url=str(path),bytes=8,entries=index,sha256=hashlib.sha256(payload).hexdigest()))
        self.manifest=self.root/'declared.json';self.manifest.write_text(json.dumps(dict(files=self.files)))
        # A compliant target name inside /tmp is only a planned string; tiny engine
        # tests override it to the already-owned private TemporaryDirectory subtree.
        gate = self.root/'private-v6/FROZEN_SOURCES.json'
        gate.parent.mkdir()
        gate.write_text('{}')
        self.plan=self.metadata_plan(self.manifest,'/tmp/rdf-agc-ht10-local-unit-only')
        self.plan['output']=str(self.root/'staged')
        for index,row in enumerate(self.plan['files']):row['target']=str(self.root/'staged'/f'{index:02d}-source-{index}.root')
        self.plan['rate_bytes_per_s']=8
        self.clock=Clock();self.gates=[]
    def metadata_plan(self, *args, **kwargs):
        return stage.metadata_plan(*args, preparation=self.root, **kwargs)

    def gate(self):
        self.gates.append(self.clock());self.clock.sleep(5)
        return dict(ready=True,host=dict(accepted=True,interval_s=5))
    def copy(self,**kwargs):
        return stage.stage_files(self.plan,gate=self.gate,clock=self.clock,sleep=self.clock.sleep,
            disk_usage=lambda path:SimpleNamespace(free=100*stage.GIB),
            mount_reader=lambda path:dict(filesystem='xfs',mountpoint='/tmp'),
            block_bytes=4,window_bytes=8,**kwargs)
    def test_plan_default_reads_only_manifest_and_helper_metadata(self):
        original_stat=Path.stat;original_open=Path.open
        sources={Path(item['url']) for item in self.files};target=Path('/tmp/rdf-agc-ht10-local-plan-never-created')
        def guarded_stat(path,*args,**kwargs):
            if path in sources or path==target:raise AssertionError('planning statted dataset/target')
            return original_stat(path,*args,**kwargs)
        def guarded_open(path,*args,**kwargs):
            if path in sources:raise AssertionError('planning opened dataset')
            return original_open(path,*args,**kwargs)
        with patch.object(Path,'stat',guarded_stat),patch.object(Path,'open',guarded_open),patch.object(stage,'run_managed') as run:
            with patch('sys.argv',['stage_local_inputs.py','--input-list',str(self.manifest),'--output',str(target),'--preparation',str(self.root)]),redirect_stdout(io.StringIO()) as output:
                self.assertEqual(stage.main(),0)
            run.assert_not_called()
            plan=json.loads(output.getvalue())
        self.assertEqual(plan['total_bytes'],48)
        self.assertEqual(plan['required_free_bytes'],96+64*stage.GIB)
        self.assertFalse(plan['dataset_opened']);self.assertFalse(plan['dataset_stat_called'])
        self.assertEqual(plan['gate_manifest_sha256'],hashlib.sha256((self.root/'private-v6/FROZEN_SOURCES.json').read_bytes()).hexdigest())
    def test_bad_metadata_and_limits_fail_without_opening_sources(self):
        for options in (dict(rate_mib=8.001),dict(rate_mib=0),dict(rate_mib=float('nan')),dict(timeout=7201),dict(timeout=29)):
            with self.subTest(options=options),self.assertRaises(ValueError):
                self.metadata_plan(self.manifest,'/tmp/rdf-agc-ht10-local-unit-only',**options)
        for target in ('/data/staged','/tmp/not-named','/tmp/rdf-agc-ht10-local-x/child','/tmp/rdf-agc-ht10-local-x/../oops'):
            with self.subTest(target=target),self.assertRaises(ValueError):self.metadata_plan(self.manifest,target)
        bad=dict(self.files[0],entries=True)
        self.manifest.write_text(json.dumps(dict(files=[bad,*self.files[1:]])))
        with self.assertRaises(ValueError):self.metadata_plan(self.manifest,'/tmp/rdf-agc-ht10-local-unit-only')
    def test_copy_full_identity_manifest_and_source_proofs(self):
        result=self.copy();self.assertTrue(result['accepted'])
        saved=json.loads((self.root/'staged/inputs.json').read_text())
        self.assertEqual(saved['total_bytes'],48);self.assertEqual(saved['total_entries'],15)
        self.assertEqual(len(self.gates),8)  # before, six full windows, final partial-window gate
        self.assertEqual(len(saved['staging']['source_proofs']),6)
        for row,source,proof in zip(saved['files'],self.files,saved['staging']['source_proofs']):
            self.assertEqual(Path(row['url']).read_bytes(),Path(source['url']).read_bytes())
            self.assertEqual(row['sha256'],source['sha256'])
            self.assertEqual(row['staging_source_url'],source['url'])
            self.assertEqual(proof['before'],proof['path_after'])
            self.assertEqual(proof['before'],proof['opened_after'])
        self.assertFalse(list((self.root/'staged').glob('*.partial')))
        self.assertEqual(json.loads((self.root/'staged/PROGRESS.json').read_text())['phase'],'complete')
    def test_pacer_has_no_pause_or_blocked_read_credit(self):
        clock=Clock();pacer=stage.Pacer(8,clock,clock.sleep)
        pacer.before_read(4,lambda:None);pacer.before_read(4,lambda:None)
        self.assertEqual(clock(),.5)
        clock.now+=100;pacer.before_read(4,lambda:None)
        pacer.before_read(4,lambda:None)
        self.assertEqual(clock(),101.)
        clock.now+=5;pacer.reset();pacer.before_read(4,lambda:None);pacer.before_read(4,lambda:None)
        self.assertEqual(clock(),106.5)
    def test_busy_gate_preserves_partial_and_no_completed_manifest(self):
        calls=[]
        def gate():
            calls.append(1)
            return dict(ready=True,host=dict(accepted=len(calls)==1))
        with patch.object(self,'gate',gate),self.assertRaisesRegex(RuntimeError,'busy'):
            self.copy()
        self.assertTrue(list((self.root/'staged').glob('.*.partial')))
        self.assertFalse((self.root/'staged/inputs.json').exists())
        state=json.loads((self.root/'staged/PROGRESS.json').read_text())
        self.assertEqual(state['phase'],'failed');self.assertEqual(state['bytes_copied'],8)
    def test_source_change_after_read_rejected_and_partial_retained(self):
        calls=[]
        def gate():
            calls.append(1)
            if len(calls)==2:
                source=Path(self.files[0]['url']);before=source.stat();source.write_bytes(b'changed!')
                os.utime(source,ns=(before.st_atime_ns,before.st_mtime_ns+1000000))
            return dict(ready=True,host=dict(accepted=True))
        with patch.object(self,'gate',gate),self.assertRaisesRegex(ValueError,'source identity changed'):
            self.copy()
        self.assertFalse((self.root/'staged/inputs.json').exists())
        self.assertTrue(list((self.root/'staged').glob('.*.partial')))
    def test_wrong_checksum_and_existing_outputs_never_overwritten(self):
        self.plan['files'][0]['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'checksum'):
            self.copy()
        self.assertFalse((self.root/'staged/inputs.json').exists())
        marker=self.root/'staged/marker';marker.write_text('preserve')
        with self.assertRaises(FileExistsError):self.copy()
        self.assertEqual(marker.read_text(),'preserve')
        final=self.root/'already.json';final.write_text('preserve')
        with self.assertRaises(FileExistsError):stage.fresh_json(final,dict(accepted=True))
        self.assertEqual(final.read_text(),'preserve')
    def test_capacity_and_deadline_fail_closed(self):
        with patch.object(stage.shutil,'disk_usage',return_value=SimpleNamespace(free=0)):
            with self.assertRaisesRegex(ValueError,'free space'):
                stage.stage_files(self.plan,gate=self.gate,clock=self.clock,sleep=self.clock.sleep,
                    disk_usage=lambda path:SimpleNamespace(free=0),mount_reader=lambda path:dict(filesystem='xfs'))
        self.assertFalse((self.root/'staged/inputs.json').exists())
        self.plan['output']=str(self.root/'timeout')
        for row in self.plan['files']:row['target']=str(self.root/'timeout'/Path(row['target']).name)
        self.plan['timeout_s']=30
        def slow_gate():self.clock.now+=11;return dict(ready=True,host=dict(accepted=True))
        with patch.object(self,'gate',slow_gate),self.assertRaises(TimeoutError):self.copy()
        self.assertFalse((self.root/'timeout/inputs.json').exists())
    def test_local_readback_failure_and_nonlocal_target_refused(self):
        with patch.object(stage,'digest_file',return_value='0'*64),self.assertRaisesRegex(ValueError,'readback'):
            self.copy()
        self.assertFalse((self.root/'staged/inputs.json').exists())
        self.plan['output']=str(self.root/'nonlocal')
        with self.assertRaisesRegex(ValueError,'XFS'):
            stage.stage_files(self.plan,gate=self.gate,mount_reader=lambda path:dict(filesystem='nfs'))
        self.assertFalse((self.root/'nonlocal/inputs.json').exists())
    def test_source_aliases_cannot_substitute_for_six_physical_files(self):
        alias=self.root/'source-alias.root';alias.symlink_to(self.files[0]['url'])
        self.plan['files'][1]['source_url']=str(alias)
        with self.assertRaisesRegex(ValueError,'distinct physical'):
            self.copy()
        self.assertFalse((self.root/'staged/inputs.json').exists())
        self.assertFalse(list((self.root/'staged').glob('.*.partial')))
    def test_short_writes_are_completed_before_checksum_and_publication(self):
        original=Path.open
        class ShortWriter:
            def __init__(self,stream):self.stream=stream
            def __enter__(self):self.stream.__enter__();return self
            def __exit__(self,*args):return self.stream.__exit__(*args)
            def write(self,value):return self.stream.write(value[:1])
            def flush(self):return self.stream.flush()
            def fileno(self):return self.stream.fileno()
        def open_file(path,*args,**kwargs):
            stream=original(path,*args,**kwargs)
            return ShortWriter(stream) if path.name.endswith('.partial') and args[:1]==('xb',) else stream
        with patch.object(Path,'open',open_file):
            self.assertTrue(self.copy()['accepted'])
        for item in self.plan['files']:
            self.assertEqual(Path(item['target']).read_bytes(),Path(item['source_url']).read_bytes())
    def test_mutated_plan_rejected_before_policy_or_child(self):
        plan=self.metadata_plan(self.manifest,'/tmp/rdf-agc-ht10-local-unit-only')
        reviewed=plan['plan_sha256'];plan['rate_bytes_per_s']*=2
        with patch.object(stage,'assert_execution_policy') as policy,patch.object(stage.subprocess,'Popen') as child:
            with self.assertRaisesRegex(ValueError,'plan hash'):stage.run_managed(plan,reviewed)
            policy.assert_not_called();child.assert_not_called()
    def test_missing_host_counters_fail_before_source_open(self):
        with patch.object(self,'gate',lambda:dict(ready=True)),self.assertRaisesRegex(RuntimeError,'unobservable'):
            self.copy()
        state=json.loads((self.root/'staged/PROGRESS.json').read_text())
        self.assertEqual(state['bytes_copied'],0)
        self.assertFalse((self.root/'staged/inputs.json').exists())
    def test_internal_child_rejects_mutated_plan_before_copy(self):
        plan=self.metadata_plan(self.manifest,'/tmp/rdf-agc-ht10-local-unit-only')
        plan['total_bytes']+=1
        path=self.root/'child-plan.json';path.write_text(json.dumps(plan))
        with patch('sys.argv',['stage_local_inputs.py','--copy-child',str(path)]),\
             patch.object(stage,'assert_execution_policy'),patch.object(stage,'stage_files') as copy:
            with self.assertRaisesRegex(ValueError,'plan changed'):stage.main()
            copy.assert_not_called()
    def test_managed_timeout_records_owned_group_cleanup_and_retains_plan(self):
        plan=dict(self.plan);plan.pop('plan_sha256')
        plan['plan_sha256']=hashlib.sha256(stage.json_bytes(plan)).hexdigest()
        calls=[]
        class Child:
            pid=123456789;returncode=None
            def wait(self,timeout):
                calls.append(('wait',timeout))
                if len([x for x in calls if x[0]=='wait'])==1:
                    raise subprocess.TimeoutExpired('ownedcopy',timeout)
                self.returncode=-9;return -9
            def poll(self):return self.returncode
        ticks=iter(range(1000))
        def killpg(pid,signum):calls.append(('killpg',pid,signum))
        with patch.object(stage,'assert_execution_policy'),patch.object(stage.subprocess,'Popen',return_value=Child()),\
             patch.object(stage.os,'killpg',killpg),patch.object(stage.time,'monotonic',side_effect=lambda:next(ticks)),\
             patch.object(stage.time,'sleep'),patch.object(stage.signal,'signal',return_value=stage.signal.SIG_DFL):
            with self.assertRaises(subprocess.TimeoutExpired):stage.run_managed(plan,plan['plan_sha256'])
        control=Path(plan['output']).with_name(Path(plan['output']).name+'-control')
        result=json.loads((control/'STATE.json').read_text())
        self.assertFalse(result['accepted']);self.assertEqual(result['phase'],'failed')
        self.assertEqual(result['returncode'],-9)
        self.assertTrue(result['cleanup']['sigterm_sent']);self.assertTrue(result['cleanup']['sigkill_sent'])
        self.assertTrue((control/'PLAN.json').is_file())
        self.assertTrue(all(row[1]==Child.pid for row in calls if row[0]=='killpg'))
        self.assertFalse((Path(plan['output'])/'inputs.json').exists())


if __name__=='__main__':unittest.main()
