"""Stdlib controller tests: all worker/process/host calls mocked; no real data."""
from contextlib import redirect_stdout
import copy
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

import local_correctness as controller


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def catalog(root):
    preparation = root / "prep"
    manifest = root / "inputs.json"
    files = [dict(url=str(root / f"not-opened-{index}.root"), entries=1, bytes=20, sha256="a" * 64) for index in range(6)]
    write(manifest, dict(files=files))
    fixture_path = preparation / "private-v5/SIX_BACKEND_CORRECTNESS.json"
    write(fixture_path, dict(accepted=True, backends={name: dict(comparison=dict(equal=True)) for name in controller.NAMES}))
    python = root / "python";python.write_text("not executed")
    binding = root / "binding.so";binding.write_text("not loaded")
    binaries = {name: root / (name + "-binary") for name in ("core", "bare")}
    for binary in binaries.values():
        binary.write_text("not executed")
    write(preparation / "private-v5/native-workers/plan.json", dict(commands={name: [str(binary)] for name, binary in binaries.items()}))
    write(preparation / "private-v5/NATIVE_ACCEPTANCE.json", dict(accepted=True, artifacts_sha256={str(binary): controller.digest(binary) for binary in binaries.values()}))
    for version in (5, 6):
        write(preparation / f"private-v{version}/FROZEN_SOURCES.json", dict(source_root=str(root), files_sha256={}))
    write(preparation / "private-v5/results/numba.json", dict(imported_native_module=str(binding)))
    commands = {
        "numba": [str(python), "/frozen/analysis.py", "--run"],
        "bamboo-v2": [str(python), "/frozen/bamboo.py", "--run"],
        "coffea": [str(python), "/frozen/ht_systematics_coffea.py", "--mode", "run", "--cpu", "82", "--chunksize", "500000"],
        "columnflow-file": [str(python), "/frozen/run_worker.py", "--run", "--work", "/old/work", "--chunksize", "500000", "--verify-input-sha256"],
    }
    for name, command in commands.items():
        write(preparation / f"private-v5/steps/{name}/state.json", dict(accepted=True, phase="complete",
            command=command + ["--input-list", "/old/inputs.json", "--output", "/old/result.json"]))
    coverage_worker = root / "coffea_coverage.py";coverage_worker.write_text("not executed")
    write(preparation / "coffea-range-v1/COVERAGE_ACCEPTANCE.json", dict(
        format="agc-ht10-coffea-coverage-acceptance-v1", accepted=True,
        fixture_gate_sha256=controller.digest(fixture_path), worker_path=str(coverage_worker),
        worker_sha256=controller.digest(coverage_worker), frozen_manifests=[str(preparation / "private-v5/FROZEN_SOURCES.json")],
        checks={name: dict(comparison=dict(equal=True), coverage=dict(complete=True, files=count, chunks=count, entries=entries))
                for name, count, entries in (("fixture", 1, 15), ("replay", 2, 30))}))
    return manifest, preparation


def oracle(identity):
    specification, contract = controller.contract_identity()
    return dict(schema="agc-4j1b-systematics-result-v1", contract_sha256=contract,
        input_manifest_sha256=identity["sha256"], input_urls=identity["urls"],
        counts={"input": identity["entries"], "4j1b/nominal": 2, "4j1b/pt_scale_up": 3},
        histograms={"4j1b/" + label: dict(sumw=[0.0] * 26 + [-0.2], sumw2=[0.0] * 26 + [0.04])
                    for label in specification["labels"]},
        bookkeeping=dict(genweight_sum=-1e-12, genweight_sign_sum=-2.0))


