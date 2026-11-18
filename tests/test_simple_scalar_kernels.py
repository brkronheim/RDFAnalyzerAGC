"""Equivalent Numba authoring layouts for accepted positive-HT events."""
import importlib.util
from pathlib import Path
import unittest
import numpy as np

path=Path(__file__).resolve().parents[1]/'simple/analysis.py'
spec=importlib.util.spec_from_file_location('agc_simple_scalar',path)
analysis=importlib.util.module_from_spec(spec);spec.loader.exec_module(analysis)


class ScalarKernelTests(unittest.TestCase):
    def test_layouts_agree_at_selection_boundaries_and_for_nonfinite_inputs(self):
        rng=np.random.default_rng(1741)
        for index in range(300):
            n=int(rng.integers(0,20));pt=rng.uniform(0,300,n).astype('float32')
            eta=rng.uniform(-3,3,n).astype('float32');tags=rng.uniform(0,1,n).astype('float32')
            ids=rng.integers(0,8,n,dtype='int32')
            if n:
                pt[0]=(30.,np.nan,np.inf,29.5)[index%4]
                eta[-1]=(np.float32(2.4),np.nan,0.)[index%3]
            vector=analysis.ht_summary(pt,eta,tags,ids)
            scalar=analysis.selected_ht(pt,eta,tags,ids)
            accepted=analysis.accepted_jets(pt,eta,tags,ids)
            self.assertEqual(bool(vector[0]),accepted)
            self.assertEqual(bool(vector[0]),bool(scalar>=0))
            if accepted:
                self.assertEqual(vector[1],scalar)
                self.assertEqual(vector[1],analysis.jet_ht(pt,eta,ids))


if __name__=='__main__':unittest.main()
