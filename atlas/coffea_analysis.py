#!/usr/bin/env python3
"""ATLAS BaseSchema Coffea adapter, with configurable chunks and direct input."""
import argparse
import importlib.metadata
import json
from pathlib import Path
import resource
import time

from common import LABELS, add_sample, constants, empty_result, samples
from benchmark_inputs import uproot_options

from benchmark_inputs import DEFAULT_CHUNKSIZE


def worker(args):
    start = time.perf_counter()
    import awkward as ak
    import hist
    import numpy as np
    import vector
    from coffea import processor
    from coffea.nanoevents import BaseSchema
    vector.register_awkward()
    cfg = constants()
    inputs = samples(args.manifest)
    lookup = {item["name"]: item for item in inputs}

    class HZZ(processor.ProcessorABC):
        def process(self, events):
            item = lookup[events.metadata["dataset"]]
            counts = {"input": len(events)}
            four = events.lep_n == cfg["atlas_nleptons"]
            if getattr(args, "audit_events", False):
                entries = np.arange(events.metadata["entrystart"], events.metadata["entrystop"])[ak.to_numpy(four)]
            events = events[four]
            counts["four_leptons"] = len(events)
            type_sum, charge_sum = ak.sum(events.lep_type, axis=1), ak.sum(events.lep_charge, axis=1)
            mask = (charge_sum == cfg["atlas_charge"]) & (
                (type_sum == cfg["atlas_types_4e"]) | (type_sum == cfg["atlas_types_2e2mu"]) |
                (type_sum == cfg["atlas_types_4mu"]))
            events = events[mask]
            counts["selected"] = len(events)
            counts["negative_selected"] = 0 if item["is_data"] else int(ak.sum(events.mcWeight < 0))
            leptons = ak.zip({"pt": ak.values_astype(events.lep_pt, "float64"), "eta": ak.values_astype(events.lep_eta, "float64"),
                              "phi": ak.values_astype(events.lep_phi, "float64"), "energy": ak.values_astype(events.lep_E, "float64")}, with_name="Momentum4D")
            mass = (leptons[:, 0]+leptons[:, 1]+leptons[:, 2]+leptons[:, 3]).mass/cfg["atlas_mass_unit"]
            histograms = {}
            if item["is_data"]:
                observables = {"nominal": (mass, np.ones(len(events)))}
            else:
                sf = (events.scaleFactor_ELE*events.scaleFactor_MUON*
                      events.scaleFactor_LepTRIGGER*events.scaleFactor_PILEUP)
                base = item["normalization"]*events.mcWeight
                observables = {"nominal": (mass, base*sf),
                    "scaleFactorUP": (mass, base*(sf*(cfg["atlas_sf_up"]/cfg["atlas_sf_den"]))),
                    "scaleFactorDOWN": (mass, base*(sf*(cfg["atlas_sf_down"]/cfg["atlas_sf_den"]))),
                    "m4lUP": (mass*(cfg["atlas_mass_up_num"]/cfg["atlas_mass_den"]), base*sf),
                    "m4lDOWN": (mass*(cfg["atlas_mass_down_num"]/cfg["atlas_mass_den"]), base*sf)}
            for label, (observable, weights) in observables.items():
                histogram = hist.Hist.new.Reg(cfg["atlas_bins"], cfg["atlas_low"], cfg["atlas_high"], name="mass").Weight()
                histogram.fill(mass=ak.to_numpy(observable), weight=ak.to_numpy(weights))
                histograms[f"sample/{item['name']}/{label}"] = histogram
                histograms[f"category/{item['category']}/{label}"] = histogram.copy()
            result = {"histograms": histograms, "counts": {"input": counts["input"],
                    **{f"{item['name']}/{key}": value for key, value in counts.items()}},
                    "chunk_entries": {str(counts["input"]): 1}}
            if getattr(args, "audit_events", False):
                rows = (mass, events.mcWeight, *(observables[label][1] for label in LABELS[:3]))
                result["event_rows"] = [[int(entry), *map(float, values)] for entry, *values in
                                        zip(entries[ak.to_numpy(mask)], *(ak.to_numpy(v) for v in rows))]
            return result

        def postprocess(self, accumulator):
            return accumulator

    runner = processor.Runner(executor=processor.IterativeExecutor(), schema=BaseSchema,
                              chunksize=args.chunksize, savemetrics=True)
    ready = time.perf_counter()
    result, metrics = runner({item["name"]: [item["url"]] for item in inputs}, HZZ(), treename="mini",
                             uproot_options=uproot_options(inputs[0]["url"]))
    end = time.perf_counter()
    payload = empty_result("coffea", cfg)
    payload["counts"] = result["counts"]
    payload["histograms"] = {key: {"sumw": histogram.values(flow=True).tolist(),
                                    "sumw2": histogram.variances(flow=True).tolist()}
                             for key, histogram in result["histograms"].items()}
    payload.update(setup_s=ready-start, execute_s=end-ready, cpu_s=time.process_time(),
                   peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
                   metrics={key: value for key, value in metrics.items() if isinstance(value, (float, int))},
                   packages={name: importlib.metadata.version(name) for name in ("coffea", "awkward", "uproot", "hist", "vector")})
    if getattr(args, "audit_events", False):
        payload["event_rows"] = result["event_rows"]
    args.output.write_text(json.dumps(payload, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-events", action="store_true")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chunksize", type=int, default=DEFAULT_CHUNKSIZE)
    args = parser.parse_args()
    if args.chunksize < 1:
        parser.error("positive chunk size required")
    worker(args)
