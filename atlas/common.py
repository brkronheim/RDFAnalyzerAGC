"""Analysis-owned ATLAS input/normalization and output contracts (no ROOT import)."""
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
AGC = HERE.parent
REPO = AGC.parents[1]
sys.path.insert(0, str(AGC / "benchmarks"))
from agc_compare import compare

LABELS = ("nominal", "scaleFactorUP", "scaleFactorDOWN", "m4lUP", "m4lDOWN")
BRANCHES = ("lep_n", "lep_charge", "lep_type", "lep_pt", "lep_eta", "lep_phi", "lep_E",
            "mcWeight", "scaleFactor_ELE", "scaleFactor_MUON", "scaleFactor_LepTRIGGER", "scaleFactor_PILEUP")


def constants(path=HERE / "config/selection.txt"):
    result = {}
    for line in Path(path).read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            key, value = line.split("=", 1)
            result[key] = int(value)
    return result


def samples(manifest):
    inputs = json.loads(Path(manifest).read_text())
    normalizations = json.loads((HERE / "config/normalizations.json").read_text())["samples"]
    lumi = constants()["atlas_lumi"]
    result = []
    for item in inputs["files"]:
        name = item["url"].rsplit("/", 1)[1].removesuffix(".root")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
            raise ValueError(f"invalid sample name: {name}")
        data = item["category"] == "Data"
        norm = 1.
        if not data:
            sample = name.split(".", 1)[1].removesuffix(".4lep")
            info = normalizations[sample]
            norm = lumi*info["xsec"]/(info["sumw"]*info["red_eff"])
        result.append({**item, "name": name, "is_data": data, "normalization": norm})
    if len({item["name"] for item in result}) != len(result):
        raise ValueError("duplicate ATLAS sample identity")
    return result


def add_sample(result, item, histograms, counts):
    result["counts"]["input"] += counts["input"]
    for key, value in counts.items():
        result["counts"][f"{item['name']}/{key}"] = int(value)
    for label, histogram in histograms.items():
        result["histograms"][f"sample/{item['name']}/{label}"] = histogram
        key = f"category/{item['category']}/{label}"
        if key not in result["histograms"]:
            result["histograms"][key] = {field: list(histogram[field]) for field in ("sumw", "sumw2")}
        else:
            for field in ("sumw", "sumw2"):
                result["histograms"][key][field] = [x+y for x, y in zip(
                    result["histograms"][key][field], histogram[field])]


def empty_result(backend, cfg):
    return {"backend": backend, "counts": {"input": 0}, "histograms": {}, "samples": [],
            "setup_s": 0., "execute_s": 0.,
            "kinematic_precision": "float64; raw columns are float32",
            "weight_precision": "upstream float32 products; histogram accumulation float64",
            "binning": {"bins": cfg["atlas_bins"], "low": cfg["atlas_low"], "high": cfg["atlas_high"]}}


def compare_atlas(reference, candidate):
    result = compare(reference, candidate)
    if reference["binning"] != candidate["binning"]:
        result["differences"].append("histogram binning differs")
        result["equal"] = False
    return result
