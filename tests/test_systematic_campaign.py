"""Sustained calibration gates and weighted replay oracle contracts."""
import importlib.util
import math
from pathlib import Path
import sys
import json
import tempfile
import unittest

AGC=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(AGC/'benchmarks'))
sys.path.insert(0,str(AGC/'integrated'))
from systematic_campaign import plan_passes,failure_details
spec=importlib.util.spec_from_file_location('integrated_compare',AGC/'integrated/compare.py')
comparison=importlib.util.module_from_spec(spec);spec.loader.exec_module(comparison)


class SystematicCampaignTests(unittest.TestCase):
    def record(self,*times):
        return {'performance_accepted':True,'input_passes':1,'runs':[{'execute_s':t} for t in times]}

    def test_common_workload_covers_fastest_backend_and_mode(self):
        records=[self.record(100,130,150),self.record(25,40,60)]
        self.assertEqual(plan_passes(records,300,1.3),16)

    def test_reject_unaccepted_or_invalid_calibration(self):
        for record in ({**self.record(10),'performance_accepted':False},
                       {**self.record(10),'input_passes':2},self.record(0),self.record(math.nan)):
            with self.assertRaises(ValueError):plan_passes([record],300,1.3)
        with self.assertRaises(ValueError):plan_passes([],300,1.3)
        with self.assertRaises(ValueError):plan_passes([self.record(10)],math.inf,1.3)

    def test_signed_weight_replay_scales_variance_linearly(self):
        reference={'counts':{'input':3,'selected/Nominal':2,'selected/pt_res_up':1},
                   'histograms':{'btag_var_0_down/f0':{'sumw':[-2.,0.,4.],'sumw2':[4.,0.,16.]}}}
        result=comparison.repeated_reference(reference,7)
        self.assertEqual(result['counts']['selected/pt_res_up'],7)
        self.assertEqual(result['histograms']['btag_var_0_down/f0']['sumw'],[-14.,0.,28.])
        self.assertEqual(result['histograms']['btag_var_0_down/f0']['sumw2'],[28.,0.,112.])
        self.assertNotIn('bookkeeping',result)
        self.assertEqual(reference['counts']['input'],3)

    def test_failure_points_to_worker_cause_with_bounded_tail(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);worker=root/'r1-coffea';worker.mkdir()
            (root/'results.json').write_text(json.dumps({'active':{'repeat':1,'backend':'coffea'}}))
            case=root/'case.log';case.write_text('outer subprocess error')
            (worker/'stderr.log').write_text('old message\n'+'x'*20000+'\nroot cause\n')
            report=failure_details(root,case)
            self.assertEqual(report['logs']['worker_stderr'],str(worker/'stderr.log'))
            self.assertIn('root cause',report['tail'])
            self.assertNotIn('old message',report['tail'])
            self.assertLessEqual(len(report['tail']),8192)

    def test_malformed_or_unsafe_active_record_falls_back_to_case_log(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);case=root/'case.log';case.write_text('preflight failed')
            for record in ('not json','[]',json.dumps({'active':{'repeat':0,'backend':'../../outside'}}),
                           json.dumps({'active':{'repeat':0,'backend':'core'}})):
                (root/'results.json').write_text(record)
                result=failure_details(root,case)
                self.assertEqual(result['logs'],{'case_log':str(case)})
                self.assertEqual(result['tail'],'preflight failed')


if __name__=='__main__':unittest.main()
