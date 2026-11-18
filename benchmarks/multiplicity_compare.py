#!/usr/bin/env python3
"""Synthetic object tails with fixed leading jets and capped ML/uncapped trijets."""
import argparse
import json
import math
import os
from pathlib import Path
import sys

from agc_compare import ANALYSIS,digest,compare
from benchmark_inputs import DEFAULT_CHUNKSIZE
from process_metrics import run_monitored


def generate(directory,entries,multiplicities):
    import awkward as ak
    import numpy as np
    import uproot
    rng=np.random.default_rng(1741);maximum=max(multiplicities)
    shape=(entries,maximum)
    jets={'pt':rng.uniform(35,180,shape).astype('float32'),
          'eta':rng.uniform(-1.8,1.8,shape).astype('float32'),
          'phi':rng.uniform(-np.pi,np.pi,shape).astype('float32'),
          'mass':rng.uniform(2,20,shape).astype('float32'),
          'qgl':rng.uniform(.05,.95,shape).astype('float32'),
          'jetId':np.full(shape,6,dtype='int32'),'btagCSVV2':np.full(shape,.1,dtype='float32')}
    jets['btagCSVV2'][:,0]=.9;jets['btagCSVV2'][:,1]=np.where(np.arange(entries)%4==0,.1,.9)
    electron={name:ak.from_regular(np.full((entries,1),value,dtype=dtype)) for name,value,dtype in
              [('pt',45.,'float32'),('eta',.2,'float32'),('phi',.4,'float32'),('mass',.000511,'float32'),
               ('charge',-1,'int32'),('cutBased',4,'int32'),('sip3d',0.,'float32')]}
    muon={name:ak.unflatten(np.empty(0,dtype=dtype),np.zeros(entries,dtype='int64')) for name,dtype in
          [('pt','float32'),('eta','float32'),('phi','float32'),('mass','float32'),('charge','int32'),
           ('tightId','bool'),('sip3d','float32'),('pfRelIso04_all','float32')]}
    manifests={}
    for count in multiplicities:
        payload={'Jet':ak.zip({name:ak.from_regular(array[:,:count].copy()) for name,array in jets.items()}),
                 'Electron':ak.zip(electron),'Muon':ak.zip(muon),'event':np.arange(entries,dtype='uint64'),
                 'run':np.ones(entries,dtype='uint32'),'luminosityBlock':np.ones(entries,dtype='uint32')}
        source=directory/f'jets{count}.root'
        with uproot.recreate(source) as target:
            target.mktree('Events',{name:value.type.content if isinstance(value,ak.Array) else value.dtype for name,value in payload.items()})
            target['Events'].extend(payload)
        manifest=directory/f'jets{count}.json';manifest.write_text(json.dumps([{'url':str(source),'expected_entries':entries}]))
        manifests[count]=manifest
    return manifests


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime',type=Path,required=True,help='completed integrated comparison runtime supporting reconstruction')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--python',type=Path,default=Path(sys.executable))
    parser.add_argument('--reference',type=Path, required=True)
    parser.add_argument('--models',type=Path, required=True)
    parser.add_argument('--jets',nargs='+',type=int,default=[4,6,12,24,32])
    parser.add_argument('--events',type=int,default=512)
    parser.add_argument('--repeats',type=int,default=3)
    parser.add_argument('--cpu',default=str(min(os.sched_getaffinity(0))))
    parser.add_argument('--max-rss-mib',type=float,default=2560.)
    args=parser.parse_args()
    if args.events<4 or args.repeats<1 or len(set(args.jets))!=len(args.jets) or any(jet<4 for jet in args.jets):
        parser.error('at least4events, positive repeats and unique multiplicities >=4 required')
    args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
    inputs=args.output/'inputs';inputs.mkdir();manifests=generate(inputs,args.events,args.jets)
    info={'complete':False,'scope':'synthetic diagnostic, not pileup simulation or a larger independent physics sample; identical leading jets and leptons across multiplicities; uncapped tagged trijet reconstruction plus capped-six-jet ML',
        'source_sha256':digest(Path(__file__)),'events_per_case':args.events,'coffea_requested_chunksize':DEFAULT_CHUNKSIZE,
        'max_sampled_case_tree_rss_mib':args.max_rss_mib,'cases':[]}
    report=args.output/'results.json';report.write_text(json.dumps(info,indent=2));reference=None
    for count,manifest in manifests.items():
        directory=args.output/f'jets{count}';logs=args.output/f'jets{count}-launch';logs.mkdir()
        command=[str(args.python.absolute()),str(ANALYSIS/'integrated/compare.py'),'--input-list',str(manifest),
            '--runtime-source',str(args.runtime.absolute()),'--output',str(directory),'--python',str(args.python.absolute()),
            '--reference',str(args.reference.absolute()),'--models',str(args.models.absolute()),
            '--reconstruction','--share-matrix','--prune-records','--repeats',str(args.repeats),'--cpu',args.cpu,
            '--chunksize',str(DEFAULT_CHUNKSIZE)]
        try:run_monitored(command,logs,os.environ.copy(),1800,cpu_list=args.cpu,max_rss_mib=args.max_rss_mib)
        except Exception as error:
            info['failure']={'jets':count,'error':str(error),'logs':str(logs)}
            report.write_text(json.dumps(info,indent=2));raise
        result=json.loads((directory/'results.json').read_text())
        if not result['complete']:raise ValueError('incomplete multiplicity comparison')
        # From six jets onwards only reconstruction sees the extra objects.
        # The same leading six/lepton inputs must retain all ML histograms.
        oracle=next(run for run in result['runs'] if run['backend']=='coffea')
        if count>=6:
            physics={**oracle,'histograms':{name:value for name,value in oracle['histograms'].items() if not name.startswith('reco/')}}
            if reference is None:reference=physics
            elif not compare(reference,physics)['equal']:raise ValueError('capped ML outputs changed when adding only trailing jets')
        info['cases'].append({'jets':count,'all_trijet_combinations_per_event':math.comb(count,3),
            'results':str(directory/'results.json'),'medians':result['medians'],'command':command})
        report.write_text(json.dumps(info,indent=2));print(f'{count}jets: outputs match',flush=True)
    info['complete']=True;report.write_text(json.dumps(info,indent=2))


if __name__=='__main__':main()
