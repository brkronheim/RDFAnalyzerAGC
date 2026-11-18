#!/usr/bin/env python3
"""AGC nominal ML through released PocketCoffea's actual BaseProcessor lifecycle."""
import argparse
import importlib.metadata
import json
from pathlib import Path
import resource
import time
from common import HERE,upstream,promote_kinematics,prune_collection,CANDIDATE_SCHEMA
from benchmark_inputs import DEFAULT_CHUNKSIZE,load_inputs


def worker(args):
    started=time.perf_counter()
    import awkward as ak
    import numpy as np
    import xgboost as xgb
    from coffea import processor
    from coffea.nanoevents import NanoAODSchema
    from omegaconf import OmegaConf
    from pocket_coffea.workflows.base import BaseProcessorABC
    from pocket_coffea.utils.configurator import Configurator
    from pocket_coffea.lib.cut_definition import Cut
    from pocket_coffea.parameters.cuts import passthrough
    from pocket_coffea.lib.hist_manager import Axis,HistConf
    NanoAODSchema.warn_missing_crossrefs=False
    get_features,_=upstream(args.reference)
    contract=json.loads((HERE/'config/contract.json').read_text())
    models={}
    for fold in ('even','odd'):
        model=xgb.Booster(params={'nthread':1})
        model.load_model(args.models/f'model_{fold}.json')
        model.set_param({'nthread':1})
        models[fold]=model
    items=load_inputs(manifest=args.input_list)
    offsets={};total=0
    for item in items:
        offsets[item['url']]=total;total+=int(item.get('expected_entries',item.get('entries',0)))

    def accepted(events,**kwargs):
        return ((events.nElectronGood+events.nMuonGood)==1)&(events.nJetGood>=4)&(events.nBtagGood>=2)

    class AgcProcessor(BaseProcessorABC):
        def __init__(self,cfg):
            super().__init__(cfg)
            self.output_format['agc_candidate_rows']={}
            if args.audit_output:
                self.output_format['agc_candidates']={name:processor.column_accumulator(np.empty(0,dtype=dtype))
                    for name,dtype in (('source_entry','uint64'),('event','uint64'),('counts','int64'),('features','float32'),('scores','float32'))}

        def process_extra_before_skim(self):
            if args.audit_output:
                start=offsets[self.events.metadata['filename']]+int(self.events.metadata['entrystart'])
                self.events['agc_source_entry']=np.arange(start,start+len(self.events),dtype='uint64')
            if args.prune_records:
                for name in ('Jet','Electron','Muon'):
                    self.events[name]=prune_collection(self.events[name],name)

        def apply_object_preselection(self,variation):
            e,m,j=self.events.Electron,self.events.Muon,self.events.Jet
            self.events['ElectronGood']=e[(e.pt>30)&(abs(e.eta)<np.float32(2.1))&(e.cutBased==4)&(e.sip3d<4)]
            self.events['MuonGood']=m[(m.pt>30)&(abs(m.eta)<np.float32(2.1))&m.tightId&(m.sip3d<4)&(m.pfRelIso04_all<np.float32(.15))]
            self.events['JetGood']=j[(j.pt>30)&(abs(j.eta)<np.float32(2.4))&j.isTightLeptonVeto]

        def count_objects(self,variation):
            for collection in ('Electron','Muon','Jet'):
                self.events['n'+collection+'Good']=ak.num(self.events[collection+'Good'])
            self.events['nBtagGood']=ak.sum(self.events.JetGood.btagCSVV2>.5,axis=1)

        def define_common_variables_after_presel(self,variation):
            arrays=[promote_kinematics(self.events[name+'Good']) for name in ('Jet','Electron','Muon')]
            features,counts=get_features(*arrays,max_n_jets=6)
            features=np.ascontiguousarray(features,dtype='float32')
            counts=ak.to_numpy(counts)
            event=np.repeat(ak.to_numpy(self.events.event),counts)
            scores=np.empty(len(features),dtype='float32')
            for fold,model in models.items():
                selected=event%2==(1 if fold=='even' else 0)
                if np.any(selected):scores[selected]=model.inplace_predict(features[selected])
            # Preserve upstream first-maximum ordering.
            starts=np.cumsum(counts)-counts
            best=np.array([start+np.argmax(scores[start:start+n]) for start,n in zip(starts,counts)],dtype='int64')
            for i in range(20):self.events['agc_feature_'+str(i)]=features[best,i]
            self.output['agc_candidate_rows'][self._dataset]=len(features)
            if args.audit_output:
                self.output['agc_candidates']={name:processor.column_accumulator(value) for name,value in
                    (('source_entry',ak.to_numpy(self.events.agc_source_entry)),('event',ak.to_numpy(self.events.event)),
                     ('counts',counts),('features',features.ravel()),('scores',scores))}

    variables={name:HistConf(axes=[Axis(field='agc_feature_'+str(i),name='observable',label=name,
        bins=contract['bins'],start=contract['low'][i],stop=contract['high'][i])])
        for i,name in enumerate(contract['feature_names'])}
    cfg=Configurator(workflow=AgcProcessor,
        parameters=OmegaConf.create({'jets_calibration':{'legacy_txt_calibration':False},'default_nano_version':{'2015':1}}),
        datasets={'jsons':[]},skim=[passthrough],
        preselections=[Cut('agc_4j2b',{},accepted)],categories={'4j2b':[passthrough]},
        weights={'common':{'inclusive':[]}},weights_classes=[],calibrators=[],
        variations={'weights':{'common':{'inclusive':[]}},'shape':{'common':{'inclusive':[]}}},
        variables=variables,columns={},do_postprocessing=False)
    cfg.set_filesets_manually({'agc':{'files':[i['url'] for i in items],
        'metadata':{'sample':'ttbar','year':'2015','isMC':'True','xsec':396.87+332.97,'nano_version':1}}})
    cfg.load()
    packages={name:importlib.metadata.version(name) for name in ('pocket-coffea','coffea','awkward','vector','numpy')}
    packages['xgboost']=xgb.__version__
    ready=time.perf_counter()
    runner=processor.Runner(processor.IterativeExecutor(status=False),schema=NanoAODSchema,
                            chunksize=args.chunksize,savemetrics=True)
    result,metrics=runner(cfg.filesets,treename='Events',processor_instance=cfg.processor_instance)
    finished=time.perf_counter()
    histograms={}
    for name,by_sample in result['variables'].items():
        histogram=by_sample['ttbar']['agc'][{'cat':'4j2b','variation':'nominal'}]
        histograms[name]={'sumw':histogram.values(flow=True).tolist(),'sumw2':histogram.variances(flow=True).tolist()}
    output={'backend':'pocket','counts':{'input':int(result['cutflow']['initial']['agc']),
        'selected':int(result['cutflow']['4j2b']['agc']['ttbar']['nominal']),
        'permutation_rows':int(result['agc_candidate_rows']['agc'])},'histograms':histograms,
        'setup_s':ready-started,'execute_s':finished-ready,'cpu_s':time.process_time(),
        'peak_rss_mib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,'packages':packages,
        'metrics':{k:v for k,v in metrics.items() if isinstance(v,(int,float))},
        'bookkeeping':{'genweight_sum':float(result['sum_genweights']['agc']),
                       'genweight_sign_sum':float(result['sum_signOf_genweights']['agc'])},
        'scope':'real Configurator/BaseProcessor/HistManager; nominal common64 4j2b ML, unit weights; no calibrators or MC weight factors',
        'bookkeeping_policy':'BaseProcessor also reads/sums genWeight and sign(genWeight) before selections; normalization postprocess explicitly disabled'}
    if args.audit_output:
        import uproot
        arrays=result['agc_candidates'];counts=arrays['counts'].value
        payload={'source_entry':arrays['source_entry'].value,'event':arrays['event'].value,
            'agc_features':ak.unflatten(arrays['features'].value,counts*20),'agc_scores':ak.unflatten(arrays['scores'].value,counts)}
        with uproot.recreate(args.audit_output,compression=uproot.ZLIB(1)) as target:
            target.mktree('Events',CANDIDATE_SCHEMA)
            target['Events'].extend(payload)
    args.output.write_text(json.dumps(output,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-list',type=Path,required=True)
    parser.add_argument('--reference',type=Path,required=True)
    parser.add_argument('--models',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--chunksize',type=int,default=DEFAULT_CHUNKSIZE)
    parser.add_argument('--prune-records',action='store_true')
    parser.add_argument('--audit-output',type=Path)
    args=parser.parse_args()
    if args.chunksize<1:parser.error('positive chunk size required')
    worker(args)
