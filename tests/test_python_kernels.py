"""AGC v2 object-quality and boundary contracts for Python-authored kernels."""
import importlib.util
from pathlib import Path
import unittest
import numpy as np

spec = importlib.util.spec_from_file_location("agc_kernels", Path(__file__).resolve().parents[1] / "python/kernels.py")
kernels = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kernels)


class PythonWorkloadTests(unittest.TestCase):
    def test_lepton_quality_boundaries(self):
        ept = np.array([31], dtype="float32")
        eta = np.zeros(1, dtype="float32")
        cut = np.array([4], dtype="int32")
        sip = np.zeros(1, dtype="float32")
        empty = np.empty(0, dtype="float32")
        def accepted():
            return kernels.one_lepton(ept, eta, cut, sip, empty, empty, np.empty(0, dtype="bool"), empty, empty)
        self.assertTrue(accepted())
        ept[0] = 30; self.assertFalse(accepted())
        ept[0] = 31; eta[0] = np.float32(2.1); self.assertFalse(accepted())
        eta[0] = 0; cut[0] = 3; self.assertFalse(accepted())
        cut[0] = 4; sip[0] = 4; self.assertFalse(accepted())

    def test_jet_id_bit_and_selection_boundaries(self):
        pt = np.array([31, 40, 50, 60], dtype="float32")
        eta, phi = np.zeros(4, dtype="float32"), np.zeros(4, dtype="float32")
        mass = np.full(4, 5, dtype="float32")
        btag = np.array([.9, .1, .1, .1], dtype="float32")
        jet_id = np.array([4, 6, 7, 4], dtype="int32")
        def summary():
            return kernels.summarize(pt, eta, phi, mass, btag, jet_id)
        self.assertEqual(summary()[0], 0)
        self.assertEqual(summary()[1], 181)
        pt[0] = 30; self.assertEqual(summary()[0], -1)
        pt[0] = np.nan; self.assertEqual(summary()[0], -1)
        pt[0] = 31; eta[0] = np.float32(2.4); self.assertEqual(summary()[0], -1)
        eta[0] = 0; jet_id[0] = 2; self.assertEqual(summary()[0], -1)

    def test_split_kernels_preserve_nominal_and_migrated_reconstruction(self):
        rng = np.random.default_rng(1847)
        for count in range(13):
            pt = rng.uniform(20, 140, count).astype("float32")
            eta = rng.uniform(-2.6, 2.6, count).astype("float32")
            phi = rng.uniform(-3.14, 3.14, count).astype("float32")
            mass = np.full(count, 5, dtype="float32")
            tags = np.where(np.arange(count)%3, .9, .1).astype("float32")
            ids = np.where(np.arange(count)%4, 6, 2).astype("int32")
            if count: pt[0] = np.float32(29.5)
            quality = kernels.split_quality(eta, ids)
            for pts in (pt, kernels.scale_jets(pt)):
                selected = kernels.split_selected(pts, quality)
                region = kernels.split_region(selected, tags)
                expected = kernels.summarize(pts, eta, phi, mass, tags, ids)
                for geometry in (kernels.empty_geometry(), kernels.split_geometry(eta, phi, mass, quality)):
                    result = kernels.split_assemble(region, kernels.split_ht(pts, selected, region),
                        kernels.split_trijet(pts, eta, phi, mass, tags, selected, region, geometry),
                        kernels.split_first_four(pts, selected, region))
                    np.testing.assert_array_equal(result, expected)


if __name__ == "__main__":
    unittest.main()
