"""Instruction-dump and postprocessing failure contracts; no profiler required."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'benchmarks'))
from profile_histogram_booking import instruction_total, record_failure, reuse_control


class HistogramProfileTests(unittest.TestCase):
    def test_toggled_zero_summary_uses_nonzero_accumulated_totals(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'callgrind.out'
            path.write_text('events: Ir\nsummary: 0\nfn=event_loop\n0 41\ntotals: 41\n')
            self.assertEqual(instruction_total(path),41)
            for text in ('events: Ir\nsummary: 99\ntotals: 0\n',
                         'events: Ir Dr\ntotals: 41 2\n', 'events: Ir\ntotals: 41\ntotals: 3\n'):
                path.write_text(text)
                with self.assertRaises(ValueError):instruction_total(path)

    def test_postprocessing_failure_is_terminal_without_losing_completed_rows(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'profile.json'
            path.write_text(json.dumps({'status':'running','profiles':[
                {'profile':'old','status':'accepted'},{'profile':'new','status':'running'}]}))
            record_failure(temporary,ValueError('invalid dump'))
            result=json.loads(path.read_text())
            self.assertEqual(result['status'],'failed')
            self.assertEqual([row['status'] for row in result['profiles']],['accepted','failed'])
            for text in ('partial JSON','[]'):
                path.write_text(text);record_failure(temporary,ValueError('original error'))
                self.assertIn('original error',json.loads(path.read_text())['error'])

    def test_control_reuse_requires_matching_configuration_and_frozen_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);source=root/'old';source.mkdir();destination=root/'new';destination.mkdir()
            (root/'profile.json').write_text(json.dumps({'calibration_sha256':'frozen-calibration'}))
            config={'files':['file6.root'],'output':'old.root',
                    'options':{'metaFile':'old-metadata.root','normalization':'42'}}
            (source/'analysis.json').write_text(json.dumps(config))
            (source/'callgrind.out').write_text('events: Ir\nsummary: 0\ntotals: 41\n')
            for name in ('ready.json','result.json','valgrind.log','stdout.log','stderr.log'):
                (source/name).write_text('{}')
            expected={**config,'output':'new.root','options':{**config['options'],'metaFile':'new-metadata.root'}}
            reuse_control(source,destination,expected,'frozen-calibration')
            self.assertEqual((destination/'analysis.json').read_bytes(),(source/'analysis.json').read_bytes())
            with self.assertRaisesRegex(ValueError,'configuration differs'):
                reuse_control(source,destination,{**expected,'files':['other.root']},'frozen-calibration')
            with self.assertRaisesRegex(ValueError,'different calibration'):
                reuse_control(source,destination,expected,'different-source')


if __name__=='__main__':unittest.main()
