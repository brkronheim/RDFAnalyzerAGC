#!/usr/bin/env python3
"""Compare completed published reconstruction shards on exactly the same Core source ranges."""
import argparse
import json
import math
from pathlib import Path

from agc_compare import compare as compare_matched
from remote_campaign import write_json
from validate_published_histograms import compare, root_histograms


def read(path):
    return json.loads(path.read_text())


def core_histograms(payload, sample):
    bank = {}
    for key, row in payload["histograms"].items():
        if key.startswith("reco/"):
            _, region = key.split("/")
            label = sample["variation"]
        elif "/reco/" in key:
            label, _, region = key.split("/")
        else:
            continue
        bank[f"{region}/{label}"] = row
    return bank


def published_histograms(records):
    import numpy as np

    arrays = {}
    edges = np.linspace(50, 550, 26)
    for payload in records:
        for key, row in payload["histograms"].items():
            if key.split("/")[0] not in ("4j1b", "4j2b"):
                continue
            np.testing.assert_allclose(row["edges"], edges, rtol=0, atol=1e-12)
            values = arrays.setdefault(key, {moment: np.zeros(27) for moment in ("sumw", "sumw2")})
            for moment in values:
                values[moment] += row[moment]
    return arrays


def coverage(shard):
    return {(row["url"], row["first_entry"], row["stop_entry"]) for row in shard["ranges"]}


def summarize(expected, observed):
    check = compare(expected, observed)
    worst = []
    for name, row in check["templates"].items():
        for moment, result in row["differences"].items():
            if result["mismatched_bins"] and not row["resolution"]:
                worst.append({"template": name, "moment": moment, **result})
    return {key: check[key] for key in ("deterministic_pass", "deterministic_expected", "strict_equal", "missing", "extra")} | {
        "worst_deterministic_bin_residuals": sorted(worst, key=lambda row: -row["max_abs"])[:4]}


def matched_shard(base, shard, inputs, core):
    import numpy as np

    receipt_path = base / shard["id"] / "committed.json"
    if not receipt_path.exists():
        return None
    paired = read(receipt_path)
    if coverage(paired) != inputs or paired["normalization"] != shard["normalization"]:
        raise ValueError(f"matched shard input or normalization differs: {shard['id']}")
    candidate = read(base / paired["result"])["runs"][0]
    check = compare_matched(core, candidate)
    moments_c, moments_p = core["bookkeeping"], candidate["bookkeeping"]
    generator_agreement = moments_c.keys() == moments_p.keys() and all(
        math.isclose(moments_c[key], moments_p[key], rel_tol=1e-10, abs_tol=1e-8) for key in moments_c
    )
    if not generator_agreement:
        check["equal"] = False
        check["differences"].append("generator-weight sums differ")
    residuals = {}
    if not check["equal"]:
        for name in sorted(core["histograms"].keys() & candidate["histograms"].keys()):
            for moment in ("sumw", "sumw2"):
                left = np.asarray(core["histograms"][name][moment])
                right = np.asarray(candidate["histograms"][name][moment])
                if left.shape != right.shape:
                    residuals[f"{name}/{moment}"] = {"inconsistent_bin_shape": True}
                    continue
                bad = np.flatnonzero(~np.isclose(right, left, rtol=1e-10, atol=1e-8))
                if len(bad):
                    residuals[f"{name}/{moment}"] = {
                        "mismatched_bins": bad.tolist(),
                        f"signed_{candidate['backend']}_minus_core": (right[bad] - left[bad]).tolist(),
                    }
    reconstruction_equal = not any("reco/" in name for name in residuals)
    return dict(id=shard["id"], files=len(inputs), entries=shard["expected_and_observed_entries"],
                histogram_slices=len(core["histograms"]), comparison=check, residuals=residuals,
                reconstruction_equal=reconstruction_equal and core["histograms"].keys() == candidate["histograms"].keys(),
                selection_counts_equal=core["counts"] == candidate["counts"], generator_sums_equal=generator_agreement)


