#!/usr/bin/env python3
"""Exercise the actual core ROOT+sidecar+completion merge on persistent jobs."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import time

from agc_compare import REPO,digest
from runtime_artifacts import copy_verified


def validate_histograms(path,expected):
    import numpy as np
    import uproot
    with uproot.open(path,handler=uproot.source.file.MultithreadedFileSource,num_workers=1) as source:
        prefix='python_histograms/'
        keys={name[len(prefix):] for name,kind in source.classnames(cycle=False,recursive=True).items() if name.startswith(prefix) and kind=='TH1D'}
        if keys!=expected.keys():raise ValueError('persistent histogram inventory differs')
        for name,payload in expected.items():
            histogram=source[prefix+name]
            for field,values in [('sumw',histogram.values(flow=True)),('sumw2',histogram.variances(flow=True))]:
                if not np.allclose(values,payload[field],rtol=1e-10,atol=1e-8):
                    raise ValueError(f'merged {name}/{field} differs from validated one-pass outputs')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--repeat',type=int,default=0)
    parser.add_argument('--workers',type=int,default=1)
    args=parser.parse_args()
    suite=json.loads(args.suite.read_text())
    if not suite['complete'] or not suite.get('persist_histograms'):raise ValueError('completed persistent-output suite required')
    run=next(run for run in suite['runs'] if run['backend']=='python' and run['repeat']==args.repeat and run['workers_requested']==args.workers)
    results=sorted((item for group in run['workers'] for item in group['results']),key=lambda item:item['job']['id'])
    if len(results)!=len(suite['jobs']):raise ValueError('missing committed partitions')
    inputs=[Path(item['result']['metadata']) for item in results]
    if not all(path.is_file() for path in inputs):raise ValueError('persistent metadata ROOT file missing')
    args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
    runtime=args.output/'runtime';runtime.mkdir()
    for name in ('metadata_io.py','extract_nd_histograms.py','histogram_io.py'):
        copy_verified(REPO/'core/python'/name,runtime/name)
    sys.path.insert(0,str(runtime))
    from metadata_io import merge_root_files,validate_metadata_bundle,metadata_artifact_paths
    hadd=shutil.which('hadd')
    if hadd is None:raise ValueError('hadd unavailable; source the matching ROOT environment')
    info={'complete':False,'input_suite':{'path':str(args.suite.absolute()),'sha256':digest(args.suite)},
        'inputs':[{'path':str(path),'sha256':digest(path)} for path in inputs],
        'runtime_sha256':{path.name:digest(path) for path in runtime.glob('*.py')},
        'hadd':{'path':hadd,'sha256':digest(hadd)},'scope':'actual framework metadata_io merger, physical standard TH1D slices, portable companions, hierarchical and duplicate-retry checks',
        'operations':[]}
    report=args.output/'results.json'
    def merge(name,paths):
        target=args.output/(name+'.root');started=time.perf_counter()
        with (args.output/(name+'.log')).open('w') as log:
            ref=merge_root_files(target,paths,role='histograms',hadd=hadd,jobs=1,log=log)
        records=validate_metadata_bundle(target)
        if len(records)!=ref['n_inputs']:raise ValueError('metadata leaf count differs')
        info['operations'].append({'name':name,'seconds':time.perf_counter()-started,
            'metadata_inputs':len(records),'artifacts':[str(path) for path in metadata_artifact_paths(target)]})
        report.write_text(json.dumps(info,indent=2));return target
    direct=merge('direct',inputs)
    validate_histograms(direct,run['histograms'])
    midpoint=max(1,len(inputs)//2)
    parents=[merge('left',inputs[:midpoint]),merge('right',inputs[midpoint:])]
    hierarchical=merge('hierarchical',parents)
    validate_histograms(hierarchical,run['histograms'])
    if len(validate_metadata_bundle(hierarchical))!=len(inputs):raise ValueError('hierarchical merge lost leaf records')
    # A repeated leaf through a merged parent must fail before numerical addition.
    duplicate=args.output/'duplicate.root'
    try:merge_root_files(duplicate,[parents[0],inputs[0]],role='histograms',hadd=hadd)
    except ValueError as error:
        if 'Duplicate logical job' not in str(error):raise
        info['overlapping_parent_rejected']=str(error)
    else:raise ValueError('duplicate hierarchical contribution was accepted')
    if duplicate.exists():raise ValueError('duplicate validation published an output')
    # Include the computed-but-uncommitted retry artifact deliberately. Its
    # stable logical ID must equal its committed retry despite different paths.
    case=args.suite.parent/f'r{args.repeat}-{args.workers}-python'
    failures=list(case.glob('**/uncommitted-result.json'))
    if not failures:raise ValueError('retry diagnostic with persistent output required')
    failed=json.loads(failures[0].read_text());failed_root=Path(failed['metadata'])
    committed=next(item for item in results if item['job']['id']==suite['failure_injection']['partition'])
    try:merge_root_files(args.output/'duplicate-retry.root',[failed_root,committed['result']['metadata']],role='histograms',hadd=hadd)
    except ValueError as error:
        if 'Duplicate logical job' not in str(error):raise
        info['failed_and_committed_retry_rejected']=str(error)
    else:raise ValueError('computed failed retry was counted twice')
    relocated=args.output/'relocated';relocated.mkdir()
    for path in metadata_artifact_paths(hierarchical):shutil.copy2(path,relocated/path.name)
    copy=relocated/hierarchical.name
    if len(validate_metadata_bundle(copy))!=len(inputs):raise ValueError('relocated bundle lost metadata')
    validate_histograms(copy,run['histograms'])
    completion=Path(str(copy)+'.merge.json');saved=completion.read_bytes();completion.unlink()
    try:
        try:validate_metadata_bundle(copy)
        except FileNotFoundError:info['missing_completion_rejected']=True
        else:raise ValueError('missing completion was accepted')
    finally:completion.write_bytes(saved)
    info.update(complete=True,logical_inputs=len(inputs),histograms=len(run['histograms']),
        portable_copy_validated=True,all_histograms_flows_variances_match=True)
    report.write_text(json.dumps(info,indent=2));print(json.dumps({key:value for key,value in info.items() if key not in ('inputs','runtime_sha256')},indent=2))


if __name__=='__main__':main()