class ControllerTest(unittest.TestCase):
    def test_default_plan_and_scan_no_input_reads_or_workers(self):
        # Forbid array runtimes during planning even when a different test imported one.
        blocked_imports = patch.dict(sys.modules, dict.fromkeys(("ROOT", "coffea", "awkward", "numpy")))
        blocked_imports.start()
        self.addCleanup(blocked_imports.stop)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary);manifest, prep = catalog(root)
            output = root / "campaign"
            argv = ["local_correctness.py", "--input-list", str(manifest), "--preparation", str(prep),
                    "--output", str(output), "--scan-chunks"]
            with patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()) as printed, patch.object(controller, "execute") as execute:
                self.assertEqual(controller.main(), 0)
                execute.assert_not_called()
            plan = json.loads(printed.getvalue())
            self.assertEqual(len(plan["rows"]), 10)
            self.assertEqual(sum(row["backend"] == "bare" for row in plan["rows"]), 1)
            self.assertEqual(sum(row["backend"] == "core" for row in plan["rows"]), 1)
            self.assertFalse(output.exists())
            self.assertEqual(plan["blockers"], [])

    def test_remote_incomplete_inputs_and_chunk_policy_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary);manifest, prep = catalog(root)
            original = controller.read_json(manifest)
            invalid = copy.deepcopy(original);invalid["files"][0]["url"] = "root://remote/file.root";write(manifest, invalid)
            with self.assertRaises(ValueError):
                controller.metadata_plan(manifest, root / "output", prep)
            write(manifest, original)
            for chunks in ((499999,), (1000000, 1000000), ()):
                with self.assertRaises(ValueError):
                    controller.metadata_plan(manifest, root / "output", prep, chunks)

    def test_reader_gate_missing_blocks_run_before_effects(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary);manifest, prep = catalog(root)
            (prep / "coffea-range-v1/COVERAGE_ACCEPTANCE.json").unlink()
            plan = controller.metadata_plan(manifest, root / "output", prep)
            self.assertTrue(plan["blockers"])
            with patch.object(controller, "_load_step_runner") as load, self.assertRaises(ValueError):
                controller.execute(plan, plan["plan_sha256"])
            load.assert_not_called()

    def test_review_hash_timeout_and_manifest_drift_guards(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary);manifest, prep = catalog(root)
            plan = controller.metadata_plan(manifest, root / "output", prep)
            with self.assertRaises(ValueError):
                controller.execute(plan, "not-reviewed")
            with self.assertRaises(ValueError):
                controller.execute(plan, plan["plan_sha256"], timeout=7200)
            runner = SimpleNamespace(verify_sources=lambda path: None)
            controller._verify_assets(plan, runner)
            data = controller.read_json(manifest);data["note"] = "changed";write(manifest, data)
            with self.assertRaisesRegex(ValueError, "input manifest changed"):
                controller._verify_assets(plan, runner)

    def test_plan_mutation_rejected_before_process_or_affinity_check(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary);manifest, prep = catalog(root)
            plan = controller.metadata_plan(manifest, root / "output", prep)
            plan["rows"][0]["command"].append("mutated")
            with patch.object(controller.os, "sched_getaffinity") as affinity, self.assertRaises(ValueError):
                controller.execute(plan, plan["plan_sha256"])
            affinity.assert_not_called()

    def test_malformed_range_acceptance_blocks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary);manifest, prep = catalog(root)
            path = prep / "coffea-range-v1/COVERAGE_ACCEPTANCE.json"
            record = controller.read_json(path)
            record["checks"]["replay"]["coverage"]["complete"] = False
            write(path, record)
            self.assertTrue(controller.metadata_plan(manifest, root / "output", prep)["blockers"])

    def test_compiled_bamboo_includes_only_accepted_cached_run(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary);manifest, prep = catalog(root)
            with self.assertRaises(ValueError):
                controller.metadata_plan(manifest, root / "output", prep, include_bamboo_compiled=True)
            native = prep / "compiled-bamboo-v1/NATIVE_ACCEPTANCE.json"
            replay = prep / "all-backend-replay-v1/bamboo-controls/REPLAY_ACCEPTANCE.json"
            write(native, dict(accepted=True, counts={"input": 15, "4j1b/nominal": 5, "4j1b/pt_scale_up": 6},
                               event_loops=1, comparisons={"fixture": dict(equal=True)}))
            write(replay, dict(accepted=True, workers={"bamboo-compiled": dict(
                counts={"input": 30, "4j1b/nominal": 10, "4j1b/pt_scale_up": 12}, event_loops=1,
                comparison=dict(equal=True), same_executable_as_15event_acceptance=True)}))
            build = root / "cached-build";build.mkdir()
            write(prep / "compiled-bamboo-v1/FROZEN_SOURCES.json", dict(source_root=str(root), files_sha256={}))
            write(prep / "compiled-bamboo-v1/run-step/state.json", dict(accepted=True, returncode=0,
                command=["python", "run_frozen.py", "--manifest", "/old/manifest.json", "--record", "/old/record.json",
                         "--", "python", "compiled_analysis.py", "--stage", "run", "--execute", "--build-dir", str(build),
                         "--input-list", "/old/input.json", "--output", "/old/output.json"]))
            plan = controller.metadata_plan(manifest, root / "output", prep)
            self.assertEqual(len(plan["rows"]), 7)
            row = plan["rows"][-1]
            self.assertEqual(row["backend"], "bamboo-compiled")
            self.assertEqual(row["command"][row["command"].index("--build-dir") + 1], str(build))
            self.assertEqual(row["command"][row["command"].index("--record") + 1], str(root / "output/workers/bamboo-compiled-source-guard.json"))
            self.assertFalse(controller.metadata_plan(manifest, root / "excluded", prep, include_bamboo_compiled=False)["optional_bamboo_compiled"]["included"])

    def test_existing_repo_paths_absolutized_without_alias_rewrite(self):
        command = ["python", "analyses/AGC/systematics_ht/input_hash_worker.py", "--input-list", "/alias/nonexistent.root"]
        actual = controller.absolute_command(command)
        self.assertEqual(actual[1], str(controller.HERE / 'input_hash_worker.py'))
        self.assertEqual(actual[-1], command[-1])

    def test_bounded_hash_child_is_owned_and_distinct_from_event_steps(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary);manifest, prep = catalog(root)
            plan = controller.metadata_plan(manifest, root / "output", prep)
            calls = []
            class Runner:
                def run(self, command, work, frozen, timeout):
                    calls.append((command, work, timeout))
                    write(Path(command[command.index("--output") + 1]), dict(accepted=True, files=[
                        dict(url=item["url"], bytes=item["bytes"], sha256=item["sha256"], entries_declared=item["entries"])
                        for item in plan["files"]]))
            result = controller._bounded_hash_inputs(plan, Runner(), root, "preflight", 3600)
            self.assertEqual(len(result["files"]), 6)
            command, work, timeout = calls[0]
            self.assertEqual(command[:10], ["ionice", "-c", "3", "nice", "-n", "19", "taskset", "-c", "82", sys.executable])
            self.assertEqual(work, root / "steps/hash-preflight")
            self.assertEqual(timeout, 3600)

    def test_hash_worker_gates_each_plaintext_file_and_default_no_reads(self):
        import input_hash_worker
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary);files = []
            for index in range(6):
                path = root / str(index);path.write_text(str(index))
                files.append(dict(url=str(path), bytes=1, sha256=controller.digest(path), entries=0))
            calls = []
            self.assertEqual(len(input_hash_worker.check(files, lambda value: calls.append(value) or {"ready": True})), 6)
            self.assertEqual(calls, [True] * 6)
            with patch.object(sys, "argv", ["input_hash_worker.py", "--input-list", "/not-opened.json", "--manifest-sha256", "x", "--gate-helper", "/not-imported.py", "--output", str(root / "absent")]), redirect_stdout(io.StringIO()):
                input_hash_worker.main()
            self.assertFalse((root / "absent").exists())

    def test_full_comparison_includes_flows_variances_bookkeeping(self):
        identity = dict(sha256="a" * 64, urls=["/source.root"], entries=6)
        expected = oracle(identity)
        self.assertTrue(controller.compare_complete(expected, copy.deepcopy(expected), identity)["equal"])
        for field in ("sumw", "sumw2"):
            changed = copy.deepcopy(expected);changed["histograms"]["4j1b/nominal"][field][-1] += 0.01
            self.assertFalse(controller.compare_complete(changed, expected, identity)["equal"])
        changed = copy.deepcopy(expected);changed["bookkeeping"]["genweight_sum"] = -0.1
        self.assertFalse(controller.compare_complete(changed, expected, identity)["equal"])
        changed = copy.deepcopy(expected);changed["histograms"].pop("4j1b/pt_scale_up")
        with self.assertRaises(ValueError):
            controller.compare_complete(changed, expected, identity)

    def test_actual_size_sha_preflight_uses_plaintext_fixtures(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary);files = []
            for index in range(6):
                path = root / f"plain-{index}.txt";path.write_text(str(index))
                files.append(dict(url=str(path), bytes=1, sha256=controller.digest(path), entries=0))
            self.assertEqual(len(controller._hash_inputs(files)), 6)
            Path(files[0]["url"]).write_text("X")
            with self.assertRaises(ValueError):
                controller._hash_inputs(files)

    def test_mocked_full_controller_runs_bare_first_and_all_six(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary);manifest, prep = catalog(root)
            plan = controller.metadata_plan(manifest, root / "output", prep)
            identity = dict(sha256=plan["input_manifest_sha256"], urls=[item["url"] for item in plan["files"]], entries=6)
            order = []
            class Runner:
                def require_ready(self, observe):
                    return dict(ready=True)
                def run(self, command, step, frozen, timeout):
                    row = next(row for row in plan["rows"] if row["command"] == command)
                    order.append(row["backend"])
                    result = oracle(identity);result["backend"] = controller.BACKENDS[row["backend"]]
                    result["event_loops"] = 1
                    if row["chunksize"] is not None:
                        result.update(requested_chunksize=row["chunksize"], complete=True, input_passes=1)
                        result["actual_chunks"] = [dict(filename=item["url"], file=item["url"], occurrence=index,
                            start=0, stop=1, entries=1) for index, item in enumerate(plan["files"])]
                    write(Path(row["result"]), result)
            with patch.object(controller, "_load_step_runner", return_value=Runner()), patch.object(controller, "_verify_assets"), \
                 patch.object(controller, "_bounded_hash_inputs", return_value=[]), \
                 patch.object(controller.os, "sched_getaffinity", return_value={82}), \
                 patch.object(controller.os, "getpriority", return_value=19), \
                 patch.object(controller.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, stdout="idle\n")):
                state = controller.execute(plan, plan["plan_sha256"])
            self.assertEqual(order, list(controller.NAMES))
            self.assertTrue(state["accepted"])
            self.assertFalse(state["accepted_for_timing"])
            self.assertEqual(len(state["rows"]), 6)


if __name__ == "__main__":
    unittest.main()
