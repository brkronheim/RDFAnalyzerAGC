#!/usr/bin/env python3
"""Export published reconstruction templates in the shared fit input format."""
import argparse
import json
from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integrated"))
from sample_contract import CROSS_SECTIONS_PB


def from_coffea(campaign, output):
    receipt = json.loads((campaign / "receipt.json").read_text())
    if not receipt["complete"] or not receipt["completed_files"]:
        raise ValueError("a completed campaign is required")

    import hist
    import uproot

    artifacts = sorted((campaign / "templates").glob("*.json"))
    samples = {(row["sample"]["process"], row["sample"]["variation"]) for row in receipt["shards"]}
    if len(artifacts) != len(samples):
        raise ValueError("incomplete merged template inventory")
    seen = set()
    with uproot.create(output) as root:
        for p in artifacts:
            row = json.loads(p.read_text())
            sample = row["sample"]
            pair = sample["process"], sample["variation"]
            if pair not in samples or pair in seen:
                raise ValueError(f"missing or duplicate sample {pair}")
            seen.add(pair)
            for label, payload in row["histograms"].items():
                region, variation = label.split("/")
                if region not in ("4j1b", "4j2b"):
                    raise ValueError(f"unexpected reconstruction region {region}")
                if pair[1] != "nominal" and variation != pair[1]:
                    raise ValueError("alternative samples must preserve their variation label")
                histogram = hist.Hist.new.Var(payload["edges"], name="observable").Weight()
                view = histogram.view(flow=True)
                view.value[:] = payload["sumw"]
                view.variance[:] = payload["sumw2"]
                root["/".join((pair[0], variation, "reco", region))] = histogram


def from_root(source, output):
    import uproot

    with uproot.open(source) as original, uproot.create(output) as target:
        for name, kind in original.classnames(cycle=False).items():
            region, _, process_label = name.partition("_")
            if not kind.startswith("TH1") or region not in ("4j1b", "4j2b") or process_label == "pseudodata":
                continue
            process = next((sample for sample in CROSS_SECTIONS_PB
                            if process_label == sample or process_label.startswith(sample + "_")), None)
            if process is None:
                raise ValueError(f"unrecognized published ROOT sample {name}")
            variation = process_label.removeprefix(process).removeprefix("_") or "nominal"
            histogram = original[name]
            if len(histogram.member("fSumw2")) != len(histogram.values(flow=True)):
                raise ValueError(f"published ROOT template has no stored sumw2: {name}")
            target[f"{process}/{variation}/reco/{region}"] = histogram.to_hist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--campaign", type=Path, help="completed virtual-array or Dask campaign")
    source.add_argument("--root-histograms", type=Path, help="published ROOT flat reconstruction templates")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.campaign:
        from_coffea(args.campaign, args.output)
    else:
        from_root(args.root_histograms, args.output)


if __name__ == "__main__":
    main()
