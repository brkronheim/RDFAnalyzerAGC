import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from histogram_stress import compare_cells


class StorageComparisonTests(unittest.TestCase):
    def test_cancelled_cell_variance_and_inventory_are_required(self):
        expected={'input':2,'systematic_slices':1,'cells':{'Nominal/0/0/1':[0.,8.]}}
        compare_cells(expected,copy.deepcopy(expected))
        for change in ('variance','missing','count','slices'):
            candidate=copy.deepcopy(expected)
            if change=='variance':candidate['cells']['Nominal/0/0/1'][1]=0.
            elif change=='missing':candidate['cells']={}
            elif change=='count':candidate['input']=1
            else:candidate['systematic_slices']=2
            with self.subTest(change=change),self.assertRaises(ValueError):compare_cells(expected,candidate)


if __name__=='__main__':unittest.main()
