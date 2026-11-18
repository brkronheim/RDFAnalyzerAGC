#!/usr/bin/env python3
"""Stdlib-only source/contract audit; never import or execute an array framework."""
import argparse
import ast
from contextlib import redirect_stdout, redirect_stderr
import hashlib
import importlib.util
import io
import json
import math
from pathlib import Path
import sys
import tarfile
import unittest

from contract_data import CANONICAL_PATH, SPECIFICATION, LABELS, HIST_KEYS, COUNT_KEYS, CONTRACT_SHA256

HERE = Path(__file__).resolve().parent
AGC = HERE.parents[1]
PINS = {
    ".": "9659c4ac888a62424bc96ce84dfaf0418b62b6ba",
    "modules/columnflow": "5bec45638903fa8ace2aa0a7d9317dc6c4662a88",
    "modules/analysis-grand-challenge": "be91d2c80225b7a91ce6b153591f8605167bf555",
    "modules/columnflow/modules/law": "b0fca8fd30c29fe573bc838258f71c9c22bc40cb",
    "modules/columnflow/modules/order": "12eedf2d5d72afc85c780e638275e81036df4efe",
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(reference, lock):
    manifest = json.loads((lock / "manifest.json").read_text())
    components = {item["path"]: item for item in manifest["components"]}
    assert {path: item["commit"] for path, item in components.items()} == PINS
    # Check the actual imported-source candidates against their original pinned
    # archives, not just a mutable directory's self-reported version string.
    checked_sources = {}
    for component, names in {
        ".": ("agc/selection/default.py",),
        "modules/columnflow": ("columnflow/columnar_util.py", "columnflow/selection/__init__.py",
                               "columnflow/selection/util.py", "columnflow/production/__init__.py"),
    }.items():
        record = components[component]
        archive = lock / record["archive"]
        assert digest(archive) == record["sha256"], str(archive)
        with tarfile.open(archive) as source:
            for name in names:
                expected = source.extractfile(name).read()
                actual = reference / component / name
                assert actual.read_bytes() == expected, str(actual)
                checked_sources[str(actual)] = digest(actual)

    shared_path = AGC / "bamboo/systematics/contract.py"
    spec = importlib.util.spec_from_file_location("shared_ht_contract_offline", shared_path)
    shared = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(shared)
    assert SPECIFICATION == shared.specification()
    assert json.loads((HERE / "specification.json").read_text()) == SPECIFICATION
    assert LABELS == shared.LABELS and HIST_KEYS == shared.HIST_KEYS and COUNT_KEYS == shared.COUNT_KEYS
    assert CONTRACT_SHA256 == shared.contract_sha256()
    fixture = shared.fixture_events()
    oracle = shared.oracle(fixture)
    assert oracle["counts"] == {"input": 15, "4j1b/nominal": 5, "4j1b/pt_scale_up": 6}
    assert oracle["selected_event_indices"] == {
        "nominal": [0, 3, 4, 9, 14], "pt_scale_up": [0, 2, 4, 5, 9, 14],
    }
    assert oracle["bookkeeping"] == {"genweight_sum": -1.0, "genweight_sign_sum": 0}
    assert set(oracle["histograms"]) == set(HIST_KEYS)
    for payload in oracle["histograms"].values():
        assert set(payload) == {"sumw", "sumw2"}
        assert all(len(values) == 27 for values in payload.values())
        assert all(value >= 0 and math.isfinite(value) for value in payload["sumw2"])
    assert math.isclose(oracle["histograms"]["4j1b/btag_var_0_down"]["sumw"][-1], -0.2)
    assert math.isclose(oracle["histograms"]["4j1b/btag_var_0_down"]["sumw2"][-1], 0.04)
    assert shared.oracle([])["counts"] == dict.fromkeys(COUNT_KEYS, 0)

    # Parse prepared array tests and the real TAF kernel without importing them.
    own_files = sorted([*HERE.glob("*.py"), HERE / "specification.json"])
    for path in own_files:
        if path.suffix == ".py":
            ast.parse(path.read_text(), filename=str(path))
    kernel = ast.parse((HERE / "kernel.py").read_text())
    modules = {node.module for node in ast.walk(kernel) if isinstance(node, ast.ImportFrom)}
    assert {"columnflow.production", "columnflow.columnar_util", "minimal_overlay"} <= modules
    test_spec = importlib.util.spec_from_file_location("cf_ht_launcher_guards", HERE / "test_launcher.py")
    launcher_tests = importlib.util.module_from_spec(test_spec)
    test_spec.loader.exec_module(launcher_tests)
    launcher_log = io.StringIO()
    with redirect_stdout(launcher_log), redirect_stderr(launcher_log):
        result = unittest.TextTestRunner(stream=launcher_log, verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromModule(launcher_tests))
    assert result.wasSuccessful() and result.testsRun == 4, launcher_log.getvalue()
    worker_test_spec = importlib.util.spec_from_file_location("cf_ht_worker_guards", HERE / "test_worker_contract.py")
    worker_tests = importlib.util.module_from_spec(worker_test_spec)
    worker_test_spec.loader.exec_module(worker_tests)
    worker_log = io.StringIO()
    with redirect_stdout(worker_log), redirect_stderr(worker_log):
        worker_result = unittest.TextTestRunner(stream=worker_log, verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromModule(worker_tests))
    assert worker_result.wasSuccessful() and worker_result.testsRun == 8, worker_log.getvalue()
    forbidden = {"ROOT", "rdfanalyzer", "awkward", "numpy", "coffea", "columnflow"}.intersection(sys.modules)
    assert not forbidden, forbidden
    return dict(
        format="columnflow-ht-systematics-offline-readiness-v1", accepted_offline=True,
        contract_sha256=CONTRACT_SHA256, shared_fixture_sha256=digest(shared_path),
        canonical_contract_path=str(CANONICAL_PATH), canonical_contract_sha256=digest(CANONICAL_PATH),
        pinned_components=PINS, checked_pinned_sources=checked_sources,
        source_sha256={str(path.relative_to(AGC)): digest(path) for path in own_files},
        reused_adapter_sha256=digest(HERE.parent / "minimal_overlay.py"),
        stdlib_fixture=dict(events=15, histograms=10, cells_per_histogram=27,
                            nominal_selected=5, scale_selected=6,
                            shape_acceptance_migration=True, negative_weight_overflow=True),
        launcher_guard_tests=result.testsRun, launcher_guard_log=launcher_log.getvalue(),
        worker_guard_tests=worker_result.testsRun, worker_guard_log=worker_log.getvalue(),
        array_kernel_executed=False, native_kernel_compiled=False, event_workers_launched=False,
        dataset_worker_implemented=True, dataset_worker_executed=False,
        timing_ready=False, persisted_systematics_implemented=False,
        scope="source/contract/pinned-TAF audit and stdlib fixture only; no array/native parity claim",
        deferred=["run synthetic array tests in pinned ColumnFlow environment",
                  "compile and run independent native/bare HT-only oracle",
                  "cross-framework ROOT fixture: all counts, flows, sumw2, bookkeeping and input identity",
                  "freeze and execute the new dedicated ChunkedIO worker; verify actual reader configuration",
                  "local six-file correctness at requested chunks >=500k, plus reordered/zero-selected cases",
                  "only then calibrate/freeze sustained >=300 execute seconds per worker and time serially",
                  "implement/audit persisted shift lifecycle separately; do not reuse nominal persisted timings"],
    ), oracle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--lock", type=Path, default=AGC / "results/20261106-columnflow-preflight/reference")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    state, oracle = audit(args.reference.resolve(), args.lock.resolve())
    (args.output / "READINESS.json").write_text(json.dumps(state, indent=2) + "\n")
    (args.output / "fixture-oracle.json").write_text(json.dumps(oracle, indent=2) + "\n")
    (args.output / "launcher-tests.log").write_text(state["launcher_guard_log"])
    (args.output / "worker-tests.log").write_text(state["worker_guard_log"])
    print("Offline audit passed; array/native parity and timing readiness remain unvalidated.")


if __name__ == "__main__":
    main()
