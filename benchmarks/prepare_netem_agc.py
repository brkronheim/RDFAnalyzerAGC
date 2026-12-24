#!/usr/bin/env python3
"""Prepare read-only XRootD fixtures from verified staged public files."""
import argparse
import json
from pathlib import Path

from remote_campaign import write_json
from agc_compare import digest


def split_files(path, local, base, count, entries):
    import ROOT

    source = ROOT.TFile.Open(str(local / Path(base["id"]).name))
    tree = source.Get(base["tree"])
    if entries*count > tree.GetEntries():
        raise ValueError("the requested range exceeds the source file")
    rows = []
    for index in range(count):
        name = f"agc-loopback-{index:02}.root"
        target = path/"data/events"/name
        output = ROOT.TFile(str(target), "RECREATE")
        copy = tree.CloneTree(0)
        start, stop = index*entries, (index+1)*entries
        for entry in range(start,stop):
            if tree.GetEntry(entry) <= 0:
                raise IOError(f"cannot clone entry {entry}")
            copy.Fill()
        copy.Write()
        uuid = output.GetUUID().AsString()
        output.Close()
        url = f"root://127.0.0.1:19109//events/{name}"
        rows.append(base | {"id":name,"url":url,"alternate_url":url,"uuid":uuid,"bytes":target.stat().st_size,
                            "expected_entries":entries,"first_entry":0,"stop_entry":entries,
                            "fixture_parent_id":base["id"],"fixture_parent_range":[start,stop]})
    source.Close()
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--receipt", type=Path, required=True, help="latency campaign receipt with exact file identities")
    p.add_argument("--local", type=Path, required=True, help="checksum-verified local copies named as in the manifest")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--small-files",type=int,default=0,help="clone consecutive ranges from the first fixture source")
    p.add_argument("--entries-per-file",type=int,default=4000)
    args = p.parse_args()
    if args.small_files < 0 or args.entries_per_file < 1:
        p.error("provide nonnegative file count and positive range size")
    import uproot

    path = args.output.resolve()
    report = json.loads(args.receipt.read_text())
    samples = []
    files = []
    for sample in report["samples"]:
        rows = sample["source_files"]
        samples.append({k:v for k,v in sample.items() if k != "source_files"} | {"files": len(rows)})
        for row in rows:
            copy = args.local / Path(row["id"]).name
            with uproot.open(copy) as f:
                if (copy.stat().st_size != row["bytes"] or str(f.file.uuid) != row["uuid"]
                        or f[row["tree"]].num_entries != row["expected_entries"]):
                    raise ValueError(f"local copy identity differs: {row['id']}")
            url = f"root://127.0.0.1:19109//events/{copy.name}"
            files.append(row | {"url":url,"alternate_url":url})
    if len(files) != 2:
        raise ValueError("the loopback fixture requires the two measured source files")
    path.mkdir(parents=True,exist_ok=False)
    for d in ("data/events","admin","pid"):
        (path/d).mkdir(parents=True)
    if args.small_files:
        files = split_files(path,args.local,files[0],args.small_files,args.entries_per_file)
        samples[0]["files"] = len(files)
    else:
        for row in files:
            name = Path(row["id"]).name
            (path/"data/events"/name).symlink_to((args.local/name).resolve())
    write_json(path/"inventory.json",{"samples":samples,"files":files,"fixture_receipt_sha256":digest(args.receipt)})
    with (path/"metadata.jsonl").open("x") as stream:
        for row in files:
            stream.write(json.dumps({k:row[k] for k in ("id","uuid","url","bytes")}
                                    | {"entries":row["expected_entries"],"verified":True})+"\n")
    write_json(path/"plan.json",{"files_per_sample":len(files),"groups":["ttbar/nominal"],
                               "recipes":[t["recipe"] | {"shard":len(files)} for t in report["trials"][:3]]})
    (path/"xrootd.cfg").write_text(f"all.export /events r/o\noss.localroot {path}/data\n"
                                   f"xrd.port 19109\nxrd.adminpath {path}/admin\nxrd.pidpath {path}/pid\n")


if __name__ == "__main__":
    main()
