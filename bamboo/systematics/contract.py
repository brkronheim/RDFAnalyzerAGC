"""Stdlib reference for the original AGC4j1b histogram slice, not runtime physics."""
import copy
import hashlib
import json
import math
import struct

LABELS=('nominal','pt_scale_up',*(f'btag_var_{i}_{d}' for i in range(4) for d in ('up','down')))
HIST_KEYS=tuple('4j1b/'+label for label in LABELS)
COUNT_KEYS=('input','4j1b/nominal','4j1b/pt_scale_up')


def f32(value):
    return struct.unpack('f',struct.pack('f',value))[0]


def specification():
    return dict(schema='agc-4j1b-systematics-v1',labels=list(LABELS),region='4j1b',
        bins=25,low=50.,high=550.,flows=True,variance='sum of squared event weights',
        nominal_weight=1.,generator_weight='preselection bookkeeping only; not histogram weighting',
        normalization='unit, no luminosity/xsec factor',pt_scale='float32(pt * float32(1.03))',
        electron_selection='pt>30f && abs(eta)<2.1f && cutBased==4 && sip3d<4f',
        muon_selection='pt>30f && abs(eta)<2.1f && tightId && sip3d<4f && pfRelIso04_all<0.15f',
        ht_arithmetic='double sequential sum of selected float32 pT, in original input order',
        jet_selection='pt>30f && abs(eta)<2.4f && (jetId&4)!=0; original input order',
        region_selection='exactly one selected lepton, >=4 selected jets, exactly one CSVv2>0.5f tag',
        analytic_weight='1 +/- 0.075 * double(nominal_selected_jets[index].pt) / 50',
        nuisance_policy='one at a time; shape shifts reselection and double HT; weights reuse nominal objects',
        excluded=['4j2b/trijet','correctionlib weights','resolution RNG','ML','calibrated JEC/JER','normalization'])


def contract_sha256():
    return hashlib.sha256(json.dumps(specification(),sort_keys=True,separators=(',',':')).encode()).hexdigest()


def selected_jets(event, shifted=False):
    result=[]
    for jet in event['Jet']:
        pt=f32(jet['pt'])
        if shifted:pt=f32(pt*f32(1.03))
        if pt>30. and abs(f32(jet['eta']))<f32(2.4) and jet['jetId']&4:
            result.append((pt,f32(jet['btagCSVV2'])))
    return result


def one_lepton(event):
    electrons=sum(f32(el['pt'])>30. and abs(f32(el['eta']))<f32(2.1) and el['cutBased']==4
                  and f32(el['sip3d'])<4. for el in event['Electron'])
    muons=sum(f32(mu['pt'])>30. and abs(f32(mu['eta']))<f32(2.1) and mu['tightId']
              and f32(mu['sip3d'])<4. and f32(mu['pfRelIso04_all'])<f32(.15) for mu in event['Muon'])
    return electrons+muons==1


def oracle(events):
    histograms={key:dict(sumw=[0.]*27,sumw2=[0.]*27) for key in HIST_KEYS}
    counts=dict.fromkeys(COUNT_KEYS,0);counts['input']=len(events)
    selected={label:[] for label in ('nominal','pt_scale_up')}
    for index,event in enumerate(events):
        if not one_lepton(event):continue
        for label in ('nominal','pt_scale_up'):
            jets=selected_jets(event,label=='pt_scale_up')
            if len(jets)<4 or sum(tag>.5 for _,tag in jets)!=1:continue
            counts['4j1b/'+label]+=1;selected[label].append(index)
            ht=0.
            for pt,_ in jets:ht+=pt
            cell=0 if ht<50. else 26 if ht>=550. else int((ht-50.)/20.)+1
            fills={label:1.}
            if label=='nominal':
                fills.update({f'btag_var_{i}_{direction}':1.+sign*.075*jets[i][0]/50.
                              for i in range(4) for direction,sign in (('up',1),('down',-1))})
            for variation,weight in fills.items():
                histogram=histograms['4j1b/'+variation]
                histogram['sumw'][cell]+=weight;histogram['sumw2'][cell]+=weight*weight
    weights=[f32(event['genWeight']) for event in events]
    return dict(schema='agc-4j1b-systematics-result-v1',contract_sha256=contract_sha256(),
        backend='stdlib-fixture-oracle',counts=counts,histograms=histograms,
        bookkeeping=dict(genweight_sum=math.fsum(weights),genweight_sign_sum=sum((w>0)-(w<0) for w in weights)),
        selected_event_indices=selected)


def fixture_events():
    base=dict(Electron=[],Muon=[dict(pt=40.,eta=.1,tightId=True,sip3d=1.,pfRelIso04_all=.1)],
              Jet=[dict(pt=50.,eta=.1,jetId=4,btagCSVV2=.6 if i==0 else .1) for i in range(4)],genWeight=1.)
    events=[copy.deepcopy(base) for _ in range(15)]
    events[1]['Jet'].pop()                             # no fourth jet
    events[2]['Jet'][0]['pt']=29.5                     # shape-only acceptance
    events[3]['Jet'].append(dict(pt=29.5,eta=.1,jetId=4,btagCSVV2=.6)) # shape adds second tag
    events[4]['Jet'].append(dict(pt=29.5,eta=.1,jetId=4,btagCSVV2=.1)) # shape changes HT/multiplicity
    events[5]['Jet'][0]['pt']=30.                     # strict equality; shape-only acceptance
    events[6]['Jet'][0]['btagCSVV2']=.5               # tag equality fails
    events[7]['Jet'][1]['btagCSVV2']=.6               # two tags
    events[8].update(Muon=[],Jet=[])                  # empty collections
    events[9]['Jet'][0]['pt']=800.                   # overflow; btag0down weight <0
    events[10]['Muon'][0]['eta']=2.1                  # strict float boundary
    events[11]['Muon'][0]['pfRelIso04_all']=.15
    events[12]['Jet'][0]['eta']=2.4
    events[13]['Jet'][0]['jetId']=2
    # Non-sorted pts prove original selected-jet order, not a pT-sorted weight.
    for jet,pt in zip(events[14]['Jet'],[40.,100.,60.,80.]):jet['pt']=pt
    for i,event in enumerate(events):event['genWeight']=float((i+1)*(-1 if i%2 else 1)) if i!=8 else 0.
    return events
