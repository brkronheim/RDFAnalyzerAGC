#!/usr/bin/env python3
"""Integrated AGC processor using the pinned upstream feature function and XGBoost."""
import argparse
import importlib.metadata
import json
from pathlib import Path
import resource
import sys
import time
if __package__:
    from .common import (
        CANDIDATE_SCHEMA, HERE, histogram_result, promote_kinematics, prune_collection, upstream,
    )
else:
    from common import (
        CANDIDATE_SCHEMA, HERE, histogram_result, promote_kinematics, prune_collection, upstream,
    )
from benchmark_inputs import DEFAULT_CHUNKSIZE,load_inputs,uproot_options


def chunk_records(metadata,entries):
    """Plain lists remain Addable throughout Coffea's add/iadd reduction."""
    return [{'entries':entries,**{key:metadata[key] for key in ('filename','entrystart','entrystop')}}]


def create_processor(args,items=None):
    """Prepare one processor/model set for independent NanoEvents partitions."""
    import awkward as ak
    import numpy as np
    from coffea import processor
    from coffea.nanoevents import NanoAODSchema
    NanoAODSchema.warn_missing_crossrefs=False
    stage = getattr(args, "stage", "integrated")
    raw_ranking = getattr(args, "raw_ranking", False)
    audit_fastforest = getattr(args, "audit_fastforest", False)
    if stage != "reco":
        get_features,config=upstream(args.reference)
    contract=json.loads((HERE/'config/contract.json').read_text())
    systematic=getattr(args,'systematics',False)
    if systematic:
        import correctionlib
        from coffea_systematics import resolution_pt
        cset=correctionlib.CorrectionSet.from_file(str(args.corrections))
        normalization=args.normalization
    models={}
    if stage in ("score", "integrated"):
        import xgboost as xgb
        for label in ('even','odd'):
            model=xgb.Booster(params={'nthread':1})
            model.load_model(args.models/f'model_{label}.json')
            model.set_param({'nthread':1})
            models[label]=model
    if items is None:items=load_inputs(manifest=args.input_list)
    offsets={};total=0
    for item in items:
        offsets[item['url']]=total
        total+=int(item.get('expected_entries',item.get('entries',0)))

    class Integrated(processor.ProcessorABC):
        def process(self,events):
            e,m=events.Electron,events.Muon
            jets=events.Jet
            if getattr(args,'prune_records',False):
                e,m,jets=[prune_collection(array,name) for array,name in ((e,'Electron'),(m,'Muon'),(jets,'Jet'))]
            e=e[(e.pt>30)&(abs(e.eta)<np.float32(2.1))&(e.cutBased==4)&(e.sip3d<4)]
            m=m[(m.pt>30)&(abs(m.eta)<np.float32(2.1))&m.tightId&(m.sip3d<4)&(m.pfRelIso04_all<np.float32(.15))]
            labels=('Nominal','pt_scale_up','pt_res_up') if systematic and args.systematic_mode not in ('weights','nominal') else ('Nominal',)
            output={'counts':{'input':len(events)},'histograms':{},'reconstruction_fills':{},
                    'chunk_entries':{str(len(events)):1}}
            metadata=events.metadata
            # Modern Coffea's generic add() turns list_accumulator into a plain
            # list on the second chunk; a third merge then calls its broken
            # mixed-type __radd__. Plain lists concatenate throughout reduction.
            output['chunks']=chunk_records(metadata,len(events))
            if getattr(args,'book_genweights',False):
                weights=ak.to_numpy(events.genWeight)
                output['bookkeeping']={'genweight_sum':float(np.sum(weights,dtype='float64')),
                                       'genweight_sign_sum':float(np.sum(np.sign(weights),dtype='float64'))}
            for label in labels:
                result=self.process_shape(events,e,m,jets,label)
                output['histograms'].update(result.pop('histograms'))
                output['counts'].update(result.pop('counts'))
                output['reconstruction_fills'].update(result.pop('reconstruction_fills'))
                output.update(result)
            return output

        def process_shape(self,events,e,m,jets,label):
            j=jets
            if label=='pt_scale_up':j=ak.with_field(j,j.pt*np.float32(1.03),'pt')
            elif label=='pt_res_up':j=ak.with_field(j,resolution_pt(j,events),'pt')
            j=j[(j.pt>30)&(abs(j.eta)<np.float32(2.4))&j.isTightLeptonVeto]
            reconstruction, fills = (self.reconstruct(j,(ak.num(e)+ak.num(m))==1,label)
                                     if getattr(args,'reconstruction',False) else ({},{}))
            if stage == "reco":
                count = {"selected":0,"permutation_rows":0} if label=="Nominal" else {}
                return {"counts":count,"histograms":reconstruction,"reconstruction_fills":fills}
            accepted=((ak.num(e)+ak.num(m))==1)&(ak.num(j)>=4)&(ak.sum(j.btagCSVV2>.5,axis=1)>=2)
            n=int(ak.sum(accepted))
            arrays=[j[accepted],e[accepted],m[accepted]]
            if args.precision=='common64':
                arrays=[promote_kinematics(a) for a in arrays]
            if n:
                features,counts=get_features(*arrays,max_n_jets=6)
                features=np.ascontiguousarray(features,dtype='float32')
                counts=ak.to_numpy(counts)
            else:
                features=np.empty((0,20),dtype='float32');counts=np.empty(0,dtype='int64')
            if models:
                event=ak.to_numpy(events.event[accepted])
                repeated=np.repeat(event,counts)
                scores=np.empty(len(features),dtype='float32')
                ranking_scores=np.empty_like(scores) if raw_ranking else scores
                for fold,model in models.items():
                    selection=repeated%2==(1 if fold=='even' else 0)
                    if np.any(selection):
                        selected_features = features[selection]
                        scores[selection] = model.inplace_predict(selected_features)
                        if raw_ranking:
                            ranking_scores[selection] = model.inplace_predict(selected_features, predict_type='margin')
            counters={'selected':n,'permutation_rows':len(features)} if label=='Nominal' else {}
            if getattr(args,'profile_stages',False) and label!='Nominal':
                counters['permutation_rows/'+label]=len(features)
            if systematic:counters['selected/'+label]=n
            if stage != "integrated":
                if label=='Nominal':
                    counters.update({"selected/"+name.split("/")[0]:n for name in fills if not name.startswith("reco/")})
                return {"counts":counters,"histograms":reconstruction,"reconstruction_fills":fills}
            weights=np.full(n,normalization if systematic else 1.,dtype='float64')
            histograms,winners=histogram_result(features,ranking_scores,counts,contract,weights)
            if label!='Nominal':histograms={label+'/'+name:value for name,value in histograms.items()}
            if systematic and label=='Nominal' and args.systematic_mode not in ('shapes','nominal'):
                for i in range(4):
                    for direction in ('up','down'):
                        weight_label=f'btag_var_{i}_{direction}'
                        pts=ak.to_numpy(j[accepted].pt[:,i]).astype('float64')
                        factor=cset['event_systematics'].evaluate('btag_var',direction,pts)
                        varied,_=histogram_result(features,ranking_scores,counts,contract,weights*factor)
                        histograms.update({weight_label+'/'+name:value for name,value in varied.items()})
                        counters['selected/'+weight_label]=n
                if getattr(args,'process','ttbar')=='wjets':
                    for direction in ('up','down'):
                        weight_label='scale_var_'+direction
                        pts=ak.to_numpy(j[accepted].pt[:,0]).astype('float64')
                        factor=cset['event_systematics'].evaluate('scale_var',direction,pts)
                        varied,_=histogram_result(features,ranking_scores,counts,contract,weights*factor)
                        histograms.update({weight_label+'/'+name:value for name,value in varied.items()})
                        counters['selected/'+weight_label]=n
            histograms.update(reconstruction)
            result={'counts':counters,'reconstruction_fills':fills,
                    'histograms':{name:{field:np.asarray(values) for field,values in payload.items()}
                                  for name,payload in histograms.items()}}
            if audit_fastforest:
                from agc_margin_audit import get_margin_audit
                result["margin_audit/" + label] = get_margin_audit(args.models).evaluate(
                    features, ranking_scores, counts, event)
            if args.audit_output:
                metadata=events.metadata
                source=offsets[metadata['filename']]+int(metadata['entrystart'])+np.flatnonzero(ak.to_numpy(accepted))
                # One row per selected event, variable-length candidates/features.
                for key,value in [('source_entry',source.astype('uint64')),('event',event),('permutation_counts',counts),
                                  ('features',features.ravel()),('scores',scores)]:
                    result[label+'/'+key]=processor.column_accumulator(value)
            return result

        def reconstruct(self,jets,one_lepton,label):
            histograms={}
            fills={}
            tags=ak.sum(jets.btagCSVV2>.5,axis=1)
            for region in ('4j1b','4j2b'):
                accepted=one_lepton&(ak.num(jets)>=4)&((tags==1) if region=='4j1b' else (tags>=2))
                j=jets[accepted]
                if args.precision=='common64':j=promote_kinematics(j)
                if region=='4j1b':values=ak.to_numpy(ak.sum(j.pt,axis=-1))
                elif len(j):
                    tri=ak.combinations(j,3,fields=['j1','j2','j3'])
                    tri=tri[np.maximum(tri.j1.btagCSVV2,np.maximum(tri.j2.btagCSVV2,tri.j3.btagCSVV2))>.5]
                    p4=tri.j1+tri.j2+tri.j3
                    values=ak.to_numpy(ak.flatten(p4[ak.argmax(p4.pt,axis=1,keepdims=True)].mass))
                else:values=np.empty(0,dtype='float64')
                indices=np.searchsorted(np.linspace(50,550,26),values,side='right')
                nominal=np.full(len(values),normalization if systematic else 1.,dtype='float64')
                weights={label:nominal}
                if systematic and label=='Nominal' and args.systematic_mode not in ('shapes','nominal'):
                    for i in range(4):
                        for direction in ('up','down'):
                            factor=cset['event_systematics'].evaluate('btag_var',direction,ak.to_numpy(j.pt[:,i]).astype('float64'))
                            weights[f'btag_var_{i}_{direction}']=nominal*factor
                    if getattr(args,'process','ttbar')=='wjets':
                        for direction in ('up','down'):
                            factor=cset['event_systematics'].evaluate('scale_var',direction,ak.to_numpy(j.pt[:,0]).astype('float64'))
                            weights['scale_var_'+direction]=nominal*factor
                for variation,weight in weights.items():
                    key='reco/'+region if variation=='Nominal' else variation+'/reco/'+region
                    histograms[key]={'sumw':np.bincount(indices,weights=weight,minlength=27),
                                     'sumw2':np.bincount(indices,weights=weight*weight,minlength=27)}
                    fills[key]=len(indices)
            return histograms,fills
        def postprocess(self,accumulator):return accumulator

    return Integrated()


