"""Contracts for AGC payload validation and equal-budget scaling."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import unittest
import numpy as np

AGC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGC/"benchmarks"))
from parallel_scan import cpu_list, topology


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


io = module("agc_io_compare", AGC/"io/compare.py")
kernels = module("agc_io_kernels", AGC/"io/kernels.py")


class AdditionalBenchmarkTests(unittest.TestCase):
    def test_payload_checks_missing_elements_changed_values_and_nonfinite(self):
        reference = {"counts": {"input": 2}, "moments": {"Jet_pt": [3., 6., 14., 6.]}}
        self.assertTrue(io.compare(reference, copy.deepcopy(reference))["equal"])
        for position in range(4):
            changed = copy.deepcopy(reference)
            changed["moments"]["Jet_pt"][position] += 1
            self.assertFalse(io.compare(reference, changed)["equal"])
        for change in (float("nan"), float("inf")):
            changed = copy.deepcopy(reference)
            changed["moments"]["Jet_pt"][2] = change
            self.assertFalse(io.compare(reference, changed)["equal"])
        changed = copy.deepcopy(reference)
        changed["moments"] = {}
        self.assertFalse(io.compare(reference, changed)["equal"])
        # Different reduction grouping can round the signed sum after cancellation.
        cancellation = {"counts": {"input": 2}, "moments": {"Jet_eta": [2., 0., 2.e12, 2.e6]}}
        rounded = copy.deepcopy(cancellation)
        rounded["moments"]["Jet_eta"][1] = 1.e-8
        self.assertTrue(io.compare(cancellation, rounded)["equal"])

    def test_payload_reduction_empty_negative_float_and_integer(self):
        for dtype in ("float32", "int32", "uint8", "uint16"):
            values = np.array([0, 2, 5], dtype=dtype)
            np.testing.assert_array_equal(kernels.moments(values), [3, 7, 29, 7])
        np.testing.assert_array_equal(kernels.moments(np.array([-2., 3.])), [2, 1, 13, 5])
        np.testing.assert_array_equal(kernels.moments(np.empty(0)), [0, 0, 0, 0])
        with self.assertRaises(ValueError):
            kernels.moments(np.array([np.nan]))

    def test_pinned_recipe_inventory(self):
        recipes = json.loads((AGC/"io/recipes.json").read_text())
        self.assertEqual(recipes["reference_commit"], "c37bf595519089fb1f20272721c705a20cd34d24")
        self.assertEqual({k: len(v) for k, v in recipes["recipes"].items()}, {"4.1": 7, "15": 3, "25": 5, "50": 28})
        for branches in recipes["recipes"].values():
            self.assertEqual(len(set(branches)), len(branches))
        self.assertIn("GenPart_statusFlags", recipes["recipes"]["50"])
        self.assertIn("LHEPdfWeight", recipes["recipes"]["15"])

    def test_chunk_moments_compensate_roundoff_like_root_sum(self):
        import math
        values = [np.array([1.e10])] + [np.array([.1])] * 1000
        result = kernels.jagged_moments(values)
        self.assertEqual(result[0], 1001)
        self.assertEqual(result[1], math.fsum(float(row[0]) for row in values))

    def test_affinity_rejects_duplicates_and_unavailable_cpus(self):
        import os
        available = min(os.sched_getaffinity(0))
        self.assertEqual(cpu_list(str(available)), [available])
        for value in (f"{available},{available}", str(max(os.sched_getaffinity(0)) + 1)):
            with self.assertRaises(ValueError):
                cpu_list(value)
        self.assertEqual(topology([available])[0]["cpu"], available)


if __name__ == "__main__":
    unittest.main()
