#!/usr/bin/env python3
"""Check published source ranges and physics and summarize end-to-end resource use."""
import argparse
import json
from pathlib import Path

from validate_published_histograms import compare, json_histograms, root_histograms


def read(path):
    return json.loads(path.read_text())


def resources(path):
    lines = dict(line.strip().rsplit(": ",1) for line in path.read_text().splitlines() if ": " in line)
    hms = lines["Elapsed (wall clock) time (h:mm:ss or m:ss)"].split(":")
    wall = sum(float(value)*60**index for index,value in enumerate(reversed(hms)))
    user = float(lines["User time (seconds)"])
    system = float(lines["System time (seconds)"])
    return {"elapsed_s":wall,"user_cpu_s":user,"system_cpu_s":system,"actual_cpu_s":user+system,
            "gnu_time_maximum_rss_mib":float(lines["Maximum resident set size (kbytes)"])/1024}


def load(directory):
    receipts = read(directory/"receipt.json")
    if not receipts["complete"]:
        raise ValueError(f"published campaign has incomplete source ranges: {directory.name}")
    config = read(directory/"config.json")
    mode = config.get("mode","root")
    shards = receipts["shards"]
    source_rows = [r for shard in (shards.values() if isinstance(shards,dict) else shards)
                   for r in (shard["sample"]["ranges"] if mode == "root" else shard["ranges"])]
    ranges = sorted((r["url"],r["first_entry"],r["stop_entry"]) for r in source_rows)
    if len(ranges)!=receipts["completed_files"] or len(set(ranges))!=len(ranges):
        raise ValueError(f"missing or repeated source range: {directory.name}")
    counts=receipts["completed_entries"]
    if counts!=sum(hi-lo for _,lo,hi in ranges):
        raise ValueError(f"source entries differ from receipt: {directory.name}")
    usage=resources(Path(str(directory)+".time"))
    timings=usage | {"events_per_s":counts/usage["elapsed_s"],
                     "events_per_allocated_cpu_s":counts/(usage["elapsed_s"]*len(config["cpus"])),
                     "events_per_actual_cpu_s":counts/usage["actual_cpu_s"]}
    phases = []
    if mode == "root":
        histograms = root_histograms(directory/"histograms.root")
    else:
        histograms = json_histograms(directory/"templates",True)
        for worker in directory.glob("*/attempt-*/results.json"):
            row = read(worker)
            phases.append({"shard":worker.parent.parent.name,"phase_metrics":row["phases"],
                           "receipt_transport":row["receipts"],"versions":row["versions"]})
    return {"name":directory.name,"mode":mode,"settings":config,"files":len(ranges),"ranges":ranges,
            "entries":counts,"timing":timings,"per_worker_phases":phases}, histograms


def deterministic(histograms):
    return {key:value for key,value in histograms.items() if "pt_res_up" not in key}


def controlled(path):
    d = read(path)
    bank={}
    for group, sample in d["merged"].items():
        process,variation = group.split("__",1)
        for name,hist in sample["histograms"].items():
            key = name.split("/")
            if len(key) not in (2,3) or key[-2]!="reco":
                continue
            label=key[0] if len(key)==3 else variation
            output=f"{key[-1]}_{process}"+("" if label=="nominal" else f"_{label}")
            bank[output]=hist
    ranges=sorted((f["url"],f["first_entry"],f["stop_entry"]) for row in d["workers"] for f in row["files"])
    return ranges,bank


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--controlled",type=Path)
    p.add_argument("campaign",type=Path,nargs="+")
    args=p.parse_args()
    runs = {}
    publications = {}
    for path in args.campaign:
        record,histograms=load(path)
        runs[path.name]=record
        publications[path.name]=histograms
    comparisons={}
    if args.controlled:
        ranges,expected = controlled(args.controlled)
        for name, record in runs.items():
            if list(record["ranges"])!=ranges:
                raise ValueError("controlled input ranges differ")
            comparisons[name+"_versus_common_arithmetic"]=compare(deterministic(expected),
                                                                    deterministic(publications[name]))
    virtual=next((name for name,r in runs.items() if r["mode"]=="virtual"),None)
    if virtual:
        for name,record in runs.items():
            if record["mode"]!="dask":
                continue
            if record["ranges"]!=runs[virtual]["ranges"]:
                raise ValueError("virtual and Dask source ranges differ")
            comparisons[name+"_versus_"+virtual]=compare(deterministic(publications[virtual]),
                                                          deterministic(publications[name]))
    report={"scope":"Authentic upstream reconstruction graphs. Cross-route physics checks exclude different resolution draws.",
            "runs":runs,"deterministic_comparisons":comparisons}
    with args.output.open("x") as stream:
        json.dump(report,stream,indent=2,allow_nan=False)
        stream.write("\n")


if __name__=="__main__":
    main()
