#!/usr/bin/env python3
"""Replay historical accepted shard durations under alternate offline queue orderings."""
import argparse
from collections import defaultdict
import heapq
import json
from pathlib import Path
import statistics


def makespan(rows, slots):
    consumers=[0.]*slots
    for row in rows:
        heapq.heapreplace(consumers,consumers[0]+row["wall_s"])
    return max(consumers)


def predict(training, testing):
    import numpy as np

    rates=defaultdict(list)
    for row in training:
        rates[row["sample"]].append(row["feature_proxy"]/row["entries"])
    overall=statistics.median([v for values in rates.values() for v in values])
    typical={sample:statistics.median(values) for sample,values in rates.items()}

    def matrix(rows):
        return [[1., row["entries"]/1e6,
                 row["entries"]*typical.get(row["sample"],overall)/1e6] for row in rows]
    coef=np.linalg.lstsq(matrix(training),[row["wall_s"] for row in training],rcond=None)[0]
    return np.asarray(matrix(testing))@coef


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("campaign",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--slots",type=int,default=8)
    args=p.parse_args()
    import numpy as np

    records=[]
    for file in sorted(args.campaign.glob("*/committed.json")):
        row=json.loads(file.read_text())
        run=row["runs"][0]
        counts=run["counts"]
        ratio=(counts["selected"]+counts.get("selected/pt_scale_up",0)+counts.get("selected/pt_res_up",0)) / max(counts["selected"],1)
        sample,index=row["id"].rsplit("-",1)
        records.append({"id":row["id"],"sample":sample,"input_group_index":int(index),"entries":counts["input"],
                        "nominal_candidates":counts["permutation_rows"],"feature_proxy":ratio*counts["permutation_rows"],
                        "selected":counts["selected"],"wall_s":run["wall_s"],"cpu_s":run["aggregate_cpu_s"],
                        "files":len(row["ranges"]),"reported_failed_attempts":len(row["failures"])})
    if len(records)<args.slots or args.slots<1:
        raise ValueError("insufficient accepted shards")
    predicted={}
    for fold in (0,1):
        training=[row for row in records if row["input_group_index"]%2!=fold]
        testing=[row for row in records if row["input_group_index"]%2==fold]
        predicted.update({row["id"]:float(value) for row,value in zip(testing,predict(training,testing),strict=True)})
    for row in records:
        row["out_of_fold_predicted_wall_s"]=predicted[row["id"]]
    ranking={"sample_file_order":lambda r:r["id"],"decreasing_entries":lambda r:-r["entries"],
             "decreasing_estimated_duration":lambda r:-r["out_of_fold_predicted_wall_s"],
             "decreasing_realized_duration":lambda r:-r["wall_s"]}
    by_sample={}
    for sample in sorted({r["sample"] for r in records}):
        rows=[r for r in records if r["sample"]==sample]
        by_sample[sample]={"shards":len(rows),"median_selected_fraction":statistics.median(r["selected"]/r["entries"] for r in rows),
                           "median_nominal_rows_per_input_event":statistics.median(r["nominal_candidates"]/r["entries"] for r in rows),
                           "median_cpu_s_per_million_events":statistics.median(1e6*r["cpu_s"]/r["entries"] for r in rows)}
    correlations={k:float(np.corrcoef([r[k] for r in records],[r["wall_s"] for r in records])[0,1])
                  for k in ("entries","feature_proxy","out_of_fold_predicted_wall_s")}
    report={"scope":"Offline replay with fixed accepted durations, independent nonpreemptive slots and no retry, scheduling or I/O-interaction model.",
            "allocated_slots":args.slots,"accepted_worker_cpu_s":sum(r["cpu_s"] for r in records),
            "accepted_worker_wall_s":sum(r["wall_s"] for r in records),"pearson_correlation_with_observed_wall_s":correlations,
            "simulated_makespans_s":{k:makespan(sorted(records,key=key),args.slots) for k,key in ranking.items()},
            "by_sample":by_sample,"workers":records}
    with args.output.open("x") as stream:
        json.dump(report,stream,indent=2,allow_nan=False)
        stream.write("\n")


if __name__=="__main__":
    main()
