#!/usr/bin/env python3
"""Run equal-work native AGC experiments with timed slots and range receipts."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import itertools
import json
import math
import os
from pathlib import Path
from queue import SimpleQueue
import re
import statistics
import subprocess
import sys
import time

from agc_compare import compare, digest
from merge_remote_campaign import accumulate
from process_metrics import run_monitored
from remote_campaign import metadata_records, write_json
from replay_inputs import replay_coverage
from worker_config import bare_integrated_command, integrated_inputs, write_config, write_models

HERE = Path(__file__).resolve().parents[1]
from sys import path
path.insert(0, str(HERE / "integrated"))
from sample_contract import CROSS_SECTIONS_PB, LUMINOSITY_INVERSE_PB


def select(inventory, metadata, per_group, groups):
    samples = {(row["process"], row["variation"]): row for row in inventory["samples"]}
    files = defaultdict(list)
    for source in inventory["files"]:
        key = source["process"], source["variation"]
        if (groups and "/".join(key) not in groups) or len(files[key]) == per_group:
            continue
        identity = metadata[source["id"]]
        if identity["entries"] != source["expected_entries"] or identity["url"] not in (source["url"], source["alternate_url"]):
            raise ValueError(f"unverified input {source['id']}")
        files[key].append(source | {field: identity[field] for field in ("uuid", "url", "bytes")} |
                          {"first_entry": 0, "stop_entry": identity["entries"]})
    if groups and len(files) != len(groups):
        raise ValueError("some requested sample groups were not found")
    return [samples[key] | {"source_files": records} for key, records in files.items()]


def jobs(samples, shard_size, balance):
    result = []
    for sample in samples:
        files = sample["source_files"]
        if balance == "entries":
            buckets = [[] for _ in range(math.ceil(len(files) / shard_size))]
            for item in sorted(files, key=lambda row: -row["expected_entries"]):
                bucket = min((b for b in buckets if len(b) < shard_size),
                             key=lambda b: sum(f["expected_entries"] for f in b))
                bucket.append(item)
        else:
            buckets = [files[i:i + shard_size] for i in range(0, len(files), shard_size)]
        for index, rows in enumerate(buckets):
            result.append((sample, index, rows))
    return result


def capture_cache(directory):
    lines = (directory / "stdout.log").read_text().splitlines() + (directory / "stderr.log").read_text().splitlines()
    output = []
    markers = ("reading statistics", "file_bytes_read=", "file bytes read=", "file-transition", "cache-lifetime snapshot", "next-file ",
               "warmup", "open-ahead", "xrd input", "XrdSourceManager", "XrdAdaptor", "prefetch cache",
               "xrd_read_summary", "rdf-xrd", "InputCache] fallback")
    for line in lines:
        if any(marker.lower() in line.lower() for marker in markers):
            output.append(line)
    return output


def config_worker(args, recipe, sample, files, directory, cores, models):
    process, variation = sample["process"], sample["variation"]
    mode = recipe["systematics"] if variation == "nominal" else "nominal"
    norm = CROSS_SECTIONS_PB[process] * LUMINOSITY_INVERSE_PB / sample["normalization_entries"]
    urls = [str(args.local / Path(f["url"]).name) if args.local else f["url"] for f in files]
    if args.local:
        for src, file in zip(files, urls, strict=True):
            if Path(file).stat().st_size != src["bytes"]:
                raise ValueError(f"local file size differs: {src['id']}")
    stage, backend = recipe["stage"], recipe["backend"]
    opts = integrated_inputs(HERE / "integrated/config") | {
        "fileList": ",".join(urls), "treeList": "Events", "saveTree": "Events",
        "saveFile": str(directory / "unused.root"), "metaFile": str(directory / "metadata.root"),
        "enableSkim": "false", "enableCounters": "true", "batch": "true",
        "metadataAnalysisGitHash": args.core_revision, "metadataAnalysisGitDirty": "false",
        "threads": str(len(cores)), "enableSystematics": "true", "strictSystematics": "true",
        "agcReconstruction": "true", "agcNativeHistogramHelper": "true", "agcStage": stage,
        "agcMlSystematics": "true", "agcMlSystematicMode": mode, "agcProcess": process, "agcNormalization": repr(norm),
        "agcCorrections": str(args.reference / "analyses/cms-open-data-ttbar/corrections.json"),
        "correctionScalarOutputType": "double", "agcBookGenWeights": "true",
    }
    if stage in ("score", "integrated"):
        opts.update(bdtConfig=str(models), bdtInputLayout="flatRows", bdtFlatRowsInputColumn="agc_features")
    opts.update({str(k):str(v) for k,v in recipe.get("settings", {}).items()})
    env = dict(os.environ, OMP_NUM_THREADS="1", OMP_THREAD_LIMIT="1", MKL_NUM_THREADS="1",
               OPENBLAS_NUM_THREADS="1", NUMEXPR_NUM_THREADS="1", BLIS_NUM_THREADS="1",
               AGC_STAGE=stage, AGC_RDF_THREADS=str(len(cores)))
    if backend == "coffea":
        manifest=directory/"coffea-inputs.json"
        write_json(manifest, [{"url":url,"entries":f["expected_entries"],"expected_entries":f["expected_entries"]} for url,f in zip(urls,files,strict=True)])
        cmd=[sys.executable,str(HERE/"integrated/coffea_analysis.py"),"--input-list",str(manifest),
             "--reference",str(args.reference),"--models",str(args.model_dir),"--output",str(directory/"result.json"),
             "--systematics","--systematic-mode",mode,"--process",process,"--normalization",repr(norm),
             "--corrections",opts["agcCorrections"],"--book-genweights","--prune-records","--reconstruction",
             "--stage",stage,"--profile-stages","--chunksize",str(recipe.get("chunksize",500_000))]
    elif backend == "bare":
        # Use the existing command formatter with the original selection table and model directory.
        cmd = bare_integrated_command(args.bare, args.runtime, opts, urls, directory)
    else:
        write_config(opts, directory / "analysis.yaml")
        exe = args.core_xrd if backend == "core-xrd" else args.core
        cmd = [str(exe), str(directory / "analysis.yaml"), str(directory / "result.json")]
    return ["taskset", "-c", ",".join(map(str,cores)), *cmd], env


def trial(args, recipe, samples, directory, models):
    cpus = args.cpus[:recipe.get("cpus",len(args.cpus))]
    threads = recipe["threads"]
    if len(cpus) % threads:
        raise ValueError("CPU allocation must be divisible by ROOT threads")
    slots = [cpus[i:i+threads] for i in range(0,len(cpus),threads)]
    stream_count = recipe.get("jobs",len(slots))
    all_jobs = jobs(samples, recipe["shard"], recipe.get("balance","files"))
    queue = SimpleQueue()
    for slot in range(stream_count):
        queue.put((slot,slots[slot % len(slots)]))
    start = time.monotonic()
    def work(job):
        sample, index, files = job
        key = sample["process"] + "__" + sample["variation"]
        slot, cores = queue.get()
        directory_job = directory / f"{key}-{index:03}"
        directory_job.mkdir(parents=True)
        timeline = []
        try:
            cmd, env = config_worker(args,recipe,sample,files,directory_job,cores,models)
            cpu_list = ",".join(map(str,cores))
            for number in range(recipe.get("attempts",1)):
                attempt=directory_job / f"attempt-{number}"
                attempt.mkdir()
                launched=time.monotonic()-start
                try:
                    measured=run_monitored(cmd,attempt,env,recipe.get("timeout",1200),cpu_list=cpu_list,
                                          sample_interval_s=recipe.get("memory_interval_s", .25),
                                          sample_log=recipe.get("trace_memory", False))
                except (subprocess.SubprocessError, RuntimeError) as error:
                    timeline.append({"state":"failed","start_s":launched,"end_s":time.monotonic()-start,
                                     "returncode":getattr(error,"returncode",None),
                                     "cpu_s":getattr(error,"aggregate_cpu_s",None)})
                    write_json(directory_job/"attempts.json",timeline)
                    continue
                timeline.append({"state":"accepted","start_s":launched,"end_s":time.monotonic()-start,
                                 "cpu_s":measured["aggregate_cpu_s"]})
                observed=json.loads((directory_job/"result.json").read_text())
                observed["backend"]=recipe["backend"]
                expected=sum(f["expected_entries"] for f in files)
                if observed["counts"]["input"]!=expected:
                    raise ValueError("executed input range differs")
                if recipe["backend"]=="coffea":
                    items=json.loads((directory_job/"coffea-inputs.json").read_text())
                    observed["coverage"]=replay_coverage(items,observed["chunks"])
                elif observed["event_loops"]!=1:
                    raise ValueError("expected one ROOT event loop")
                result={"key":key,"files":files,"slot":slot,"cpus":cores,"attempts":timeline,
                        "data":observed|measured,"cache":capture_cache(attempt)}
                write_json(directory_job/"worker.json",result)
                return result
            return {"key":key,"files":files,"slot":slot,"cpus":cores,"attempts":timeline,"failed":True}
        finally:
            queue.put((slot,cores))
    with ThreadPoolExecutor(max_workers=stream_count) as pool:
        rows=list(pool.map(work,all_jobs))
    covered=[f["id"] for row in rows if not row.get("failed") for f in row["files"]]
    expected=[f["id"] for sample in samples for f in sample["source_files"]]
    complete=sorted(covered)==sorted(expected) and len(covered)==len(set(covered))
    loop_end=time.monotonic()
    merged={}
    for key, group in itertools.groupby(sorted((x for x in rows if not x.get("failed")),key=lambda x:x["key"]),key=lambda x:x["key"]):
        group=list(group)
        merged[key]=accumulate([x["data"] for x in group])
        merged[key]["reconstruction_fills"]={
            k:sum(row["data"]["reconstruction_fills"][k] for row in group)
            for k in group[0]["data"]["reconstruction_fills"]}
    merged_at=time.monotonic()
    return {"recipe":recipe,"cpus":cpus,"input_s":loop_end-start,"merge_s":merged_at-loop_end,
            "complete":complete,"workers":rows,"merged":merged}


def validate(reference, result):
    if set(reference)!=set(result):
        return {"equal":False,"sample_keys":sorted(result)}
    checks={}
    for name in reference:
        a,b=reference[name],result[name]
        check=compare(a,b)
        fill_counts_available = "reconstruction_fills" in a and "reconstruction_fills" in b
        check["reconstruction_fill_counts_checked"] = fill_counts_available
        fills_equal = not fill_counts_available or a["reconstruction_fills"] == b["reconstruction_fills"]
        if not fills_equal:
            check["differences"].append("reconstruction fill counts differ")
        if not all(math.isclose(a["bookkeeping"][k],b["bookkeeping"][k],rel_tol=1e-10,abs_tol=1e-6)
                   for k in a["bookkeeping"]):
            check["differences"].append("generator weights differ")
        check["equal"]=not check["differences"]
        reco=lambda row: {k:v for k,v in row["histograms"].items() if "reco/" in k}
        check["reconstruction_and_counts_equal"] = (
            compare(a|{"histograms":reco(a)},b|{"histograms":reco(b)})["equal"]
            and fills_equal
            and "generator weights differ" not in check["differences"])
        checks[name]=check
    return {"equal":all(c["equal"] for c in checks.values()),
            "reconstruction_and_counts_equal":all(c["reconstruction_and_counts_equal"] for c in checks.values()),
            "per_sample":checks}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("plan","inventory","metadata","reference","runtime","model-dir","core","bare","output"):
        parser.add_argument("--"+name,type=lambda p:Path(p).resolve(),required=True)
    for name in ("core-xrd","local"):
        parser.add_argument("--"+name,type=lambda p:Path(p).resolve())
    parser.add_argument("--cpus",type=int,nargs="+",required=True)
    parser.add_argument("--core-revision",default="423daba36b6ac02c39800c140e787e36ffc2845a")
    parser.add_argument("--repeats",type=int,default=2)
    parser.add_argument("--oracle",type=Path,nargs="+",default=[])
    args=parser.parse_args()
    if args.repeats<1 or len(set(args.cpus))!=len(args.cpus) or not set(args.cpus)<=os.sched_getaffinity(0):
        parser.error("positive repetitions and distinct available CPUs required")
    configuration=json.loads(args.plan.read_text())
    samples=select(json.loads(args.inventory.read_text()),metadata_records(args.metadata),
                   configuration["files_per_sample"],set(configuration.get("groups",[])))
    entries=sum(f["expected_entries"] for sample in samples for f in sample["source_files"])
    args.output.mkdir(parents=True)
    models=args.output/"models.yaml"
    write_models(models,args.model_dir)
    report={"samples":samples,"entries":entries,"input":"local" if args.local else "remote",
            "core_revision":args.core_revision,"artifact_sha256":{
                name:digest(p) for name,p in (("core",args.core),("core-xrd",args.core_xrd),("bare",args.bare),
                ("reference_corrections",args.reference/"analyses/cms-open-data-ttbar/corrections.json")) if p},
            "topology":subprocess.check_output(["lscpu","-p=CPU,CORE,SOCKET,NODE"],text=True),
            "kernel":os.uname().release,"cpu_governor":{cpu:Path(
                f"/sys/devices/system/cpu/cpu{cpu}/cpufreq/scaling_governor").read_text().strip()
                for cpu in args.cpus if Path(f"/sys/devices/system/cpu/cpu{cpu}/cpufreq/scaling_governor").exists()},
            "environment":{k:os.environ.get(k) for k in ("LD_PRELOAD","GLIBC_TUNABLES","MALLOC_CONF","XRD_CONNECTIONWINDOW",
                           "XRD_CONNECTIONRETRY","XRD_REQUESTTIMEOUT")},"trials":[]}
    recipes=configuration["recipes"]
    references={}
    expected_ids=sorted(f["id"] for sample in samples for f in sample["source_files"])
    for path in args.oracle:
        oracle=json.loads(path.read_text())
        oracle_ids=sorted(f["id"] for worker in oracle["workers"] for f in worker["files"])
        if not oracle["complete"] or oracle_ids!=expected_ids:
            raise ValueError("the oracle's input inventory differs")
        references[oracle["recipe"]["stage"],oracle["recipe"]["systematics"]]=oracle["merged"]
    for index in range(args.repeats):
        for recipe in recipes if index%2==0 else reversed(recipes):
            directory=args.output/f"r{index}-{recipe['name']}"
            result=trial(args,recipe,samples,directory,models)
            validation_start=time.monotonic()
            signature=recipe["stage"],recipe["systematics"]
            if result["complete"]:
                baseline=references.setdefault(signature,result["merged"])
                result["comparison"]=validate(baseline,result["merged"])
            result["validation_s"]=time.monotonic()-validation_start
            result["elapsed_s"]=result["input_s"]+result["merge_s"]+result["validation_s"]
            accepted=[row for worker in result["workers"] for row in worker["attempts"] if row["state"]=="accepted"]
            failed=[row for worker in result["workers"] for row in worker["attempts"] if row["state"]=="failed"]
            result["accepted_worker_wall_s"]=sum(x["end_s"]-x["start_s"] for x in accepted)
            result["failed_worker_wall_s"]=sum(x["end_s"]-x["start_s"] for x in failed)
            result["worker_cpu_s"]=sum(x["cpu_s"] for x in accepted)
            result["events_per_s"]=entries/result["elapsed_s"] if result["complete"] else None
            result["events_per_allocated_cpu_s"]=result["events_per_s"]/len(result["cpus"]) if result["complete"] else None
            result["events_per_actual_cpu_s"]=entries/result["worker_cpu_s"] if result["complete"] else None
            write_json(directory/"result.json",result)
            report["trials"].append({k:v for k,v in result.items() if k not in ("workers","merged")} | {"worker_report":str(directory.relative_to(args.output)/"result.json")})
            write_json(args.output/"report.json",report)
            print(recipe["name"],index,result["elapsed_s"],result["complete"],result.get("comparison",{}).get("equal"),flush=True)
    report["medians"]={recipe["name"]:{field:statistics.median(t[field] for t in report["trials"]
        if t["recipe"]["name"]==recipe["name"] and t["complete"])
        for field in ("elapsed_s","worker_cpu_s","events_per_s","events_per_actual_cpu_s","events_per_allocated_cpu_s")}
        for recipe in recipes if any(t["recipe"]["name"]==recipe["name"] and t["complete"] for t in report["trials"])}
    write_json(args.output/"report.json",report)
    return 0 if all(t["complete"] and t["comparison"]["equal"] for t in report["trials"]) else 1


if __name__=="__main__":
    raise SystemExit(main())
