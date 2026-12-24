"""Regression for persistent Python source receipts after the controller exits."""
import json
from pathlib import Path
import sys
import tempfile
import unittest


sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"benchmarks"))
from performance_python import recover_finished_jobs


class RecoverPythonBatches(unittest.TestCase):
    def test_reuses_completed_source_once_and_rejects_conflicting_replay(self):
        def workload(name, entries):
            return {"key":"ttbar/nominal","files":[{"id":name,"expected_entries":entries}]}

        completed, pending = workload("file-a",3), workload("file-b",2)
        first = completed | {"result":{"event_loops":1,"counts":{"input":3},
                                      "histograms":{"mass":{"sumw":[0.,3.,0.]}}}}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for index in range(2):
                attempt = folder/f"attempt-{index}"
                attempt.mkdir()
                (attempt/"result.json").write_text(json.dumps({"jobs":[first]}))
            accepted, todo = recover_finished_jobs(folder,[completed,pending])
            self.assertEqual(accepted,[first])
            self.assertEqual(todo,[pending])
            changed = first | {"result":first["result"] | {"histograms":{"mass":{"sumw":[1.,2.,0.]}}}}
            (attempt/"result.json").write_text(json.dumps({"jobs":[changed]}))
            with self.assertRaisesRegex(ValueError,"repeated completed job output differs"):
                recover_finished_jobs(folder,[completed,pending])
