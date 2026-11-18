#!/usr/bin/env python3
"""Bounded-memory canonical AGC ML preparation for multiple NanoAOD files.

Uses the exact pinned upstream feature functions and NanoAODSchema. This is
untimed preparation for the existing inference benchmark, not an RDF feature
construction implementation or integrated ML timing.
"""
import argparse
import ast
from functools import lru_cache
import json
from pathlib import Path
import resource
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time
import uuid
import zipfile

from agc_compare import digest
from benchmark_inputs import inspect_inputs, load_inputs, uproot_options
from prepare_ml import COMMIT, RELATIVE, export_model

BRANCHES = ["run", "luminosityBlock", "event", "nJet", "nElectron", "nMuon"]
for collection, fields in {"Jet": ("pt", "eta", "phi", "mass", "btagCSVV2", "qgl", "jetId"),
                           "Electron": ("pt", "eta", "phi", "mass", "charge", "cutBased", "sip3d"),
                           "Muon": ("pt", "eta", "phi", "mass", "charge", "tightId", "sip3d", "pfRelIso04_all")}.items():
    BRANCHES += [f"{collection}_{field}" for field in fields]


def write_reference_npz(destination, raw_files, sizes, dtypes):
    """Package flat temporary streams as NPZ without materializing full arrays."""
    import numpy as np
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
        for name, source in raw_files.items():
            with archive.open(name+".npy", "w", force_zip64=True) as output:
                np.lib.format.write_array_header_1_0(output, {
                    "descr": np.dtype(dtypes[name]).str, "fortran_order": False, "shape": (sizes[name],)})
                with open(source, "rb") as stream:
                    shutil.copyfileobj(stream, output, length=8*1024*1024)


