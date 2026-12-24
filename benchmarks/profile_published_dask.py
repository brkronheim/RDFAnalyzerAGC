#!/usr/bin/env python3
"""Observe actual local-scheduler tasks and logical uproot traffic for a published worker."""
from collections import Counter
import json
import os
from pathlib import Path
import threading
import time

from dask.callbacks import Callback
from uproot.source.xrootd import XRootDSource

import published_coffea


def main():
    result = Path(os.environ["AGC_DASK_DIAGNOSTICS"])
    lock = threading.Lock()
    sources = set()
    tasks = Counter()
    task_elapsed = Counter()
    started = {}
    graph_nodes = []

    class ObserveXRootD(XRootDSource):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            with lock:
                sources.add(self)

    def start(graph):
        graph_nodes.append(len(graph))

    def pretask(key, graph, state):
        started[key] = time.monotonic()

    def posttask(key, payload, graph, state, worker):
        label = str(key[0] if isinstance(key, tuple) else key).split("-", 1)[0]
        tasks[label] += 1
        task_elapsed[label] += time.monotonic() - started.pop(key)

    original = published_coffea.uproot_options

    def observed_options(url):
        opts = original(url)
        if opts["handler"] is XRootDSource:
            opts["handler"] = ObserveXRootD
        return opts

    published_coffea.uproot_options = observed_options
    with Callback(start=start, pretask=pretask, posttask=posttask):
        published_coffea.main()
    rows = [{"file": source.file_path, "logical_bytes_requested": source.num_requested_bytes,
             "requests": source.num_requests, "chunks": source.num_requested_chunks}
            for source in sources]
    diagnostic = {"scope": "Unchanged published worker with diagnostic wrappers. Uproot logical requests, not wire bytes.",
                  "graphs": graph_nodes, "completed_tasks": dict(tasks),
                  "task_dispatch_to_completion_seconds_sum": dict(task_elapsed),
                  "source_open_objects": len(rows), "sources": sorted(rows, key=lambda r: r["file"])}
    with result.open("x") as stream:
        json.dump(diagnostic,stream,indent=2,allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
