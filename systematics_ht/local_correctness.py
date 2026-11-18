#!/usr/bin/env python3
"""Finite real-six HT10 coordinator; default metadata-only planning, never sustained.

Explicit execution requires the reviewed plan hash and prior finite reader gates.
No array/ROOT modules are imported by this controller.
"""
import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
AGC = HERE.parent
REPO = Path(os.environ.get('RDF_AGC_REPO_ROOT', AGC.parents[1])).resolve()
PREPARATION = AGC / "results/20261107-ht-systematics-preparation"
NAMES = ("bare", "core", "numba", "bamboo", "coffea", "columnflow")
BACKENDS = dict(bare="bare", core="core", numba="python-numba", bamboo="bamboo-dataframe",
                coffea="coffea", columnflow="columnflow", **{"bamboo-compiled": "bamboo-compiled"})
COUNT_KEYS = ("input", "4j1b/nominal", "4j1b/pt_scale_up")


def digest(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text())


def canonical_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def contract_identity():
    specification = read_json(HERE / "contract.json")
    return specification, canonical_hash(specification)


def manifest_metadata(path):
    files = read_json(path).get("files")
    if not isinstance(files, list) or len(files) != 6:
        raise ValueError("finite local correctness requires exactly six declared physical files")
    for item in files:
        if not isinstance(item, dict):
            raise ValueError("manifest entries must be objects")
        url = item.get("url")
        if type(url) is not str or "://" in url or not Path(url).is_absolute() or any(c in url for c in "\n\r\0,#"):
            raise ValueError("absolute representable local file paths required; no remote URLs")
        if type(item.get("entries")) is not int or item["entries"] < 0 or type(item.get("bytes")) is not int or item["bytes"] <= 0:
            raise ValueError("complete declared file sizes/entry counts required")
        sha = item.get("sha256")
        if type(sha) is not str or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise ValueError("declared lowercase SHA256 required")
    if len({item["url"] for item in files}) != 6:
        raise ValueError("six distinct URLs required")
    return files


def replace_option(command, option, value):
    command = list(command)
    if command.count(option) != 1:
        raise ValueError("accepted argv must contain exactly one " + option)
    command[command.index(option) + 1] = str(value)
    return command


def absolute_command(command):
    """Resolve existing repository source/wrapper/build paths, preserving URL aliases."""
    resolved = []
    for value in command:
        if value.startswith(("-", "@")) or "=" in value or Path(value).is_absolute():
            resolved.append(value)
            continue
        path = AGC / value[len("analyses/AGC/"):] if value.startswith("analyses/AGC/") else REPO / value
        resolved.append(str(path) if path.exists() else value)
    return resolved