def prepare(args):
    import awkward as ak
    import numpy as np
    import uproot
    import vector
    import xgboost
    from coffea.nanoevents import NanoAODSchema, NanoEventsFactory
    started = time.perf_counter()
    root = args.reference.resolve()
    if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip() != COMMIT:
        raise ValueError("reference must be pinned to AGC v2.0.0")
    paths = [RELATIVE / path for path in ("utils/ml.py", "utils/config.py", "models/model_even.json", "models/model_odd.json")]
    for path in paths:
        if (root / path).read_bytes() != subprocess.check_output(["git", "show", f"HEAD:{path}"], cwd=root):
            raise ValueError(f"modified upstream asset: {path}")
    items = load_inputs(args.input, args.input_list)
    inputs = inspect_inputs(items, BRANCHES)
    args.output.mkdir(parents=True, exist_ok=False)
    vector.register_awkward()
    NanoAODSchema.warn_missing_crossrefs = False
    nodes = [node for node in ast.parse((root / RELATIVE / "utils/ml.py").read_text()).body
             if isinstance(node, ast.FunctionDef) and node.name in ("get_features", "get_permutations_dict")]
    if {node.name for node in nodes} != {"get_features", "get_permutations_dict"}:
        raise ValueError("missing upstream feature functions")
    namespace = {"ak": ak, "np": np, "vector": vector}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "pinned_upstream_ml.py", "exec"), namespace)
    # The function returns the same immutable lookup for each batch.
    namespace["get_permutations_dict"] = lru_cache(maxsize=1)(namespace["get_permutations_dict"])
    configuration = ast.literal_eval(ast.parse((root / RELATIVE / "utils/config.py").read_text()).body[0].value)
    max_jets = configuration["ml"]["MAX_N_JETS"]
    models = {}
    for fold in ("even", "odd"):
        source = root / RELATIVE / f"models/model_{fold}.json"
        shutil.copy2(source, args.output / source.name)
        models[fold] = export_model(source, args.output / f"model_{fold}.txt")
    dtypes = {"score": "float32", "event": "uint64", "source_entry": "uint64", "permutation_counts": "int64"}
    sizes = {name: 0 for name in dtypes}
    events_seen, selected_events, rows, peak_rows = 0, 0, 0, 0
    batches = []
    class Preloaded(dict):
        def __init__(self, arrays, identity):
            super().__init__(arrays)
            self.uuid = str(uuid.uuid5(uuid.NAMESPACE_URL, identity))
            self.metadata = {"uuid": self.uuid, "num_rows": len(arrays["event"]), "object_path": "Events"}

    schema = {f"f{i}": "float32" for i in range(20)}
    schema.update(row="uint64", event="uint64", source_entry="uint64", reference_score="float32")
    with TemporaryDirectory(prefix="reference-stream-", dir=args.output) as temporary:
        raw_files = {name: Path(temporary) / (name+".raw") for name in dtypes}
        for path in raw_files.values():
            path.touch()
        with uproot.recreate(args.output / "features.root", compression=uproot.ZLIB(1)) as output:
            output.mktree("Events", schema)
            for item in inputs["files"]:
                if args.max_events is not None and events_seen >= args.max_events:
                    break
                with uproot.open(item["url"], **uproot_options(item["url"])) as source:
                    tree = source["Events"]
                    for begin in range(0, tree.num_entries, args.chunksize):
                        remaining = tree.num_entries-begin
                        if args.max_events is not None:
                            remaining = min(remaining, args.max_events-events_seen)
                        if remaining <= 0:
                            break
                        stop = begin+min(args.chunksize, remaining)
                        arrays = tree.arrays(BRANCHES, entry_start=begin, entry_stop=stop, how=dict)
                        events = NanoEventsFactory.from_preloaded(Preloaded(arrays, f"{item['url']}:{begin}:{stop}"),
                                                                 schemaclass=NanoAODSchema).events()
                        e, m, j = events.Electron, events.Muon, events.Jet
                        e = e[(e.pt > 30) & (abs(e.eta) < np.float32(2.1)) & (e.cutBased == 4) & (e.sip3d < 4)]
                        m = m[(m.pt > 30) & (abs(m.eta) < np.float32(2.1)) & m.tightId & (m.sip3d < 4) &
                              (m.pfRelIso04_all < np.float32(.15))]
                        j = j[(j.pt > 30) & (abs(j.eta) < np.float32(2.4)) & j.isTightLeptonVeto]
                        accepted = ((ak.num(e)+ak.num(m)) == 1) & (ak.num(j) >= 4) & (ak.sum(j.btagCSVV2 > .5, axis=1) >= 2)
                        accepted_count = int(ak.sum(accepted))
                        if accepted_count:
                            features, counts = namespace["get_features"](j[accepted], e[accepted], m[accepted], max_n_jets=max_jets)
                            features = np.ascontiguousarray(features, dtype="float32")
                            counts = np.asarray(ak.to_numpy(counts), dtype="int64")
                            if features.ndim != 2 or features.shape[1] != 20 or np.sum(counts) != len(features):
                                raise ValueError("upstream feature shape/permutation counts differ from the model contract")
                            entry = np.repeat(np.flatnonzero(ak.to_numpy(accepted))+events_seen, counts).astype("uint64")
                            event = np.repeat(ak.to_numpy(events.event[accepted]), counts).astype("uint64")
                            scores = np.empty(len(features), dtype="float32")
                            for fold, model in models.items():
                                selected = event % 2 == (1 if fold == "even" else 0)
                                if np.any(selected):
                                    scores[selected] = model.inplace_predict(features[selected])
                            columns = {f"f{i}": features[:, i] for i in range(20)}
                            columns.update(row=np.arange(rows, rows+len(features), dtype="uint64"),
                                           event=event, source_entry=entry, reference_score=scores)
                            output["Events"].extend(columns)
                            for name, value in (("score", scores), ("event", event), ("source_entry", entry), ("permutation_counts", counts)):
                                with raw_files[name].open("ab") as stream:
                                    stream.write(np.asarray(value, dtype=dtypes[name]).tobytes())
                                sizes[name] += len(value)
                            rows += len(features)
                            peak_rows = max(peak_rows, len(features))
                        events_seen += len(events)
                        selected_events += accepted_count
                        batches.append({"file": item["url"], "entry_start": begin, "entry_stop": stop,
                                        "selected_events": accepted_count, "cumulative_rows": rows})
                        print(f"events={events_seen}, selected={selected_events}, permutation_rows={rows}", flush=True)
        write_reference_npz(args.output / "reference.npz", raw_files, sizes, dtypes)
    if rows == 0:
        raise ValueError("no selected 4j2b feature rows; choose a larger input range")
    assets = ["features.root", "reference.npz", "model_even.txt", "model_odd.txt", "model_even.json", "model_odd.json"]
    info = {"reference_commit": COMMIT, "task_version": 2, "scope": "AGC v2 nominal 4j2b canonical features; inference only",
            "event_repeats": 1, "scaling_kind": "unreplicated real input", "input": inputs,
            "upstream_assets": {str(path): digest(root / path) for path in paths},
            "assets": {name: digest(args.output / name) for name in assets}, "events": events_seen,
            "selected_events": selected_events, "permutation_rows": rows, "feature_count": 20,
            "feature_order": [f"f{i}" for i in range(20)], "feature_names": configuration["ml"]["FEATURE_NAMES"],
            "max_n_jets": max_jets, "fold_routing": "even event -> model_odd; odd event -> model_even",
            "base_score_export": "binary:logistic prior converted to raw logit for FastForest",
            "xgboost_version": xgboost.__version__, "numpy_version": np.__version__,
            "streaming": {"chunksize": args.chunksize, "peak_batch_rows": peak_rows, "batches": batches,
                          "reference_arrays": "streamed into NPZ through disk buffers"},
            "preparation_s": time.perf_counter()-started,
            "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024}
    (args.output / "manifest.json").write_text(json.dumps(info, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--input")
    inputs.add_argument("--input-list", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chunksize", type=int, default=100000)
    parser.add_argument("--max-events", type=int)
    args = parser.parse_args()
    if args.chunksize < 1 or (args.max_events is not None and args.max_events < 1):
        parser.error("positive chunk/event counts required")
    prepare(args)
