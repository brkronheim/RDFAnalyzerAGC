#!/usr/bin/env python3
"""Produce a conditional fit input with official deterministic bin contents."""
import argparse
import json
from pathlib import Path

from agc_compare import ANALYSIS, digest
from upstream_ttbar import UPSTREAM


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "reference", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--tier", choices=("1", "all"), default="all")
    args = parser.parse_args()
    reference = UPSTREAM / f"reference/histos_{args.tier}_file_per_process.json"
    pins = json.loads((ANALYSIS / "agc-reference.json").read_text())["reference_files_sha256"]
    if digest(args.reference / reference) != pins[str(reference)]:
        raise ValueError("unexpected reference histogram bytes")
    official = json.loads((args.reference / reference).read_text())

    import numpy as np
    import uproot

    used = set()
    with uproot.open(args.source) as source, uproot.create(args.output) as target:
        for key, kind in source.classnames(recursive=True, cycle=False).items():
            if not kind.startswith("TH1") or not key.endswith(("/reco/4j1b", "/reco/4j2b")):
                continue
            sample, variation, _, region = key.split("/")
            name = f"{region}_{sample}" + ("" if variation == "nominal" else f"_{variation}")
            reference = official[name]
            output = source[key].to_hist()
            np.testing.assert_allclose(output.axes[0].edges, reference["edges"], rtol=0, atol=1e-12)
            if variation != "pt_res_up":
                output.view(flow=True).value[:] = reference["contents"]
            target[key] = output
            used.add(name)
        if used != {name for name in official if not name.endswith("_pseudodata")}:
            raise ValueError("conditional model input needs the complete published template inventory")


if __name__ == "__main__":
    main()