def matched_summary(rows):
    return dict(files=sum(row["files"] for row in rows), entries=sum(row["entries"] for row in rows),
                histogram_slice_checks=sum(row["histogram_slices"] for row in rows),
                matching_histogram_shards=sum(row["comparison"]["equal"] for row in rows),
                all_paired_shards_equal=bool(rows) and all(row["comparison"]["equal"] for row in rows),
                reconstruction_agreement_shards=sum(row["reconstruction_equal"] for row in rows),
                selection_count_agreement_shards=sum(row["selection_counts_equal"] for row in rows),
                generator_sum_agreement_shards=sum(row["generator_sums_equal"] for row in rows),
                paired_shards=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", type=Path, required=True)
    parser.add_argument("--virtual", type=Path, required=True)
    parser.add_argument("--dask", type=Path, required=True)
    parser.add_argument("--matched-coffea", type=Path, help="same-contract integrated Coffea campaign")
    parser.add_argument("--matched-bare", type=Path, help="same-kernel integrated RDF campaign")
    parser.add_argument("--root", type=Path, help="published ROOT reconstruction shard recovery")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    lanes = {}
    for mode in ("virtual", "dask"):
        base = getattr(args, mode)
        lanes[mode] = [(row, coverage(row), base) for row in map(read, base.glob("*/receipt.json")) if row["complete"]]
    if args.root:
        lanes["root"] = [(row, coverage(row["sample"]), args.root)
                         for row in map(read, args.root.glob("*/committed.json")) if row["complete"]]
    combined = []
    matched = {name: [] for name, base in (("coffea", args.matched_coffea), ("bare", args.matched_bare)) if base}
    for path in sorted(args.core.glob("*/committed.json")):
        shard = read(path)
        inputs = coverage(shard)
        record = read(args.core / shard["result"])
        core = next(item for item in record["runs"] if item["backend"] == "core")
        sample = record["sample"]
        expected = core_histograms(core, sample)
        for name, rows in matched.items():
            paired = matched_shard(getattr(args, f"matched_{name}"), shard, inputs, core)
            if paired is not None:
                rows.append(paired)
        pairs = {}
        for mode, entries in lanes.items():
            candidates = [(row, ranges, base) for row, ranges, base in entries if ranges <= inputs]
            if not candidates or set.union(*(ranges for _, ranges, _ in candidates)) != inputs:
                continue
            if sum(len(ranges) for _, ranges, _ in candidates) != len(inputs):
                raise ValueError("published shards have overlapping source ranges")
            if mode == "root":
                names = {
                    f"{region}_{sample['process']}" + ("" if label == "nominal" else f"_{label}"): key
                    for key in expected for region, label in (key.split("/"),)
                }
                published = [{"sample": {"nevts": row["sample"]["normalization_entries"]},
                              "histograms": {names[key]: value for key, value in root_histograms(base / row["histograms"]).items()
                                             if key in names}} for row, _, base in candidates]
            else:
                published = [read(base / row["output"]) for row, _, base in candidates]
            if any(item["sample"]["nevts"] != record["normalization"]["denominator_events"] for item in published):
                raise ValueError("the paired shards use different sample denominators")
            pairs[mode] = published_histograms(published)
        if not pairs:
            continue
        checks = {mode: summarize(expected, rows) for mode, rows in pairs.items()}
        if {"dask", "virtual"} <= pairs.keys():
            checks["published_virtual_vs_dask"] = summarize(pairs["virtual"], pairs["dask"])
        combined.append({"id": shard["id"], "sample": sample,
                         "files": len(inputs), "entries": shard["expected_and_observed_entries"], "validation": checks})

    output = {}
    for mode in (*lanes, "published_virtual_vs_dask"):
        selected = [row for row in combined if mode in row["validation"]]
        checks = [row["validation"][mode] for row in selected]
        output[mode] = {"files": sum(row["files"] for row in selected),
                        "entries": sum(row["entries"] for row in selected),
                        "shards": len(selected),
                        "deterministic_pass": sum(row["deterministic_pass"] for row in checks),
                        "deterministic_expected": sum(row["deterministic_expected"] for row in checks)}
    write_json(args.output, {"scope": "paired completed source ranges; published original arithmetic; resolution excluded from the published deterministic criterion",
                            "summary": output, "shards": combined,
                            **{f"matched_integrated_{name}": matched_summary(rows) for name, rows in matched.items()}})


if __name__ == "__main__":
    main()
