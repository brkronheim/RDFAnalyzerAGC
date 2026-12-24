#!/usr/bin/env python3
"""Run an AGC v2 histogram subset (ML disabled) with RDFAnalyzerCore, RDF and Coffea."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import resource
import re
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ANALYSIS = HERE.parent
REPO = ANALYSIS.parents[1]
sys.path.insert(0, str(HERE))
from benchmark_inputs import load_inputs, inspect_inputs, uproot_options, core_options
from worker_config import write_config
from benchmark_metrics import rates, enrich
from process_metrics import run_monitored

BRANCHES = ["Jet_pt", "Jet_eta", "Jet_phi", "Jet_mass", "Jet_btagCSVV2", "Jet_jetId",
            "Electron_pt", "Electron_eta", "Electron_cutBased", "Electron_sip3d",
            "Muon_pt", "Muon_eta", "Muon_tightId", "Muon_sip3d", "Muon_pfRelIso04_all"]

from benchmark_inputs import DEFAULT_CHUNKSIZE


def digest(path):
    checksum = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def generate(path, entries):
    import awkward as ak
    import numpy as np
    import uproot
    rng = np.random.default_rng(1741)
    counts = rng.integers(0, 11, entries)
    jets = {}
    for field, values in {
        "pt": rng.exponential(45, counts.sum()) + 10,
        "eta": rng.uniform(-2.4, 2.4, counts.sum()),
        "phi": rng.uniform(-np.pi, np.pi, counts.sum()),
        "mass": rng.uniform(0, 20, counts.sum()),
        "btagCSVV2": rng.uniform(0, 1, counts.sum()),
    }.items():
        jets[field] = ak.unflatten(values.astype("float32"), counts)
    jets["jetId"] = ak.unflatten(rng.choice(np.array([0, 2, 4, 6, 7], dtype="int32"), counts.sum()), counts)
    payload = {"Jet": ak.zip(jets), "event": np.arange(entries, dtype="uint64"),
               "run": np.ones(entries, dtype="uint32"),
               "luminosityBlock": np.ones(entries, dtype="uint32")}
    for collection in ("Electron", "Muon"):
        counts = rng.integers(0, 3, entries)
        pt = ak.unflatten(rng.uniform(0, 80, counts.sum()).astype("float32"), counts)
        fields = {"pt": pt, "eta": ak.unflatten(rng.uniform(-2.5, 2.5, counts.sum()).astype("float32"), counts),
                  "phi": ak.zeros_like(pt), "mass": ak.zeros_like(pt),
                  "charge": ak.ones_like(pt, dtype=np.int32),
                  "sip3d": ak.unflatten(rng.uniform(0, 6, counts.sum()).astype("float32"), counts)}
        if collection == "Electron":
            fields["cutBased"] = ak.unflatten(rng.integers(0, 5, counts.sum(), dtype="int32"), counts)
        else:
            fields["tightId"] = ak.unflatten(rng.integers(0, 2, counts.sum()).astype("bool"), counts)
            fields["pfRelIso04_all"] = ak.unflatten(rng.uniform(0, .3, counts.sum()).astype("float32"), counts)
        payload[collection] = ak.zip(fields)
    with uproot.recreate(path) as output:
        output.mktree("Events", {k: v.type.content if isinstance(v, ak.Array)
                                  else v.dtype for k, v in payload.items()})
        output["Events"].extend(payload)


def coffea_worker(args):
    started = time.perf_counter()
    import awkward as ak
    import numpy as np
    import hist
    import vector
    import uproot
    from coffea import processor
    from coffea.nanoevents import NanoAODSchema
    vector.register_awkward()
    NanoAODSchema.warn_missing_crossrefs = False

    class AgcSubset(processor.ProcessorABC):
        def process(self, events):
            histogram = (hist.Hist.new.Reg(25, 50, 550, name="observable")
                         .StrCat(["4j1b", "4j2b"], name="region")
                         .StrCat(["nominal", "pt_scale_up"] +
                                 [f"btag_var_{i}_{d}" for i in range(4)
                                  for d in ("up", "down")], name="variation").Weight())
            result = {"hist": histogram, "counts": {"input": len(events)},
                      "chunk_entries": {str(len(events)): 1}}
            audit_events = getattr(args, "audit_events", False)
            if audit_events:
                result["event_rows"] = []
            electrons, muons = events.Electron, events.Muon
            electron_reqs = ((electrons.pt > 30) & (np.abs(electrons.eta) < np.float32(2.1)) &
                             (electrons.cutBased == 4) & (electrons.sip3d < 4))
            muon_reqs = ((muons.pt > 30) & (np.abs(muons.eta) < np.float32(2.1)) & muons.tightId &
                        (muons.sip3d < 4) & (muons.pfRelIso04_all < np.float32(.15)))
            lepton = (ak.sum(electron_reqs, axis=1) + ak.sum(muon_reqs, axis=1)) == 1
            events = events[lepton]
            for label, scale in (("nominal", np.float32(1)),
                                 ("pt_scale_up", np.float32(1.03))):
                pt = events.Jet.pt * scale
                selected = ((pt > 30) & (np.abs(events.Jet.eta) < np.float32(2.4)) &
                            events.Jet.isTightLeptonVeto)
                jets = ak.zip({"pt": ak.values_astype(pt[selected], "float64"),
                               "eta": ak.values_astype(events.Jet.eta[selected], "float64"),
                               "phi": ak.values_astype(events.Jet.phi[selected], "float64"),
                               "mass": ak.values_astype(events.Jet.mass[selected], "float64"),
                               "btag": events.Jet.btagCSVV2[selected]}, with_name="Momentum4D")
                tags = ak.sum(jets.btag > .5, axis=1)
                accepted = (ak.num(jets) >= 4) & (tags >= 1)
                jets, tags = jets[accepted], tags[accepted]
                for region in ("4j1b", "4j2b"):
                    local = jets[tags == 1] if region == "4j1b" else jets[tags >= 2]
                    result["counts"][f"{region}/{label}"] = len(local)
                    if region == "4j1b":
                        observable = ak.sum(local.pt, axis=1)
                    else:
                        candidates = ak.combinations(local, 3, fields=["a", "b", "c"])
                        candidates = candidates[np.maximum(candidates.a.btag,
                                                np.maximum(candidates.b.btag,
                                                           candidates.c.btag)) > .5]
                        p4 = candidates.a + candidates.b + candidates.c
                        observable = ak.flatten(p4[ak.argmax(p4.pt, axis=1, keepdims=True)].mass)
                    observable = ak.to_numpy(observable)
                    if audit_events:
                        region_idx = 0 if region == "4j1b" else 1
                        entries = events[accepted][tags == 1 if region_idx == 0 else tags >= 2]
                        pts = ak.to_numpy(local.pt[:, :4])
                        factors = np.stack([1. + sign * .075 * pts[:, i] / 50.
                                            for i in range(4) for sign in (1, -1)], axis=-1)
                        for index, (run, lumi, event) in enumerate(zip(entries.run, entries.luminosityBlock, entries.event)):
                            row = [label, int(run), int(lumi), int(event), region_idx, float(observable[index])]
                            if label == "nominal":
                                row.extend(factors[index].tolist())
                            result["event_rows"].append(row)
                    histogram.fill(observable=observable, region=region,
                                   variation=label, weight=np.ones(len(observable)))
                    if label != "nominal":
                        continue
                    for index in range(4):
                        for sign, direction in ((1, "up"), (-1, "down")):
                            variation = f"btag_var_{index}_{direction}"
                            weights = 1. + sign * .075 * ak.to_numpy(local.pt[:, index]) / 50.
                            histogram.fill(observable=observable, region=region,
                                           variation=variation, weight=weights)
            return result

        def postprocess(self, accumulator):
            return accumulator

    ready = time.perf_counter()
    executor = (processor.FuturesExecutor(workers=args.workers, status=False)
                if getattr(args, "executor", "iterative") == "futures" else processor.IterativeExecutor())
    runner = processor.Runner(executor=executor, schema=NanoAODSchema,
                              chunksize=args.chunksize, savemetrics=True)
    files = [item["url"] for item in load_inputs(args.input, args.input_list)]
    if len({url.startswith("root://") for url in files}) != 1:
        raise ValueError("a timed run must use either local or remote files, not a mixture")
    result, metrics = runner({"agc": files}, AgcSubset(), treename="Events",
                             uproot_options=uproot_options(files[0]))
    executed = time.perf_counter()
    if sum(int(size) * count for size, count in result["chunk_entries"].items()) != result["counts"]["input"]:
        raise RuntimeError("actual Coffea chunk inventory does not cover every input event")
    histogram = result["hist"]
    output = {"backend": "coffea", "histograms": {}, "counts": result["counts"],
              "executor": getattr(args, "executor", "iterative"), "workers": getattr(args, "workers", 1),
              "chunk_entries": result["chunk_entries"],
              "setup_s": ready - started, "execute_s": executed - ready,
              "input_handler": uproot_options(files[0])["handler"].__name__,
              "cpu_s": time.process_time(),
              "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
              "packages": {name: importlib.metadata.version(name)
                           for name in ("coffea", "awkward", "uproot", "hist", "vector")},
              "metrics": {k: v for k, v in metrics.items() if isinstance(v, (int, float))}}
    for region in histogram.axes["region"]:
        for variation in histogram.axes["variation"]:
            item = histogram[{"region": region, "variation": variation}]
            output["histograms"][f"{region}/{variation}"] = {
                "sumw": item.values(flow=True).tolist(),
                "sumw2": item.variances(flow=True).tolist()}
    if getattr(args, "audit_events", False):
        output["event_rows"] = result["event_rows"]
    args.output.write_text(json.dumps(output, indent=2, sort_keys=True))


def compare(reference, candidate):
    import numpy as np
    differences = []
    if reference["counts"] != candidate["counts"]:
        differences.append("selection counts differ")
    if reference["histograms"].keys() != candidate["histograms"].keys():
        differences.append("histogram inventories differ")
    for key in reference["histograms"].keys() & candidate["histograms"].keys():
        for field in ("sumw", "sumw2"):
            expected = np.asarray(reference["histograms"][key][field])
            observed = np.asarray(candidate["histograms"][key][field])
            if expected.shape != observed.shape or not np.allclose(expected, observed, rtol=1e-10, atol=1e-8):
                differences.append(f"{key}: {field} differs")
    return {"equal": not differences, "differences": differences,
            "rtol": 1e-10, "atol": 1e-8}


def suite(args, validated=None):
    core_source = Path(getattr(args, "core_source", REPO)).resolve()
    if not (core_source / "core/python/native_config_io.py").is_file():
        raise ValueError("pass --core-source pointing at the Core checkout used for this build")
    sys.path.insert(0, str(core_source / "core/python"))
    if args.output.exists():
        raise ValueError("output directory already exists; choose a fresh directory")
    args.output.mkdir(parents=True)
    synthetic = args.input is None and args.input_list is None
    if synthetic:
        source = args.output / "synthetic.root"
        generate(source, args.synthetic_events)
        items = load_inputs(source)
    else:
        items = load_inputs(args.input, args.input_list)
    audit_events = getattr(args, "audit_events", False)
    if audit_events and (synthetic or len(items) != 1 or args.threads != 1):
        raise ValueError("event audit expects one supplied file and one thread")
    validated = validated or inspect_inputs(items, BRANCHES, checksums=args.remote_checksums)
    input_list = args.output.resolve() / "inputs.json"
    input_list.write_text(json.dumps({"files": items}, indent=2))
    files = [item["url"] for item in items]
    info = {"schema_version": 2, "created_utc": datetime.now(timezone.utc).isoformat(),
            "task": json.loads((ANALYSIS / "agc-reference.json").read_text()),
            "input": {**validated, "kind": "synthetic" if synthetic else "user-supplied",
                      "origin": args.input_origin},
            "executable": {"path": str(args.executable.resolve()), "sha256": digest(args.executable)},
            "sources": {name: digest(ANALYSIS / name) for name in
                        ("src/analysis.cc", "src/AgcWorkload.h", "python/analysis.py", "python/kernels.py",
                         "benchmarks/agc_compare.py", "benchmarks/benchmark_inputs.py")},
            "framework_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=core_source, text=True).strip(),
            "framework_diff_sha256": hashlib.sha256(subprocess.check_output(["git", "diff"], cwd=core_source)).hexdigest(),
            "host": platform.platform(),
            "cpu": next((line.split(":", 1)[1].strip()
                         for line in Path("/proc/cpuinfo").read_text().splitlines()
                         if line.startswith("model name")), platform.processor()),
            "memory_kib": int(Path("/proc/meminfo").read_text().splitlines()[0].split()[1]),
            "cpu_affinity": args.cpu or sorted(os.sched_getaffinity(0)),
            "thread_environment": dict(OMP_NUM_THREADS=1, OPENBLAS_NUM_THREADS=1, MKL_NUM_THREADS=1),
            "input_cache": "uncontrolled; input metadata and local SHA-256 read during preflight",
            "coffea_nanoevents_mode": "virtual",
            "build_manifest": json.loads(args.build_manifest.read_text())
                if getattr(args, "build_manifest", None) else None,
            "threads": args.threads, "chunksize": args.chunksize, "runs": []}
    options = core_options(args.core_option)
    info["core_reader_options"] = options
    if getattr(args, "baseline_core_source", None):
        info["baseline_framework_commit"] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=args.baseline_core_source, text=True).strip()
    if args.baseline_executable:
        info["baseline_executable"] = {"path": str(args.baseline_executable.resolve()),
                                       "sha256": digest(args.baseline_executable)}
    for relative in ("core/interface/detail/DefineVariations.h", "core/interface/detail/SelectionFilters.h",
                     "core/interface/analyzer.h", "core/interface/api/IDataFrameProvider.h",
                     "core/src/analyzer.cc", "core/src/DataManager.cc", "core/src/InputCache.cc",
                     "core/python/rdfanalysis.py", "core/python/bindings/python_bindings.cpp"):
        info["sources"][relative] = digest(core_source / relative)
    module_source = Path(getattr(args, "module_dir", None) or core_source / "build/python")
    info["python_native_modules"] = {str(path): digest(path) for path in
                                     sorted(module_source.glob("rdfanalyzer*.so"))}
    # Freeze native artifacts before workers start; other work may rebuild this checkout.
    runtime = args.output.resolve() / "runtime"
    runtime.mkdir()
    module_dir = runtime / "python"
    module_dir.mkdir()
    for path in info["python_native_modules"]:
        shutil.copy2(path, module_dir)
    binaries = {}
    for name, binary in (("current", args.executable), ("baseline", args.baseline_executable)):
        if binary is not None:
            binaries[name] = runtime / f"{name}-rdf-agc-benchmark"
            shutil.copy2(binary, binaries[name])
    info["runtime_artifacts_frozen"] = True
    if args.phase_hooks:
        info["phase_hooks"] = {"path": str(args.phase_hooks.resolve()), "sha256": digest(args.phase_hooks)}
    info["coffea_environment"] = subprocess.check_output(
        [str(args.coffea_python), "-m", "pip", "freeze", "--local"], text=True).splitlines()
    for repeat in range(args.repeats):
        order = list(args.backends)
        if repeat % 2:
            order.reverse()
        for backend in order:
            directory = args.output / f"{repeat}_{backend}"
            directory.mkdir()
            output = directory / "result.json"
            if backend == "coffea":
                command = [str(args.coffea_python), str(Path(__file__).resolve()), "coffea-worker",
                           "--input-list", str(input_list), "--output", str(output), "--chunksize", str(args.chunksize),
                           "--executor", ("futures" if args.threads > 1 else getattr(args, "coffea_executor", "iterative")),
                           "--workers", str(args.threads)]
                if audit_events:
                    command.append("--audit-events")
            elif backend in ("python", "python-strict"):
                command = [str(args.rdf_python), str(ANALYSIS / "python/analysis.py"),
                           "--input-list", str(input_list), "--output", str(output), "--threads", str(args.threads)]
                if audit_events:
                    command.append("--audit-events")
                if backend == "python-strict":
                    command.append("--strict")
                for key, value in options.items():
                    command.extend(["--core-option", f"{key}={value}"])
            else:
                config = directory / "analysis.yaml"
                settings = dict(fileList=files, threads=args.threads, enableSkim=False,
                                  saveFile=str(directory / "unused.root"), metaFile=str(directory / "metadata.root"),
                                  enableSystematics=True, enableCounters=True, batch=True)
                if audit_events:
                    settings["agcAuditEvents"] = True
                if backend == "core-strict":
                    settings["strictSystematics"] = True
                write_config({**settings, **options}, config)
                binary = binaries.get("baseline" if backend.endswith("-baseline") else "current")
                if binary is None:
                    raise ValueError("baseline backend requires --baseline-executable")
                command = [str(binary.resolve()), backend.removesuffix("-baseline").removesuffix("-strict"), str(config), str(output)]
            if args.cpu is not None:
                command = ["taskset", "-c", args.cpu, *command]
            env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
            env["RDF_AGC_PYTHON_MODULE_DIR"] = str(module_dir)
            if backend in ("python", "python-strict"):
                frontend = module_source if (module_source / "rdfanalysis.py").is_file() else core_source / "core/python"
                env["RDF_AGC_CORE_PYTHON_DIR"] = str(frontend)
                env["PYTHONPATH"] = os.pathsep.join(
                    part for part in (str(frontend), env.get("PYTHONPATH")) if part)
            if backend != "coffea" and args.phase_hooks:
                env["LD_PRELOAD"] = str(args.phase_hooks.resolve()) + (
                    ":" + env["LD_PRELOAD"] if env.get("LD_PRELOAD") else "")
            measured = run_monitored(command, directory, env, args.timeout, cpu_list=args.cpu)
            payload = json.loads(output.read_text())
            payload["root_phases"] = [{"phase": phase, "wall_s": float(wall), "cpu_s": float(cpu)}
                                      for phase, wall, cpu in re.findall(
                                          r"rdf phase: (\S+) wall_s=([\d.]+) cpu_s=([\d.]+)",
                                          (directory / "stderr.log").read_text())]
            if payload["counts"]["input"] != validated["total_entries"]:
                raise RuntimeError(f"{backend}: processed count differs from validated input total")
            if backend != "coffea" and payload["event_loops"] != 1:
                raise RuntimeError(f"{backend}: expected exactly one event loop")
            info["runs"].append({**payload, "repeat": repeat, "backend": backend,
                                 **measured,
                                 "result": str(output), "command": command})
            info["runs"][-1].update(rates(info["runs"][-1]))
            (args.output / "results.json").write_text(json.dumps(info, indent=2, sort_keys=True))
    reference = info["runs"][0]
    info["comparisons"] = [{"backend": run["backend"], "repeat": run["repeat"],
                            **compare(reference, run)} for run in info["runs"]]
    enrich(info)
    (args.output / "results.json").write_text(json.dumps(info, indent=2, sort_keys=True))
    if not all(item["equal"] for item in info["comparisons"]):
        raise RuntimeError("benchmark outputs differ; timings are not a validated comparison")
    print(json.dumps(info["medians"], indent=2))
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    inputs = run.add_mutually_exclusive_group()
    inputs.add_argument("--input", help="local path or root:// URL")
    inputs.add_argument("--input-list", type=Path, help="JSON list or object containing files")
    run.add_argument("--remote-checksums", action="store_true", help="query server Adler32 before timing")
    run.add_argument("--core-option", action="append", default=[], metavar="KEY=VALUE",
                     help="reader setting for core and Python; bare RDF keeps its stock policy")
    run.add_argument("--audit-events", action="store_true")
    run.add_argument("--input-origin", help="record the input's original public URL or dataset identifier")
    run.add_argument("--synthetic-events", type=int, default=100000)
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--executable", type=Path, default=REPO / "build/analyses/AGC/rdf-agc-benchmark")
    run.add_argument("--baseline-executable", type=Path)
    run.add_argument("--baseline-core-source", type=Path)
    run.add_argument("--core-source", type=Path, default=REPO,
                     help="Core source checkout used for provenance and Python helpers")
    run.add_argument("--module-dir", type=Path, help="directory containing the matching rdfanalyzer native module")
    run.add_argument("--build-manifest", type=Path, help="JSON with compiler, flags, allocator and build configuration")
    run.add_argument("--backends", nargs="+", default=["bare", "core", "python", "coffea"],
                     choices=["bare", "core", "python", "coffea", "core-baseline", "bare-baseline", "core-strict", "python-strict"])
    run.add_argument("--coffea-python", type=Path, required=True)
    run.add_argument("--rdf-python", type=Path, default=Path(sys.executable))
    run.add_argument("--repeats", type=int, default=3)
    run.add_argument("--threads", type=int, default=1,
                     help="RDF threads and matched Coffea process workers")
    run.add_argument("--coffea-executor", choices=("iterative", "futures"), default="iterative",
                     help="one-worker executor; threads > 1 always uses FuturesExecutor")
    run.add_argument("--chunksize", type=int, default=DEFAULT_CHUNKSIZE)
    run.add_argument("--cpu", help="taskset CPU list, shared by all backends")
    run.add_argument("--timeout", type=int, default=600)
    run.add_argument("--phase-hooks", type=Path, help="optional ROOT diagnostic timer library")
    worker = commands.add_parser("coffea-worker")
    worker_inputs = worker.add_mutually_exclusive_group(required=True)
    worker_inputs.add_argument("--input")
    worker_inputs.add_argument("--input-list", type=Path)
    worker.add_argument("--audit-events", action="store_true")
    worker.add_argument("--output", type=Path, required=True)
    worker.add_argument("--chunksize", type=int, default=DEFAULT_CHUNKSIZE)
    worker.add_argument("--executor", choices=("iterative", "futures"), default="iterative")
    worker.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    if getattr(args, "threads", 1) < 1 or getattr(args, "workers", 1) < 1:
        parser.error("thread and worker counts must be positive")
    if args.command == "coffea-worker" and args.executor == "iterative" and args.workers != 1:
        parser.error("IterativeExecutor requires one worker")
    if getattr(args, "repeats", 1) < 1 or args.chunksize < 1 or getattr(args, "synthetic_events", 1) < 1:
        parser.error("repeat, chunk and event counts must be positive")
    if args.command == "run":
        if len(set(args.backends)) != len(args.backends):
            parser.error("backends must be unique")
        if any(backend.endswith("-baseline") for backend in args.backends) and not args.baseline_executable:
            parser.error("baseline backends require --baseline-executable")
    suite(args) if args.command == "run" else coffea_worker(args)


if __name__ == "__main__":
    main()
