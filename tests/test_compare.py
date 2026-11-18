import copy
import importlib.util
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[1] / "benchmarks/agc_compare.py"
SPEC = importlib.util.spec_from_file_location("agc_compare", PATH)
benchmark = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(benchmark)


class BenchmarkContractTests(unittest.TestCase):
    def setUp(self):
        self.reference = {"counts": {"input": 5, "4j1b/nominal": 2},
                          "histograms": {"4j1b/nominal": {"sumw": [1., 2., 0.],
                                                          "sumw2": [3., 4., 1.]}}}

    def test_rejects_changed_flows_variances_and_inventory(self):
        self.assertTrue(benchmark.compare(self.reference, copy.deepcopy(self.reference))["equal"])
        for field, position in (("sumw", 0), ("sumw", 2), ("sumw2", 1)):
            with self.subTest(field=field, position=position):
                changed = copy.deepcopy(self.reference)
                changed["histograms"]["4j1b/nominal"][field][position] += 1
                self.assertFalse(benchmark.compare(self.reference, changed)["equal"])
        changed = copy.deepcopy(self.reference)
        changed["histograms"]["unexpected"] = changed["histograms"]["4j1b/nominal"]
        self.assertFalse(benchmark.compare(self.reference, changed)["equal"])

    def test_rejects_changed_selection_and_nonfinite_outputs(self):
        changed = copy.deepcopy(self.reference)
        changed["counts"]["4j1b/nominal"] += 1
        self.assertFalse(benchmark.compare(self.reference, changed)["equal"])
        changed = copy.deepcopy(self.reference)
        changed["histograms"]["4j1b/nominal"]["sumw"][1] = float("nan")
        self.assertFalse(benchmark.compare(self.reference, changed)["equal"])


if __name__ == "__main__":
    unittest.main()
