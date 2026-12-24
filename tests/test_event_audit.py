import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from validate_event_rows import event_payload


class EventAuditTests(unittest.TestCase):
    def test_identity_fingerprint_detects_a_swap_hidden_by_aggregate_counts(self):
        first, second = (1, 7, 11), (1, 7, 12)
        ids = {first, second}
        rows = [["pt_scale_up", *first, 0, 200.0]]
        shifted = [["pt_scale_up", *second, 0, 200.0]]
        _, first_matrix, first_hash = event_payload({"backend": "first", "event_rows": rows}, ids)
        _, second_matrix, second_hash = event_payload({"backend": "second", "event_rows": shifted}, ids)
        self.assertEqual(first_matrix, second_matrix)
        self.assertNotEqual(first_hash, second_hash)

    def test_duplicate_identity_is_rejected(self):
        identity = (1, 7, 11)
        row = ["pt_scale_up", *identity, 0, 200.0]
        with self.assertRaisesRegex(ValueError, "invalid or duplicate"):
            event_payload({"backend": "broken", "event_rows": [row, row]}, {identity})
