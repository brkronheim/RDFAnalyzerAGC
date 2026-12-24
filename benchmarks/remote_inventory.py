#!/usr/bin/env python3
"""Build the pinned CMS inventory and record resumable XRootD metadata checks."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import time
from urllib.parse import urlsplit

from benchmark_inputs import uproot_options

UPSTREAM_PATH = "analyses/cms-open-data-ttbar/nanoaod_inputs.json"
CERN = "root://eospublic.cern.ch//eos/opendata/cms/upload/agc/1.0.0/"
UNL = "root://xrootd-local.unl.edu:1094//store/user/AGC/nanoAOD/"
REPOSITORY = Path(__file__).resolve().parents[1]


def inventory(reference):
    pin = json.loads((REPOSITORY / "agc-reference.json").read_text())
    raw = (reference / UPSTREAM_PATH).read_bytes()
    source_digest = sha256(raw).hexdigest()
    if source_digest != pin["reference_files_sha256"][UPSTREAM_PATH]:
        raise ValueError("unexpected upstream input manifest")
    files, samples = [], []
    for process, variations in json.loads(raw).items():
        for variation, sample in variations.items():
            denominator = sum(item["nevts"] for item in sample["files"])
            if denominator != sample["nevts_total"]:
                raise ValueError(f"event total disagrees for {process}/{variation}")
            samples.append(dict(process=process, variation=variation, files=len(sample["files"]),
                                normalization_entries=denominator))
            for item in sample["files"]:
                relative = urlsplit(item["path"]).path.split("/nanoAOD/", 1)[1]
                files.append(dict(id=relative, process=process, variation=variation, tree="Events",
                                  expected_entries=item["nevts"], url=CERN + relative,
                                  alternate_url=UNL + relative, upstream_url=item["path"]))
    if len({row["id"] for row in files}) != len(files):
        raise ValueError("duplicate input identity")
    return dict(upstream_revision=pin["reference_commit"], upstream_manifest_sha256=source_digest,
                samples=samples, total_files=len(files), total_expected_entries=sum(
                    item["expected_entries"] for item in files), files=files)


def probe(row, timeout):
    import uproot

    attempts = []
    for url in (row["url"], row["url"], row["alternate_url"], row["alternate_url"]):
        start = time.monotonic()
        try:
            with uproot.open(url, **{**uproot_options(url), "timeout": timeout}) as file:
                tree = file[row["tree"]]
                entries = tree.num_entries
                size = file.file.source.num_bytes
                uuid = str(file.file.uuid)
                if entries != row["expected_entries"] or size <= 0:
                    raise ValueError(f"expected {row['expected_entries']} entries, got {entries}; size={size}")
            return dict(id=row["id"], url=url, entries=entries, bytes=size, uuid=uuid,
                        metadata_s=time.monotonic()-start, attempts=attempts)
        except (OSError, ValueError, KeyError, RuntimeError) as error:
            attempts.append(dict(url=url, error=str(error).splitlines()[0], wall_s=time.monotonic()-start))
            time.sleep(1)
    return dict(id=row["id"], attempts=attempts)


def preflight(plan, output, timeout):
    records = {}
    if output.exists():
        for line in output.read_text().splitlines():
            row = json.loads(line)
            records[row["id"]] = row
    with output.open("a") as stream:
        for row in plan["files"]:
            if "entries" in records.get(row["id"], {}):
                continue
            result = probe(row, timeout)
            stream.write(json.dumps(result, allow_nan=False) + "\n")
            stream.flush()
            records[row["id"]] = result
    print(json.dumps({"verified_files": sum("entries" in row for row in records.values()),
                      "expected_files": plan["total_files"],
                      "bytes_of_verified_files": sum(row.get("bytes", 0) for row in records.values())}))
    return 0 if all("entries" in records.get(row["id"], {}) for row in plan["files"]) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    build = actions.add_parser("build")
    build.add_argument("--reference", type=Path, required=True)
    build.add_argument("--output", type=Path, required=True)
    check = actions.add_parser("preflight")
    check.add_argument("--inventory", type=Path, required=True)
    check.add_argument("--output", type=Path, required=True)
    check.add_argument("--timeout", type=int, default=15)
    args = parser.parse_args()
    if args.action == "build":
        with args.output.open("x") as stream:
            json.dump(inventory(args.reference), stream, indent=2)
            stream.write("\n")
        return 0
    return preflight(json.loads(args.inventory.read_text()), args.output, args.timeout)


if __name__ == "__main__":
    raise SystemExit(main())
