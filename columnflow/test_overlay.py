"""Boundary and chunk-invariance tests of the genuine ColumnFlow TAF overlay."""
import unittest
import awkward as ak
import numpy as np
from minimal_overlay import minimal_selection,minimal_features,select_and_produce
from agc.selection.default import jet_selection


def fixture():
    # one accepted row, exact-btag boundary, two tags, exact-pt boundary,
    # exact-eta boundary, zero tags, empty jets, no good lepton, overflow.
    pts=[[80,60,50,40]]*9
    pts=[list(row) for row in pts];pts[0]=[40,80,50,60];pts[3][3]=30;pts[6]=[];pts[8]=[200]*4
    eta=[[0]*len(row) for row in pts];eta[4][3]=float(np.float32(2.4))
    tags=[[.6,0,0,0] for _ in pts];tags[1][0]=.5;tags[2][1]=.7;tags[5][0]=0;tags[6]=[]
    def arrays(rows,dtype):return ak.values_astype(ak.Array(rows),dtype)
    jets=ak.zip({'pt':arrays(pts,np.float32),'eta':arrays(eta,np.float32),
        'jetId':arrays([[4]*len(row) for row in pts],np.int32),'btagCSVV2':arrays(tags,np.float32)})
    electrons=ak.zip({'pt':arrays([[40]]*9,np.float32),'eta':arrays([[0]]*9,np.float32),
        'cutBased':arrays([[4]]*9,np.int32),'sip3d':arrays([[0]]*7+[[4]]+[[0]],np.float32)})
    # Below-threshold muons ensure concrete types even for empty selected collections.
    muons=ak.zip({'pt':arrays([[10]]*9,np.float32),'eta':arrays([[0]]*9,np.float32),
        'tightId':arrays([[True]]*9,np.bool_),'sip3d':arrays([[0]]*9,np.float32),
        'pfRelIso04_all':arrays([[0]]*9,np.float32)})
    return ak.zip({'Jet':jets,'Electron':electrons,'Muon':muons},depth_limit=1)

class OverlayTest(unittest.TestCase):
    def test_boundaries_order_and_chunk_invariance(self):
        events=fixture();select=minimal_selection();features=minimal_features()
        reduced,result=select_and_produce(events,select,features)
        self.assertEqual(ak.to_list(result.event),[True,False,False,False,False,False,False,False,True])
        self.assertEqual(ak.to_list(reduced.Jet.pt),[[40,80,50,60],[200,200,200,200]])
        self.assertEqual(ak.to_list(reduced.ht),[230.,800.])
        self.assertEqual(str(ak.type(reduced.ht)), '2 * float64')
        parts=[select_and_produce(events[start:start+2],select,features)[0].ht for start in range(0,len(events),2)]
        self.assertEqual(ak.to_list(ak.concatenate(parts)),ak.to_list(reduced.ht))
    def test_original_reference_gap_is_explicit(self):
        events=fixture();_,old=jet_selection()(events)
        _,new=minimal_selection()(events)
        self.assertEqual(ak.to_list(old.objects.Jet.Jet[0]),[1,3,2,0])
        self.assertEqual(int(old.x.n_btags[1]),1)
        self.assertFalse(bool(new.event[1]))
        self.assertEqual(int(old.x.n_btags[2]),2)
        self.assertFalse(bool(new.event[2]))

if __name__=='__main__':unittest.main()
