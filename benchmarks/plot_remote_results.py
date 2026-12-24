#!/usr/bin/env python3
"""Render the remote timing trials and profile-likelihood scan from compact evidence."""
import argparse
import json
from pathlib import Path

from release_report import LABELS, plot_timing


def profile(plt, report, output):
    fig, ax = plt.subplots(figsize=(7.8, 4.2), layout="constrained")
    labels = {"generated": "Generated Core templates", "conditional": "Archived deterministic bins with Core resolution"}
    for label, style in (("generated", "-"), ("conditional", "--")):
        rows = report["results"][label]["poi_profile"]["scan"]
        points = sorted({(row["poi"], row["delta_twice_nll"]) for row in rows})
        ax.plot(*(list(values) for values in zip(*points)), linestyle=style, label=labels[label])
    ax.axhline(1, color="0.4", linewidth=1, linestyle=":", label="Profile interval threshold")
    ax.set(xlabel="ttbar normalization", ylabel=r"$\Delta(-2\log L)$")
    ax.set_ylim(bottom=0)
    ax.grid(alpha=.2)
    ax.legend(frameon=False)
    fig.savefig(output, dpi=180)
    plt.close(fig)


def reconstruction(plt, workspace, output):
    import numpy as np

    # The pinned common fit starts at 110 GeV and combines adjacent
    # 20 GeV analysis bins.
    edges = np.arange(110, 551, 40)
    centers = (edges[:-1] + edges[1:]) / 2
    observations = {row["name"]: row["data"] for row in workspace["observations"]}
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
    regions = (("4j1b CR", "Control region", r"$H_T$ (GeV)"),
               ("4j2b SR", "Signal region", r"$m_{bjj}$ (GeV)"))
    for ax, (name, title, xlabel) in zip(axes, regions, strict=True):
        channel = next(row for row in workspace["channels"] if row["name"] == name)
        sources = {row["name"]: np.asarray(row["data"]) for row in channel["samples"]}
        if any(len(values) != len(centers) for values in (*sources.values(), observations[name])):
            raise ValueError("workspace bin count changed")
        single_top = sum(values for process, values in sources.items() if process not in ("ttbar", "W+jets"))
        cumulative = np.zeros(len(centers))
        for label, data, color in (
            ("Single top", single_top, "#73a8a1"), ("W+jets", sources["W+jets"], "#e6a456"),
            (r"$t\bar{t}$", sources["ttbar"], "#3a669c"),
        ):
            ax.stairs(cumulative + data, edges, baseline=cumulative, fill=True, color=color, label=label)
            cumulative += data
        ax.plot(centers, observations[name], ".", color="#18222c", label="Pseudodata")
        ax.set(xlabel=xlabel, ylabel="Expected events per fit bin", title=title, xlim=(edges[0], edges[-1]))
        ax.grid(axis="y", alpha=.18)
    axes[0].legend(frameon=False)
    fig.savefig(output, dpi=180)
    plt.close(fig)


def main():
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    args.output.mkdir(parents=True, exist_ok=True)
    labels = LABELS | {"core": "Core C++ strict", "virtual": "Published Coffea virtual arrays",
                      "dask": "Published Dask-Awkward"}
    for name, lanes in (
        ("remote-six", ("core-strict", "bare", "python-strict", "coffea")),
        ("bare-integrated-ab", ("core", "bare")),
        ("published-reconstruction-ab", ("virtual", "dask")),
    ):
        trial = json.loads((args.evidence / f"{name}.json").read_text())
        measurements = [row | {"backend": row.get("backend", row.get("worker"))} for row in trial["runs"]]
        plot_timing(plt, measurements, lanes, labels, args.output / f"{name}.png")

    data = json.loads((args.evidence / "full-fit-profile.json").read_text())
    profile(plt, data, args.output / "full-fit-profile.png")
    workspace = json.loads((args.evidence / "full-core-workspace.json").read_text())
    reconstruction(plt, workspace, args.output / "full-reconstruction.png")


if __name__ == "__main__":
    main()
