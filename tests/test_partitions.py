from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from partition_compare import partition_inputs,validate_coverage,reduce_results


class PartitionTests(unittest.TestCase):
    def test_exact_coverage_including_tail_and_duplicate_rejection(self):
        files=[{'url':'a','entries':1200001},{'url':'b','entries':500000}]
        jobs=partition_inputs(files,500000)
        self.assertEqual([(job['start'],job['stop']) for job in jobs],[(0,500000),(500000,1000000),(1000000,1200001),(0,500000)])
        for invalid in (jobs[:-1],jobs+[jobs[0]],jobs[1:]):
            with self.assertRaises(ValueError):validate_coverage(files,invalid)
        gap=[dict(job) for job in jobs];gap[1]['start']+=1
        with self.assertRaisesRegex(ValueError,'gap'):validate_coverage(files,gap)

    def test_retry_cannot_be_merged_twice(self):
        jobs=partition_inputs([{'url':'a','entries':2}],1)
        def result(job):return {'job':job,'result':{'counts':{'input':1,'selected':1},'histograms':{'x':{'sumw':[0,-2,0],'sumw2':[0,4,0]}}}}
        results=list(map(result,jobs))
        aggregate=reduce_results(results,jobs)
        self.assertEqual(aggregate['counts']['input'],2)
        self.assertEqual(aggregate['histograms']['x']['sumw'],[0,-4,0])
        self.assertEqual(aggregate['histograms']['x']['sumw2'],[0,8,0])
        with self.assertRaisesRegex(ValueError,'exactly one'):reduce_results(results+[results[0]],jobs)
        with self.assertRaisesRegex(ValueError,'exactly one'):reduce_results(results[:1],jobs)


if __name__=='__main__':unittest.main()
