#!/usr/bin/env python3
"""Verify native source-range boundaries and summarize ROOT client cache telemetry."""
import argparse
import json
from pathlib import Path
import re

from remote_campaign import write_json

FILE = re.compile(
    r"\[InputCache\] reading statistics .*? tree=(\S+) file_index=(\d+) file=(\S+) "
    r"backend=(\S+) tree_entries=(\d+) last_loaded_entry=(-?\d+)"
)
STATS = re.compile(r"file_bytes_read=(\d+) file_read_calls=(\d+)")
CACHE = re.compile(
    r"\[InputCache\] file=\S+ bytes=(\d+) async=([01]) legacy_async_reading=([01]) "
    r"async_open_next_file=([01]).*?registered=(\d+)"
)
WAIT = re.compile(r"prefetch_wait_lifetime_s=([0-9.eE+-]+)")
BLOCKS = re.compile(r"Prefetching \.+: (\d+) blocks")


def inspect(receipt, log):
    records = []
    matches = list(FILE.finditer(log))
    if len(matches) != len(receipt["ranges"]):
        raise ValueError(f"{receipt['id']}: missing or duplicated file observations")
    for index, (item, match) in enumerate(zip(receipt["ranges"], matches, strict=True)):
        tree, observed_index, url, backend, entries, last = match.groups()
        if (tree, int(observed_index), url, int(entries), int(last)) != (
            "Events", index, item["url"], item["stop_entry"], item["stop_entry"] - 1
        ) or item["first_entry"] != 0:
            raise ValueError(f"{receipt['id']}: file boundary disagrees for {item['id']}")
        end = matches[index + 1].start() if index + 1 < len(matches) else len(log)
        text = log[match.end():end]
        stats, observed, wait, blocks = (p.search(text) for p in (STATS, CACHE, WAIT, BLOCKS))
        if stats is None or observed is None:
            raise ValueError(f"{receipt['id']}: cache or byte telemetry missing for {item['id']}")
        size, async_prefetch, legacy_async, async_open, branches = map(int, observed.groups())
        records.append({
            "id": item["id"], "last_loaded_entry": int(last), "backend": backend,
            "file_read_bytes": int(stats[1]), "file_read_calls": int(stats[2]), "cache_bytes": size,
            "cache_async_prefetch": bool(async_prefetch), "legacy_async_reading": bool(legacy_async),
            "async_open_next_file": bool(async_open), "registered_branches": branches,
            "cache_lifetime_prefetch_wait_s": float(wait[1]) if wait else None,
            "cache_lifetime_prefetched_blocks": int(blocks[1]) if blocks else None,
        })
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary = json.loads((args.campaign / "receipt.json").read_text())
    if not summary["complete"]:
        raise ValueError("expected a complete native campaign")
    rows, leaves = [], []
    for _, receipt in sorted(summary["shards"].items()):
        if receipt["backend_order"] != ["core"]:
            raise ValueError("cache audit expects the single native worker configuration")
        log_path = (args.campaign / receipt["result"]).parent / "r0-core" / "stdout.log"
        files = inspect(receipt, log_path.read_text())
        rows.extend(files)
        leaves.append(files[-1])
    write_json(args.output, {
        "scope": "ROOT file-level observations from accepted native workers; cache wait and block counters are cumulative within a worker",
        "observed_files_with_matching_boundaries": len(rows),
        "root_file_backends": sorted({row["backend"] for row in rows}),
        "cache_sizes_bytes": sorted({row["cache_bytes"] for row in rows}),
        "registered_branches": sorted({row["registered_branches"] for row in rows}),
        "cache_async_prefetch_files": sum(row["cache_async_prefetch"] for row in rows),
        "async_open_next_file_configured_files": sum(row["async_open_next_file"] for row in rows),
        "file_read_bytes_sum": sum(row["file_read_bytes"] for row in rows),
        "file_read_calls_sum": sum(row["file_read_calls"] for row in rows),
        "sum_terminal_worker_cache_prefetch_wait_s": sum(row["cache_lifetime_prefetch_wait_s"] or 0 for row in leaves),
        "sum_terminal_worker_cache_prefetched_blocks": sum(row["cache_lifetime_prefetched_blocks"] or 0 for row in leaves),
        "terminal_workers_missing_prefetch_snapshot": sum(row["cache_lifetime_prefetch_wait_s"] is None for row in leaves),
        "files": rows,
    })


if __name__ == "__main__":
    main()
