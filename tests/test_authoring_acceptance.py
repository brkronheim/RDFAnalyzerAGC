"""Queued authoring gates reject changed/unaccepted source and predecessor state."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

AGC=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(AGC/'benchmarks'))
import authoring_acceptance
from authoring_acceptance import predecessor_ready,validate_source,PROFILES
from runtime_artifacts import runtime_hashes


class AuthoringAcceptanceTests(unittest.TestCase):
    def test_predecessor_requires_success_and_does_not_treat_failure_as_permission(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            for status,accepted in [('running',False),('complete',True)]:
                (root/'campaign.json').write_text(json.dumps({'status':status,'performance_accepted':accepted}))
                self.assertIs(predecessor_ready(root),accepted)
            for status in ('failed','cancelled','timed_out','complete'):
                (root/'campaign.json').write_text(json.dumps({'status':status,'performance_accepted':False}))
                with self.assertRaises((RuntimeError,ValueError)):predecessor_ready(root)

    def test_source_requires_inventory_identity_and_exact_workload_scope(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);runtime=root/'runtime';runtime.mkdir();(runtime/'source.py').write_text('frozen')
            record={'complete':True,'runtime_verified_unchanged':True,'physical_input_stat_identity_unchanged':True,
                'runtime_sha256':runtime_hashes(runtime),'input_passes':1,'systematic_mode':'all','reconstruction_histograms':True}
            def write(value):(root/'results.json').write_text(json.dumps(value))
            write(record);self.assertEqual(validate_source(root),record)
            for fields in ({'complete':False},{'input_passes':2},{'systematic_mode':'weights'},
                           {'reconstruction_histograms':False},{'physical_input_stat_identity_unchanged':False}):
                write({**record,**fields})
                with self.assertRaises(ValueError):validate_source(root)
            write(record);(runtime/'shadow.py').write_text('changed inventory')
            with self.assertRaises(ValueError):validate_source(root)

    def test_profiles_separate_module_and_two_opt_in_changes(self):
        self.assertEqual(PROFILES,(('control','baseline','python','single'),('ordinary','candidate','python','single'),
            ('corrections','candidate','python','batch'),('both-batches','candidate','python-batch','batch')))

    def test_complete_finite_plan_uses_frozen_driver_common_replay_and_paired_repeats(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);source=root/'source';source.mkdir();runtime=source/'runtime';runtime.mkdir()
            (runtime/'source.py').write_text('frozen');(source/'inputs.json').write_text('{}')
            source_record={'complete':True,'runtime_verified_unchanged':True,'physical_input_stat_identity_unchanged':True,
                'runtime_sha256':runtime_hashes(runtime),'input_passes':1,'systematic_mode':'all','reconstruction_histograms':True}
            (source/'results.json').write_text(json.dumps(source_record))
            predecessor=root/'predecessor';predecessor.mkdir()
            (predecessor/'campaign.json').write_text(json.dumps({'status':'complete','performance_accepted':True}))
            output=root/'campaign';commands=[]
            def run(command,**kwargs):
                commands.append(command);case=Path(command[command.index('--output')+1]);case.mkdir()
                frozen=case/'runtime';frozen.mkdir();(frozen/'worker.py').write_text('frozen')
                row={'backend':command[command.index('--backends')+1],'repeat':0,'counts':{'input':1},'event_loops':1,
                    'execute_s':400.,'execute_throughput_khz':.0000025,'throughput_khz':.000002,
                    'sampled_tree_peak_rss_mib':10.}
                record={'complete':True,'performance_accepted':True,'duration_qualified':True,
                    'runtime_verified_unchanged':True,'physical_input_stat_identity_unchanged':True,
                    'input_passes':1 if '--input-passes' not in command else int(command[command.index('--input-passes')+1]),
                    'input':{'total_entries':1},'runtime_sha256':runtime_hashes(frozen),'runs':[row],
                    'comparisons':[{'equal':True}]}
                (case/'results.json').write_text(json.dumps(record))
            argv=['authoring_acceptance.py','--output',str(output),'--baseline-source',str(source),
                '--candidate-source',str(source),'--oracle-source',str(source),'--wait-for',str(predecessor),
                '--cpu',str(min(os.sched_getaffinity(0)))]
            with patch.object(sys,'argv',argv),patch.object(authoring_acceptance.subprocess,'run',side_effect=run):
                authoring_acceptance.main()
            self.assertEqual(len(commands),16)
            self.assertTrue(all(Path(c[1]).is_relative_to(output/'driver') for c in commands))
            self.assertTrue(all('--input-passes' not in c for c in commands[:4]))
            self.assertTrue(all(c[c.index('--input-passes')+1]=='2' and c[c.index('--minimum-execute-seconds')+1]=='300' for c in commands[4:]))
            report=json.loads((output/'accepted-summary.json').read_text())
            self.assertTrue(report['accepted'])
            self.assertEqual({name:m['samples'] for name,m in report['medians'].items()},
                {'control':3,'ordinary':3,'corrections':3,'both-batches':3})
            self.assertEqual(len(report['paired_times']),4)


if __name__=='__main__':unittest.main()
