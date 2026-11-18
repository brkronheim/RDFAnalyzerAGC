#!/usr/bin/env python3
"""Read pinned installed source without importing Bamboo, ROOT or native modules."""
import argparse
import ast
import hashlib
import json
from pathlib import Path


def inspect(package,reference):
    expected=json.loads(reference.read_text())['bamboo']
    if expected['version']!='1.1.0':raise ValueError('recorded runtime version differs')
    files=('treefunctions.py','plots.py','dataframebackend.py','treeoperations.py','treedecorators.py')
    hashes={name:hashlib.sha256((package/name).read_bytes()).hexdigest() for name in files}
    if any(value!=expected['installed_file_sha256'][name] for name,value in hashes.items()):raise ValueError('installed source differs from pinned accepted package')
    texts={name:(package/name).read_text() for name in files}
    trees={name:ast.parse(text) for name,text in texts.items()}
    def definitions(file):return {node.name for node in ast.walk(trees[file]) if isinstance(node,(ast.FunctionDef,ast.ClassDef))}
    required={'treefunctions.py':{'systematic','c_float','static_cast','select','rng_sum','rng_len'},
              'plots.py':{'Plot','Selection','refine','make1D'},
              'dataframebackend.py':{'getBackend','makeHistoName','DataframeBackend','getResults','addSelection','addPlot'}}
    for file,names in required.items():
        if not names<=definitions(file):raise ValueError('required pinned API definitions missing: '+file)
    return dict(scope='installed-source identity/API inspection only; no Bamboo/ROOT import or execution',
        source_api_matches=True,native_correctness_accepted=False,accepted_for_timing=False,
        package_root=str(package.resolve()),pinned_version='1.1.0',package_file_sha256=hashes,
        original_probe_sha256=hashlib.sha256(reference.read_bytes()).hexdigest(),
        inspected_semantics=['systematic arbitrary labels remain exact; up/down names may be prefixed',
            'Selection.refine automatically propagates cut/weight dependencies',
            'DataframeBackend.addSelection builds independent varied cut nodes',
            'DataframeBackend.addPlot takes union of nuisances, not Cartesian products',
            'makeHistoName determines exported histogram names'])


def main():
    parser=argparse.ArgumentParser(allow_abbrev=False,description=__doc__)
    parser.add_argument('--package-root',type=Path,required=True)
    parser.add_argument('--reference-probe',type=Path,default=Path(__file__).resolve().parents[2]/'results/20261106-bamboo-probe/probe.json')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();result=inspect(args.package_root,args.reference_probe)
    with args.output.open('x') as stream:json.dump(result,stream,indent=2);stream.write('\n')


if __name__=='__main__':main()
