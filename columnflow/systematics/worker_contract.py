"""Stdlib manifest, complete-chunk coverage and ten-histogram accumulation guards."""
import hashlib
import json
import math
from pathlib import Path
import re

from contract_data import CONTRACT_SHA256, COUNT_KEYS, HIST_KEYS


def load_manifest(path):
    raw = Path(path).read_bytes()
    document = json.loads(raw)
    files = document.get("files") if isinstance(document, dict) else None
    if not isinstance(files, list) or not files:
        raise ValueError("input manifest requires a nonempty files list")
    for item in files:
        if not isinstance(item, dict):
            raise ValueError("manifest files must be objects")
        url = item.get("url")
        if type(url) is not str or "://" in url or not Path(url).is_absolute():
            raise ValueError("only absolute local input file paths are supported")
        if type(item.get("bytes")) is not int or item["bytes"] <= 0:
            raise ValueError("positive declared input byte sizes are required")
        if type(item.get("entries")) is not int or item["entries"] < 0:
            raise ValueError("nonnegative declared input entry counts are required")
        if type(item.get("sha256")) is not str or not re.fullmatch(r"[0-9a-fA-F]{64}", item["sha256"]):
            raise ValueError("declared input SHA256 values are required")
    return files, hashlib.sha256(raw).hexdigest()


def verify_local_files(files, checksums=False):
    verified = {}
    for item in files:
        path = Path(item["url"])
        if not path.is_file() or path.stat().st_size != item["bytes"]:
            raise ValueError("input missing or byte size differs: " + str(path))
        if checksums:
            if item["url"] not in verified:
                digest = hashlib.sha256()
                with path.open("rb") as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(block)
                verified[item["url"]] = digest.hexdigest()
            if verified[item["url"]] != item["sha256"].lower():
                raise ValueError("input SHA256 differs: " + str(path))


class ChunkCoverage:
    """Coverage is per manifest occurrence, including repeated physical paths."""
    def __init__(self, files):
        self.files = files
        self.stops = [0] * len(files)
        self.seen = [False] * len(files)
        self.chunks = []

    def add(self, occurrence, start, stop, entries):
        if type(occurrence) is not int or not 0 <= occurrence < len(self.files):
            raise ValueError("unknown manifest occurrence")
        if any(type(value) is not int for value in (start, stop, entries)):
            raise ValueError("chunk boundaries must be integers")
        expected = self.files[occurrence]["entries"]
        if start != self.stops[occurrence] or stop - start != entries or entries < 0 or stop > expected:
            raise ValueError("chunk gap, overlap, length or declared coverage differs")
        if entries == 0 and (expected != 0 or self.seen[occurrence]):
            raise ValueError("unexpected empty chunk")
        self.stops[occurrence] = stop
        self.seen[occurrence] = True
        self.chunks.append(dict(occurrence=occurrence, file=self.files[occurrence]["url"],
                                start=start, stop=stop, entries=entries))

    def finish(self):
        if self.stops != [item["entries"] for item in self.files]:
            raise ValueError("incomplete input coverage")
        return self.chunks


class Accumulator:
    def __init__(self):
        self.counts = dict.fromkeys(COUNT_KEYS, 0)
        self.histograms = {key: dict(sumw=[0.0] * 27, sumw2=[0.0] * 27) for key in HIST_KEYS}
        self._generator_sums = []
        self._sign_sums = []

    def add(self, payload, expected_entries):
        if payload.get("schema") != "agc-4j1b-systematics-result-v1" or payload.get("contract_sha256") != CONTRACT_SHA256:
            raise ValueError("chunk physics contract differs")
        counts = payload.get("counts", {})
        if set(counts) != set(COUNT_KEYS) or any(type(value) is not int or value < 0 for value in counts.values()):
            raise ValueError("invalid chunk count inventory or values")
        if counts["input"] != expected_entries or any(counts[key] > counts["input"] for key in COUNT_KEYS[1:]):
            raise ValueError("chunk input/selected counts differ")
        histograms = payload.get("histograms", {})
        if set(histograms) != set(HIST_KEYS):
            raise ValueError("chunk histogram inventory differs")
        for histogram in histograms.values():
            if set(histogram) != {"sumw", "sumw2"}:
                raise ValueError("chunk histogram fields differ")
            for field, values in histogram.items():
                if not isinstance(values, list) or len(values) != 27 or any(
                    type(value) not in (int, float) or not math.isfinite(value)
                    or field == "sumw2" and value < 0 for value in values
                ):
                    raise ValueError("invalid flow-inclusive chunk values/variances")
        bookkeeping = payload.get("bookkeeping", {})
        if set(bookkeeping) != {"genweight_sum", "genweight_sign_sum"} or any(
            type(value) not in (int, float) or not math.isfinite(value) for value in bookkeeping.values()
        ):
            raise ValueError("invalid chunk bookkeeping")
        # Validate completely before mutating the accumulator.
        for key, value in counts.items():
            self.counts[key] += value
        for key in HIST_KEYS:
            for field in ("sumw", "sumw2"):
                self.histograms[key][field] = [a + b for a, b in zip(
                    self.histograms[key][field], histograms[key][field])]
        self._generator_sums.append(bookkeeping["genweight_sum"])
        self._sign_sums.append(bookkeeping["genweight_sign_sum"])

    def result(self):
        return dict(schema="agc-4j1b-systematics-result-v1", contract_sha256=CONTRACT_SHA256,
                    backend="columnflow", counts=dict(self.counts), histograms={
                        key: {field: list(values) for field, values in histogram.items()}
                        for key, histogram in self.histograms.items()}, bookkeeping={
                            "genweight_sum": math.fsum(self._generator_sums),
                            "genweight_sign_sum": math.fsum(self._sign_sums)})
