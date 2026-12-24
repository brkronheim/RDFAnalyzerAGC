#!/usr/bin/env python3
"""Validate actual accepted-event decisions and numeric outputs from the CMS histogram workers."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import uproot

from agc_compare import digest
from benchmark_inputs import uproot_options
from upstream_ttbar import ATOL, RTOL, STATES


def event_payload(run, identities):
    states = {state: {} for state in STATES}
    for state, run_id, lumi, event, region, observable, *weights in run["event_rows"]:
        identity = (run_id, lumi, event)
        rows = states[state]
        if identity not in identities or identity in rows or region not in (0, 1):
            raise ValueError(f"invalid or duplicate {state} event in {run['backend']}: {identity}")
        if len(weights) != (8 if state == "nominal" else 0):
            raise ValueError("unexpected event weight inventory")
        rows[identity] = (region, observable, *weights)
    migrations = np.zeros((3, 3), dtype=np.int64)
    fingerprint = hashlib.sha256()
    for identity in sorted(identities):
        nominal, shifted = [states[state].get(identity, (-1,))[0] for state in STATES]
        migrations[nominal + 1, shifted + 1] += 1
        fingerprint.update(json.dumps((*identity, nominal, shifted), separators=(",", ":")).encode())
    return states, migrations.tolist(), fingerprint.hexdigest()


def validate(benchmark, input_path):
    files = benchmark["input"]["files"]
    if len(files) != 1 or digest(input_path) != files[0]["sha256"]:
        raise ValueError("input checksum differs from the single-file benchmark")
    with uproot.open(str(input_path), **uproot_options(str(input_path))) as source:
        branches = ("run", "luminosityBlock", "event")
        columns = source["Events"].arrays(branches, library="np")
        identities = {tuple(map(int, row)) for row in zip(*(columns[name] for name in branches))}
        if len(identities) != source["Events"].num_entries:
            raise ValueError("input event identities are not unique")
    data = [event_payload(run, identities) for run in benchmark["runs"]]
    reference = next(payload[0] for run, payload in zip(benchmark["runs"], data)
                     if run["backend"] == "coffea")
    results = []
    for run, (states, migrations, fingerprint) in zip(benchmark["runs"], data):
        differences = []
        max_observable, max_weight = 0.0, 0.0
        for state, actual in states.items():
            expected = reference[state]
            for identity in sorted(actual.keys() ^ expected.keys()):
                differences.append({"identity": identity, "state": state,
                                    "actual": actual.get(identity), "expected": expected.get(identity)})
            for identity in sorted(actual.keys() & expected.keys()):
                a, b = actual[identity], expected[identity]
                max_observable = max(max_observable, abs(a[1] - b[1]))
                max_weight = max(max_weight, *(abs(x - y) for x, y in zip(a[2:], b[2:])), 0.)
                if a[0] != b[0] or not np.allclose(a[1:], b[1:], rtol=RTOL, atol=ATOL):
                    differences.append({"identity": identity, "state": state, "actual": a, "expected": b})
        results.append({"backend": run["backend"], "repeat": run["repeat"], "equal": not differences,
                        "differences": differences, "max_observable_delta_gev": max_observable,
                        "max_weight_delta": max_weight, "migration": migrations,
                        "identity_and_region_sha256": fingerprint})
    return {"input_sha256": files[0]["sha256"], "inputs": len(identities),
            "migration_axes": ["outside", "4j1b", "4j2b"], "atol": ATOL, "rtol": RTOL,
            "comparisons": results, "equal": all(result["equal"] for result in results)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("benchmark", "input", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    report = validate(json.loads(args.benchmark.read_text()), args.input)
    with args.output.open("x") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return 0 if report["equal"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
