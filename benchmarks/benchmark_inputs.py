"""Shared benchmark input contract. ROOT URLs must never pass through pathlib."""
import hashlib
import json
from pathlib import Path
import subprocess
from urllib.parse import urlsplit


# Standard timed Coffea request; explicit scans may override it.
DEFAULT_CHUNKSIZE = 500_000

def core_options(values):
    allowed = {"rootInputBackend", "treeCacheEnabled", "treeCacheSizeMB", "treeCacheAsyncPrefetch",
               "treeCacheLearnEntries", "treeCachePrefetchNextFile", "treeCacheAsyncOpenNext",
               "treeCacheOpenAheadFiles", "xrdReadPipelineDepth", "xrdReadDiagnostics", "xrdReadPolicy"}
    result = {}
    for value in values:
        key, separator, setting = value.partition("=")
        if not separator or key not in allowed or not setting or any(c in setting for c in "\n\r"):
            raise ValueError(f"unsupported reader option: {value}")
        if key == "xrdReadPolicy" and setting not in {"adaptive", "legacy"}:
            raise ValueError(f"unsupported xrdReadPolicy: {setting}")
        if key in result:
            raise ValueError(f"duplicate reader option: {key}")
        result[key] = setting
    return result


def load_inputs(source=None, manifest=None):
    if source is not None and manifest is not None:
        raise ValueError("choose --input or --input-list")
    if manifest is not None:
        payload = json.loads(Path(manifest).read_text())
        if isinstance(payload, dict) and 'replay' in payload:
            from replay_inputs import load_replay_items
            return load_replay_items(payload)
        items = payload["files"] if isinstance(payload, dict) else payload
    else:
        items = [str(source)] if source is not None else []
    result = []
    for item in items:
        entry = dict(item) if isinstance(item, dict) else {"url": item}
        url = entry["url"]
        if not isinstance(url, str) or not url or any(c in url for c in (",", "\n", "\r")):
            raise ValueError("input URL must be nonempty and contain no comma or newline")
        if "://" in url:
            if urlsplit(url).scheme != "root":
                raise ValueError("remote benchmarks currently require root:// URLs")
        else:
            entry["url"] = str(Path(url).resolve())
        result.append(entry)
    if not result or len({item["url"] for item in result}) != len(result):
        raise ValueError("input list must be nonempty and contain no duplicate files")
    return result


def uproot_options(url):
    import uproot
    handler = (uproot.source.xrootd.XRootDSource if url.startswith("root://")
               else uproot.source.file.MultithreadedFileSource)
    return {"handler": handler, "num_workers": 1, "timeout": 60}


def inspect_inputs(items, branches, checksums=False):
    """Validate before timing; never read a known incomplete local copy."""
    import uproot
    observed = []
    for item in items:
        url = item["url"]
        local = not url.startswith("root://")
        before = Path(url).stat() if local else None
        if before is not None and "bytes" in item and before.st_size != item["bytes"]:
            raise ValueError(f"incomplete or different copy: {url}: {before.st_size} != {item['bytes']} bytes")
        with uproot.open(url, **uproot_options(url)) as source:
            tree = source["Events"]
            entries, size = tree.num_entries, source.file.source.num_bytes
            missing = set(branches) - set(tree.keys())
            if missing:
                raise ValueError(f"{url}: missing branches {sorted(missing)}")
        for key, actual in (("expected_entries", entries), ("bytes", size)):
            if key in item and item[key] != actual:
                raise ValueError(f"{url}: {key}: expected {item[key]}, observed {actual}")
        record = {**item, "entries": entries, "bytes": size}
        if local:
            sha = hashlib.sha256()
            import zlib
            adler = 1
            with open(url, "rb") as stream:
                for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
                    sha.update(chunk)
                    adler = zlib.adler32(chunk, adler)
            observed_sha256 = sha.hexdigest()
            if item.get("sha256") and item["sha256"] != observed_sha256:
                raise ValueError(f"{url}: SHA-256 differs from the input manifest")
            record.update(sha256=observed_sha256, adler32=f"{adler & 0xffffffff:08x}")
            after = Path(url).stat()
            if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
                raise ValueError(f"copy changed during validation: {url}")
        elif checksums:
            parts = urlsplit(url)
            response = subprocess.check_output(
                ["xrdfs", f"root://{parts.netloc}", "query", "checksum", parts.path],
                text=True, timeout=60).strip().split()
            if len(response) != 2 or response[0].lower() != "adler32":
                raise ValueError(f"unsupported remote checksum response: {response}")
            record["adler32"] = response[1].lower().zfill(8)
        observed.append(record)
    return {"files": observed, "total_entries": sum(item["entries"] for item in observed),
            "total_bytes": sum(item["bytes"] for item in observed),
            "validation_outside_timing": True,
            "cache_condition": "local paths pre-read for hashing, cache residency uncontrolled; remote metadata preflight only"}
