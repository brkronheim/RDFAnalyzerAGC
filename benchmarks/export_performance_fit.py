#!/usr/bin/env python3
"""Export validated Python session reconstruction templates with flows and sumw2."""
import argparse
import json
from pathlib import Path

from agc_compare import digest


def export(summary, mode, output, inventory=None):
    import hist
    import uproot

    record = json.loads(summary.read_text())
    run = record["results"][mode]
    if not run["validation"]["equal"]:
        raise ValueError("the selected run did not pass its validation checks")
    if inventory:
        planned=json.loads(inventory.read_text())
        if (set(record["input_files"])!={row["id"] for row in planned["files"]}
                or len(record["input_files"])!=len(planned["files"])
                or run["entries"]!=planned["total_expected_entries"]):
            raise ValueError("the run does not cover the complete specified inventory")
    with uproot.create(output) as root:
        for key, sample in run["merged"].items():
            process,variation=key.split("__",1)
            for name, payload in sample["histograms"].items():
                parts=name.split("/")
                if parts[-2:-1]!=["reco"]:
                    continue
                region=parts[-1]
                label=parts[0] if len(parts)==3 else variation
                histogram=hist.Hist.new.Reg(25,50,550,name="observable").Weight()
                view=histogram.view(flow=True)
                view.value[:]=payload["sumw"]
                view.variance[:]=payload["sumw2"]
                root[f"{process}/{label}/reco/{region}"]=histogram
    return {"worker_summary_sha256":digest(summary),"fit_histogram_sha256":digest(output)}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--summary",type=Path,required=True)
    p.add_argument("--mode",choices=("fresh","persistent"),default="persistent")
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--inventory",type=Path)
    args=p.parse_args()
    print(json.dumps(export(args.summary,args.mode,args.output,args.inventory)))


if __name__=="__main__":
    main()
