#!/usr/bin/env python3
"""Validate and count complete Python source jobs in accepted and active session batches."""
import argparse
import json
from pathlib import Path

from performance_campaign import validate
from remote_campaign import write_json


def identity(files):
    return tuple(sorted((f["id"],f["first_entry"],f["stop_entry"],f["uuid"]) for f in files))


def rollup(lane, native):
    oracle = {}
    for file in native.glob("*/committed.json"):
        shard = json.loads(file.read_text())
        oracle[identity(shard["ranges"])] = native/shard["result"]
    committed = {}
    active = {}
    failures = []
    for batch in sorted(lane.glob("persistent/slot-*-batch-*")):
        accepted_file = batch/"receipt.json"
        if accepted_file.is_file():
            record = json.loads(accepted_file.read_text())
            for row in record["jobs"]:
                key = identity(row["files"])
                if key in committed:
                    raise ValueError(f"repeated accepted source range in {batch.name}")
                committed[key] = row
        else:
            for output in sorted(batch.glob("attempt-*/result.json")):
                progress = json.loads(output.read_text())
                for row in progress["jobs"]:
                    active[identity(row["files"])] = row
        error = batch/"attempts.json"
        if error.is_file():
            failures += [{"batch":batch.name, **row} for row in json.loads(error.read_text()) if not row["accepted"]]
    summaries = {}
    for name, rows in (("committed",committed),("observed_uncommitted",{k:v for k,v in active.items() if k not in committed})):
        records = []
        for key, payload in sorted(rows.items()):
            actual = payload["result"]
            record={"sample":payload["key"],"input":actual["counts"]["input"],
                    "selected":actual["counts"]["selected"],"file_ranges":key}
            if key in oracle:
                expected = json.loads(oracle[key].read_text())["runs"][0]
                record["validation"] = validate({payload["key"]:expected},{payload["key"]:actual})
            records.append(record)
        summaries[name]={"jobs":len(rows),"files":sum(len(x) for x in rows),
                         "entries":sum(x["input"] for x in records),
                         "matching_native_jobs":sum(x.get("validation",{}).get("equal",False) for x in records),
                         "records":records}
    summaries["failed_attempts"] = failures
    aggregate = lane/"summary.json"
    if aggregate.is_file():
        known = json.loads(aggregate.read_text())
        run = known["results"]["persistent"]
        if run["entries"] != summaries["committed"]["entries"] or len(known["input_files"]) != summaries["committed"]["files"]:
            raise ValueError("merged Python result differs from the committed source coverage")
        record = {k:v for k,v in run.items() if k not in ("merged","jobs")}
        elapsed=run.get("full_elapsed_s",run["wall_s"])
        recovered=run.get("interrupted_jobs_process_cpu_s",0.)
        cpu = run["observed_child_cpu_s"] + run.get("failed_attempt_cpu_s",0.) + recovered
        event_rate=run["entries"]/cpu
        record.update({"threads_per_process":1,"cpus":known["cpus"],"events_per_s":run["entries"]/elapsed,
                       "events_per_allocated_cpu_s":run["entries"]/(elapsed*len(known["cpus"])),
                       "accounted_cpu_s":cpu,"cpu_accounting_complete":not recovered,
                       "events_per_actual_cpu_s":event_rate if not recovered else None,
                       "events_per_actual_cpu_s_upper_bound":event_rate if recovered else None,"histogram_slices":sum(
                       len(x["histograms"]) for x in run["merged"].values()),
                       "compiled_signatures":sum(job["compilation"]["numba_kernels_compiled"] for job in run["jobs"]),
                       "signature_cache_hits":sum(job["compilation"]["numba_cache_hits"] for job in run["jobs"]),
                       "summed_compilation_seconds":sum(job["compilation"]["numba_compile_s"] for job in run["jobs"]),
                       "root_bytes_read":sum(job["root_io"]["bytes_read"] for job in run["jobs"]),
                       "root_read_calls":sum(job["root_io"]["read_calls"] for job in run["jobs"]),
                       "job_metrics":run["jobs"]})
        summaries["run"]=record
        if (lane/"run-config.json").is_file():
            summaries["configuration"]=json.loads((lane/"run-config.json").read_text())
    return summaries


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("lane",type=Path)
    p.add_argument("native",type=Path)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    write_json(args.output,rollup(args.lane,args.native))


if __name__=="__main__":
    main()