def metadata_plan(input_list, output, preparation=PREPARATION, chunksizes=(1000000,), coverage_acceptance=None, timeout=3600, include_bamboo_compiled=None):
    input_list, output, preparation = Path(input_list).absolute(), Path(output).absolute(), Path(preparation).absolute()
    chunksizes = tuple(chunksizes)
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise ValueError("bounded1..3600second backend timeout required")
    if not chunksizes or len(set(chunksizes)) != len(chunksizes) or any(type(c) is not int or c not in (500000, 1000000, 2000000) for c in chunksizes):
        raise ValueError("choose unique500k/1M/2M array chunk points")
    files = manifest_metadata(input_list)
    fixture_path = preparation / "private-v5/SIX_BACKEND_CORRECTNESS.json"
    fixture = read_json(fixture_path)
    if fixture.get("accepted") is not True or set(fixture.get("backends", {})) != set(NAMES):
        raise ValueError("accepted six-backend finite fixture gate required")
    if any(row.get("comparison", {}).get("equal") is not True for row in fixture["backends"].values()):
        raise ValueError("finite fixture numerical comparison incomplete")
    coverage_acceptance = Path(coverage_acceptance).absolute() if coverage_acceptance else preparation / "coffea-range-v1/COVERAGE_ACCEPTANCE.json"
    coverage = read_json(coverage_acceptance) if coverage_acceptance.is_file() else None
    blockers = []
    if (coverage is None or coverage.get("accepted") is not True
        or coverage.get("format") != "agc-ht10-coffea-coverage-acceptance-v1"
        or coverage.get("fixture_gate_sha256") != digest(fixture_path)
        or type(coverage.get("worker_sha256")) is not str or len(coverage["worker_sha256"]) != 64
        or not coverage.get("frozen_manifests")
        or any(coverage.get("checks", {}).get(name, {}).get("coverage") !=
               dict(complete=True, files=files_count, chunks=files_count, entries=entries)
               for name, files_count, entries in (("fixture", 1, 15), ("replay", 2, 30)))
        or any(coverage.get("checks", {}).get(name, {}).get("comparison", {}).get("equal") is not True
               for name in ("fixture", "replay"))):
        blockers.append("fresh Coffea exact-range fixture/replay acceptance is missing or incompatible")
    worker = coverage.get("worker_path") if coverage else str(HERE / "coffea_coverage.py")
    native_plan = read_json(preparation / "private-v5/native-workers/plan.json")
    native_acceptance = read_json(preparation / "private-v5/NATIVE_ACCEPTANCE.json")
    if native_acceptance.get("accepted") is not True:
        raise ValueError("actual compiled native correctness acceptance required")
    manifest_hash = digest(input_list)
    prefix = ["ionice", "-c", "3", "nice", "-n", "19", "taskset", "-c", "82"]
    rows = []
    for name in ("bare", "core"):
        binary = native_plan["commands"][name][0]
        source = "@" + str(output / "native/inputs.txt") if name == "bare" else str(output / "native/analysis.txt")
        rows.append(dict(name=name, backend=name, chunksize=None, result=str(output / f"results/{name}.json"),
                         command=prefix + [binary, source, str(output / f"results/{name}.json"), manifest_hash]))
    templates = {}
    for name, step in (("numba", "numba"), ("bamboo", "bamboo-v2"), ("coffea", "coffea"), ("columnflow", "columnflow-file")):
        state = read_json(preparation / f"private-v5/steps/{step}/state.json")
        if state.get("accepted") is not True or state.get("phase") != "complete":
            raise ValueError("actual accepted finite worker argv required: " + name)
        templates[name] = state["command"]
    for name in ("numba", "bamboo", "coffea", "columnflow"):
        for chunk in (chunksizes if name in ("coffea", "columnflow") else (None,)):
            label = name if chunk is None else f"{name}-{chunk}"
            result = output / f"results/{label}.json"
            command = replace_option(templates[name], "--input-list", input_list)
            command = replace_option(command, "--output", result)
            if chunk is not None:
                command = replace_option(command, "--chunksize", chunk)
            if name == "coffea":
                positions = [i for i, value in enumerate(command) if value.endswith("ht_systematics_coffea.py")]
                if len(positions) != 1:
                    raise ValueError("accepted Coffea physics entry point not found")
                command[positions[0]] = worker
            if name == "columnflow":
                command = replace_option(command, "--work", output / f"workers/{label}")
                command = [value for value in command if value != "--verify-input-sha256"]
            rows.append(dict(name=label, backend=name, chunksize=chunk, result=str(result),
                             command=absolute_command(["ionice", "-c", "3", *command])))
    manifests = [preparation / f"private-v{version}/FROZEN_SOURCES.json" for version in (5, 6)]
    if coverage:
        manifests += [Path(path) for path in coverage.get("frozen_manifests", [])]
    compiled_gates = [preparation / "compiled-bamboo-v1/NATIVE_ACCEPTANCE.json",
                      preparation / "all-backend-replay-v1/bamboo-controls/REPLAY_ACCEPTANCE.json"]
    compiled_present = all(path.is_file() for path in compiled_gates)
    use_compiled = any(path.is_file() for path in compiled_gates) if include_bamboo_compiled is None else include_bamboo_compiled
    extra_acceptance = []
    if use_compiled:
        if not compiled_present or any(read_json(path).get("accepted") is not True for path in compiled_gates):
            raise ValueError("compiled Bamboo requires separate accepted15+30event lifecycle gates")
        native_compiled = read_json(compiled_gates[0])
        replay_compiled = read_json(compiled_gates[1]).get("workers", {}).get("bamboo-compiled", {})
        if (native_compiled.get("counts") != {"input": 15, "4j1b/nominal": 5, "4j1b/pt_scale_up": 6}
            or native_compiled.get("event_loops") != 1
            or not native_compiled.get("comparisons")
            or any(row.get("equal") is not True for row in native_compiled["comparisons"].values())
            or replay_compiled.get("counts") != {"input": 30, "4j1b/nominal": 10, "4j1b/pt_scale_up": 12}
            or replay_compiled.get("event_loops") != 1 or replay_compiled.get("comparison", {}).get("equal") is not True
            or replay_compiled.get("same_executable_as_15event_acceptance") is not True):
            raise ValueError("compiled Bamboo15+30 full-output/native reuse evidence incomplete")
        template = read_json(preparation / "compiled-bamboo-v1/run-step/state.json")
        if template.get("accepted") is not True or template.get("returncode") != 0:
            raise ValueError("compiled Bamboo accepted run template required")
        command = replace_option(template["command"], "--input-list", input_list)
        command = replace_option(command, "--output", output / "results/bamboo-compiled.json")
        command = replace_option(command, "--record", output / "workers/bamboo-compiled-source-guard.json")
        rows.append(dict(name="bamboo-compiled", backend="bamboo-compiled", chunksize=None,
                         result=str(output / "results/bamboo-compiled.json"),
                         command=absolute_command(["ionice", "-c", "3", *command])))
        manifests.append(preparation / "compiled-bamboo-v1/FROZEN_SOURCES.json")
        extra_acceptance = [dict(path=str(path), sha256=digest(path)) for path in compiled_gates]
    specification, identity = contract_identity()
    payload = dict(schema="agc-ht10-local-correctness-plan-v1", input_manifest=str(input_list),
        input_manifest_sha256=manifest_hash, files=files, expected_entries=sum(item["entries"] for item in files),
        output=str(output), preparation=str(preparation), contract_sha256=identity,
        fixture_gate=dict(path=str(fixture_path), sha256=digest(fixture_path)),
        native_acceptance=dict(path=str(preparation / "private-v5/NATIVE_ACCEPTANCE.json"),
                               sha256=digest(preparation / "private-v5/NATIVE_ACCEPTANCE.json")),
        native_binary_sha256={native_plan["commands"][name][0]: native_acceptance["artifacts_sha256"][native_plan["commands"][name][0]]
                              for name in ("core", "bare")},
        source_manifests=[dict(path=str(path), sha256=digest(path)) for path in manifests],
        coverage_acceptance=dict(path=str(coverage_acceptance), sha256=digest(coverage_acceptance)) if coverage else None,
        coverage_worker=dict(path=worker, sha256=coverage.get("worker_sha256")) if coverage else None,
        controller_sha256=digest(Path(__file__)),
        controller_dependency_sha256={str(path): digest(path) for path in (HERE / "coffea_coverage.py", HERE / "contract.json", HERE / "input_hash_worker.py")},
        rows=rows, chunk_points=list(chunksizes), timeout_s=timeout,
        runtime_candidates=[str(Path(read_json(preparation / "private-v5/results/numba.json")["imported_native_module"]))],
        optional_bamboo_compiled=dict(included=use_compiled, policy="auto includes accepted lifecycle when present; explicit exclusion recorded"),
        additional_acceptance=extra_acceptance,
        runtime_closure="selected interpreter/binding/frontend hashes only; not a complete ROOT/ORT mapped-library closure",
        host_policy="CPU82/sibling26/NIC fresh accepted gate before input hashing and each backend; ioniceidle/nice19",
        scope="single-pass real-six full-output correctness only; no replay/sustained/remote/build/install",
        reviewed_plan_hash_required=True, blockers=blockers, accepted_for_timing=False)
    payload["plan_sha256"] = canonical_hash(payload)
    return payload


