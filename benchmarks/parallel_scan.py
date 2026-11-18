#!/usr/bin/env python3
"""Equal CPU budgets: RDF IMT versus Coffea FuturesExecutor, with output checks."""
import argparse
import json
import os
import sys
from pathlib import Path
import statistics
import shutil

from agc_compare import BRANCHES, REPO, compare, digest, suite
from benchmark_inputs import inspect_inputs, load_inputs


def cpu_list(value):
    result = []
    for part in value.split(","):
        bounds = part.split("-")
        result.extend(range(int(bounds[0]), int(bounds[-1]) + 1))
    if len(set(result)) != len(result) or not set(result) <= os.sched_getaffinity(0):
        raise ValueError("CPU list must contain unique CPUs inside the current affinity")
    return result


def topology(cpus):
    result = []
    for cpu in cpus:
        base = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology")
        result.append({"cpu": cpu, "package": int((base/"physical_package_id").read_text()),
                       "core": int((base/"core_id").read_text())})
    if len({(r["package"], r["core"]) for r in result}) != len(cpus):
        raise ValueError("choose distinct physical cores; SMT sibling budgets are a separate experiment")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-list", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cpu", required=True, help="ordered distinct physical cores, e.g. 32,34,36,38,40,42,44,46")
    parser.add_argument("--budgets", nargs="+", type=int, default=[1, 2, 4, 8])
    parser.add_argument("--chunksizes", nargs="+", type=int, default=[500000, 1000000])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--coffea-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--rdf-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--executable", type=Path, default=REPO/"build/analyses/AGC/rdf-agc-benchmark")
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--core-option", action="append", default=[])
    parser.add_argument("--remote-checksums", action="store_true")
    args = parser.parse_args()
    cpus = cpu_list(args.cpu)
    if (min(args.budgets) < 1 or args.budgets[0] != 1 or max(args.budgets) > len(cpus)
            or len(set(args.budgets)) != len(args.budgets) or min(args.chunksizes) < 1
            or len(set(args.chunksizes)) != len(args.chunksizes) or args.repeats < 1):
        parser.error("unique positive budgets starting at 1, enough CPUs, and positive unique chunks/repeats required")
    cpu_topology = topology(cpus)
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    # Keep every budget on the same artifact, even if another task rebuilds.
    runtime = args.output / "runtime"
    runtime.mkdir()
    binary = runtime / "rdf-agc-benchmark"
    shutil.copy2(args.executable, binary)
    args.executable = binary
    args.module_dir = runtime / "python"
    args.module_dir.mkdir()
    for source in (REPO / "build/python").glob("rdfanalyzer*.so"):
        shutil.copy2(source, args.module_dir / source.name)
    items = load_inputs(manifest=args.input_list)
    validated = inspect_inputs(items, BRANCHES, checksums=args.remote_checksums)
    info = {"complete": False, "cpu_topology": cpu_topology, "input": validated, "points": [],
            "scope": "single-host CPU scaling; no distributed scheduler; NFS/remote caches uncontrolled",
            "source_sha256": digest(Path(__file__)), "rate_definition": "all input events / whole-worker wall seconds / 1000"}
    reference = None
    # One-worker Futures is measured as well as iterative to expose executor startup.
    cases = [(budget, chunk) for budget in args.budgets for chunk in args.chunksizes]
    for budget, chunk in cases:
        output = args.output/f"cores{budget}-chunk{chunk}"
        backends = ["bare", "core", "python", "coffea"] if chunk == args.chunksizes[0] else ["coffea"]
        options = argparse.Namespace(**vars(args))
        options.output, options.threads, options.chunksize = output, budget, chunk
        options.cpu = ",".join(map(str, cpus[:budget]))
        options.input, options.input_origin, options.synthetic_events = None, None, 100000
        options.backends, options.baseline_executable, options.phase_hooks = backends, None, None
        options.coffea_executor = "futures"
        point = suite(options, validated=validated)
        reference = reference or point["runs"][0]
        checks = [compare(reference, run) for run in point["runs"]]
        if not all(c["equal"] for c in checks):
            raise RuntimeError("parallel output differs from single-core reference")
        rows = []
        for backend in backends:
            runs = [run for run in point["runs"] if run["backend"] == backend]
            rows.append({"backend": backend, **point["medians"][backend],
                         "min_khz": min(run["throughput_khz"] for run in runs),
                         "max_khz": max(run["throughput_khz"] for run in runs),
                         **{key: statistics.median(run[key] for run in runs) for key in
                            ("aggregate_cpu_s", "sampled_tree_peak_rss_mib")}})
        info["points"].append({"cores": budget, "chunksize": chunk, "results": str(output/"results.json"),
                               "comparisons": checks, "summary": rows})
        (args.output/"results.json").write_text(json.dumps(info, indent=2))
        write_report(info, args.output/"README.md")
    info["complete"] = True
    (args.output/"results.json").write_text(json.dumps(info, indent=2))
    write_report(info, args.output/"README.md")


def write_report(info, path):
    lines = ["# Equal-budget CPU scaling", "", f"Complete: {info['complete']}", "",
             "RDF IMT threads and Coffea Futures workers share the same CPU affinity budget.",
             "Rates include startup, JIT/imports, I/O and reduction. RSS is a 50 ms sampled",
             "process-tree sum, including duplicate shared pages. This is single-host scaling.", "",
             "| Cores | Requested chunk | Backend | kHz | Range kHz | Speedup | Efficiency | Reaped CPU s | Tree RSS MiB |",
             "|---:|---:|---|---:|---:|---:|---:|---:|---:|"]
    baselines = {}
    for point in info["points"]:
        for row in point["summary"]:
            key = (row["backend"], point["chunksize"] if row["backend"] == "coffea" else None)
            if point["cores"] == 1:
                baselines[key] = row["throughput_khz"]
            speedup = row["throughput_khz"] / baselines[key]
            chunk_label = str(point["chunksize"]) if row["backend"] == "coffea" else "—"
            lines.append(f"| {point['cores']} | {chunk_label} | {row['backend']} | "
                         f"{row['throughput_khz']:.2f} | {row['min_khz']:.2f}–{row['max_khz']:.2f} | "
                         f"{speedup:.2f} | {speedup/point['cores']:.1%} | {row['aggregate_cpu_s']:.2f} | "
                         f"{row['sampled_tree_peak_rss_mib']:.0f} |")
    path.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
