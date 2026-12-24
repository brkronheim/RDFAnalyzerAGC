"""Exercise real per-worker config writers and frozen-runtime selection."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

AGC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGC / "benchmarks"))

from benchmark_inputs import core_options
from framework_compare import native_config
from worker_config import dump_config, integrated_inputs, read_config, read_records, write_config, write_models


class WorkerConfigTests(unittest.TestCase):
    def test_native_worker_and_model_recipes(self):
        with TemporaryDirectory() as temp:
            run = Path(temp)
            config, _ = native_config(run, {"files": [{"url": "a.root"}, {"url": "b.root"}]})
            self.assertEqual(config.name, "analysis.yaml")
            self.assertEqual(read_config(config)["fileList"], "a.root,b.root")
            self.assertFalse(config.with_suffix(".txt").exists())
            models = run / "models.yaml"
            write_models(models, run)
            records = read_records(models)
            self.assertEqual([item["name"] for item in records], ["score_even", "score_odd"])
            self.assertEqual(records[0]["file"], str(run / "model_even.txt"))
            self.assertEqual(records[0]["inputVariables"].split(","), [f"f{i}" for i in range(20)])
            self.assertEqual(records[1]["runVar"], "run_odd_model")
            selected = core_options(["xrdReadPolicy=legacy"])
            write_config(selected, config)
            self.assertEqual(config.read_text(), dump_config(selected))
            self.assertEqual(read_config(config)["xrdReadPolicy"], "legacy")
            with self.assertRaisesRegex(ValueError, "unsupported xrdReadPolicy"):
                core_options(["xrdReadPolicy=bad"])

    def test_frozen_archive_inputs_remain_readable(self):
        normal = integrated_inputs(AGC / "integrated/config")
        self.assertEqual({Path(p).suffix for p in normal.values()}, {".yaml"})
        with TemporaryDirectory() as temp:
            run = Path(temp)
            for name in ("ints", "floats", "histograms"):
                (run / (name + ".txt")).write_text("field=0012\n")
            legacy = integrated_inputs(run)
            self.assertEqual({Path(p).suffix for p in legacy.values()}, {".txt"})
            self.assertEqual(read_config(legacy["floatConfig"]), {"field": "0012"})
            self.assertFalse(list(run.glob("*.yaml")))
