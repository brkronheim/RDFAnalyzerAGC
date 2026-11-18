"""Regression: Coffea's third merge used to fail for list_accumulator records."""
import copy
from importlib.util import find_spec
from pathlib import Path
import sys
import unittest

coffea_spec = find_spec('coffea')
if coffea_spec is None or coffea_spec.origin is None:
    raise unittest.SkipTest('Coffea is optional; use requirements-modern-py312.lock')

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integrated.coffea_analysis import chunk_records
from replay_inputs import replay_coverage
from coffea.processor.accumulator import accumulate


class ChunkTrackingTests(unittest.TestCase):
    def test_real_coffea_reduction_covers_many_chunks_without_mutating_inputs(self):
        records=[]
        for name in ('first.root','second.root'):
            for start in range(0,100,10):
                records.append({'chunks':chunk_records({'filename':name,'entrystart':start,'entrystop':start+10},10)})
        original=copy.deepcopy(records)
        merged=accumulate(records)
        self.assertEqual(records,original)
        self.assertEqual(len(merged['chunks']),20)
        self.assertTrue(replay_coverage([{'url':name,'entries':100} for name in ('first.root','second.root')],merged['chunks'])['complete'])

    def test_third_merge_and_subsequent_merge_do_not_change_record_type(self):
        records=[{'chunks':chunk_records({'filename':'f.root','entrystart':i,'entrystop':i+1},1)} for i in range(4)]
        self.assertEqual([r['entrystart'] for r in accumulate(records)['chunks']],[0,1,2,3])


if __name__=='__main__':unittest.main()
