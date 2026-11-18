"""Deferred synthetic-array tests of actual pinned ColumnFlow TAFs; no files read.

These tests are prepared but must be explicitly run in the pinned CF environment.
The shared stdlib oracle is test-only and never called by the event kernel.
"""
import importlib.util
import importlib.metadata
import json
import os
from pathlib import Path
import unittest
import sys

if (importlib.util.find_spec("columnflow") is None or
        importlib.util.find_spec("columnflow.production") is None):
    raise unittest.SkipTest("Requires the pinned ColumnFlow production environment")

import awkward as ak
import columnflow
import numpy as np

from contract_data import CONTRACT_SHA256, HIST_KEYS, COUNT_KEYS
from kernel import SystematicHTKernel

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[1] / "bamboo/systematics/contract.py"
spec = importlib.util.spec_from_file_location("shared_ht_fixture_oracle", SHARED)
reference = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reference)


def arrays(events):
    fields = {
        "Jet": {"pt": np.float32, "eta": np.float32, "jetId": np.int32, "btagCSVV2": np.float32},
        "Electron": {"pt": np.float32, "eta": np.float32, "cutBased": np.int32, "sip3d": np.float32},
        "Muon": {"pt": np.float32, "eta": np.float32, "tightId": np.bool_,
                 "sip3d": np.float32, "pfRelIso04_all": np.float32},
    }
    columns = {}
    for collection, properties in fields.items():
        counts = np.asarray([len(event[collection]) for event in events], dtype=np.int64)
        columns[collection] = ak.zip({
            name: ak.unflatten(np.asarray([
                obj[name] for event in events for obj in event[collection]
            ], dtype=dtype), counts) for name, dtype in properties.items()
        })
    columns.update(genWeight=np.asarray([event["genWeight"] for event in events], dtype=np.float32),
                   run=np.ones(len(events), dtype=np.uint32),
                   luminosityBlock=np.ones(len(events), dtype=np.uint32),
                   event=np.arange(len(events), dtype=np.uint64))
    return ak.zip(columns, depth_limit=1)


class ArrayKernelTest(unittest.TestCase):
    def assert_payload(self, observed, expected):
        self.assertEqual(observed["schema"], expected["schema"])
        self.assertEqual(observed["contract_sha256"], expected["contract_sha256"])
        self.assertEqual(observed["counts"], expected["counts"])
        self.assertEqual(observed["selected_event_indices"], expected["selected_event_indices"])
        self.assertEqual(set(observed["histograms"]), set(HIST_KEYS))
        for key in HIST_KEYS:
            for field in ("sumw", "sumw2"):
                self.assertEqual(len(observed["histograms"][key][field]), 27)
                np.testing.assert_allclose(observed["histograms"][key][field],
                                           expected["histograms"][key][field], rtol=1e-12, atol=1e-12)
        self.assertEqual(observed["bookkeeping"], expected["bookkeeping"])

    def test_fixture_and_actual_taf_reuse(self):
        self.assertEqual(CONTRACT_SHA256, reference.contract_sha256())
        self.assertTrue(Path(columnflow.__file__).resolve().is_relative_to(Path(os.environ["CF_BASE"]).resolve()))
        events = reference.fixture_events()
        kernel = SystematicHTKernel()
        calls = dict(selection=0, ht=0, pt_shape=0)
        for attribute, label in (("selection", "selection"), ("features", "ht"), ("scale", "pt_shape")):
            original = getattr(kernel, attribute)
            def counted(*args, _original=original, _label=label, **kwargs):
                calls[_label] += 1
                return _original(*args, **kwargs)
            setattr(kernel, attribute, counted)
        observed = kernel.process(arrays(events), audit_selected_indices=True)
        self.assert_payload(observed, reference.oracle(events))
        self.assertEqual(calls, dict(selection=2, ht=2, pt_shape=1))
        self.assertEqual(observed["tafs_per_chunk"], calls)

    def test_empty_zero_selected_and_shift_only(self):
        fixture = reference.fixture_events()
        for events in ([], [fixture[6], fixture[7], fixture[8]], [fixture[2], fixture[5]]):
            with self.subTest(events=len(events)):
                self.assert_payload(SystematicHTKernel().process(arrays(events), audit_selected_indices=True), reference.oracle(events))

    def test_reordered_and_partitioned_input(self):
        events = reference.fixture_events()[::-1]
        self.assert_payload(SystematicHTKernel().process(arrays(events), audit_selected_indices=True), reference.oracle(events))
        expected = reference.oracle(events)
        for size in (1, 2, 5):
            kernel = SystematicHTKernel()
            parts = [kernel.process(arrays(events[start:start + size])) for start in range(0, len(events), size)]
            self.assertEqual({key: sum(part["counts"][key] for part in parts) for key in COUNT_KEYS}, expected["counts"])
            for key in HIST_KEYS:
                for field in ("sumw", "sumw2"):
                    total = np.sum([part["histograms"][key][field] for part in parts], axis=0)
                    np.testing.assert_allclose(total, expected["histograms"][key][field], rtol=1e-12, atol=1e-12)
            self.assertEqual({key: sum(part["bookkeeping"][key] for part in parts)
                              for key in expected["bookkeeping"]}, expected["bookkeeping"])


if __name__ == "__main__":
    result = unittest.main(exit=False)
    if os.environ.get("CF_HT_ARRAY_EVIDENCE"):
        Path(os.environ["CF_HT_ARRAY_EVIDENCE"]).write_text(json.dumps(dict(
            tests_run=result.result.testsRun, passed=result.result.wasSuccessful(),
            python=sys.version, executable=sys.executable,
            modules={"columnflow": columnflow.__file__, "awkward": ak.__file__, "numpy": np.__file__},
            packages={name: importlib.metadata.version(name) for name in ("awkward", "numpy", "law", "order")},
        ), indent=2) + "\n")
    sys.exit(0 if result.result.wasSuccessful() else 1)
