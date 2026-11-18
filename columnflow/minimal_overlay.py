"""Explicit minimal-HT overlay over the historical AGC project's real TAF API.

This diagnostic reuses its electron/muon selectors and the SelectionResult /
Producer dependency machinery. It does not claim to execute its persisted
Calibrate/Select/Reduce/Produce/CreateHistograms workflow.
"""
import awkward as ak
import numpy as np
from columnflow.selection import selector,SelectionResult
from columnflow.production import producer
from columnflow.columnar_util import set_ak_column
from columnflow.selection.util import create_collections_from_masks
from agc.selection.default import electron_selection,muon_selection

@selector(uses={'Jet.pt','Jet.eta','Jet.jetId','Jet.btagCSVV2'})
def matched_jets(self,events,**kwargs):
    mask=(events.Jet.pt>30)&(abs(events.Jet.eta)<np.float32(2.4))&((events.Jet.jetId&4)!=0)
    tags=mask&(events.Jet.btagCSVV2>.5)
    # Preserve input order, strict tagging, matching our v2/minimal contract.
    index=ak.local_index(events.Jet.pt,axis=1)
    return events,SelectionResult(objects={'Jet':{'Jet':index[mask]}},
        aux={'n_jets':ak.sum(mask,axis=1),'n_btags':ak.sum(tags,axis=1)})

@selector(uses={electron_selection,muon_selection,matched_jets},exposed=True)
def minimal_selection(self,events,**kwargs):
    result=SelectionResult()
    for cls in (electron_selection,muon_selection,matched_jets):
        events,part=self[cls](events,**kwargs);result+=part
    result.steps.lepton=(result.x.n_electrons+result.x.n_muons)==1
    result.steps.jet=result.x.n_jets>=4
    result.steps.btag=result.x.n_btags==1
    result.event=result.steps.lepton&result.steps.jet&result.steps.btag
    return events,result

@producer(uses={'Jet.pt'},produces={'ht'})
def minimal_features(self,events,**kwargs):
    return set_ak_column(events,'ht',ak.sum(ak.values_astype(events.Jet.pt,np.float64),axis=1))


def select_and_produce(events,selection,features):
    events,result=selection(events)
    # Use the framework's collection materializer, with event rejection first.
    selected=events[result.event]
    masks=ak.Array(result.objects)[result.event]
    reduced=create_collections_from_masks(selected,masks)
    return features(reduced),result
