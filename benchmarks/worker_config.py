"""Native worker documents for analysis comparisons and frozen runtime replays."""
from pathlib import Path
import sys


def _io():
    """Keep native configuration imports out of other frameworks' worker startup."""
    try:
        import native_config_io
    except ModuleNotFoundError as error:
        if error.name != "native_config_io":
            raise
        here = Path(__file__).resolve()
        candidates = (here.parents[1] / "python", here.parents[1] / "frontend",
                      here.parents[2] / "frontend", here.parents[3] / "core/python")
        directory = next((path for path in candidates if (path / "native_config_io.py").is_file()), None)
        if directory is None:
            raise
        sys.path.insert(0, str(directory))
        import native_config_io
    return native_config_io


def dump_config(settings):
    return _io().dump_config(settings)


def write_config(settings, path):
    _io().write_config(settings, path)


def read_config(path):
    return _io().read_config(path)


def read_records(path):
    return _io().read_config_records(path, strict_legacy=True)


def integrated_inputs(config_dir):
    """Frozen runtimes can still contain the verified historical table names."""
    settings = {}
    for role, stem in (("floatConfig", "floats"), ("intConfig", "ints"), ("agcMlHistConfig", "histograms")):
        path = config_dir / (stem + ".yaml")
        if not path.is_file():
            path = config_dir / (stem + ".txt")
        if not path.is_file():
            raise FileNotFoundError(f"Missing {role} in {config_dir}")
        settings[role] = str(path)
    return settings


def write_models(path, directory):
    """Two fold-specific BDT records; the trained text model files remain payloads."""
    records = [{"file": str(directory / f"model_{fold}.txt"), "name": f"score_{fold}",
                "inputVariables": ",".join(f"f{i}" for i in range(20)), "runVar": f"run_{fold}_model"}
               for fold in ("even", "odd")]
    write_config(records, path)


def bare_integrated_command(executable, runtime, settings, urls, directory):
    """Translate a verified Core case to inputs for the same-kernel RDF driver."""
    float_keys = ("pt_min", "lepton_eta_max", "jet_eta_max", "sip_max", "muon_iso_max", "btag_min")
    int_keys = ("electron_id", "jet_id_mask", "min_jets", "min_tags", "max_jets")
    files = directory / "inputs.txt"
    files.write_text("\n".join(urls) + "\n")
    selection = directory / "selection.txt"
    inputs = integrated_inputs(runtime / "analysis" / "config")
    reals = read_config(inputs["floatConfig"])
    integers = read_config(inputs["intConfig"])
    selection.write_text(" ".join(str(config["agc_ml_" + name])
                                 for config, keys in ((reals, float_keys), (integers, int_keys))
                                 for name in keys) + "\n")
    histograms = directory / "histograms.txt"
    definitions = read_records(inputs["agcMlHistConfig"])
    histograms.write_text("".join(" ".join(str(row[key]) for key in ("name", "bins", "low", "high")) + "\n"
                                  for row in definitions))
    return [str(executable), str(files), str(selection), str(histograms), str(runtime / "corrections.json"),
            str(runtime / "models"), settings["agcProcess"], settings["agcMlSystematicMode"],
            settings["agcNormalization"], str(directory / "result.json")]
