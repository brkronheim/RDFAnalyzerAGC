import copy
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"benchmarks"))
from agc_compare import digest
from collect_cern_results import collect


class CERNCollectionTests(unittest.TestCase):
    def test_waits_for_both_scans_and_rechecks_outputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            reference = directory/"reference.json"
            item = {"url": "root://example.org/test.root", "bytes": 100, "entries": 5, "adler32": "12345678"}
            run = {"backend": "core", "counts": {"input": 5},
                   "histograms": {"x": {"sumw": [1., 2., 0.], "sumw2": [1., 4., 0.]}},
                   "wall_s": 1., "execute_s": .9, "cpu_s": .8, "peak_rss_mib": 10.,
                   "throughput_khz": .005, "execute_throughput_khz": 5/.9/1000,
                   "chunksize": 100, "repeat": 0, "chunk_entries": {"5": 1},
                   "comparison": {"equal": True}}
            reference.write_text(json.dumps({"input": {"files": [item], "total_entries": 5},
                                             "runs": [run], "comparisons": [{"equal": True}]}))
            paths = [directory/"small"/"results.json", directory/"large"/"results.json"]
            output = directory/"collected"
            output.mkdir()
            args = SimpleNamespace(reference=reference, scans=paths, output=output)
            self.assertFalse(collect(args))
            scan = {"reference_sha256": digest(reference), "input": {"files": [item]},
                    "complete": True, "order": [[0, 100]], "runs": [run]}
            for path in paths:
                path.parent.mkdir()
                path.write_text(json.dumps(scan))
            self.assertTrue(collect(args))
            self.assertTrue(json.loads((output/"results.json").read_text())["complete"])
            corrupt = copy.deepcopy(scan)
            # A stored success flag alone must not allow changed physics output.
            corrupt["runs"][0]["histograms"]["x"]["sumw2"][1] += 1
            paths[1].write_text(json.dumps(corrupt))
            with self.assertRaisesRegex(ValueError, "comparison failed"):
                collect(args)
            paths[1].write_text(json.dumps({**scan, "complete": False}))
            self.assertFalse(collect(args))


if __name__ == "__main__":
    unittest.main()
