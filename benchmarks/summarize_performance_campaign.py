#!/usr/bin/env python3
"""Export compact per-trial and per-slot records from a performance campaign."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re


def worker_metrics(data):
    fields = ("counts", "bookkeeping", "event_loops", "reconstruction_fills", "initialization_s", "booking_s",
              "setup_s", "execute_s", "run_s", "materialization_s", "wall_s", "aggregate_cpu_s",
              "histogram_actions", "defined_columns_on_analysis_node", "native_histogram_booking",
              "sampled_tree_peak_rss_mib", "sampled_max_processes", "root_io", "metrics",
              "host_cpu_observation", "monitor_cpu_s", "peak_rss_mib",
              "voluntary_context_switches", "involuntary_context_switches")
    return {key: data[key] for key in fields if key in data}


def utilization(workers, elapsed, allocated):
    events = []
    for worker in workers:
        for row in worker["attempts"]:
            for cpu in worker["cpus"]:
                events.extend(((row["start_s"], cpu, 1), (row["end_s"], cpu, -1)))
    active = Counter()
    before = 0.
    used = 0.
    weighted_peak = 0
    for instant, cpu, delta in sorted(events):
        used += (instant - before) * len(active)
        active[cpu] += delta
        if not active[cpu]:
            del active[cpu]
        before = instant
        weighted_peak = max(weighted_peak, sum(active.values()))
    capacity = elapsed * allocated
    return {"allocated_logical_cpu_seconds": capacity, "logical_cpu_seconds_with_assigned_worker": used,
            "logical_cpu_seconds_without_assigned_worker": capacity - used,
            "tail_after_last_worker_s": elapsed - before, "maximum_assigned_thread_slots": weighted_peak,
            "first_worker_launch_s": events and min(row[0] for row in events) or None,
            "accepted_worker_cpu_s": sum(row["cpu_s"] for w in workers for row in w["attempts"]
                                         if row["state"]=="accepted" and row["cpu_s"] is not None),
            "failed_worker_cpu_s": sum(row["cpu_s"] for w in workers for row in w["attempts"]
                                       if row["state"]=="failed" and row["cpu_s"] is not None)}


def log_records(lines):
    keep = []
    for line in lines:
        # Retain diagnostic counters, source URLs and handle classes while removing scratch prefixes.
        line = re.sub(r"/home/[^/ ]+/RDFAnalyzerCore/[^\s]+", "<checkout path>", line)
        line = re.sub(r"(dns:cern\.ch:)[^ ,\]]+\.cern\.ch(?=:\d+)", r"\1<storage-host>", line)
        keep.append(line)
    return keep


def aggregate_sampled_rss(workers):
    events = []
    for index, worker in enumerate(workers):
        if worker.get("failed") or len(worker["attempts"]) != 1:
            return None
        path = worker["data"].get("resource_sample_log")
        if not path or not Path(path).is_file():
            return None
        attempt = worker["attempts"][0]
        for row in Path(path).read_text().splitlines():
            sample = json.loads(row)
            events.append((attempt["start_s"] + sample["elapsed_s"], index, sample["tree_rss_mib"]))
        events.append((attempt["end_s"], index, 0.))
    resident = {}
    peak = 0.
    for _, index, rss in sorted(events):
        resident[index] = rss
        peak = max(peak, sum(resident.values()))
    return peak


def compact(path):
    source = json.loads((path / "report.json").read_text())
    output = {key: val for key, val in source.items() if key != "trials"}
    output["timing_boundary"] = "launch through merge and bin, count and weight checks"
    output["trials"] = []
    planned_files = {f["id"] for row in source["samples"] for f in row["source_files"]}
    for t in source["trials"]:
        original = json.loads((path / t["worker_report"]).read_text())
        workers = []
        for w in original["workers"]:
            compact_worker = {key: w[key] for key in ("key","slot","cpus","attempts")}
            compact_worker["file_ranges"] = [[f["id"],f["first_entry"],f["stop_entry"]] for f in w["files"]]
            compact_worker["failed"] = w.get("failed",False)
            if not compact_worker["failed"]:
                compact_worker["metrics"] = worker_metrics(w["data"])
                if w["cache"]:
                    compact_worker["io_diagnostics"] = log_records(w["cache"])
            workers.append(compact_worker)
        accepted_files = [source_id for w in workers if not w["failed"] for source_id,_,_ in w["file_ranges"]]
        if (set(accepted_files) == planned_files and len(accepted_files) == len(planned_files)) != t["complete"]:
            raise ValueError("recorded file receipt differs from campaign status")
        memory = [w["metrics"]["sampled_tree_peak_rss_mib"] for w in workers if not w["failed"]]
        accounting = utilization(workers,t["elapsed_s"],len(t["cpus"]))
        raw = {k:v for k,v in t.items() if k != "worker_report"}
        if memory:
            raw["largest_sampled_single_worker_rss_mib"] = max(memory)
        total_rss=aggregate_sampled_rss(original["workers"])
        if total_rss is not None:
            raw["sampled_concurrent_worker_tree_rss_mib"]=total_rss
        raw["utilization"] = accounting
        raw["workers"] = workers
        accounting["events_per_actual_cpu_second_including_failures"] = (
            source["entries"]/(accounting["accepted_worker_cpu_s"]+accounting["failed_worker_cpu_s"])
            if raw["complete"] else None)
        output["trials"].append(raw)
    return output


def draw(campaign, output):
    import matplotlib.pyplot as plt
    labels = ("core-integrated", "bare-integrated", "core-reco", "bare-reco")
    trials = [next(row for row in campaign["trials"] if row["recipe"]["name"]==name) for name in labels]
    figure, axes = plt.subplots(4,1,figsize=(9,7),sharex=True,layout="constrained")
    colors = {key:plt.colormaps["tab10"](i) for i,key in enumerate(sorted({w["key"] for row in trials for w in row["workers"]}))}
    for label, axis, trial in zip(labels,axes,trials,strict=True):
        for worker in trial["workers"]:
            for attempt in worker["attempts"]:
                axis.barh(worker["slot"],attempt["end_s"]-attempt["start_s"],left=attempt["start_s"],
                          height=.72,color=colors[worker["key"]],hatch="//" if attempt["state"]=="failed" else "")
        axis.axvline(trial["elapsed_s"],color="black",linewidth=1.2)
        axis.set_title(label.replace("-"," ").replace("bare","direct RDF").replace("core","Core"),loc="left")
        axis.set_yticks((0,3,7),labels=("1","4","8"))
        axis.set_ylabel("Slot")
        axis.grid(axis="x",alpha=.24)
    axes[-1].set_xlabel("Seconds from trial start")
    figure.savefig(output,dpi=145)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--timeline",type=Path)
    args=parser.parse_args()
    report=compact(args.run)
    with args.output.open("x") as stream:
        json.dump(report,stream,indent=2,allow_nan=False)
        stream.write("\n")
    if args.timeline:
        draw(report,args.timeline)


if __name__=="__main__":
    main()
