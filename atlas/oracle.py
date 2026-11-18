"""Untimed oracle executing the unmodified pinned upstream HZZ processor."""
import ast
import re
from types import SimpleNamespace
import json

from common import HERE, LABELS, BRANCHES, add_sample, constants, empty_result, samples
from benchmark_inputs import uproot_options, DEFAULT_CHUNKSIZE


class Events:
    def __init__(self, array, metadata):
        self.array, self.metadata = array, metadata

    def __getitem__(self, mask):
        return Events(self.array[mask], self.metadata)

    def __getattr__(self, name):
        return self.array[name]


def reference(manifest, checkout, chunksize=DEFAULT_CHUNKSIZE, kinematic_precision=64):
    import awkward as ak
    import hist
    import numpy as np
    import uproot
    import vector
    from coffea import processor
    vector.register_awkward()
    cfg = constants()
    module = ast.parse((checkout / "analyses/atlas-open-data-hzz/HZZ_analysis_pipeline.py").read_text())
    required = {"get_xsec_weight", "lepton_filter", "HZZAnalysis"}
    nodes = [node for node in module.body if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in required]
    if {node.name for node in nodes} != required:
        raise ValueError("missing upstream HZZ functions")
    infos = json.loads((HERE / "config/normalizations.json").read_text())["samples"]
    namespace = dict(ak=ak, np=np, hist=hist, vector=vector, processor=processor, re=re,
                     infofile=SimpleNamespace(infos=infos), fileset={key: [] for key in ("Data", "z_ttbar", "zzstar", "signal")},
                     num_bins=cfg["atlas_bins"], bin_edge_low=cfg["atlas_low"], bin_edge_high=cfg["atlas_high"])
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "pinned_atlas_hzz.py", "exec"), namespace)
    analysis = namespace["HZZAnalysis"]()
    result = empty_result("upstream-oracle", cfg)
    for item in samples(manifest):
        totals = {"input": 0, "four_leptons": 0, "selected": 0, "negative_selected": 0}
        histograms = {}
        with uproot.open(item["url"], **uproot_options(item["url"])) as source:
            for raw in source["mini"].iterate(BRANCHES, step_size=chunksize):
                totals["input"] += len(raw)
                for field in ("lep_pt", "lep_eta", "lep_phi", "lep_E"):
                    raw = ak.with_field(raw, ak.values_astype(raw[field], "float64" if kinematic_precision == 64 else "float32"), field)
                raw = raw[raw.lep_n == cfg["atlas_nleptons"]]
                totals["four_leptons"] += len(raw)
                selected = namespace["lepton_filter"](raw.lep_charge, raw.lep_type)
                totals["selected"] += int(ak.sum(selected))
                if not item["is_data"]:
                    totals["negative_selected"] += int(ak.sum(raw.mcWeight[selected] < 0))
                sf = raw.scaleFactor_ELE*raw.scaleFactor_MUON*raw.scaleFactor_LepTRIGGER*raw.scaleFactor_PILEUP
                for name, value in (("lep_energy", raw.lep_E), ("lep_typeid", raw.lep_type),
                                    ("scaleFactor", sf), ("scaleFactorUP", sf*1.1), ("scaleFactorDOWN", sf*.9)):
                    raw = ak.with_field(raw, value, name)
                output = analysis.process(Events(raw, {"filename": item["url"], "dataset_name": item["category"]}))
                for label in (("nominal",) if item["is_data"] else LABELS):
                    histogram = output["data"] if item["is_data"] else output["MC"][{
                        "dataset": item["category"], "variation": label}]
                    if label not in histograms:
                        histograms[label] = histogram.copy()
                    else:
                        histograms[label] += histogram
        add_sample(result, item, {label: {"sumw": histogram.values(flow=True).tolist(),
                                          "sumw2": histogram.variances(flow=True).tolist()}
                                  for label, histogram in histograms.items()}, totals)
    return result