def validate_numeric(document, identity):
    specification, contract = contract_identity()
    if document.get("schema") != "agc-4j1b-systematics-result-v1" or document.get("contract_sha256") != contract:
        raise ValueError("wrong physics envelope")
    if document.get("input_manifest_sha256") != identity["sha256"] or document.get("input_urls") != identity["urls"]:
        raise ValueError("raw manifest or ordered input identity differs")
    counts = document.get("counts", {})
    if set(counts) != set(COUNT_KEYS) or any(type(value) is not int or value < 0 for value in counts.values()):
        raise ValueError("count inventory/types differ")
    if counts["input"] != identity["entries"] or any(counts[key] > counts["input"] for key in COUNT_KEYS[1:]):
        raise ValueError("input/selected count differs")
    histograms = document.get("histograms", {})
    if set(histograms) != {"4j1b/" + label for label in specification["labels"]}:
        raise ValueError("histogram inventory differs")
    for histogram in histograms.values():
        if set(histogram) != {"sumw", "sumw2"}:
            raise ValueError("histogram field inventory differs")
        for field, values in histogram.items():
            if not isinstance(values, list) or len(values) != 27 or any(type(value) not in (int, float)
                or not math.isfinite(value) or field == "sumw2" and value < 0 for value in values):
                raise ValueError("invalid full histogram values/variances")
    bookkeeping = document.get("bookkeeping", {})
    if set(bookkeeping) != {"genweight_sum", "genweight_sign_sum"} or any(type(value) not in (int, float)
        or not math.isfinite(value) for value in bookkeeping.values()):
        raise ValueError("invalid generator bookkeeping")