def worker(args):
    start=time.perf_counter()
    systematic=args.systematics
    import awkward as ak
    from coffea import processor
    from coffea.nanoevents import NanoAODSchema
    NanoAODSchema.warn_missing_crossrefs=False
    items=load_inputs(manifest=args.input_list)
    implementation=create_processor(args,items)
    packages={name:importlib.metadata.version(name) for name in ('coffea','awkward','vector','numpy')}
    try:
        packages['xgboost']=importlib.metadata.version('xgboost-cpu')
    except importlib.metadata.PackageNotFoundError:
        packages['xgboost']=importlib.metadata.version('xgboost')
    ready=time.perf_counter()
    runner=processor.Runner(processor.IterativeExecutor(status=False),schema=NanoAODSchema,
                            chunksize=args.chunksize,savemetrics=True)
    if packages['coffea'].startswith('0.'):
        result,metrics=runner({'agc':[i['url'] for i in items]},treename='Events',processor_instance=implementation)
    else:
        result,metrics=runner({'agc':[i['url'] for i in items]},implementation,treename='Events',
                              uproot_options=uproot_options(items[0]['url']))
    finished=time.perf_counter()
    output={'backend':'coffea','counts':result['counts'],'reconstruction_fills':result['reconstruction_fills'],
            'histograms':{name:{k:v.tolist() for k,v in values.items()} for name,values in result['histograms'].items()},
            'chunk_entries':result['chunk_entries'],'chunks':list(result['chunks']),'setup_s':ready-start,'execute_s':finished-ready,
            'cpu_s':time.process_time(),'peak_rss_mib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
            'precision':args.precision,
            'ranking':'raw-margin' if args.raw_ranking else 'probability',
            'metrics':{k:v for k,v in metrics.items() if isinstance(v,(float,int))},
            'packages':packages}
    if 'bookkeeping' in result:output['bookkeeping']=result['bookkeeping']
    if args.audit_fastforest:
        output["margin_audit"] = {key.split("/", 1)[1]: value for key, value in result.items()
                                  if key.startswith("margin_audit/")}
    if args.audit_output:
        import uproot
        with uproot.recreate(args.audit_output,compression=uproot.ZLIB(1)) as target:
            for label in (('Nominal','pt_scale_up','pt_res_up') if systematic and args.systematic_mode not in ('weights','nominal') else ('Nominal',)):
                counts=result[label+'/permutation_counts'].value
                payload={'source_entry':result[label+'/source_entry'].value,'event':result[label+'/event'].value,
                         'agc_features':ak.unflatten(result[label+'/features'].value,counts*20),
                         'agc_scores':ak.unflatten(result[label+'/scores'].value,counts)}
                name='Events' if label=='Nominal' else 'Events_'+label
                target.mktree(name,CANDIDATE_SCHEMA)
                target[name].extend(payload)
    args.output.write_text(json.dumps(output,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-list',type=Path,required=True)
    parser.add_argument('--reference',type=Path,required=True)
    parser.add_argument('--models',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--chunksize',type=int,default=DEFAULT_CHUNKSIZE)
    parser.add_argument('--precision',choices=('common64','original32'),default='common64')
    parser.add_argument('--audit-output',type=Path)
    parser.add_argument('--raw-ranking',action='store_true',
                        help='rank candidates by XGBoost margin while retaining probability scores')
    parser.add_argument('--audit-fastforest',action='store_true')
    parser.add_argument('--stage',choices=('reco','features','score','integrated'),default='integrated')
    parser.add_argument('--profile-stages',action='store_true')
    parser.add_argument('--systematics',action='store_true')
    parser.add_argument('--systematic-mode',choices=('all','shapes','weights','nominal'),default='all')
    parser.add_argument('--process',default='ttbar')
    parser.add_argument('--reconstruction',action='store_true')
    parser.add_argument('--normalization',type=float,default=1.)
    parser.add_argument('--corrections',type=Path)
    parser.add_argument('--book-genweights',action='store_true')
    parser.add_argument('--prune-records',action='store_true')
    args=parser.parse_args()
    if args.audit_fastforest and not (args.raw_ranking and args.stage == 'integrated'):
        parser.error('the FastForest audit requires integrated raw ranking')
    if args.chunksize<1:parser.error('positive chunk size required')
    if args.stage!="integrated" and args.audit_output:parser.error("row export requires the integrated stage")
    worker(args)
