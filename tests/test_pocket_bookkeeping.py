"""Precision regressions using the installed legacy Awkward/Coffea reductions."""
import importlib.util
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import unittest

try:
    legacy_stack = (version('coffea'), version('awkward'))
except PackageNotFoundError:
    legacy_stack = None
if legacy_stack != ('0.7.29', '1.10.5'):
    raise unittest.SkipTest('Requires the legacy stack in requirements-pocket-py311.lock')

import awkward as ak
import numpy as np
from coffea.processor import accumulate

source = Path(__file__).resolve().parents[1] / 'simple/array_analysis.py'
spec = importlib.util.spec_from_file_location('agc_array_analysis', source)
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


def totals(weights):
    events = ak.Array({'genWeight': np.asarray(weights, dtype=np.float32)})
    adapter.prepare_double_bookkeeping(events)
    return {'sum': ak.sum(events.genWeight),
            'sign': ak.sum(np.sign(events.genWeight))}


class BookkeepingTests(unittest.TestCase):
    def test_float64_before_first_reduction(self):
        result = totals([2**24, 1, -(2**24)])
        self.assertEqual(result, {'sum': 1., 'sign': 1.})
        self.assertTrue(all(isinstance(value, np.float64) for value in result.values()))

    def test_full_replay_chunk_accumulation_exceeds_float32_integer_range(self):
        sizes = [1334428, 1297266, 1337402, 1228708, 1191997, 36651]
        chunks = [totals(np.ones(size, dtype=np.float32)) for size in sizes]
        result = accumulate(chunks * 40)
        self.assertEqual(result, {'sum': 257058080., 'sign': 257058080.})

    def test_signed_nonunit_weights_and_empty_chunks(self):
        chunks = [totals([.5, -2., 0., 4.]), totals([]), totals([-.25, .125])]
        result = accumulate(chunks * 100)
        self.assertEqual(result, {'sum': 237.5, 'sign': 100.})


if __name__ == '__main__':
    unittest.main()
