#!/usr/bin/env python3
"""Repackage canonical scalar features as float32[20] for an I/O-layout ablation."""
import argparse
import json
from pathlib import Path
import shutil

from agc_compare import digest


def main():
    import numpy as np
    import uproot
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads((args.dataset/"manifest.json").read_text())
    for name, expected in manifest["assets"].items():
        if digest(args.dataset/name) != expected: raise ValueError(f"input hash differs: {name}")
    args.output.mkdir(parents=True, exist_ok=False)
    for name in manifest["assets"]:
        if name != "features.root": shutil.copy2(args.dataset/name, args.output/name)
    rows = 0
    with uproot.open(args.dataset/"features.root", handler=uproot.source.file.MultithreadedFileSource, num_workers=1) as source:
        tree = source["Events"]
        with uproot.recreate(args.output/"features.root", compression=uproot.ZLIB(1)) as output:
            output.mktree("Events", {"row": "uint64", "event": "uint64", "features": np.dtype(("float32", (20,)))})
            for begin in range(0, tree.num_entries, 100000):
                arrays = tree.arrays(["row", "event", *[f"f{i}" for i in range(20)]],
                                     entry_start=begin, entry_stop=begin+100000, library="np")
                matrix = np.column_stack([arrays[f"f{i}"] for i in range(20)])
                output["Events"].extend({"row": arrays["row"], "event": arrays["event"], "features": matrix})
                rows += len(matrix)
    if rows != manifest["permutation_rows"]: raise ValueError("row count changed")
    manifest["original_scalar_dataset"] = {"path": str(args.dataset.resolve()), "assets": dict(manifest["assets"])}
    manifest["input_layout"] = "fixed float32[20], element i equals canonical f_i; native layout diagnostic"
    manifest["assets"] = {name: digest(args.output/name) for name in manifest["assets"]}
    (args.output/"manifest.json").write_text(json.dumps(manifest, indent=2))
    print("Packed", rows, "rows; file bytes", (args.output/"features.root").stat().st_size, flush=True)


if __name__ == "__main__":
    main()
