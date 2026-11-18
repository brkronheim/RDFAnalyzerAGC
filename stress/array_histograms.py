#!/usr/bin/env python3
"""Same synthetic cells/flows/signed variations through Coffea Hist storage."""
import argparse
import json
from pathlib import Path
import time
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from benchmark_inputs import DEFAULT_CHUNKSIZE,uproot_options


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();started=time.perf_counter()
    import awkward as ak
    import hist
    import numpy as np
    from coffea import processor
    from coffea.nanoevents import BaseSchema
    cfg=json.loads(args.config.read_text());bins,regions,categories,active,weights,shapes=[cfg[key] for key in ('bins','regions','categories','active','weights','shapes')]
    labels=['Nominal']+[f'weight{i}{direction}' for i in range(weights) for direction in ('Up','Down')]+[f'shape{i}' for i in range(shapes)]
    class Workload(processor.ProcessorABC):
        def process(self,events):
            entry=ak.to_numpy(events.entry);coordinate=entry%active
            observable=np.where(entry%97==0,-1.,np.where(entry%101==0,bins+1.,coordinate%bins+.5)).astype('float32')
            region=(coordinate//bins%regions).astype('float32')+.5
            category=(coordinate//(bins*regions)%categories).astype('float32')+.5
            nominal=np.where(entry%3==0,-1.,1.).astype('float32')
            h=hist.Hist(hist.axis.StrCategory(labels,name='systematic'),hist.axis.Regular(regions,0,regions,name='region'),
                hist.axis.Regular(categories,0,categories,name='category'),hist.axis.Regular(bins,0,bins,name='observable'),storage=hist.storage.Weight())
            h.fill(systematic='Nominal',region=region,category=category,observable=observable,weight=nominal)
            for i in range(weights):
                for direction,sign in (('Up',1),('Down',-1)):
                    h.fill(systematic=f'weight{i}{direction}',region=region,category=category,observable=observable,
                           weight=nominal*np.float32(1+sign*(i+1)/16))
            for i in range(shapes):h.fill(systematic=f'shape{i}',region=region,category=category,observable=observable+np.float32(i+1),weight=nominal)
            return {'input':len(entry),'hist':h}
        def postprocess(self,result):return result
    ready=time.perf_counter();runner=processor.Runner(processor.IterativeExecutor(status=False),schema=BaseSchema,
        chunksize=DEFAULT_CHUNKSIZE,savemetrics=True)
    result,metrics=runner({'stress':[cfg['file']]},Workload(),treename='Events',uproot_options=uproot_options(cfg['file']))
    executed=time.perf_counter();h=result['hist'];values=h.values(flow=True);variances=h.variances(flow=True)
    cells={}
    for systematic,r,c,o in zip(*np.nonzero(variances)):
        cells[f'{labels[systematic]}/{r-1}/{c-1}/{o}']=[float(values[systematic,r,c,o]),float(variances[systematic,r,c,o])]
    args.output.write_text(json.dumps({'input':result['input'],'cells':cells,'setup_s':ready-started,'execute_s':executed-ready,
        'systematic_slices':len(labels),'metrics':{key:value for key,value in metrics.items() if isinstance(value,(float,int))}},indent=2))


if __name__=='__main__':main()
