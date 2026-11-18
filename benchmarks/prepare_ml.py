#!/usr/bin/env python3
"""Freeze canonical AGC v2 feature rows and export its two XGBoost models.

Preparation is outside all timing. Features come from the pinned upstream
get_features/get_permutations_dict functions, not a substitute implementation.
"""
import argparse
import ast
import json
from pathlib import Path
import subprocess
import shutil

from agc_compare import digest

COMMIT = "c37bf595519089fb1f20272721c705a20cd34d24"
RELATIVE = Path("analyses/cms-open-data-ttbar")


def export_model(source, target):
    import numpy as np
    import xgboost as xgb
    booster = xgb.Booster(params={"nthread": 1})
    booster.load_model(source)
    booster.set_param({"nthread": 1})
    if booster.num_features() != 20:
        raise ValueError("expected the AGC 20-feature model")
    booster.dump_model(str(target), dump_format="text", with_stats=False)
    config = json.loads(booster.save_config())["learner"]
    if config["objective"]["name"] != "binary:logistic":
        raise ValueError("expected binary:logistic")
    probability = np.asarray(json.loads(config["learner_model_param"]["base_score"])).reshape(-1)
    if len(probability) != 1 or not 0 < probability[0] < 1:
        raise ValueError("unsupported base score")
    # FastForest adds a raw margin, whereas XGBoost stores the logistic prior.
    margin = float(np.log(probability[0] / (1 - probability[0])))
    with target.open("a") as stream:
        stream.write(f"base_score=[{margin:.17g}]\n")
    return booster


