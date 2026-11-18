"""Detect changed inference scores, dropped rows and fold-routing errors."""
from pathlib import Path
import sys
import tempfile
import unittest
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from ml_compare import validate


class InferenceContractTests(unittest.TestCase):
    def test_scores_rows_and_winners(self):
        import numpy as np
        import uproot
        expected = np.array([.1, .9, .3, .7, .2], dtype="float32")
        counts = np.array([2, 3])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "predictions.root"
            for rows, scores, equal in (
                (np.arange(5), expected, True),
                (np.array([4, 3, 2, 1, 0]), expected[::-1], True),
                (np.array([0, 1, 2, 3, 3]), expected, False),
                (np.arange(5), 1 - expected, False),
                (np.arange(5), np.full(5, np.nan), False),
            ):
                with self.subTest(rows=rows, equal=equal):
                    with uproot.recreate(path) as output:
                        output.mktree("Events", {"row": rows.dtype, "score": scores.dtype})
                        output["Events"].extend({"row": rows, "score": scores})
                    result = validate(path, expected, counts)
                    json.dumps(result)
                    self.assertEqual(result["equal"], equal)
                    if equal:
                        self.assertEqual(result["different_winner_indices"], 0)

    def test_numerical_winner_ties_are_reported(self):
        import numpy as np
        import uproot
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "predictions.root"
            expected = np.array([.5, .5], dtype="float32")
            with uproot.recreate(path) as output:
                output.mktree("Events", {"row": np.dtype("uint64"), "score": np.dtype("float32")})
                output["Events"].extend({"row": np.arange(2, dtype="uint64"),
                                         "score": np.array([.5, .50000006], dtype="float32")})
            result = validate(path, expected, np.array([2]))
            self.assertTrue(result["equal"])
            self.assertEqual(result["different_winner_indices"], 1)
            self.assertEqual(result["materially_different_winners"], 0)


if __name__ == "__main__":
    unittest.main()
