#!/usr/bin/env python3
"""Build and fit the pinned AGC two-region model from the nine-sample ROOT export."""
import argparse
from contextlib import ExitStack
import importlib.metadata
import json
import os
from pathlib import Path

from agc_compare import ANALYSIS, digest
from upstream_ttbar import REGIONS, UPSTREAM


def export_fit_histograms(source, target, resolution_source=None):
    import numpy as np
    import uproot

    edges = np.linspace(50, 550, 26)
    with ExitStack() as files:
        original = files.enter_context(uproot.open(source))
        resolution = files.enter_context(uproot.open(resolution_source)) if resolution_source else original
        output = files.enter_context(uproot.recreate(target))
        for region in REGIONS:
            templates = {}
            for key, classname in original.classnames(recursive=True, cycle=False).items():
                if not classname.startswith("TH1") or not key.endswith("/reco/" + region):
                    continue
                sample, variation, _, _ = key.split("/")
                name = sample if variation == "nominal" else f"{sample}_{variation}"
                root_histogram = (resolution if variation == "pt_res_up" else original)[key]
                if len(root_histogram.member("fSumw2")) != len(edges) + 1:
                    raise ValueError(f"Missing stored sumw2 for {key}")
                histogram = root_histogram.to_hist()
                np.testing.assert_allclose(histogram.axes[0].edges, edges, rtol=0, atol=1e-12)
                templates[name] = histogram
                output[f"{region}_{name}"] = histogram
            # The upstream pseudodata uses the two alternate ttbar generators and nominal W+jets.
            output[f"{region}_pseudodata"] = (
                (templates["ttbar_ME_var"] + templates["ttbar_PS_var"]) * 0.5
                + templates["wjets"]
            )


def fit(args):
    import cabinetry
    import hist
    import numpy as np
    import pyhf

    reference = args.reference.resolve()
    config_path = reference / UPSTREAM / "cabinetry_config.yml"
    router_path = reference / UPSTREAM / "utils/rebinning.py"
    pin = json.loads((ANALYSIS / "agc-reference.json").read_text())
    for path in (config_path, router_path):
        if digest(path) != pin["reference_files_sha256"][str(path.relative_to(reference))]:
            raise ValueError(f"Unrecognized pinned reference file: {path.name}")
    namespace = {}
    exec(compile(router_path.read_bytes(), str(router_path), "exec"), namespace)

    args.output.mkdir(parents=True, exist_ok=False)
    resolution = getattr(args, "resolution_histograms", None)
    export_fit_histograms(args.histograms, args.output / "histograms.root", resolution)
    source_sha256 = digest(args.histograms)
    resolution_sha256 = digest(resolution) if resolution else None
    previous = Path.cwd()
    try:
        os.chdir(args.output)
        pyhf.set_backend("numpy", "minuit")
        config = cabinetry.configuration.load(config_path)
        router = namespace["get_cabinetry_rebinning_router"](config, rebinning=slice(110j, None, hist.rebin(2)))
        cabinetry.templates.build(config, router=router)
        cabinetry.templates.postprocess(config)
        workspace = cabinetry.workspace.build(config)
        cabinetry.workspace.save(workspace, "workspace.json")
        model, data = cabinetry.model_utils.model_and_data(workspace)
        result = cabinetry.fit.fit(model, data)
        payload = {
            "reference_commit": pin["reference_commit"],
            "source_sha256": source_sha256,
            **({"resolution_source_sha256": resolution_sha256} if resolution_sha256 else {}),
            "workspace_sha256": digest("workspace.json"),
            "backend": "pyhf NumPy / Minuit",
            "fit_status": "converged",
            "packages": {name: importlib.metadata.version(name)
                         for name in ("pyhf", "cabinetry", "iminuit", "numpy")},
            "channels": model.config.channel_nbins,
            "samples": model.config.samples,
            "poi": model.config.poi_name,
            "best_twice_nll": float(result.best_twice_nll),
            "covariance_order": list(result.labels),
            "covariance": (np.asarray(result.corr_mat) *
                           np.outer(result.uncertainty, result.uncertainty)).tolist(),
            "parameters": {label: {"value": float(value), "uncertainty": float(uncertainty)}
                           for label, value, uncertainty in zip(result.labels, result.bestfit, result.uncertainty)},
        }
        Path("fit.json").write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n")
    finally:
        os.chdir(previous)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("histograms", "reference", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--resolution-histograms", type=Path,
                        help="sensitivity check replacing pt_res_up templates from another shared-format export")
    fit(parser.parse_args())


if __name__ == "__main__":
    main()
