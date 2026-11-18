"""Stdlib reader/launcher guards; no arrays, ROOT files or actual subprocesses."""
from contextlib import redirect_stdout, redirect_stderr
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import worker
import run_worker
from worker_contract import Accumulator, ChunkCoverage, load_manifest, verify_local_files

HERE = Path(__file__).resolve().parent
shared_spec = importlib.util.spec_from_file_location("ht_worker_stdlib_fixture", HERE.parents[1] / "bamboo/systematics/contract.py")
shared = importlib.util.module_from_spec(shared_spec)
shared_spec.loader.exec_module(shared)


def write_manifest(root, files=None):
    files = files if files is not None else [dict(url=str(root / "not-opened.root"), bytes=20, entries=15, sha256="a" * 64)]
    path = root / "inputs.json"
    path.write_text(json.dumps(dict(files=files)))
    return path


class WorkerContractTest(unittest.TestCase):
    def test_local_manifest_identity_and_invalid_inputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = write_manifest(root)
            files, identity = load_manifest(path)
            self.assertEqual(identity, hashlib.sha256(path.read_bytes()).hexdigest())
            for key, value in (("url", "root://remote/file.root"), ("url", "relative.root"),
                               ("entries", True), ("bytes", 0), ("sha256", "bad")):
                invalid = copy.deepcopy(files)
                invalid[0][key] = value
                path.write_text(json.dumps(dict(files=invalid)))
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    load_manifest(path)

    def test_untimed_file_size_and_optional_sha_guards(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "plain-fixture.txt"
            path.write_bytes(b"stdlib plaintext only")
            item = dict(url=str(path), bytes=path.stat().st_size, entries=0,
                        sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            verify_local_files([item, item], checksums=True)
            item["sha256"] = "0" * 64
            verify_local_files([item], checksums=False)
            with self.assertRaises(ValueError):
                verify_local_files([item], checksums=True)

    def test_occurrence_coverage_replay_gaps_overlap_and_empty(self):
        files = [dict(url="/same.root", entries=3), dict(url="/same.root", entries=3),
                 dict(url="/empty.root", entries=0)]
        coverage = ChunkCoverage(files)
        coverage.add(0, 0, 1, 1)
        coverage.add(0, 1, 3, 2)
        coverage.add(1, 0, 3, 3)
        self.assertEqual(sum(chunk["entries"] for chunk in coverage.finish()), 6)
        for start, stop, length in ((1, 3, 2), (0, 4, 4), (0, 2, 1), (0, 0, 0)):
            with self.subTest(start=start, stop=stop, length=length), self.assertRaises(ValueError):
                ChunkCoverage(files).add(0, start, stop, length)
        with self.assertRaises(ValueError):
            ChunkCoverage(files).finish()
        with self.assertRaises(ValueError):
            coverage.add(0, 0, 1, 1)

    def test_partitioned_ten_histogram_accumulation(self):
        events = shared.fixture_events()
        expected = shared.oracle(events)
        for size in (1, 2, 5, 15):
            accumulation = Accumulator()
            for start in range(0, len(events), size):
                part = events[start:start + size]
                accumulation.add(shared.oracle(part), len(part))
            result = accumulation.result()
            self.assertEqual(result["counts"], expected["counts"])
            self.assertEqual(result["bookkeeping"], expected["bookkeeping"])
            for key in shared.HIST_KEYS:
                for field in ("sumw", "sumw2"):
                    for actual, value in zip(result["histograms"][key][field], expected["histograms"][key][field]):
                        self.assertAlmostEqual(actual, value, places=12)
        self.assertEqual(Accumulator().result()["histograms"], shared.oracle([])["histograms"])
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = write_manifest(root)
            args = worker.parser().parse_args(["--input-list", str(manifest), "--output", str(root / "result.json")])
            planned = worker.plan(args)
            result.update(complete=True, event_loops=1, input_manifest_sha256=planned["input_manifest_sha256"],
                          input_urls=planned["input_urls"], actual_chunks=[dict(occurrence=0,
                          file=planned["input_urls"][0], start=0, stop=15, entries=15)])
            run_worker.validate_completed_result(result, planned, manifest)
            result["actual_chunks"] = []
            with self.assertRaises(ValueError):
                run_worker.validate_completed_result(result, planned, manifest)

    def test_rejected_payloads_do_not_partially_mutate_state(self):
        original = shared.oracle(shared.fixture_events())
        bad = []
        value = copy.deepcopy(original);value["contract_sha256"] = "wrong";bad.append(value)
        value = copy.deepcopy(original);value["counts"]["input"] = True;bad.append(value)
        value = copy.deepcopy(original);value["histograms"].pop(shared.HIST_KEYS[0]);bad.append(value)
        value = copy.deepcopy(original);value["histograms"][shared.HIST_KEYS[0]]["sumw2"][0] = -1;bad.append(value)
        value = copy.deepcopy(original);value["histograms"][shared.HIST_KEYS[0]]["sumw"][0] = float("nan");bad.append(value)
        value = copy.deepcopy(original);value["bookkeeping"]["genweight_sum"] = float("inf");bad.append(value)
        for payload in bad:
            accumulation = Accumulator()
            with self.assertRaises(ValueError):
                accumulation.add(payload, 15)
            self.assertEqual(accumulation.result()["counts"]["input"], 0)

    def test_default_plan_never_launches_or_creates_work(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = write_manifest(root)
            base = root / "base-python";base.write_text("not executed")
            interpreter = root / "venv/bin/python";interpreter.parent.mkdir(parents=True);interpreter.symlink_to(base)
            argv = ["run_worker.py", "--reference", str(root / "reference"), "--python", str(interpreter),
                    "--work", str(root / "work"), "--input-list", str(manifest), "--output", str(root / "result.json")]
            output = io.StringIO()
            with patch.object(sys, "argv", argv), redirect_stdout(output), patch.object(run_worker.subprocess, "run") as child:
                self.assertEqual(run_worker.main(), 0)
                child.assert_not_called()
            planned = json.loads(output.getvalue())
            self.assertEqual(planned["command_requires_explicit_run"][0], str(interpreter.absolute()))
            self.assertNotEqual(planned["command_requires_explicit_run"][0], str(interpreter.resolve()))
            self.assertFalse(planned["subprocess_launched"])
            self.assertFalse((root / "work").exists())
            self.assertFalse((root / "result.json").exists())
            direct_argv = ["worker.py", "--input-list", str(manifest), "--output", str(root / "result.json")]
            with patch.object(sys, "argv", direct_argv), redirect_stdout(io.StringIO()), patch.object(worker, "execute") as execute:
                self.assertEqual(worker.main(), 0)
                execute.assert_not_called()
            args = worker.parser().parse_args(["--input-list", str(manifest), "--output", str(root / "result.json"), "--chunksize", "499999"])
            with self.assertRaises(ValueError):
                worker.plan(args)

    def test_explicit_wrapper_zero_exit_without_result_is_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = write_manifest(root)
            argv = ["run_worker.py", "--reference", str(root / "reference"), "--python", "/unused/venv/python",
                    "--work", str(root / "work"), "--input-list", str(manifest), "--output", str(root / "result.json"), "--run"]
            def environment(reference, target):
                target.mkdir()
                return {}
            with patch.object(sys, "argv", argv), patch.object(sys, "path", list(sys.path)), patch.dict(sys.modules, {
                "offline_audit": SimpleNamespace(audit=lambda *args: ({"accepted_offline": True}, {})),
                "run_local": SimpleNamespace(environment=environment),
            }), patch.object(run_worker.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as child:
                self.assertEqual(run_worker.main(), 1)
                self.assertEqual(child.call_count, 1)
            record = json.loads((root / "work/LAUNCH.json").read_text())
            self.assertFalse(record["backend_run_succeeded"])
            self.assertFalse(record["accepted_for_timing"])

    def test_existing_work_rejected_before_source_audit_or_launch(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = write_manifest(root)
            argv = ["run_worker.py", "--reference", temporary, "--python", "/unused/python", "--work", temporary,
                    "--input-list", str(manifest), "--output", str(root / "result.json"), "--run"]
            with patch.object(sys, "argv", argv), redirect_stderr(io.StringIO()), patch.object(run_worker.subprocess, "run") as child:
                with self.assertRaises(SystemExit):
                    run_worker.main()
                child.assert_not_called()


if __name__ == "__main__":
    unittest.main()
