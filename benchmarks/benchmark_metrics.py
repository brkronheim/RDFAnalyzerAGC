"""Comparable event rates: count all input events, including rejected events."""
import statistics


def rates(run):
    events = run["counts"]["input"]
    return {"throughput_khz": events / run["wall_s"] / 1000,
            "execute_throughput_khz": events / run["execute_s"] / 1000}


def summarize(runs):
    keys = ("wall_s", "cpu_s", "peak_rss_mib", "throughput_khz", "execute_throughput_khz")
    return {key: statistics.median(run[key] for run in runs) for key in keys}


def enrich(payload):
    for run in payload["runs"]:
        run.update(rates(run))
    payload["rate_definition"] = {
        "throughput_khz": "all input events / whole-process wall seconds / 1000; validation excluded",
        "execute_throughput_khz": "all input events / backend execute seconds / 1000; includes execution JIT and I/O"}
    payload["medians"] = {backend: summarize([run for run in payload["runs"] if run["backend"] == backend])
                          for backend in dict.fromkeys(run["backend"] for run in payload["runs"])}
    return payload
