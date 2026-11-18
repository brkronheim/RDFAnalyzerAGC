#!/usr/bin/env python3
"""Matched nominal HT through real Coffea and PocketCoffea processing lifecycles."""
import argparse
import importlib.metadata
import json
from pathlib import Path
import time
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from benchmark_inputs import DEFAULT_CHUNKSIZE,load_inputs,uproot_options


def prepare_double_bookkeeping(events):
    """Let PocketCoffea's own reductions and chunk accumulator use float64.

    Its metadata hook runs before the BaseProcessor generator-weight sums.
    Promoting only the exported total would leave earlier float32 rounding.
    """
    import awkward as ak
    events['genWeight'] = ak.values_astype(events.genWeight, 'float64')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-list',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--chunksize',type=int,default=DEFAULT_CHUNKSIZE)
    parser.add_argument('--pocket',action='store_true');args=parser.parse_args();started=time.perf_counter()
    import awkward as ak
    import numpy as np
    import hist
    from coffea import processor
    from coffea.nanoevents import NanoAODSchema
    NanoAODSchema.warn_missing_crossrefs=False

    def selected_objects(events):
        e,m,j=events.Electron,events.Muon,events.Jet
        e=e[(e.pt>30)&(abs(e.eta)<np.float32(2.1))&(e.cutBased==4)&(e.sip3d<4)]
        m=m[(m.pt>30)&(abs(m.eta)<np.float32(2.1))&m.tightId&(m.sip3d<4)&(m.pfRelIso04_all<np.float32(.15))]
        # Explicit minimal Jet record prevents legacy carry materialization of
        # unrelated taggers, masses and associations. Both array adapters use it.
        j=ak.zip({name:j[name] for name in ('pt','eta','btagCSVV2','jetId')})
        j=j[(j.pt>30)&(abs(j.eta)<np.float32(2.4))&((j.jetId&4)!=0)]
        return e,m,j

    items=load_inputs(manifest=args.input_list)
    class Plain(processor.ProcessorABC):
        def process(self,events):
            e,m,j=selected_objects(events)
            mask=((ak.num(e)+ak.num(m))==1)&(ak.num(j)>=4)&(ak.sum(j.btagCSVV2>.5,axis=1)==1)
            h=hist.Hist.new.Reg(25,50,550,name='ht').Weight()
            ht=ak.to_numpy(ak.sum(ak.values_astype(j.pt[mask],'float64'),axis=1))
            h.fill(ht=ht,weight=np.ones(len(ht)))
            weights=ak.to_numpy(events.genWeight)
            return {'counts':{'input':len(events),'selected':len(ht)},'hist':h,
                'bookkeeping':{'genweight_sum':float(np.sum(weights,dtype='float64')),
                               'genweight_sign_sum':float(np.sum(np.sign(weights),dtype='float64'))},
                'chunk_entries':{str(len(events)):1}}
        def postprocess(self,result):return result
    if args.pocket:
        from omegaconf import OmegaConf
        from pocket_coffea.workflows.base import BaseProcessorABC
        from pocket_coffea.utils.configurator import Configurator
        from pocket_coffea.lib.cut_definition import Cut
        from pocket_coffea.parameters.cuts import passthrough
        from pocket_coffea.lib.hist_manager import Axis,HistConf
        def accepted(events,**kwargs):return ((events.nElectronGood+events.nMuonGood)==1)&(events.nJetGood>=4)&(events.nBtagGood==1)
        class Pocket(BaseProcessorABC):
            def load_metadata_extra(self):
                super().load_metadata_extra()
                prepare_double_bookkeeping(self.events)
            def apply_object_preselection(self,variation):
                e,m,j=selected_objects(self.events)
                for name,value in (('Electron',e),('Muon',m),('Jet',j)):self.events[name+'Good']=value
            def count_objects(self,variation):
                for name in ('Electron','Muon','Jet'):self.events['n'+name+'Good']=ak.num(self.events[name+'Good'])
                self.events['nBtagGood']=ak.sum(self.events.JetGood.btagCSVV2>.5,axis=1)
            def define_common_variables_after_presel(self,variation):
                self.events['ht']=ak.sum(ak.values_astype(self.events.JetGood.pt,'float64'),axis=1)
        cfg=Configurator(workflow=Pocket,parameters=OmegaConf.create({'jets_calibration':{'legacy_txt_calibration':False},'default_nano_version':{'2015':1}}),
            datasets={'jsons':[]},skim=[passthrough],preselections=[Cut('agc_4j1b',{},accepted)],categories={'4j1b':[passthrough]},
            weights={'common':{'inclusive':[]}},weights_classes=[],calibrators=[],
            variations={'weights':{'common':{'inclusive':[]}},'shape':{'common':{'inclusive':[]}}},
            variables={'ht':HistConf(axes=[Axis(field='ht',name='observable',bins=25,start=50,stop=550,label='HT')])},columns={},do_postprocessing=False)
        cfg.set_filesets_manually({'agc':{'files':[item['url'] for item in items],
            'metadata':{'sample':'ttbar','year':'2015','isMC':'True','xsec':396.87+332.97,'nano_version':1}}})
        cfg.load();implementation=cfg.processor_instance;fileset=cfg.filesets
    else:implementation=Plain();fileset={'agc':[item['url'] for item in items]}
    versions={name:importlib.metadata.version(name) for name in ('coffea','awkward','numpy')}
    if args.pocket:versions['pocket-coffea']=importlib.metadata.version('pocket-coffea')
    ready=time.perf_counter();runner=processor.Runner(processor.IterativeExecutor(status=False),schema=NanoAODSchema,chunksize=args.chunksize,savemetrics=True)
    if versions['coffea'].startswith('0.'):
        result,metrics=runner(fileset,treename='Events',processor_instance=implementation)
    else:result,metrics=runner(fileset,implementation,treename='Events',uproot_options=uproot_options(items[0]['url']))
    end=time.perf_counter()
    if args.pocket:
        h=result['variables']['ht']['ttbar']['agc'][{'cat':'4j1b','variation':'nominal'}]
        counts={'input':int(result['cutflow']['initial']['agc']),'selected':int(result['cutflow']['4j1b']['agc']['ttbar']['nominal'])}
        bookkeeping={'genweight_sum':float(result['sum_genweights']['agc']),'genweight_sign_sum':float(result['sum_signOf_genweights']['agc'])}
    else:h=result['hist'];counts=result['counts'];bookkeeping=result['bookkeeping']
    output={'counts':counts,'histograms':{'ht':{'sumw':h.values(flow=True).tolist(),'sumw2':h.variances(flow=True).tolist()}},
        'bookkeeping':bookkeeping,'setup_s':ready-started,'execute_s':end-ready,'packages':versions,
        'metrics':{key:value for key,value in metrics.items() if isinstance(value,(int,float))}}
    if 'chunk_entries' in result:output['chunk_entries']=result['chunk_entries']
    if args.pocket:
        output['bookkeeping_policy']='genWeight promoted to float64 before BaseProcessor reductions and cross-chunk accumulation'
    args.output.write_text(json.dumps(output,indent=2))


if __name__=='__main__':main()
