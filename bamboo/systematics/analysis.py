#!/usr/bin/env python3
"""Bamboo1.1.0 automatic weight/pT nuisances; 4j1b HT only. Plan by default."""
import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path
import time

from contract import COUNT_KEYS, HIST_KEYS, LABELS, contract_sha256, specification


def define_plot(t,no_selection):
    from bamboo import treefunctions as op
    from bamboo.plots import Plot,EquidistantBinning
    electrons=op.select(t.Electron,lambda el:op.AND(el.pt>30.,op.abs(el.eta)<op.c_float(2.1,typeName='float'),el.cutBased==4,el.sip3d<4.))
    muons=op.select(t.Muon,lambda mu:op.AND(mu.pt>30.,op.abs(mu.eta)<op.c_float(2.1,typeName='float'),mu.tightId,mu.sip3d<4.,mu.pfRelIso04_all<op.c_float(.15,typeName='float')))
    # Bamboo1.1.0 needs an explicit nominal weight before shape-dependent cuts;
    # otherwise a later weighted child finds only varied parent-weight entries.
    lepton=no_selection.refine('lepton',cut=op.rng_len(electrons)+op.rng_len(muons)==1,
                               weight=op.c_float(1.,typeName='double'))
    def pt(jet):
        return op.systematic(jet.pt,pt_scale_up=jet.pt*op.c_float(1.03,typeName='float'))
    def quality(jet,jet_pt):
        return op.AND(jet_pt>30.,op.abs(jet.eta)<op.c_float(2.4,typeName='float'),(jet.jetId&4)!=0)
    jets=op.select(t.Jet,lambda jet:quality(jet,pt(jet)))
    tags=op.select(jets,lambda jet:jet.btagCSVV2>.5)
    accepted=lepton.refine('4j1b',cut=op.AND(op.rng_len(jets)>=4,op.rng_len(tags)==1))
    # Nominal first-four inputs are intentionally independent of the pT shape.
    # Indexed factors are attached only AFTER the >=4 nominal-jet guard.
    nominal_jets=op.select(t.Jet,lambda jet:quality(jet,jet.pt))
    alternatives={f'btag_var_{i}_{direction}':op.c_float(1.,typeName='double')+
        sign*op.c_float(.075,typeName='double')*op.static_cast('double',nominal_jets[i].pt)/op.c_float(50.,typeName='double')
        for i in range(4) for direction,sign in (('up',1),('down',-1))}
    weighted=accepted.refine('weighted',weight=op.systematic(op.c_float(1.,typeName='double'),**alternatives))
    ht=op.rng_sum(jets,lambda jet:op.static_cast('double',pt(jet)),start=op.c_float(0.,typeName='double'))
    return Plot.make1D('ht',ht,weighted,EquidistantBinning(25,50.,550.))


def run(args):
    started=time.perf_counter()
    if importlib.metadata.version('bamboo-hep')!='1.1.0':raise ValueError('pinned bamboo-hep1.1.0 required')
    import bamboo
    if bamboo.__version__!='1.1.0':raise ValueError('Bamboo module/distribution version mismatch')
    from bamboo.root import gbl
    from bamboo.treedecorators import decorateNanoAOD,NanoAODDescription
    from bamboo.dataframebackend import getBackend,makeHistoName
    gbl.gROOT.SetBatch(True);gbl.ROOT.DisableImplicitMT()
    manifest=json.loads(args.input_list.read_text());files=manifest['files'] if isinstance(manifest,dict) else manifest
    urls=[item['url'] if isinstance(item,dict) else item for item in files]
    if not urls or any(not isinstance(url,str) or not url for url in urls):raise ValueError('nonempty ordered input manifest required')
    chain=gbl.TChain('Events')
    for url in urls:
        if chain.Add(url)==0:raise ValueError('input could not be added: '+url)
    tree=decorateNanoAOD(chain,NanoAODDescription(collections=['nElectron','nMuon','nJet']))
    backend,no_selection=getBackend(tree,name='dataframe')
    if type(backend).__name__!='DataframeBackend':raise ValueError('unexpected Bamboo backend')
    plot=define_plot(tree,no_selection);backend.buildGraph([plot])
    selected=backend.selDFs['4j1b'].fdnd
    if 'pt_scale_up' not in selected.var:raise ValueError('Bamboo failed to create acceptance-changing shape branch')
    if set(backend.allSysts)!=set(LABELS[1:]):raise ValueError('automatic variation inventory differs from contract')
    counts={'input':backend.rootDF.Count(),'4j1b/nominal':selected.df.Count(),
            '4j1b/pt_scale_up':selected.var['pt_scale_up'].df.Count()}
    gen=backend.rootDF.Define('agc_genweight','double(genWeight)').Sum['double']('agc_genweight')
    signs=backend.rootDF.Define('agc_sign','double((genWeight>0)-(genWeight<0))').Sum['double']('agc_sign')
    if backend.rootDF.GetNRuns()!=0:raise ValueError('unexpected setup event loop')
    ready=time.perf_counter();backend.runGraph();executed=time.perf_counter()
    histograms={str(hist.GetName()):hist for hist in backend.getResults(plot)}
    expected={makeHistoName(plot,variation=label):'4j1b/'+label for label in LABELS}
    if set(histograms)!=set(expected):raise ValueError('unexpected/missing systematic histogram output')
    result=dict(schema='agc-4j1b-systematics-result-v1',contract_sha256=contract_sha256(),backend='bamboo-dataframe',
        bamboo_version=bamboo.__version__,counts={name:int(action.GetValue()) for name,action in counts.items()},
        bookkeeping=dict(genweight_sum=float(gen.GetValue()),genweight_sign_sum=float(signs.GetValue())),
        histograms={expected[name]:dict(sumw=[float(hist.GetBinContent(i)) for i in range(27)],
            sumw2=[float(hist.GetBinError(i))**2 for i in range(27)]) for name,hist in histograms.items()},
        event_loops=int(backend.rootDF.GetNRuns()),setup_s=ready-started,execute_s=executed-ready,
        input_manifest_sha256=hashlib.sha256(args.input_list.read_bytes()).hexdigest(),input_urls=urls,
        input_identity_scope='manifest identity only; dataset bytes/hashes require independent preflight',
        scope='unaccepted source candidate: Bamboo automatic nuisances; no compiled backend, trijet, resolution, correctionlib or ML')
    if result['event_loops']!=1:raise ValueError('expected one event loop')
    with args.output.open('x') as stream:json.dump(result,stream,indent=2);stream.write('\n')


def main():
    parser=argparse.ArgumentParser(allow_abbrev=False,description=__doc__)
    parser.add_argument('--input-list',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--run',action='store_true')
    args=parser.parse_args()
    if not args.run:
        print(json.dumps(dict(scope='source plan only; no Bamboo/ROOT import or data access',contract=specification(),
            input_list=str(args.input_list),output=str(args.output),native_correctness_accepted=False),indent=2));return
    if args.output.exists():raise FileExistsError(args.output)
    run(args)


if __name__=='__main__':main()
