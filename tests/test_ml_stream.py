import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
import numpy as np

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"
sys.path.insert(0, str(BENCHMARKS))
from prepare_ml_stream import write_reference_npz


class StreamingReferenceTests(unittest.TestCase):
    def test_streamed_npz_preserves_shapes_dtypes_and_empty_arrays(self):
        values = {"score": np.array([.1, .2, .9], dtype="float32"),
                  "source_entry": np.array([0, 0, 17], dtype="uint64"),
                  "permutation_counts": np.array([2, 1], dtype="int64"),
                  "empty": np.array([], dtype="float32")}
        with tempfile.TemporaryDirectory() as directory:
            files = {}
            for name, array in values.items():
                files[name] = Path(directory) / (name+".raw")
                with files[name].open("wb") as stream:
                    # Deliberately append multiple chunks, including empty data.
                    stream.write(array[:1].tobytes())
                    stream.write(array[1:].tobytes())
            output = Path(directory) / "reference.npz"
            write_reference_npz(output, files, {name: len(array) for name, array in values.items()},
                                {name: array.dtype for name, array in values.items()})
            with np.load(output) as observed:
                self.assertEqual(set(observed.files), set(values))
                for name, array in values.items():
                    self.assertEqual(observed[name].dtype, array.dtype)
                    np.testing.assert_array_equal(observed[name], array)


if __name__ == "__main__":
    unittest.main()
