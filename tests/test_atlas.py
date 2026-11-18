import importlib.util
from pathlib import Path
import sys
import unittest
import numpy as np

ATLAS = Path(__file__).resolve().parents[1] / "atlas"
spec = importlib.util.spec_from_file_location("atlas_kernels", ATLAS / "kernels.py")
kernels = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kernels)
sys.path.insert(0, str(ATLAS))
from common import compare_atlas, constants, empty_result


class AtlasContractTests(unittest.TestCase):
    def test_charge_flavour_and_multiplicity(self):
        charge = np.array([1, -1, 1, -1], dtype="int32")
        for types in ([11]*4, [13]*4, [11, 11, 13, 13]):
            self.assertTrue(kernels.select(charge, np.array(types, dtype="uint32"), 4, 0, 44, 48, 52))
        self.assertFalse(kernels.select(charge, np.array([11, 11, 11, 13], dtype="uint32"), 4, 0, 44, 48, 52))
        charge[0] = -1
        self.assertFalse(kernels.select(charge, np.array([11]*4, dtype="uint32"), 4, 0, 44, 48, 52))
        self.assertFalse(kernels.select(charge[:3], np.array([11]*3, dtype="uint32"), 4, 0, 44, 48, 52))

    def test_mass_units_and_misaligned_input(self):
        pt = np.full(4, 10000, dtype="float32")
        eta, phi = np.zeros(4, dtype="float32"), np.zeros(4, dtype="float32")
        energy = np.full(4, 25000, dtype="float32")
        self.assertAlmostEqual(kernels.mass(pt, eta, phi, energy, 1000, 4), np.sqrt(100**2-40**2), places=12)
        with self.assertRaises(ValueError):
            kernels.mass(pt[:-1], eta, phi, energy, 1000, 4)

    def test_upstream_float32_weights_and_variations(self):
        values = [np.float32(value) for value in (-2., 1.1, .9, 1.05, 1.02)]
        norm = 0.012345678912345
        actual = kernels.weights(*values, norm, 11, 9, 10)
        sf = values[1]*values[2]*values[3]*values[4]
        base = np.float32(norm)*values[0]
        expected = np.array([base*sf, base*(sf*np.float32(1.1)), base*(sf*np.float32(.9))], dtype="float32")
        np.testing.assert_array_equal(actual, expected)
        self.assertTrue(np.all(actual < 0))
        self.assertAlmostEqual(kernels.scale(100., 101, 100), 101.)

    def test_binning_is_part_of_comparison_contract(self):
        reference = empty_result("reference", constants())
        candidate = empty_result("candidate", constants())
        self.assertTrue(compare_atlas(reference, candidate)["equal"])
        candidate["binning"]["low"] += 1
        self.assertFalse(compare_atlas(reference, candidate)["equal"])


if __name__ == "__main__":
    unittest.main()
