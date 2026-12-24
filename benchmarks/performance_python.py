#!/usr/bin/env python3
"""Benchmark fresh and sustained strict Numba workers on the same source jobs."""
import argparse
import importlib.util
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import time

from agc_compare import digest
from merge_remote_campaign import accumulate
from performance_campaign import HERE, jobs, select, validate
from process_metrics import run_monitored
from remote_campaign import metadata_records, write_json
from worker_config import integrated_inputs, write_models
from sample_contract import CROSS_SECTIONS_PB, LUMINOSITY_INVERSE_PB


def live_worker_outputs(directory):
    for process in Path("/proc").iterdir():
        if not process.name.isdigit():
            continue
        try:
            args = (process/"cmdline").read_bytes().decode().split("\0")
        except (OSError,UnicodeDecodeError):
            continue
        if "--worker-output" not in args:
            continue
        output = Path(args[args.index("--worker-output")+1])
        if output.is_relative_to(directory):
            yield output


def core_binding():
    prefix=Path(os.environ["RDF_AGC_CORE_PYTHON_DIR"]).resolve()
    module=importlib.util.find_spec("rdfanalyzer")
    if not module or not module.origin:
        raise RuntimeError("cannot locate the RDFAnalyzerCore SDK binding")
    path=Path(module.origin).resolve()
    if not path.is_relative_to(prefix):
        raise RuntimeError("the loaded RDFAnalyzerCore binding is outside the nominated SDK")
    return path


def verify_configuration(args):
    checkout=Path(os.environ["RDF_AGC_REPO_ROOT"])
    revision=subprocess.check_output(["git","-C",str(checkout),"rev-parse","HEAD"],text=True).strip()
    if revision!=args.core_revision:
        raise ValueError("the live Core checkout differs from the release pin")
    component=core_binding()
    signature={"core_revision":revision,"binding":component.name,"binding_sha256":digest(component),
               "deterministic_inputs_sha256":digest(args.inventory),
               "source_metadata_sha256":digest(args.metadata),
               "analysis_sha256":digest(HERE/"integrated/analysis.py"),
               "analysis_configs":{p.name:digest(p) for p in sorted((HERE/"integrated/config").glob("*.yaml"))},
               "models":{p.name:digest(p) for p in sorted(args.model_dir.glob("model_*"))},
               "corrections_sha256":digest(args.reference/"analyses/cms-open-data-ttbar/corrections.json"),
               "cpus":args.cpus,"mode":args.mode,"files_per_sample":args.files_per_sample,
               "files_per_job":args.files_per_job,"max_jobs":args.max_jobs,"cache":args.cache,"prefetch":args.prefetch}
    config=args.output/"run-config.json"
    if config.is_file() and json.loads(config.read_text())!=signature:
        raise ValueError("the requested Python benchmark differs from the previously recorded configuration")
    if not config.exists():
        write_json(config,signature)
    return signature


