"""Reject incomplete/short/mismatched hardware reports before publishing claims."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from analyze_hardware_booking import report


class HardwareReportTests(unittest.TestCase):
    def fixture(self,root):
        source=root/'source';(source/'runtime').mkdir(parents=True)
        calibration=source/'results.json';calibration.write_text(json.dumps({'runtime_sha256':{}}))
        def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
        (root/'worker-driver.py').write_text('driver')
        (root/'hardware_counters.py').write_text('counter')
        rows=[]
        for repeat in range(3):
            for name in ('python-old','python','python-batch'):
                rows.append(dict(backend=name,repeat=repeat,comparison={'equal':True},event_loops=1,
                    execute_s=400.,counts={'input':1000},execute_throughput_khz=.0025,throughput_khz=.0024,
                    execute_thread_user_s=395.,execute_thread_system_s=1.,
                    hardware={'coverage_fraction':1.,'raw_counts':{'cycles':6000,'instructions':3000,
                        'reference_cycles':4000,'branches':500,'branch_misses':10,'cache_misses':30}}))
        state=dict(status='complete',performance_accepted=True,readiness_only=False,minimum_execute_seconds=300,
            input={'total_entries':1000},runs=rows,source=str(source),source_sha256=sha(calibration),
            driver_sha256=sha(root/'worker-driver.py'),counter_source_sha256=sha(root/'hardware_counters.py'))
        (root/'campaign.json').write_text(json.dumps(state));return state

    def test_complete_report_checks_artifacts_and_computes_counter_units(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);self.fixture(root)
            result=report(root)
            self.assertEqual(result['medians']['python']['cpi'],2.)
            self.assertEqual(result['medians']['python']['instructions_per_input'],3.)
            self.assertTrue((root/'SUMMARY.md').is_file())
            (root/'source/runtime/shadow.py').write_text('unexpected')
            with self.assertRaisesRegex(ValueError,'runtime changed'):report(root)

    def test_readiness_short_workers_partial_counters_and_missing_repetitions_fail(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);state=self.fixture(root)
            for mutation in ('readiness','short','partial','duplicate','input'):
                data=json.loads(json.dumps(state))
                if mutation=='readiness':data['readiness_only']=True
                if mutation=='short':data['runs'][0]['execute_s']=299.
                if mutation=='partial':data['runs'][0]['hardware']['coverage_fraction']=.5
                if mutation=='duplicate':data['runs'][0]['repeat']=1
                if mutation=='input':data['runs'][0]['counts']['input']=999
                (root/'campaign.json').write_text(json.dumps(data))
                with self.subTest(mutation=mutation),self.assertRaises(ValueError):report(root)


if __name__=='__main__':unittest.main()
