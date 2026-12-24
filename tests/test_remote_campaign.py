import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from merge_remote_campaign import worker_artifacts
from remote_campaign import receipt
from validate_published_histograms import compare


class RemoteCampaignTests(unittest.TestCase):
    def result(self):
        return {
            "complete": True, "runtime_verified_unchanged": True,
            "strict_systematics": True, "native_booking": "helper",
            "normalization": {"denominator_events": 100},
            "physical_input": {"files": [{"url": "root://example/a", "entries": 10, "bytes": 56}]},
            "comparisons": [{"equal": True}],
            "runs": [{"backend": "core", "counts": {"input": 10}, "histograms": {"ht": {}}}],
        }

    def files(self):
        return [{"id": "a", "url": "root://example/a", "uuid": "guid-a",
                 "expected_entries": 10, "bytes": 56}]

    def test_shard_receipt_keeps_full_denominator_and_half_open_range(self):
        result = receipt(self.result(), self.files(), 100, ["core"])
        self.assertEqual(result["normalization"]["denominator_events"], 100)
        self.assertEqual(result["ranges"][0]["stop_entry"], 10)
        self.assertEqual(result["expected_and_observed_entries"], 10)

    def test_receipt_rejects_short_worker_even_if_file_header_matches(self):
        result = self.result()
        result["runs"][0]["counts"]["input"] -= 1
        with self.assertRaisesRegex(ValueError, "observed graph total"):
            receipt(result, self.files(), 100, ["core"])

    def test_receipt_rejects_file_substitution(self):
        result = self.result()
        result["physical_input"]["files"][0]["url"] += "-different"
        with self.assertRaisesRegex(ValueError, "metadata does not match"):
            receipt(result, self.files(), 100, ["core"])

    def test_worker_artifact_gate_tracks_executables_and_worker_code(self):
        snapshot = {
            "analysis/compare.py": "driver",
            "analysis/bare_analysis.cc": "copied source",
            "analysis/coffea_analysis.py": "worker code",
            "analysis/coffea_systematics.py": "systematics",
            "rdf-agc-integrated-bare": "direct executable",
        }
        reference = worker_artifacts(snapshot)
        self.assertEqual(reference, worker_artifacts(snapshot | {"analysis/compare.py": "new driver"}))
        self.assertNotEqual(reference, worker_artifacts(snapshot | {"analysis/coffea_analysis.py": "new worker"}))
        self.assertNotEqual(reference, worker_artifacts(snapshot | {"rdf-agc-integrated-bare": "new executable"}))

    def test_signed_edge_residual_is_retained_and_resolution_is_separate(self):
        reference = {"mass": {"sumw": [0, 4, 8, 0]}, "mass_pt_res_up": {"sumw": [0, 4, 8, 0]}}
        actual = {key: {"sumw": [0, 5, 7, 0]} for key in reference}
        out = compare(reference, actual)
        self.assertEqual(out["deterministic_expected"], 1)
        self.assertFalse(out["strict_equal"])
        self.assertEqual(out["templates"]["mass"]["differences"]["sumw"]["signed_residuals"], [1., -1.])
        json.dumps(out, allow_nan=False)
