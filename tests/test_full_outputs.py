"""Alternative generators and weight/object nuisances must stay separate."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from collect_full_outputs import collect_histograms


class FullOutputTests(unittest.TestCase):
    def sample(self,variation,histograms):
        return ({'process':'ttbar','variation':variation},
                {'runs':[{'backend':'core','repeat':0,'histograms':histograms}]})

    def test_alternative_samples_are_distinct_from_nominal_and_internal_shifts(self):
        cases=[self.sample('nominal',{'mass':1,'pt_scale_up/mass':2,'btag_var_0_down/mass':3,'reco/4j1b':4,'pt_w1':7}),
               self.sample('ME_var',{'mass':5,'reco/4j1b':6,'pt_w1':8})]
        outputs=collect_histograms(cases,'core')
        self.assertEqual(outputs['ttbar/nominal/mass'],1)
        self.assertEqual(outputs['ttbar/pt_scale_up/mass'],2)
        self.assertEqual(outputs['ttbar/btag_var_0_down/mass'],3)
        self.assertEqual(outputs['ttbar/nominal/reco/4j1b'],4)
        self.assertEqual(outputs['ttbar/ME_var/mass'],5)
        self.assertEqual(outputs['ttbar/ME_var/reco/4j1b'],6)
        self.assertEqual(outputs['ttbar/nominal/pt_w1'],7)
        self.assertEqual(outputs['ttbar/ME_var/pt_w1'],8)
        with self.assertRaisesRegex(ValueError,'alternative'):
            collect_histograms([self.sample('ME_var',{'pt_scale_up/mass':1})],'core')
        with self.assertRaisesRegex(ValueError,'duplicate'):
            collect_histograms([cases[0],cases[0]],'core')


if __name__=='__main__':unittest.main()
