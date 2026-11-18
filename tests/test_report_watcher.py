"""Paired comparisons must use matched repetitions, not ratios of medians."""
from pathlib import Path
import sys
import unittest
import json
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from watch_authoring_reports import paired_times,report_campaign


class ReportTests(unittest.TestCase):
    def test_pairing_preserves_repeat_order_and_mixed_direction(self):
        rows=[{'backend':'base','repeat':0,'execute_s':100},
              {'backend':'base','repeat':1,'execute_s':200},
              {'backend':'new','repeat':1,'execute_s':240},
              {'backend':'new','repeat':0,'execute_s':80}]
        result=paired_times(rows,'base','new')
        self.assertEqual(result['execute_time_ratios'],[.8,1.2])
        self.assertEqual(result['observation'],'direction varies')

    def test_duplicate_or_missing_repetitions_rejected(self):
        rows=[{'backend':'base','repeat':0,'execute_s':100},{'backend':'new','repeat':1,'execute_s':100}]
        with self.assertRaises(ValueError):paired_times(rows,'base','new')
        rows[-1]['repeat']=0
        with self.assertRaises(ValueError):paired_times(rows+[rows[0]],'base','new')

    def test_report_writes_only_after_gates_and_rechecks_runtime_inventory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);case=root/'sustained';(case/'runtime').mkdir(parents=True)
            rows=[]
            for backend,seconds in (('python',400.),('python-scalar',380.)):
                rows.append({'backend':backend,'repeat':0,'execute_s':seconds,'counts':{'input':1000},
                    'event_loops':1,
                    'execute_throughput_khz':1/seconds,'throughput_khz':1/(seconds+2),
                    'sampled_tree_peak_rss_mib':10.,'comparison':{'equal':True}})
            record={flag:True for flag in ('complete','performance_accepted','duration_qualified','runtime_verified_unchanged','physical_input_stat_identity_unchanged')}
            record.update(runtime_sha256={},runs=rows,input={'total_entries':1000},input_passes=1)
            (case/'results.json').write_text(json.dumps(record))
            result=report_campaign(root,{})
            self.assertTrue(result['complete']);self.assertIn('python-scalar',(root/'SUMMARY.md').read_text())
            (case/'runtime/unexpected.py').write_text('extra code')
            with self.assertRaisesRegex(ValueError,'runtime inventory'):report_campaign(root,{})

    def test_integrated_batch_profiles_get_paired_reports_per_mode(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);case=root/'sustained-weights';(case/'runtime').mkdir(parents=True)
            rows=[{'backend':backend,'repeat':0,'execute_s':seconds,'counts':{'input':1000},
                   'event_loops':1,'execute_throughput_khz':1/seconds,'throughput_khz':1/(seconds+2),
                   'sampled_tree_peak_rss_mib':10.}
                  for backend,seconds in (('python-old',500.),('python',500.),('python-batch',400.))]
            record={flag:True for flag in ('complete','performance_accepted','duration_qualified',
                'runtime_verified_unchanged','physical_input_stat_identity_unchanged')}
            record.update(runtime_sha256={},runs=rows,input={'total_entries':1000},input_passes=1,
                          comparisons=[{'equal':True} for row in rows])
            (case/'results.json').write_text(json.dumps(record))
            result=report_campaign(root,{'modes':['weights']})
            pairs=result['cases']['sustained-weights']['paired_comparisons']
            self.assertEqual(len(pairs),3)
            self.assertEqual(pairs[0]['median_time_ratio'],.8)
            self.assertIn('python-batch / python',(root/'SUMMARY.md').read_text())


if __name__=='__main__':unittest.main()
