#!/usr/bin/env python3
"""Freeze the exact five-repository historical AGC/ColumnFlow closure, without setup."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

COMPONENTS = {
    '.': ('columnflow/agc_cms_ttbar', '9659c4ac888a62424bc96ce84dfaf0418b62b6ba'),
    'modules/columnflow': ('columnflow/columnflow', '5bec45638903fa8ace2aa0a7d9317dc6c4662a88'),
    'modules/analysis-grand-challenge': ('iris-hep/analysis-grand-challenge', 'be91d2c80225b7a91ce6b153591f8605167bf555'),
    'modules/columnflow/modules/law': ('riga/law', 'b0fca8fd30c29fe573bc838258f71c9c22bc40cb'),
    'modules/columnflow/modules/order': ('riga/order', '12eedf2d5d72afc85c780e638275e81036df4efe'),
}

def freeze(source, output):
    output.mkdir(parents=True, exist_ok=False)
    records=[]
    for relative,(repo,commit) in COMPONENTS.items():
        directory=source/relative
        actual=subprocess.check_output(['git','-C',str(directory),'rev-parse','HEAD'],text=True).strip()
        if actual!=commit:raise ValueError((relative,actual,commit))
        status=subprocess.check_output(['git','-C',str(directory),'status','--porcelain','--untracked-files=no'],text=True)
        if status:raise ValueError('reference tracked sources changed: '+relative+'\n'+status)
        archive=output/(repo.replace('/','__')+'.tar')
        with archive.open('wb') as stream:
            subprocess.run(['git','-C',str(directory),'archive','--format=tar',commit],stdout=stream,check=True)
        tree=subprocess.check_output(['git','-C',str(directory),'ls-tree','-r',commit],text=True)
        (output/(repo.replace('/','__')+'.tree')).write_text(tree)
        records.append({'repository':'https://github.com/'+repo,'path':relative,'commit':commit,
            'tree':subprocess.check_output(['git','-C',str(directory),'rev-parse','HEAD^{tree}'],text=True).strip(),
            'archive':archive.name,'bytes':archive.stat().st_size,'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),
            'gitlinks':[line for line in tree.splitlines() if line.startswith('160000 ')]})
    result={'format':'columnflow-agc-source-lock-v1','components':records,
        'setup_scripts_executed':False,
        'transport_note':'AGC SSH URL overridden in local Git config to HTTPS only; .gitmodules unchanged'}
    (output/'manifest.json').write_text(json.dumps(result,indent=2)+'\n')
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();print(json.dumps(freeze(args.source,args.output),indent=2))
