#!/usr/bin/env python3
"""Download a public XRootD manifest and write a matching local manifest."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from agc_compare import digest


def stage(item, directory):
    url = urlsplit(item["url"])
    if url.scheme != "root" or not Path(url.path).name:
        raise ValueError("expected a public root:// file URL")
    target = directory / Path(url.path).name

    def check(path):
        if "bytes" in item and path.stat().st_size != item["bytes"]:
            raise ValueError(f"size differs from the pinned manifest for {target.name}")
        if item.get("sha256") and digest(path) != item["sha256"]:
            raise ValueError(f"SHA-256 differs from the pinned manifest for {target.name}")

    if target.exists():
        check(target)
    else:
        with TemporaryDirectory(dir=directory, prefix=".agc-download-") as scratch:
            temporary = Path(scratch) / target.name
            subprocess.run(["xrdcp", item["url"], str(temporary)], check=True)
            check(temporary)
            # Publish the completed file without overwriting a concurrent download.
            try:
                os.link(temporary, target)
            except FileExistsError:
                check(target)
    return {**item, "url": str(target), "origin": item["url"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "directory", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--dataset", help="group key in a multi-dataset inventory")
    args = parser.parse_args()
    source = json.loads(args.manifest.read_text())
    if args.dataset:
        source = source["datasets"][args.dataset]
    directory = args.directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    items = [stage(item, directory) for item in source["files"]]
    with args.output.open("x") as stream:
        json.dump({"files": items}, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