def execute_session(manifest, output):
    sys.path[:0] = [str(HERE / "integrated"), str(Path(os.environ["RDF_AGC_REPO_ROOT"]) / "core/python")]
    imports_started = time.perf_counter()
    binding = core_binding()
    import ROOT
    from analysis import build
    from rdfanalysis import AnalysisConfig, AnalysisSession

    imports_s = time.perf_counter() - imports_started
    workloads = json.loads(manifest.read_text())
    records = []
    first_feature = json.loads((HERE / "integrated/config/contract.json").read_text())["feature_names"][0]
    with AnalysisSession(max_jobs=len(workloads), max_numba_signatures=64) as session:
        for workload in workloads:
            cfg = AnalysisConfig(**workload["config"])
            start = time.perf_counter()
            cpu = time.process_time()
            bytes_before, calls_before = ROOT.TFile.GetFileBytesRead(), ROOT.TFile.GetFileReadCalls()
            value = session.run(cfg, build).as_dict()
            counters = value["counts"]
            selected = counters[first_feature]
            labels = workload["labels"]
            counts = {"input": counters["input"], "selected": selected,
                      "permutation_rows": int(value["sums"]["permutation_rows"])}
            counts.update({"selected/"+label:counters[first_feature if label=="Nominal" else label+"/"+first_feature]
                           for label in labels})
            if counts["input"] != sum(row["expected_entries"] for row in workload["files"]) or value["event_loops"] != 1:
                raise RuntimeError("persistent worker source coverage or event-loop count differs")
            with Path("/proc/self/statm").open() as f:
                rss = int(f.read().split()[1])*os.sysconf("SC_PAGE_SIZE")/2**20
            result = {"backend":"python","counts":counts,"histograms":value["histograms"],
                      "bookkeeping":{key:value["sums"][key] for key in ("genweight_sum","genweight_sign_sum")},
                      "reconstruction_fills":{key:counters[key] for key in value["histograms"] if "reco/" in key},
                      "wall_s":time.perf_counter()-start,"execute_s":time.perf_counter()-start,
                      "setup_s":0.0,"aggregate_cpu_s":time.process_time()-cpu,"rss_after_job_mib":rss,
                      "peak_rss_mib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
                      "compilation":value["compilation"],"event_loops":value["event_loops"],
                      "root_io":{"bytes_read":ROOT.TFile.GetFileBytesRead()-bytes_before,
                                 "read_calls":ROOT.TFile.GetFileReadCalls()-calls_before}}
            records.append({"key":workload["key"],"files":workload["files"],"result":result})
            write_json(output,{"jobs":records,"cache":session.cache_info,"imports_s":imports_s,
                               "binding":binding.name,"complete":len(records)==len(workloads)})
            print(workload["key"],counts["input"],value["compilation"]["numba_kernels_compiled"],flush=True)


def prepare(args, models, chosen):
    config = integrated_inputs(HERE/"integrated/config")
    result=[]
    for sample,index,files in chosen:
        process,variation=sample["process"],sample["variation"]
        mode="all" if variation=="nominal" else "nominal"
        labels=["Nominal"]
        if mode=="all":
            labels += ["pt_scale_up","pt_res_up"]
            labels += [f"btag_var_{i}_{s}" for i in range(4) for s in ("up","down")]
            if process=="wjets":labels+=["scale_var_up","scale_var_down"]
        location=args.output/f"{process}__{variation}-{index:03}"
        data={"files":[f["url"] for f in files],"output":str(location)+".root","threads":1,
              "systematics":True,"skim":False,"strict_systematics":True,
              "options":config|{
                  "bdtConfig":str(models),"bdtInputLayout":"flatRows","bdtFlatRowsInputColumn":"agc_features",
                  "agcMlSystematics":"true","agcMlSystematicMode":mode,"agcProcess":process,"agcReconstruction":"true",
                  "agcNormalization":repr(CROSS_SECTIONS_PB[process]*LUMINOSITY_INVERSE_PB/sample["normalization_entries"]),
                  "agcCorrections":str(args.reference/"analyses/cms-open-data-ttbar/corrections.json"),
                  "agcHistogramBooking":"batch","agcCorrectionBooking":"single","correctionScalarOutputType":"double",
                  "agcBookGenWeights":"true","batch":"true","rootInputBackend":"root","treeCacheEnabled":args.cache,
                  "treeCacheSizeMB":"32","treeCacheAsyncPrefetch":args.prefetch,"treeCacheStats":"0",
              }}
        result.append({"key":f"{process}/{variation}","id":location.name,"files":files,"labels":labels,"config":data})
    return result


def native_oracle(source, receipt):
    payload = json.loads(source.read_text())
    if "cases" not in payload:
        if receipt:
            raise ValueError("pass a merged suite with the native production receipt")
        return payload
    if not receipt:
        raise ValueError("the merged suite needs its native production source receipt")
    ranges = json.loads(receipt.read_text())
    if not (payload["complete"] and ranges["complete"]
            and payload["total_input_events"] == ranges["completed_entries"]):
        raise ValueError("the native production oracle is incomplete or has different coverage")
    merged = {}
    for item in payload["cases"]:
        path = source.parent / Path(item["results"]).name
        sample = item["process"] + "__" + item["variation"]
        if sample in merged:
            raise ValueError("duplicate sample in the native production oracle")
        case = json.loads(path.read_text())
        run = next(row for row in case["runs"] if row["backend"] == "core")
        if not case["complete"] or run["counts"]["input"] != item["events"]:
            raise ValueError(f"incomplete native production sample {sample}")
        merged[sample] = run
    return {"workers":[{"files":row["ranges"]} for row in ranges["shards"].values()],"merged":merged}


