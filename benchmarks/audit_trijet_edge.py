#!/usr/bin/env python3
"""Scan official CMS sample variants for precision-dependent mass-bin crossings."""
import argparse
import json
from pathlib import Path

import awkward as ak
import numpy as np
import vector
from coffea.nanoevents import NanoAODSchema, NanoEventsFactory

from agc_compare import ANALYSIS
from benchmark_inputs import uproot_options


def mass(jets, *, candidate=False):
    trijet = ak.combinations(jets, 3, fields=["j1", "j2", "j3"])
    p4 = trijet.j1 + trijet.j2 + trijet.j3
    tagged = np.maximum(trijet.j1.btagCSVV2, np.maximum(trijet.j2.btagCSVV2, trijet.j3.btagCSVV2)) > 0.5
    candidates = p4[tagged]
    winner = ak.argmax(candidates.pt, axis=1, keepdims=True)
    masses = ak.to_numpy(ak.flatten(candidates[winner].mass))
    if candidate:
        selected = trijet[tagged][winner]
        ids = [ak.to_numpy(ak.flatten(selected[name]["source_index"])) for name in ("j1", "j2", "j3")]
        return masses, np.column_stack(ids)
    return masses


def audit(source, url, edge, chunk_entries, *, all_edges=False):
    vector.register_awkward()
    NanoAODSchema.warn_missing_crossrefs = False
    matches = []
    total = source["expected_entries"]
    import uproot
    with uproot.open(url, **uproot_options(url)) as input_file:
        if input_file["Events"].num_entries != total:
            raise ValueError(f"unexpected entry count for {url}")
        for start in range(0, total, chunk_entries):
            stop = min(start + chunk_entries, total)
            events = NanoEventsFactory.from_root(
                input_file, treepath="Events", mode="virtual", schemaclass=NanoAODSchema,
                entry_start=start, entry_stop=stop).events()
            if len(events) != stop - start:
                raise ValueError(f"input does not cover [{start}, {stop})")
            e, m, j = events.Electron, events.Muon, events.Jet
            e = e[(e.pt > 30) & (abs(e.eta) < 2.1) & (e.cutBased == 4) & (e.sip3d < 4)]
            m = m[(m.pt > 30) & (abs(m.eta) < 2.1) & m.tightId & (m.sip3d < 4) & (m.pfRelIso04_all < .15)]
            j = j[(j.pt > 30) & (abs(j.eta) < 2.4) & j.isTightLeptonVeto]
            accepted = (ak.num(e) + ak.num(m) == 1) & (ak.num(j) >= 4) & (ak.sum(j.btagCSVV2 > .5, axis=-1) >= 2)
            selected = j[accepted]
            first = mass(selected)
            for field in ("pt", "eta", "phi", "mass"):
                selected = ak.with_field(selected, ak.values_astype(selected[field], "float64"), field)
            second = mass(selected)
            if all_edges:
                edges = np.linspace(50., 550., 26)
                bins32 = np.searchsorted(edges, first, side="right")
                bins64 = np.searchsorted(edges, second, side="right")
                indices = np.flatnonzero(bins32 != bins64)
            else:
                indices = np.flatnonzero((first < edge) != (second < edge))
            entries = np.flatnonzero(ak.to_numpy(accepted))
            for index in indices:
                matches.append({"entry": int(entries[index]) + start, "mass_float32": float(first[index]),
                                "mass_common64": float(second[index])})
                if all_edges:
                    matches[-1].update(bin_float32=int(bins32[index]), bin_common64=int(bins64[index]))
    return {"input_url": source["url"], "entries": total, "edge_gev": edge,
            "chunk_entries": chunk_entries, "crossings": matches}


def verify_candidates(report):
    vector.register_awkward()
    NanoAODSchema.warn_missing_crossrefs = False
    observations = []
    for old in report["files"]:
        url = old["input_url"]
        for crossing in old["crossings"]:
            index = crossing["entry"]
            event = NanoEventsFactory.from_root({url: "Events"}, mode="virtual", schemaclass=NanoAODSchema,
                entry_start=index, entry_stop=index + 1, uproot_options=uproot_options(url)).events()
            jets = ak.with_field(event.Jet, ak.local_index(event.Jet.pt), "source_index")
            jets = jets[(jets.pt > 30) & (abs(jets.eta) < 2.4) & jets.isTightLeptonVeto]
            low, indices32 = mass(jets, candidate=True)
            for field in ("pt", "eta", "phi", "mass"):
                jets = ak.with_field(jets, ak.values_astype(jets[field], "float64"), field)
            high, indices64 = mass(jets, candidate=True)
            np.testing.assert_array_equal(np.array([low[0], high[0]]),
                                          [crossing["mass_float32"], crossing["mass_common64"]])
            observations.append({**crossing, "url": url, "candidate_float32": indices32[0].tolist(),
                "candidate_common64": indices64[0].tolist(), "same_candidate": bool(np.array_equal(indices32, indices64))})
    return {"input_coverage_complete": report["complete"], "events_with_bin_crossing": observations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--input", type=Path, help="local copy of the first official scaledown file")
    inputs.add_argument("--inventory", type=Path, help="remote plan with all scaledown files")
    inputs.add_argument("--verify-crossings", type=Path, help="replay reported crossing entries and compare candidate jet indices")
    parser.add_argument("--process", default="ttbar")
    parser.add_argument("--variation", default="scaledown")
    parser.add_argument("--all-edges", action="store_true", help="report changes at all 26 mass bin boundaries")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--edge", type=float, default=370.0)
    parser.add_argument("--chunk-entries", type=int, default=200000)
    args = parser.parse_args()
    if args.chunk_entries < 1 or not np.isfinite(args.edge):
        parser.error("provide a positive chunk size and finite edge")
    if args.verify_crossings:
        with args.output.open("x") as stream:
            json.dump(verify_candidates(json.loads(args.verify_crossings.read_text())), stream, indent=2, allow_nan=False)
            stream.write("\n")
        return
    if args.inventory:
        rows = json.loads(args.inventory.read_text())["files"]
        selected = [row for row in rows if (row["process"], row["variation"]) == (args.process, args.variation)]
        if not selected or len({row["url"] for row in selected}) != len(selected):
            raise ValueError("sample inventory is empty or repeats a file")
        from remote_campaign import write_json
        result = {"complete": False, "planned_files": len(selected),
                  "planned_entries": sum(row["expected_entries"] for row in selected),
                  "all_edges": args.all_edges, "files": []}
        if args.output.exists():
            raise FileExistsError(args.output)
        for row in selected:
            result["files"].append(audit(row, row["url"], args.edge, args.chunk_entries, all_edges=args.all_edges))
            write_json(args.output, result)
        result["complete"] = True
        write_json(args.output, result)
        return
    inventory = json.loads((ANALYSIS / "datasets/v2-starter-files.json").read_text())
    source, = [item for item in inventory["datasets"]["one-file-per-sample"]["files"]
               if (item["process"], item["variation"]) == ("ttbar", "scaledown")]
    if args.input and (args.input.name != Path(source["url"]).name or args.input.stat().st_size != source["bytes"]):
        parser.error("the local file name or byte size differs from the official scaledown input")
    result = audit(source, str(args.input.resolve()) if args.input else source["url"], args.edge, args.chunk_entries, all_edges=args.all_edges)
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
