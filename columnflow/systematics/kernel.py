"""Candidate ten-state HT kernel using the pinned ColumnFlow TAF machinery.

This is an explicit event-kernel replay, not a persisted-task/shift workflow.
The existing selectors, collection materializer and HT producer are reused.
Array/native oracle acceptance is pending; this module has not been timed.
"""
import awkward as ak
import numpy as np
from columnflow.production import producer
from columnflow.columnar_util import set_ak_column
from minimal_overlay import minimal_selection, minimal_features, select_and_produce
from contract_data import LABELS, CONTRACT_SHA256


READ_COLUMNS = {
    "run", "luminosityBlock", "event", "genWeight",
    "Jet.pt", "Jet.eta", "Jet.jetId", "Jet.btagCSVV2",
    "Electron.pt", "Electron.eta", "Electron.cutBased", "Electron.sip3d",
    "Muon.pt", "Muon.eta", "Muon.tightId", "Muon.sip3d", "Muon.pfRelIso04_all",
}


@producer(uses={"Jet.pt"}, produces={"Jet.agc_pt_scale_up"})
def ht_pt_scale_up(self, events, **kwargs):
    # Round the multiplication in float32 before selection and float64 HT.
    varied = ak.values_astype(events.Jet.pt, np.float32) * np.float32(1.03)
    return set_ak_column(events, "Jet.agc_pt_scale_up", varied)


def _histogram(values, weights):
    indices = np.searchsorted(np.linspace(50.0, 550.0, 26), values, side="right")
    return {
        "sumw": np.bincount(indices, weights=weights, minlength=27).tolist(),
        "sumw2": np.bincount(indices, weights=weights * weights, minlength=27).tolist(),
    }


class SystematicHTKernel:
    """Reusable TAF instances; process one caller-supplied NanoAOD chunk.

    No file reader, scheduler, timer or implicit event execution is installed.
    Each chunk has two selection/HT computations. The eight weight slices reuse
    the nominal selected collection and HT; they never call the shape producer,
    selector or feature producer again. The invariant lepton selectors currently
    run inside each of the two existing minimal_selection calls.
    """

    def __init__(self):
        self.selection = minimal_selection()
        self.features = minimal_features()
        self.scale = ht_pt_scale_up()

    def process(self, events, *, audit_selected_indices=False):
        nominal, nominal_selection = select_and_produce(events, self.selection, self.features)
        prepared = self.scale(events)
        shifted_events = set_ak_column(prepared, "Jet.pt", prepared.Jet.agc_pt_scale_up)
        shifted, shifted_selection = select_and_produce(shifted_events, self.selection, self.features)

        nominal_ht = ak.to_numpy(nominal.ht).astype(np.float64, copy=False)
        shifted_ht = ak.to_numpy(shifted.ht).astype(np.float64, copy=False)
        histograms = {
            "4j1b/nominal": _histogram(nominal_ht, np.ones(len(nominal_ht), dtype=np.float64)),
            "4j1b/pt_scale_up": _histogram(shifted_ht, np.ones(len(shifted_ht), dtype=np.float64)),
        }
        for index in range(4):
            # Nominal input order, not pT sorting or tagged-jet order. Promote
            # before arithmetic to match native double btagWeight exactly.
            pt = ak.to_numpy(nominal.Jet.pt[:, index]).astype(np.float64, copy=False)
            for direction, sign in (("up", 1.0), ("down", -1.0)):
                weights = 1.0 + sign * 0.075 * pt / 50.0
                histograms[f"4j1b/btag_var_{index}_{direction}"] = _histogram(nominal_ht, weights)

        generator_weights = ak.to_numpy(events.genWeight).astype(np.float64, copy=False)
        payload = {
            "schema": "agc-4j1b-systematics-result-v1",
            "contract_sha256": CONTRACT_SHA256,
            "backend": "columnflow-historical-taf-ht-systematics",
            "counts": {"input": len(events), "4j1b/nominal": len(nominal_ht),
                       "4j1b/pt_scale_up": len(shifted_ht)},
            "bookkeeping": {
                "genweight_sum": float(np.sum(generator_weights, dtype=np.float64)),
                "genweight_sign_sum": float(np.sum(np.sign(generator_weights), dtype=np.float64)),
            },
            "histograms": histograms,
            "execution_scope": "explicit ColumnFlow TAF event-kernel; no persisted workflow",
            "tafs_per_chunk": {"pt_shape": 1, "selection": 2, "ht": 2},
        }
        if audit_selected_indices:
            payload["selected_event_indices"] = {
                "nominal": np.flatnonzero(ak.to_numpy(nominal_selection.event)).tolist(),
                "pt_scale_up": np.flatnonzero(ak.to_numpy(shifted_selection.event)).tolist(),
            }
        return payload
