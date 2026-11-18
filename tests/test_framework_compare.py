"""Matched benchmark scheduling, identity, output and descendant-runtime guards."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from framework_compare import schedule, oracle_from, validate_payload, environment, snapshot_hashes
from process_metrics import process_tree_libraries


def payload():
    return {'counts':{'input':100,'selected':10},
        'histograms':{'ht':{'sumw':[0.]*27,'sumw2':[0.]*27}},
        'bookkeeping':{'genweight_sum':-5.,'genweight_sign_sum':0.}}


class FrameworkContracts(unittest.TestCase):
    def test_scan_does_not_repeat_native_for_every_chunk(self):
        plan=schedule(['core','coffea','python','bamboo-compiled'],[500000,1000000,2000000],3)
        self.assertEqual(len(plan),18)
        for repeat in range(3):
            row=[(backend,chunk) for r,backend,chunk in plan if r==repeat]
            self.assertEqual(row.count(('core',None)),1)
            self.assertEqual(row.count(('python',None)),1)
            self.assertEqual(row.count(('bamboo-compiled',None)),1)
            self.assertEqual({chunk for backend,chunk in row if backend=='coffea'},{500000,1000000,2000000})
        self.assertNotEqual([b for r,b,c in plan if r==0],[b for r,b,c in plan if r==1])

    def test_variances_flows_and_bookkeeping_are_checked(self):
        expected=payload()
        for field in ('sumw','sumw2'):
            for index in (0,1,26):
                actual=payload();actual['histograms']['ht'][field][index]=1.
                self.assertFalse(validate_payload(expected,actual)['equal'])
        actual=payload();actual['bookkeeping']['genweight_sum']=5.
        self.assertFalse(validate_payload(expected,actual)['equal'])
        actual=payload();actual['histograms']['ht']['sumw'].pop()
        with self.assertRaisesRegex(ValueError,'flow bins'):
            validate_payload(expected,actual)

    def test_reference_requires_exact_files_or_explicit_checksum_mirror(self):
        with tempfile.TemporaryDirectory() as temporary:
            source=Path(temporary)/'reference.json'
            entry={'url':'/tmp/input.root','bytes':10,'entries':100,'sha256':'abc','adler32':'00000123'}
            source.write_text(json.dumps({'complete':True,'input':{'files':[entry]},'runs':[payload()]}))
            actual={'files':[dict(entry)]}
            self.assertEqual(oracle_from(source,actual),payload())
            actual['files'][0]['sha256']='def'
            with self.assertRaisesRegex(ValueError,'sha256'):
                oracle_from(source,actual)
            actual['files'][0]['url']='root://example.invalid/input.root'
            self.assertEqual(oracle_from(source,actual,True),payload())
            actual['files'][0]['adler32']='00000456'
            with self.assertRaisesRegex(ValueError,'adler32'):
                oracle_from(source,actual,True)

    def test_worker_cache_directory_is_fresh_and_campaign_owned(self):
        with tempfile.TemporaryDirectory() as temporary:
            runtime=Path(temporary)/'runtime';runtime.mkdir()
            work=Path(temporary)/'worker'
            env=environment(runtime,'coffea',work)
            self.assertEqual(Path(env['NUMBA_CACHE_DIR']),work/'numba-cache')
            self.assertTrue(Path(env['NUMBA_CACHE_DIR']).is_dir())
            self.assertEqual(env['OMP_NUM_THREADS'],'1')
            with self.assertRaises(FileExistsError):
                environment(runtime,'coffea',work)

    def test_frozen_runtime_identity_detects_code_changes_but_ignores_bytecode(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);source=root/'adapter.py';source.write_text('version=1\n')
            initial=snapshot_hashes(root)
            cache=root/'__pycache__';cache.mkdir();(cache/'adapter.pyc').write_bytes(b'cache')
            self.assertEqual(snapshot_hashes(root),initial)
            source.write_text('version=2\n')
            self.assertNotEqual(snapshot_hashes(root),initial)

    @unittest.skipUnless(Path('/proc/self/maps').is_file(),'Linux process maps required')
    def test_native_child_library_is_observed(self):
        # libuuid is loaded only in the grandchild, emulating a native worker
        # launched by a stdlib Python controller. The controller stays alive.
        with tempfile.TemporaryDirectory() as temporary:
            ready=Path(temporary)/'ready'
            child='import ctypes,time;from pathlib import Path;ctypes.CDLL("libuuid.so.1");Path('+repr(str(ready))+').touch();time.sleep(10)'
            parent='import subprocess,sys;subprocess.run([sys.executable,"-c",'+repr(child)+'])'
            worker=subprocess.Popen([sys.executable,'-c',parent],start_new_session=True)
            try:
                deadline=time.monotonic()+5
                while not ready.exists() and time.monotonic()<deadline:
                    time.sleep(.02)
                self.assertTrue(ready.exists())
                libraries=process_tree_libraries(worker.pid,('libuuid.so',))
                self.assertTrue(any('libuuid.so' in path for path in libraries),libraries)
            finally:
                import signal
                os.killpg(worker.pid,signal.SIGTERM);worker.wait(timeout=5)


if __name__=='__main__':unittest.main()
