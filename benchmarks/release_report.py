#!/usr/bin/env python3
"""Export path-free trial data, a timing table and figures from a matched comparison."""
import argparse
import json
from pathlib import Path
import statistics


LABELS = {"bare": "Bare RDataFrame", "core": "RDFAnalyzerCore C++",
          "python": "RDFAnalyzerCore Python/Numba", "coffea": "Coffea virtual arrays",
          "core-baseline": "Core 1.1.0 C++", "core-strict": "Core C++ strict",
          "python-strict": "Core Python/Numba strict"}
METRICS = ("wall_s", "setup_s", "execute_s", "cpu_s", "aggregate_cpu_s", "peak_rss_mib",
           "sampled_tree_peak_rss_mib", "throughput_khz", "execute_throughput_khz")
TRIAL_FIELDS = (*METRICS, "backend", "repeat", "counts", "chunk_entries", "executor",
                "workers", "compilation", "packages", "root_version", "root_registry",
                "root_phases", "host_cpu_observation", "event_loops", "histogram_actions",
                "defined_columns_on_analysis_node", "initialization_s", "booking_s",
                "result_serialization_s", "graph_columns")


def plot_timing(plt, trials, backends, labels, output):
    fig, ax = plt.subplots(figsize=(8, 3), layout="constrained")
    for index, backend in enumerate(backends):
        wall = [run["wall_s"] for run in trials if run["backend"] == backend]
        ax.scatter(wall, [index] * len(wall), color="#2b7f79", label="Trial" if index == 0 else None)
        ax.plot(statistics.median(wall), index, "|", color="#1f2430", markersize=18,
                label="Median" if index == 0 else None)
    ax.set_yticks(range(len(backends)), [labels.get(name, name) for name in backends])
    ax.set_xlabel("Fresh process wall time (s)")
    ax.grid(axis="x", alpha=.25)
    ax.legend(frameon=False)
    fig.savefig(output, dpi=180)
    plt.close(fig)


def export(benchmark, output):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    import numpy as np

    labels = dict(LABELS)
    if "baseline_framework_commit" in benchmark:
        labels["core"] = "Core C++ legacy"
    comparisons = benchmark["comparisons"]
    source_runs = benchmark["runs"]
    if not comparisons or len(comparisons) != len(source_runs) or not all(r["equal"] for r in comparisons):
        raise ValueError("a complete, internally matched trial set is required")
    trials = [{key: run[key] for key in TRIAL_FIELDS if key in run} for run in source_runs]
    files = [{field: item.get(field) for field in ("entries", "bytes", "sha256", "adler32")}
             for item in benchmark["input"]["files"]]
    context_fields = ("created_utc", "framework_commit", "framework_diff_sha256", "baseline_framework_commit", "host", "cpu",
                      "memory_kib", "cpu_affinity", "thread_environment", "input_cache",
                      "coffea_environment", "coffea_nanoevents_mode", "chunksize", "threads",
                      "core_reader_options", "build_manifest", "rate_definition", "sources")
    report = {key: benchmark[key] for key in context_fields if key in benchmark}
    report.update({"reference_commit": benchmark["task"]["reference_commit"],
                   "executable_sha256": benchmark["executable"]["sha256"],
                   "module_sha256": sorted(benchmark["python_native_modules"].values()),
                   "input": {"kind": benchmark["input"]["kind"], "files": files},
                   "trials": trials, "internal_comparisons": comparisons})
    if "baseline_executable" in benchmark:
        report["baseline_executable_sha256"] = benchmark["baseline_executable"]["sha256"]
    output.mkdir(parents=True, exist_ok=False)
    (output / "measurements.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")

    def values(backend, key):
        return [row[key] for row in trials if row["backend"] == backend]

    backends = sorted({run["backend"] for run in trials},
                      key=lambda name: statistics.median(values(name, "execute_throughput_khz")))
    table = ["## Timing", "", "| Backend | Trials | Wall median [min–max], s | Execute median, s |"
             " Input kHz, wall | Input kHz, execute | Peak RSS median, MiB |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for backend in backends:
        wall = values(backend, "wall_s")
        median = {key: statistics.median(values(backend, key))
                  for key in ("execute_s", "throughput_khz", "execute_throughput_khz", "peak_rss_mib")}
        table.append(f"| {labels.get(backend, backend)} | {len(wall)} | "
                     f"{statistics.median(wall):.3f} [{min(wall):.3f}–{max(wall):.3f}] | "
                     f"{median['execute_s']:.3f} | {median['throughput_khz']:.2f} | "
                     f"{median['execute_throughput_khz']:.2f} | {median['peak_rss_mib']:.0f} |")
    (output / "timing.md").write_text("\n".join(table) + "\n")

    plot_timing(plt, trials, backends, labels, output / "timing.png")

    worker = next(run for run in source_runs if run["backend"] == "core")
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.4), layout="constrained")
    edges = np.linspace(50, 550, 26)
    centers = (edges[:-1] + edges[1:]) / 2
    for ax, region, observable in zip(axes, ("4j1b", "4j2b"), (r"$H_T$", r"$m_{bjj}$")):
        histograms = worker["histograms"]
        nominal = histograms[f"{region}/nominal"]
        shifted = histograms[f"{region}/pt_scale_up"]
        ax.stairs(shifted["sumw"][1:-1], edges, label="Jet pT +3%", color="#ab5f35")
        ax.errorbar(centers, nominal["sumw"][1:-1], yerr=np.sqrt(nominal["sumw2"][1:-1]),
                    fmt=".", label="Nominal", color="#256864")
        ax.set(xlabel=f"{observable} (GeV)", ylabel="Events per bin", title=region)
        ax.set_ylim(bottom=0)
        ax.legend(frameon=False)
    fig.savefig(output / "physics.png", dpi=180)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    export(json.loads(args.benchmark.read_text()), args.output)


if __name__ == "__main__":
    main()
