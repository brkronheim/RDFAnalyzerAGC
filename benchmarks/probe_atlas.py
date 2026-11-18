#!/usr/bin/env python3
"""Bounded metadata-only readiness check for the pinned ATLAS HZZ inventory."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path

from benchmark_inputs import uproot_options

BASE = Path(__file__).resolve().parents[1]
BRANCHES = ["lep_n", "lep_pt", "lep_eta", "lep_phi", "lep_E", "lep_charge", "lep_type",
            "mcWeight", "scaleFactor_ELE", "scaleFactor_MUON", "scaleFactor_LepTRIGGER",
            "scaleFactor_PILEUP"]


def probe(item):
    import uproot
    try:
        with uproot.open(item["url"], **uproot_options(item["url"])) as source:
            tree = source["mini"]
            missing = sorted(set(BRANCHES) - set(tree.keys()))
            return {**item, "entries": tree.num_entries, "bytes": source.file.source.num_bytes,
                    "missing_branches": missing, "ready": not missing}
    except Exception as error:
        return {**item, "ready": False, "error": f"{type(error).__name__}: {error}"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=BASE / "datasets/atlas-v2-files.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a fresh output file")
    manifest = json.loads(args.manifest.read_text())
    with ThreadPoolExecutor(max_workers=3) as executor:
        files = list(executor.map(probe, manifest["files"]))
    payload = {"created_utc": datetime.now(timezone.utc).isoformat(), "reference": manifest,
               "validation": "metadata and branch presence only; no full basket or checksum validation",
               "files": files, "all_ready": all(item["ready"] for item in files),
               "total_bytes": sum(item.get("bytes", 0) for item in files),
               "total_entries": sum(item.get("entries", 0) for item in files)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2) + "\n")
    print(json.dumps({key: payload[key] for key in ("all_ready", "total_bytes", "total_entries")}, indent=2))
    if not payload["all_ready"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