def merge_python(records):
    groups={}
    for row in records:
        groups.setdefault(row["key"].replace("/","__"),[]).append(row["result"])
    output={}
    for key, rows in groups.items():
        output[key]=accumulate(rows)
        output[key]["reconstruction_fills"]={name:sum(row["reconstruction_fills"][name] for row in rows)
                                             for name in rows[0]["reconstruction_fills"]}
    return output


def recover_finished_jobs(batch, workloads):
    """Find only finished, once-only work from this batch's atomic job journals."""
    expected = {tuple(f["id"] for f in w["files"]):w for w in workloads}
    recovered = {}
    for path in sorted(batch.glob("attempt-*/result.json")):
        journal = json.loads(path.read_text())
        for job in journal["jobs"]:
            key = tuple(f["id"] for f in job["files"])
            item = expected.get(key)
            if not item or item["key"] != job["key"] or item["files"] != job["files"]:
                raise ValueError(f"interrupted worker output does not match its source plan: {batch.name}")
            result = job["result"]
            if result["event_loops"] != 1 or result["counts"]["input"] != sum(f["expected_entries"] for f in job["files"]):
                raise ValueError(f"incomplete result in interrupted worker output: {batch.name}")
            earlier = recovered.setdefault(key,job)
            if earlier["result"]["counts"] != result["counts"] or earlier["result"]["histograms"] != result["histograms"]:
                raise ValueError(f"repeated completed job output differs: {batch.name}")
    remaining = [row for key,row in expected.items() if key not in recovered]
    return list(recovered.values()),remaining


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker",type=Path)
    parser.add_argument("--worker-output",type=Path)
    for option in ("inventory","metadata","reference","model-dir","output","oracle","native-receipt"):
        parser.add_argument("--"+option,type=lambda p:Path(p).resolve())
    parser.add_argument("--cpus",type=int,nargs="+")
    parser.add_argument("--files-per-sample",type=int,default=3)
    parser.add_argument("--files-per-job",type=int,default=1)
    parser.add_argument("--max-jobs",type=int,default=12)
    parser.add_argument("--core-revision",default="423daba36b6ac02c39800c140e787e36ffc2845a")
    parser.add_argument("--cache",choices=("0","1"),default="0")
    parser.add_argument("--prefetch",choices=("0","1"),default="0")
    parser.add_argument("--attempts",type=int,default=2)
    parser.add_argument("--mode",choices=("fresh","persistent","both"),default="both")
    args=parser.parse_args()
    if args.worker:
        if not args.worker_output:parser.error("--worker-output is required")
        return execute_session(args.worker,args.worker_output)
    if not all((args.inventory,args.metadata,args.reference,args.model_dir,args.output,args.cpus)):
        parser.error("pass the production manifest, reference, model and CPU arguments")
    if args.native_receipt and not args.oracle:
        parser.error("--native-receipt requires --oracle")
    if min(args.files_per_sample,args.files_per_job,args.max_jobs,args.attempts)<1:
        parser.error("positive file and lifetime controls required")
    if len(set(args.cpus))!=len(args.cpus) or not set(args.cpus)<=os.sched_getaffinity(0):
        parser.error("pass distinct available CPUs")
    inventory=json.loads(args.inventory.read_text())
    samples=select(inventory,metadata_records(args.metadata),args.files_per_sample,set())
    args.output.mkdir(parents=True,exist_ok=True)
    controller_lock=(args.output/"controller.lock").open("a")
    try:
        fcntl.flock(controller_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError as error:
        raise RuntimeError("another controller owns this Python campaign") from error
    live=list(live_worker_outputs(args.output))
    if live:
        print(f"Waiting on {len(live)} prior worker processes before recovering their journals.",flush=True)
        deadline=time.monotonic()+6000
        while live and time.monotonic()<deadline:
            time.sleep(2.)
            live=list(live_worker_outputs(args.output))
        if live:
            raise RuntimeError("prior workers remain active; no duplicate replacements were launched")
    configuration=verify_configuration(args)
    models=args.output/"models.yaml"
    write_models(models,args.model_dir)
    # Put more expensive nominal ttbar jobs first, then balance input counts.
    order=sorted(jobs(samples,args.files_per_job,"files"),
                 key=lambda row:-(1.8 if row[0]["process"]=="ttbar" and row[0]["variation"]=="nominal" else 1)
                               *sum(f["expected_entries"] for f in row[2]))
    loads=[0]*len(args.cpus)
    buckets=[[] for cpu in args.cpus]
    for sample,index,files in order:
        slot=min(range(len(loads)),key=loads.__getitem__)
        buckets[slot].append((sample,index,files))
        loads[slot]+=(1.8 if sample["process"]=="ttbar" and sample["variation"]=="nominal" else 1)*sum(f["expected_entries"] for f in files)
    records_by_slot=[prepare(args,models,bucket) for bucket in buckets]
    expected=sorted(f["id"] for record in records_by_slot for job in record for f in job["files"])
    oracle=None
    if args.oracle:
        ref=native_oracle(args.oracle,args.native_receipt)
        if expected!=sorted(f["id"] for work in ref["workers"] for f in work["files"]):
            raise ValueError("oracle coverage does not match")
        oracle=ref["merged"]
        for row in oracle.values():
            row["counts"]={k:v for k,v in row["counts"].items() if not k.startswith("permutation_rows/")}
    reports={}
    for mode in ("fresh","persistent") if args.mode=="both" else (args.mode,):
        start=time.monotonic()
        def run_slot(number):
            output=[]
            size=1 if mode=="fresh" else args.max_jobs
            items=records_by_slot[number]
            for index in range(0,len(items),size):
                directory=args.output/mode/f"slot-{number:02}-batch-{index:04}"
                directory.mkdir(parents=True,exist_ok=True)
                if (directory/"receipt.json").is_file():
                    cached=json.loads((directory/"receipt.json").read_text())
                    if items[index:index+size]!=json.loads((directory/"input.json").read_text()):
                        raise ValueError("resume changes a committed worker job")
                    output.append(cached | {"reused":True})
                    continue
                manifest=directory/"input.json"
                planned=items[index:index+size]
                if manifest.exists() and planned != json.loads(manifest.read_text()):
                    raise ValueError("resume changes an interrupted worker job")
                write_json(manifest,planned)
                recovered,remaining = recover_finished_jobs(directory,planned)
                attempts=[]
                payload={"jobs":[],"cache":{},"imports_s":None}
                observed={"wall_s":0.,"aggregate_cpu_s":0.,"sampled_tree_peak_rss_mib":0.}
                for attempt in range(args.attempts if remaining else 0):
                    attempt_dir=directory/f"attempt-{attempt}-{time.time_ns()}"
                    attempt_dir.mkdir()
                    observed_path=attempt_dir/"result.json"
                    attempt_manifest=attempt_dir/"input.json"
                    write_json(attempt_manifest,remaining)
                    try:
                        observed=run_monitored(["taskset","-c",str(args.cpus[number]),sys.executable,__file__,
                                                "--worker",str(attempt_manifest),"--worker-output",str(observed_path)],attempt_dir,
                                               dict(os.environ,OMP_NUM_THREADS="1",OMP_THREAD_LIMIT="1",
                                                    OPENBLAS_NUM_THREADS="1",MKL_NUM_THREADS="1",
                                                    NUMEXPR_NUM_THREADS="1",BLIS_NUM_THREADS="1"),6000,
                                               cpu_list=str(args.cpus[number]),sample_interval_s=.25)
                    except (subprocess.SubprocessError, RuntimeError) as error:
                        attempts.append({"accepted":False,"wall_s":getattr(error,"worker_wall_s",None),
                                         "cpu_s":getattr(error,"aggregate_cpu_s",None),
                                         "directory":attempt_dir.name})
                        write_json(directory/"attempts.json",attempts)
                        if attempt+1==args.attempts:
                            raise
                        continue
                    payload=json.loads(observed_path.read_text())
                    if not payload["complete"]:
                        raise ValueError("worker batch is incomplete")
                    attempts.append({"accepted":True,"wall_s":observed["wall_s"],"cpu_s":observed["aggregate_cpu_s"],
                                     "directory":attempt_dir.name})
                    break
                record={"resources":observed,"jobs":recovered+payload["jobs"],"cache":payload["cache"],
                        "imports_s":payload.get("imports_s"),"attempts":attempts,"reused":False,
                        "recovered_jobs":len(recovered),
                        "interrupted_jobs_process_cpu_s":sum(job["result"]["aggregate_cpu_s"] for job in recovered)}
                write_json(directory/"receipt.json",record)
                output.append(record)
            return output
        with ThreadPoolExecutor(max_workers=len(args.cpus)) as pool:
            batches=[x for group in pool.map(run_slot,range(len(args.cpus))) for x in group]
        records=[job for batch in batches for job in batch["jobs"]]
        if sorted(f["id"] for job in records for f in job["files"])!=expected:
            raise ValueError("incomplete or repeated source coverage")
        merged=merge_python(records)
        if oracle is None:oracle=merged
        agreement=validate(oracle,merged)
        total=sum(row["counts"]["input"] for row in merged.values())
        completed=time.time()
        first_attempt=min(int(x.name.rsplit("-",1)[-1])/1e9 for x in (args.output/mode).glob("slot-*/attempt-*-*"))
        reports[mode]={"wall_s":time.monotonic()-start,"full_elapsed_s":completed-first_attempt,
                       "first_attempt_creation_utc":datetime.fromtimestamp(first_attempt,timezone.utc).isoformat(),
                       "coverage_gate_utc":datetime.fromtimestamp(completed,timezone.utc).isoformat(),
                       "entries":total,"batches":len(batches),
                       "resumed_batches":sum(b["reused"] for b in batches),
                       "recovered_jobs_from_interrupted_batches":sum(b.get("recovered_jobs",0) for b in batches),
                       "interrupted_jobs_process_cpu_s":sum(b.get("interrupted_jobs_process_cpu_s",0.) for b in batches),
                       "observed_child_cpu_s":sum(b["resources"]["aggregate_cpu_s"] for b in batches),
                       "failed_attempt_cpu_s":sum(row["cpu_s"] or 0. for b in batches for row in b.get("attempts",[])
                                                  if not row["accepted"]),
                       "worker_resources":[{"cache":b["cache"],"imports_s":b.get("imports_s"),
                                            "wall_s":b["resources"]["wall_s"],"jobs":len(b["jobs"]),
                                            "peak_rss_mib":b["resources"]["sampled_tree_peak_rss_mib"],
                                            "attempts":b.get("attempts",[])} for b in batches],
                       "max_sampled_worker_rss_mib":max(b["resources"]["sampled_tree_peak_rss_mib"] for b in batches),
                       "merge_and_validation_completed":True,"validation":agreement,"merged":merged,
                       "jobs":[{k:v for k,v in job["result"].items() if k not in ("histograms", "reconstruction_fills")}
                               | {"sample":job["key"],"file_ids":[f["id"] for f in job["files"]]} for job in records]}
        write_json(args.output/"summary.json",{"input_files":expected,"cpus":args.cpus,"configuration":configuration,
                                                     "results":reports})
        print(mode,total,len(batches),reports[mode]["wall_s"],agreement["equal"],flush=True)
    return 0 if all(r["validation"]["equal"] for r in reports.values()) else 1


if __name__=="__main__":
    raise SystemExit(main())
