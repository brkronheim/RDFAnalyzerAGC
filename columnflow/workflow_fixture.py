#!/usr/bin/env python3
"""Create a deterministic local TTree boundary fixture and independent HT oracle."""
import argparse
import hashlib
import json
from pathlib import Path
import awkward as ak
import numpy as np
import uproot
from test_overlay import fixture
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--output',type=Path,required=True)
args=p.parse_args();args.output.mkdir(parents=True,exist_ok=False)
base=fixture()
weights=np.array([1,-2,3,-4,5,-6,7,-8,9],dtype=np.float32)
files=[]
for name,selection in [('boundaries',slice(None)),('empty_selected',slice(1,8))]:
    events=base[selection]; w=weights[selection]
    branches={f'{collection}_{field}':events[collection][field] for collection in events.fields
        for field in events[collection].fields}
    branches.update(run=np.ones(len(events),dtype=np.uint32),
        luminosityBlock=np.ones(len(events),dtype=np.uint32),event=np.arange(len(events),dtype=np.uint64),
        genWeight=w)
    path=(args.output/f'{name}.root').resolve()
    with uproot.recreate(path) as out:
        out['Events']=branches
    files.append({'url':str(path),'bytes':path.stat().st_size,'entries':len(events),
        'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
manifest={'files':files}
(args.output/'inputs.json').write_text(json.dumps(manifest,indent=2)+'\n')
# 230GeV in the 230--250 bin, and 800GeV in overflow. Unit weights.
bins=[0.]*27;bins[10]=1.;bins[-1]=1.
oracle={'input':manifest,'counts':{'input':16,'selected':2},
    'bookkeeping':{'genweight_sum':0.,'genweight_sign_sum':0.},
    'histograms':{'ht':{'sumw':bins,'sumw2':bins}}}
(args.output/'oracle.json').write_text(json.dumps(oracle,indent=2)+'\n')
print(args.output.resolve())
