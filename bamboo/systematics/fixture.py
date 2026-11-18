#!/usr/bin/env python3
"""Write the tiny common unsigned-counter NanoAOD fixture. Native step, opt-in."""
import argparse
from array import array
import hashlib
import json
from pathlib import Path
from contract import fixture_events,oracle

# ROOT leaf codes: l=ULong64_t, i=UInt_t; NanoAODSchema requires these IDs.
EVENT_ID_BRANCHES={'event':('Q','l'),'run':('I','i'),'luminosityBlock':('I','i')}


def event_ids(index):
    if type(index) is not int or index<0:raise ValueError('nonnegative integer row index required')
    return dict(event=index+1,run=1,luminosityBlock=1)


def main():
    parser=argparse.ArgumentParser(allow_abbrev=False,description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--write-root',action='store_true',help='explicit native step; default prints the plan')
    args=parser.parse_args()
    if not args.write_root:
        print(json.dumps(dict(scope='plan only; no ROOT import',events=len(fixture_events()),output=str(args.output)),indent=2));return
    import ROOT
    args.output.mkdir(parents=True,exist_ok=False)
    events=fixture_events();path=args.output/'edges.root'
    handle=ROOT.TFile(str(path),'RECREATE');tree=ROOT.TTree('Events','Shared4j1b weight/shape migration fixture')
    buffers={'genWeight':array('f',[0.])};tree.Branch('genWeight',buffers['genWeight'],'genWeight/F')
    for name,(dtype,leaf_code) in EVENT_ID_BRANCHES.items():
        buffers[name]=array(dtype,[0]);tree.Branch(name,buffers[name],name+'/'+leaf_code)
    # Standard NanoAOD vector/candidate behavior validates these schema fields
    # even though the HT slice never evaluates geometry or charge. Jet charge
    # is supplied by NanoAODSchema itself. Do not weaken the production schema
    # merely to accommodate a synthetic fixture.
    layouts={'Electron':dict(pt='f',eta='f',phi='f',mass='f',charge='i',cutBased='i',sip3d='f'),
        'Muon':dict(pt='f',eta='f',phi='f',mass='f',charge='i',tightId='b',sip3d='f',pfRelIso04_all='f'),
        'Jet':dict(pt='f',eta='f',phi='f',mass='f',jetId='i',btagCSVV2='f')}
    leaf={'f':'F','i':'I','b':'O'}
    for collection,fields in layouts.items():
        counter='n'+collection;buffers[counter]=array('I',[0]);tree.Branch(counter,buffers[counter],counter+'/i')
        for field,dtype in fields.items():
            name=collection+'_'+field;buffers[name]=array(dtype,[0]*8)
            tree.Branch(name,buffers[name],f'{name}[{counter}]/{leaf[dtype]}')
    for index,event in enumerate(events):
        for name,value in event_ids(index).items():buffers[name][0]=value
        buffers['genWeight'][0]=event['genWeight']
        for collection,fields in layouts.items():
            buffers['n'+collection][0]=len(event[collection])
            for index,obj in enumerate(event[collection]):
                for field in fields:
                    value=obj.get(field,0) if field in ('phi','mass','charge') else obj[field]
                    buffers[collection+'_'+field][index]=value
        tree.Fill()
    tree.Write();handle.Close()
    manifest=dict(files=[dict(url=str(path.resolve()),entries=len(events),bytes=path.stat().st_size,sha256=hashlib.sha256(path.read_bytes()).hexdigest())])
    manifest_path=args.output/'inputs.json';manifest_path.write_text(json.dumps(manifest,indent=2)+'\n')
    reference=oracle(events);reference.update(input_manifest_sha256=hashlib.sha256(manifest_path.read_bytes()).hexdigest(),input_urls=[str(path.resolve())])
    (args.output/'oracle.json').write_text(json.dumps(reference,indent=2)+'\n')
    (args.output/'events.json').write_text(json.dumps(events,indent=2)+'\n')


if __name__=='__main__':main()
