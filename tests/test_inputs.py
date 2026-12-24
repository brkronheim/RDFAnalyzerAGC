import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from benchmark_inputs import core_options, inspect_inputs, load_inputs
from benchmark_metrics import enrich, rates
from ttbar_campaign import ttbar_files


class InputContractTests(unittest.TestCase):
    def test_urls_preserved_and_duplicate_inputs_rejected(self):
        url = "root://eospublic.cern.ch//eos/opendata/test.root"
        self.assertEqual(load_inputs(url)[0]["url"], url)
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "inputs.json"
            for payload in ([url, url], [], ["https://example.org/test.root"], ["bad,path"]):
                manifest.write_text(json.dumps(payload))
                with self.assertRaises(ValueError):
                    load_inputs(manifest=manifest)

    def test_incomplete_copy_rejected_before_root_open(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "copy.root"
            target.write_bytes(b"in progress")
            with patch("uproot.open", side_effect=AssertionError("must not open partial copy")):
                with self.assertRaisesRegex(ValueError, "incomplete"):
                    inspect_inputs([{"url": str(target), "bytes": 100}], [])

    def test_multi_file_metadata_and_entry_mismatch(self):
        import numpy as np
        import uproot
        with tempfile.TemporaryDirectory() as directory:
            items = []
            for index, entries in enumerate((3, 7)):
                target = Path(directory) / f"{index}.root"
                with uproot.recreate(target) as output:
                    output.mktree("Events", {"value": "float32"})
                    output["Events"].extend({"value": np.arange(entries, dtype="float32")})
                items.append({"url": str(target), "expected_entries": entries})
            result = inspect_inputs(items, ["value"])
            self.assertEqual(result["total_entries"], 10)
            self.assertEqual(len(result["files"]), 2)
            self.assertTrue(all(len(item["adler32"]) == 8 for item in result["files"]))
            items[0]["sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                inspect_inputs(items, ["value"])
            items[0]["sha256"] = result["files"][0]["sha256"]
            self.assertEqual(inspect_inputs(items, ["value"])["total_entries"], 10)
            items[1]["expected_entries"] = 8
            with self.assertRaisesRegex(ValueError, "expected_entries"):
                inspect_inputs(items, ["value"])
            with self.assertRaisesRegex(ValueError, "missing branches"):
                inspect_inputs(items[:1], ["missing"])

    def test_six_file_campaign_totals_and_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            files = ttbar_files(Path(directory))
        self.assertTrue(all("local" not in item for item in ttbar_files()))
        self.assertEqual(sum(item["expected_entries"] for item in files), 6426452)
        self.assertEqual(sum(item["bytes"] for item in files), 15876140320)
        self.assertEqual(len({item["name"] for item in files}), 6)
        self.assertTrue(all(item["cern"].rsplit("/", 1)[1] == Path(item["local"]).name for item in files))

    def test_reader_options_cannot_override_physics_or_input(self):
        self.assertEqual(core_options(["treeCacheEnabled=true"]), {"treeCacheEnabled": "true"})
        for options in (["fileList=other.root"], ["threads=8"], ["treeCacheEnabled=true\nthreads=8"],
                        ["treeCacheEnabled=true", "treeCacheEnabled=false"]):
            with self.assertRaises(ValueError):
                core_options(options)

    def test_khz_uses_all_input_events_and_distinguishes_startup(self):
        run = {"backend": "core", "counts": {"input": 100000, "selected": 10},
               "wall_s": 5., "execute_s": 2., "cpu_s": 4., "peak_rss_mib": 500.}
        self.assertEqual(rates(run), {"throughput_khz": 20., "execute_throughput_khz": 50.})
        result = enrich({"runs": [run]})
        self.assertEqual(result["medians"]["core"]["throughput_khz"], 20.)


if __name__ == "__main__":
    unittest.main()