def prepare(args):
    import awkward as ak
    import numpy as np
    import uproot
    import vector
    import xgboost
    from coffea.nanoevents import NanoEventsFactory, NanoAODSchema
    root = args.reference.resolve()
    if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip() != COMMIT:
        raise ValueError("reference checkout must be pinned to AGC v2.0.0")
    paths = [RELATIVE / "utils/ml.py", RELATIVE / "utils/config.py",
             RELATIVE / "models/model_even.json", RELATIVE / "models/model_odd.json"]
    for relative in paths:
        committed = subprocess.check_output(["git", "show", f"HEAD:{relative}"], cwd=root)
        if (root / relative).read_bytes() != committed:
            raise ValueError(f"modified reference asset: {relative}")
    args.output.mkdir(parents=True, exist_ok=False)
    vector.register_awkward()
    NanoAODSchema.warn_missing_crossrefs = False
    events = NanoEventsFactory.from_root(
        {str(args.input.resolve()): "Events"}, mode="eager", schemaclass=NanoAODSchema,
        entry_stop=args.entries,
        uproot_options={"handler": uproot.source.file.MultithreadedFileSource, "num_workers": 1}).events()
    e, m, j = events.Electron, events.Muon, events.Jet
    e = e[(e.pt > 30) & (abs(e.eta) < np.float32(2.1)) & (e.cutBased == 4) & (e.sip3d < 4)]
    m = m[(m.pt > 30) & (abs(m.eta) < np.float32(2.1)) & m.tightId &
          (m.sip3d < 4) & (m.pfRelIso04_all < np.float32(.15))]
    j = j[(j.pt > 30) & (abs(j.eta) < np.float32(2.4)) & j.isTightLeptonVeto]
    accepted = ((ak.num(e) + ak.num(m)) == 1) & (ak.num(j) >= 4) & (ak.sum(j.btagCSVV2 > .5, axis=1) >= 2)
    # Execute only the two audited upstream feature functions. The rest of the
    # module imports notebook configuration and training/inference helpers.
    module = ast.parse((root / RELATIVE / "utils/ml.py").read_text())
    names = {"get_permutations_dict", "get_features"}
    functions = [node for node in module.body if isinstance(node, ast.FunctionDef) and node.name in names]
    if {node.name for node in functions} != names:
        raise ValueError("missing upstream feature functions")
    namespace = {"ak": ak, "np": np, "vector": vector}
    exec(compile(ast.Module(body=functions, type_ignores=[]), "upstream_agc_ml.py", "exec"), namespace)
    configuration = ast.literal_eval(ast.parse((root / RELATIVE / "utils/config.py").read_text()).body[0].value)
    max_jets = configuration["ml"]["MAX_N_JETS"]
    features, counts = namespace["get_features"](j[accepted], e[accepted], m[accepted], max_n_jets=max_jets)
    features = np.ascontiguousarray(features, dtype=np.float32)
    counts = ak.to_numpy(counts)
    event_index = np.repeat(np.flatnonzero(ak.to_numpy(accepted)), counts).astype("uint64")
    event = np.repeat(ak.to_numpy(events.event[accepted]), counts).astype("uint64")
    if args.event_repeats > 1:
        # Controlled inference-load scaling: repeated real feature rows, not
        # additional independent physics events or a larger real dataset.
        features = np.tile(features, (args.event_repeats, 1))
        event = np.tile(event, args.event_repeats)
        event_index = np.concatenate([event_index + i * len(events) for i in range(args.event_repeats)])
        counts = np.tile(counts, args.event_repeats)
    models = {}
    references = np.empty(len(features), dtype="float32")
    for label in ("even", "odd"):
        source = root / RELATIVE / f"models/model_{label}.json"
        shutil.copy2(source, args.output / source.name)
        models[label] = export_model(source, args.output / f"model_{label}.txt")
        # Evaluate on the opposite parity from the training fold.
        selected = (event % 2 == 1) if label == "even" else (event % 2 == 0)
        if np.any(selected):
            references[selected] = models[label].inplace_predict(features[selected])
    columns = {f"f{i}": features[:, i] for i in range(20)}
    columns.update(row=np.arange(len(features), dtype="uint64"), event=event,
                   source_entry=event_index, reference_score=references)
    with uproot.recreate(args.output / "features.root", compression=uproot.ZLIB(1)) as output:
        output.mktree("Events", {k: v.dtype for k, v in columns.items()})
        output["Events"].extend(columns)
    np.savez(args.output / "reference.npz", score=references, event=event, source_entry=event_index,
             permutation_counts=counts)
    info = {"reference_commit": COMMIT, "task_version": 2,
            "scope": "AGC v2 nominal 4j2b canonical features, max_n_jets=6, inference only",
            "event_repeats": args.event_repeats,
            "scaling_kind": "repeated canonical feature rows" if args.event_repeats > 1 else "unreplicated real input",
            "input": {"path": str(args.input.resolve()), "sha256": digest(args.input)},
            "upstream_assets": {str(relative): digest(root / relative) for relative in paths},
            "assets": {name: digest(args.output / name) for name in
                       ("features.root", "reference.npz", "model_even.txt", "model_odd.txt",
                        "model_even.json", "model_odd.json")},
            "events": len(events), "selected_events": int(np.count_nonzero(ak.to_numpy(accepted))),
            "permutation_rows": len(features), "feature_count": 20,
            "feature_order": [f"f{i}" for i in range(20)],
            "feature_names": configuration["ml"]["FEATURE_NAMES"], "max_n_jets": max_jets,
            "fold_routing": "even event -> model_odd; odd event -> model_even",
            "base_score_export": "binary:logistic prior converted to raw logit for FastForest",
            "xgboost_version": xgboost.__version__, "numpy_version": np.__version__}
    (args.output / "manifest.json").write_text(json.dumps(info, indent=2, sort_keys=True) + "\n")
    print(json.dumps({k: info[k] for k in ("events", "selected_events", "permutation_rows")}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--entries", type=int)
    parser.add_argument("--event-repeats", type=int, default=1,
                        help="repeat canonical feature events for controlled inference-load scaling")
    args = parser.parse_args()
    if args.event_repeats < 1 or (args.entries is not None and args.entries < 1):
        parser.error("entry and repeat counts must be positive")
    prepare(args)
