#!/usr/bin/env python3
"""Local-only real ColumnFlow TAF/ChunkedIO minimal-HT correctness diagnostic."""
import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from agc_compare import compare
from benchmark_inputs import load_inputs,inspect_inputs

p=argparse.ArgumentParser(description=__doc__)
g=p.add_mutually_exclusive_group(required=True)
g.add_argument('--input',type=Path);g.add_argument('--input-list',type=Path)
p.add_argument('--output',type=Path,required=True)
p.add_argument('--verify-input-sha256',action='store_true',help='untimed full input verification; omit in controlled timing workers')
p.add_argument('--oracle',type=Path,required=True);p.add_argument('--chunksize',type=int,default=500000)
args=p.parse_args()
if args.chunksize<500000:p.error('requested chunks must be at least500000 events')
started=time.perf_counter()
items=load_inputs(source=args.input,manifest=args.input_list)
if any('://' in item['url'] or not Path(item['url']).is_file() for item in items):p.error('local existing inputs required')
import awkward as ak
import numpy as np
import hist
import uproot
from coffea.nanoevents import NanoAODSchema
from columnflow.columnar_util import ChunkedIOHandler
from minimal_overlay import minimal_selection,minimal_features,select_and_produce
NanoAODSchema.warn_missing_crossrefs=False

selection=minimal_selection();features=minimal_features()
h=hist.Hist.new.Reg(25,50,550,name='ht').Weight()
counts={'input':0,'selected':0};bookkeeping={'genweight_sum':0.,'genweight_sign_sum':0.}
chunks=[]
columns={'run','luminosityBlock','event','genWeight','Jet.pt','Jet.eta','Jet.jetId','Jet.btagCSVV2',
    'Electron.pt','Electron.eta','Electron.cutBased','Electron.sip3d',
    'Muon.pt','Muon.eta','Muon.tightId','Muon.sip3d','Muon.pfRelIso04_all'}
setup_s=time.perf_counter()-started
executing=time.perf_counter()
for item in items:
    with ChunkedIOHandler(item['url'],source_type='coffea_root',chunk_size=args.chunksize,pool_size=1,
        open_options={'handler':uproot.source.file.MultithreadedFileSource,'num_workers':1,
            'decompression_executor':uproot.source.futures.TrivialExecutor(),
            'interpretation_executor':uproot.source.futures.TrivialExecutor()},
        read_columns=columns,read_options={'schemaclass':NanoAODSchema},iter_message='') as handler:
        assert handler.chunk_size==args.chunksize and handler.pool_size==1
        rootfile=handler.source_objects[0].file
        io_config={'source':type(rootfile.source).__name__,
            'decompression_executor':type(rootfile.decompression_executor).__name__,
            'interpretation_executor':type(rootfile.interpretation_executor).__name__,
            'source_requested_workers':1}
        for events,position in handler:
            reduced,result=select_and_produce(events,selection,features)
            values=ak.to_numpy(reduced.ht)
            h.fill(ht=values,weight=np.ones(len(values)))
            counts['input']+=len(events);counts['selected']+=len(values)
            weights=ak.to_numpy(events.genWeight)
            bookkeeping['genweight_sum']+=float(np.sum(weights,dtype=np.float64))
            bookkeeping['genweight_sign_sum']+=float(np.sum(np.sign(weights),dtype=np.float64))
            chunks.append({'file':item['url'],'start':position.entry_start,'stop':position.entry_stop,'entries':len(events)})
execute_s=time.perf_counter()-executing
output={'setup_s':setup_s,'execute_s':execute_s,'timing_scope':'execute_s: TAF input loop through completed histogram fill; excludes input hashing/comparison', 'backend':'columnflow-historical-taf-replay','contract':'minimalHT25bins50-550/unitweights/exactly1strictbtag',
    'counts':counts,'bookkeeping':bookkeeping,'histograms':{'ht':{'sumw':h.values(flow=True).tolist(),'sumw2':h.variances(flow=True).tolist()}},
    'input':{'files':items},
    'requested_chunksize':args.chunksize,'reader_pool_size':1,'io_configuration':io_config,'actual_chunks':chunks,
    'packages':{name:importlib.metadata.version(name) for name in ('coffea','awkward','numpy','pyarrow','law','order')},
    'staged_workflow':False,'timing':'adapter execution clock; controlled competitive campaigns must run serially'}
# Existing minimal comparison's first run is the same validated native oracle.
oracle=json.loads(args.oracle.read_text())
if 'runs' in oracle:
    identity=(inspect_inputs(items,{name.replace(".","_") for name in columns}) if args.verify_input_sha256
        else {'files':[{**item, 'bytes':Path(item['url']).stat().st_size,
            'entries':sum(chunk['entries'] for chunk in chunks if chunk['file']==item['url'])}
            for item in items], 'validation_outside_timing':True,'sha256_rechecked':False})
    if not args.verify_input_sha256:
        for item,actual in zip(items,identity['files'],strict=True):
            if 'bytes' in item:assert actual['bytes']==item['bytes'],('input bytes differ',item['url'])
    records=oracle['input']['files']
    assert len(records)==len(identity['files'])
    for expected,actual in zip(records,identity['files'],strict=True):
        for key in ('url','bytes','entries'):
            assert expected[key]==actual[key],('input identity differs',key)
        if 'sha256' in actual:
            assert expected['sha256']==actual['sha256'],('input manifest sha256 differs',actual['url'])
    output['input']=identity
    oracle=oracle['runs'][0]
output['complete']=False
args.output.write_text(json.dumps(output,indent=2)+'\n')
for key,value in counts.items():assert oracle['counts'][key]==value,(key,oracle['counts'][key],value)
for key,value in bookkeeping.items():
    assert np.isclose(oracle['bookkeeping'][key],value,rtol=1e-10,atol=1e-8),(key,oracle['bookkeeping'][key],value)
output['comparison']=compare(oracle,output)
assert output['comparison']['equal'],output['comparison']
output['complete']=True
output['oracle']={'path':str(args.oracle.resolve()),'sha256':hashlib.sha256(args.oracle.read_bytes()).hexdigest(),'equal':True}
args.output.write_text(json.dumps(output,indent=2)+'\n')
print(json.dumps(output,indent=2))
