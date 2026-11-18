#!/usr/bin/env python3
"""Restore the five pinned ColumnFlow source archives into a new directory."""
import argparse
import hashlib
import json
from pathlib import Path
import tarfile
import tempfile

from freeze_reference import COMPONENTS


def restore(lock, output):
    manifest = json.loads((lock / "manifest.json").read_text())
    records = manifest["components"]
    if manifest.get("format") != "columnflow-agc-source-lock-v1":
        raise ValueError("Unknown ColumnFlow source lock format")
    if [record["path"] for record in records] != list(COMPONENTS):
        raise ValueError("Source lock does not match the pinned component layout")
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        tree = Path(scratch) / "source"
        tree.mkdir()
        for record in records:
            relative = record["path"]
            repository, commit = COMPONENTS[relative]
            archive_name = repository.replace("/", "__") + ".tar"
            if record["commit"] != commit or record["archive"] != archive_name:
                raise ValueError(f"Unexpected source revision or archive for {repository}")
            target = (tree / relative).resolve()
            target.relative_to(tree.resolve())
            target.mkdir(parents=True, exist_ok=True)
            with (lock / archive_name).open("rb") as stream:
                digest = hashlib.sha256()
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(block)
                if digest.hexdigest() != record["sha256"]:
                    raise ValueError(f"Archive checksum mismatch for {repository}")
                stream.seek(0)
                with tarfile.open(fileobj=stream) as source:
                    source.extractall(target, filter="data")
        tree.rename(output)
    return output.resolve()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(restore(args.lock, args.output))
