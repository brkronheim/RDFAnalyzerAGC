"""Synthetic tail controls must preserve the leading objects used by ML."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

import awkward as ak
import numpy as np
import uproot

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from multiplicity_compare import generate


class MultiplicityInputTests(unittest.TestCase):
    def test_shared_leading_objects_and_independent_tail_fields(self):
        with tempfile.TemporaryDirectory() as temporary:
            manifests=generate(Path(temporary),8,[6,12])
            inputs=[]
            for count,manifest in manifests.items():
                with uproot.open(json.loads(manifest.read_text())[0]['url'],
                    handler=uproot.source.file.MultithreadedFileSource,num_workers=1) as source:
                    values=source['Events'].arrays(library='ak')
                self.assertTrue(ak.all(values.nJet==count))
                self.assertTrue(ak.all(values.nElectron==1))
                self.assertTrue(ak.all(values.nMuon==0))
                np.testing.assert_array_equal(ak.to_numpy(values.event),np.arange(8))
                inputs.append(values)
            for field in ('pt','eta','phi','mass','qgl','btagCSVV2','jetId'):
                np.testing.assert_array_equal(ak.to_numpy(inputs[0]['Jet_'+field]),
                    ak.to_numpy(inputs[1]['Jet_'+field][:,:6]))
            self.assertTrue(ak.all(inputs[1].Jet_pt>30))
            tags=ak.sum(inputs[1].Jet_btagCSVV2>.5,axis=1)
            np.testing.assert_array_equal(ak.to_numpy(tags),[1,2,2,2,1,2,2,2])


if __name__=='__main__':unittest.main()