def compare_complete(candidate, oracle, identity):
    validate_numeric(candidate, identity)
    validate_numeric(oracle, identity)
    differences = []
    if candidate["counts"] != oracle["counts"]:
        differences.append("counts")
    for key in oracle["histograms"]:
        for field in ("sumw", "sumw2"):
            if any(not math.isclose(a, b, rel_tol=1e-10, abs_tol=1e-8) for a, b in zip(
                candidate["histograms"][key][field], oracle["histograms"][key][field])):
                differences.append(key + "/" + field)
    for key in oracle["bookkeeping"]:
        if not math.isclose(candidate["bookkeeping"][key], oracle["bookkeeping"][key], rel_tol=1e-10, abs_tol=1e-8):
            differences.append("bookkeeping/" + key)
    return dict(equal=not differences, differences=differences, rtol=1e-10, atol=1e-8)


def _load_step_runner(plan):
    directory = Path(plan["preparation"]) / "private-v5/source/analyses/AGC/results/20261107-ht-systematics-preparation"
    # Verify executable helper bytes before importing either Python module.
    record = plan["source_manifests"][0]
    if digest(record["path"]) != record["sha256"]:
        raise ValueError("step helper manifest changed before import")
    inventory = read_json(record["path"])
    root = Path(inventory["source_root"])
    for filename in ("guarded_run.py", "check_gates.py"):
        path = directory / filename
        expected = inventory["files_sha256"].get(str(path.relative_to(root)))
        if not expected or digest(path) != expected:
            raise ValueError("step helper changed before import: " + filename)
    sys.path.insert(0, str(directory))
    spec = importlib.util.spec_from_file_location("reviewed_ht10_local_step", directory / "guarded_run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _verify_assets(plan, runner):
    if digest(Path(__file__)) != plan["controller_sha256"]:
        raise ValueError("controller changed since review")
    if digest(plan["input_manifest"]) != plan["input_manifest_sha256"]:
        raise ValueError("input manifest changed since review")
    for path, expected in plan["controller_dependency_sha256"].items():
        if digest(path) != expected:
            raise ValueError("controller dependency changed since review")
    for record in [plan["fixture_gate"], plan["native_acceptance"], *plan["source_manifests"], plan["coverage_acceptance"], *plan["additional_acceptance"]]:
        if digest(record["path"]) != record["sha256"]:
            raise ValueError("accepted metadata/source manifest changed")
    for record in plan["source_manifests"]:
        runner.verify_sources(record["path"])
    for path, expected in plan["native_binary_sha256"].items():
        if digest(path) != expected:
            raise ValueError("actual compiled binary changed")
    if digest(plan["coverage_worker"]["path"]) != plan["coverage_worker"]["sha256"]:
        raise ValueError("accepted coverage worker changed")


def _hash_inputs(files):
    if len({str(Path(item["url"]).resolve()) for item in files}) != 6:
        raise ValueError("six distinct physical targets required")
    rows = []
    for item in files:
        path = Path(item["url"])
        if not path.is_file() or path.stat().st_size != item["bytes"] or digest(path) != item["sha256"]:
            raise ValueError("actual input size/SHA differs: " + str(path))
        rows.append(dict(url=item["url"], bytes=item["bytes"], sha256=item["sha256"], entries_declared=item["entries"]))
    return rows


def _bounded_hash_inputs(plan, runner, output, phase, timeout):
    """Hash16GB only inside an owned, wall-time-bounded low-priority child."""
    result = output / ("input-" + phase + ".json")
    gate = Path(plan["preparation"]) / "private-v5/source/analyses/AGC/results/20261107-ht-systematics-preparation/check_gates.py"
    command = ["ionice", "-c", "3", "nice", "-n", "19", "taskset", "-c", "82", sys.executable,
               "-B", str(HERE / "input_hash_worker.py"), "--input-list", plan["input_manifest"],
               "--manifest-sha256", plan["input_manifest_sha256"], "--gate-helper", str(gate),
               "--output", str(result), "--run"]
    runner.run(command, output / "steps" / ("hash-" + phase), plan["source_manifests"][0]["path"], timeout)
    record = read_json(result)
    if record.get("accepted") is not True or len(record.get("files", [])) != 6:
        raise ValueError("bounded input byte-check result incomplete")
    for checked, declared in zip(record["files"], plan["files"]):
        if any(checked.get(key) != declared[key] for key in ("url", "bytes", "sha256")):
            raise ValueError("bounded input byte-check identity differs")
    return dict(path=str(result), sha256=digest(result), files=record["files"])


def execute(plan, reviewed_hash, timeout=3600):
    current_hash = canonical_hash({key: value for key, value in plan.items() if key != "plan_sha256"})
    if reviewed_hash != plan["plan_sha256"] or current_hash != plan["plan_sha256"] or plan["blockers"]:
        raise ValueError("review the current complete plan and resolve its reader gates before execution")
    if timeout != plan["timeout_s"]:
        raise ValueError("backend timeout differs from reviewed plan")
    if os.sched_getaffinity(0) != {82} or os.getpriority(os.PRIO_PROCESS, 0) < 19:
        raise RuntimeError("launch the reviewed controller under nice19 taskset-c82")
    io = subprocess.run(["ionice", "-p", str(os.getpid())], capture_output=True, text=True, check=True, timeout=10)
    if io.stdout.strip() != "idle":
        raise RuntimeError("launch the reviewed controller under ionice-c3")
    output = Path(plan["output"])
    if output.exists():
        raise FileExistsError("choose a fresh campaign directory")
    runner = _load_step_runner(plan)
    host = runner.require_ready(True)
    _verify_assets(plan, runner)
    output.mkdir(parents=True)
    (output / "results").mkdir()
    (output / "native").mkdir()
    (output / "workers").mkdir()
    state = dict(phase="input-preflight", accepted=False, plan=plan, host_before_hashing=host,
                 rows=[], accepted_for_timing=False)
    state_path = output / "CAMPAIGN.json"
    def save():
        state_path.write_text(json.dumps(state, indent=2) + "\n")
    save()
    try:
        hashing = time.perf_counter()
        runtime_paths = {Path(path) for path in plan["runtime_candidates"]}
        for row in plan["rows"]:
            for value in row["command"]:
                if Path(value).is_absolute() and Path(value).name.startswith("python"):
                    runtime_paths.add(Path(value))
                if value.startswith("PYTHONPATH="):
                    for directory in value.split("=", 1)[1].split(os.pathsep):
                        if directory.endswith("/frontend"):
                            runtime_paths.update(Path(directory).glob("rdf*.py"))
        runtime_hashes = {str(path): digest(path) for path in sorted(runtime_paths)}
        state["runtime_inventory"] = {path: dict(sha256=sha, resolved_target=str(Path(path).resolve()))
                                      for path, sha in runtime_hashes.items()}
        state["input_preflight"] = _bounded_hash_inputs(plan, runner, output, "preflight", timeout)
        state["input_preflight_s"] = time.perf_counter() - hashing
        urls = [item["url"] for item in plan["files"]]
        (output / "native/inputs.txt").write_text("".join(url + "\n" for url in urls))
        options = dict(fileList=",".join(urls), treeList="Events", saveTree="Events", threads="1",
                       enableSystematics="true", enableSkim="false", enableCounters="true", batch="true",
                       saveFile=str(output / "native/unused.root"), metaFile=str(output / "native/metadata.root"))
        (output / "native/analysis.txt").write_text("".join(key + "=" + value + "\n" for key, value in options.items()))
        identity = dict(sha256=plan["input_manifest_sha256"], urls=urls, entries=plan["expected_entries"])
        state["generated_native_inputs_sha256"] = {str(path): digest(path) for path in
            (output / "native/inputs.txt", output / "native/analysis.txt")}
        def verify_runtime():
            for path, expected in {**runtime_hashes, **state["generated_native_inputs_sha256"]}.items():
                if digest(path) != expected:
                    raise ValueError("selected runtime/generated input changed: " + path)
        oracle = None
        from coffea_coverage import exact_coverage
        for row in plan["rows"]:
            _verify_assets(plan, runner)
            verify_runtime()
            state.update(phase="worker", active=row["name"])
            save()
            # Accepted existing runner supplies the fresh CPU26/82/NIC gate,
            # owned process group, bounded logs, timeout and descendant reaping.
            runner.run(row["command"], output / "steps" / row["name"], plan["source_manifests"][0]["path"], timeout)
            result = read_json(row["result"])
            validate_numeric(result, identity)
            if result.get("backend") != BACKENDS[row["backend"]]:
                raise ValueError("actual backend identity differs")
            if row["backend"] in ("bare", "core", "numba", "bamboo", "bamboo-compiled"):
                if type(result.get("event_loops")) is not int or result["event_loops"] != 1:
                    raise ValueError("one actual RDF event loop required")
            else:
                chunks = result.get("actual_chunks", [])
                if row["backend"] == "columnflow":
                    if result.get("complete") is not True or result.get("input_passes") != 1:
                        raise ValueError("one complete ChunkedIO manifest pass required")
                    chunks = [dict(filename=c["file"], start=c["start"], stop=c["stop"], entries=c["entries"]) for c in chunks]
                coverage = exact_coverage(plan["files"], chunks)
                if result.get("requested_chunksize") != row["chunksize"]:
                    raise ValueError("actual requested chunk size differs")
            if oracle is None:
                if row["backend"] != "bare":
                    raise ValueError("complete bare oracle must execute first")
                oracle = result
            comparison = compare_complete(result, oracle, identity)
            if not comparison["equal"]:
                raise ValueError("full bare-oracle comparison failed: " + repr(comparison))
            _verify_assets(plan, runner)
            verify_runtime()
            state["rows"].append(dict(name=row["name"], result=row["result"], result_sha256=digest(row["result"]),
                comparison=comparison, coverage=coverage if row["chunksize"] is not None else "one ROOT RDF event loop"))
            save()
        runner.require_ready(True)
        state["input_postflight"] = _bounded_hash_inputs(plan, runner, output, "postflight", timeout)
        _verify_assets(plan, runner)
        verify_runtime()
        state.update(phase="complete", accepted=True, active=None,
                     scope="finite real-six correctness only; timings are not sustained performance acceptance")
        save()
    except BaseException as error:
        state.update(phase="failed", error=repr(error))
        save()
        raise
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--input-list", type=Path, default=AGC / "results/20261105-integrated-systematics-six-nfs/inputs.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--preparation", type=Path, default=PREPARATION)
    parser.add_argument("--coffea-coverage-acceptance", type=Path)
    parser.add_argument("--chunksizes", type=int, nargs="+", default=[1000000])
    parser.add_argument("--scan-chunks", action="store_true")
    parser.add_argument("--timeout", type=int, default=3600)
    compiled = parser.add_mutually_exclusive_group()
    compiled.add_argument("--include-bamboo-compiled", dest="compiled", action="store_true")
    compiled.add_argument("--exclude-bamboo-compiled", dest="compiled", action="store_false")
    parser.set_defaults(compiled=None)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--reviewed-plan-sha256")
    args = parser.parse_args()
    plan = metadata_plan(args.input_list, args.output, args.preparation,
                         (500000, 1000000, 2000000) if args.scan_chunks else args.chunksizes,
                         args.coffea_coverage_acceptance, args.timeout, args.compiled)
    if not args.run:
        print(json.dumps(plan, indent=2))
        return 0
    execute(plan, args.reviewed_plan_sha256, args.timeout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
