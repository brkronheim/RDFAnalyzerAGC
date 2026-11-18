#!/usr/bin/env python3
"""Check the compiled controller against an accepted systematic ML workload."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

from rdfworkflow import CppAnalysisSpec
from runtime_artifacts import rdf_runtime_environment
from compare import digest, physics, same


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    source=json.loads(args.reference.read_text())
    if not source['complete'] or source.get('systematic_mode')!='all':
        raise ValueError('completed all-systematics integrated reference required')
    runtime=args.reference.absolute().parent/'runtime'
    for name,expected in source['runtime_sha256'].items():
        if '__pycache__' not in name and not name.endswith('.pyc') and digest(runtime/name)!=expected:
            raise ValueError('frozen runtime changed: '+name)
    for item in source['input']['files']:
        if digest(item['url'])!=item['sha256']:raise ValueError('input changed: '+item['url'])
    core=next(run for run in source['runs'] if run['backend']=='core')
    executable=Path(core['command'][-3])
    if executable.name!='rdf-agc-integrated':raise ValueError('integrated executable adapter required')
    original=Path(core['command'][-2])
    settings=dict(line.split('=',1) for line in original.read_text().splitlines() if '=' in line)
    if settings.get('enableSkim')!='false':raise ValueError('histogram-only reference required')
    output=args.output.absolute();output.mkdir(parents=True,exist_ok=False)
    summary=output/'summary.json';metadata=output/'metadata.root'
    settings.update(metaFile=str(metadata),saveFile=str(output/'unused.root'))
    # The copied model recipe retains its already verified frozen payload paths.
    model_recipe=Path(settings['bdtConfig']);shutil.copy2(model_recipe,output/'models.txt')
    settings['bdtConfig']=str(output/'models.txt')
    config=output/'analysis.txt';config.write_text(''.join(f'{key}={value}\n' for key,value in settings.items()))
    payloads=[path for path in runtime.rglob('*') if path.is_file() and path.suffix in ('.txt','.json')]
    assets={'config':str(config),'models':str(output/'models.txt'),
            **{f'payload{i}':str(path) for i,path in enumerate(sorted(payloads))}}
    native_env=rdf_runtime_environment(runtime,dict(os.environ))
    spec=CppAnalysisSpec(str(executable),arguments=('{asset:config}','{output:summary}'),
        working_directory=str(output),assets=assets,
        outputs={'summary':str(summary),'metadata':str(metadata)},
        libraries={f'lib{i}':str(path) for i,path in enumerate(sorted((runtime/'lib').glob('*.so*')))},
        environment={key:native_env[key] for key in ('LD_LIBRARY_PATH','LD_PRELOAD') if key in native_env})
    result=spec.run(output/'execution')
    actual=json.loads(summary.read_text())
    if not same(physics(core),physics(actual)):raise ValueError('integrated physics differs from accepted oracle')
    heavy=sorted({'ROOT','rdfanalyzer','numpy','numba'}.intersection(sys.modules))
    if heavy or actual['event_loops']!=1:raise ValueError('lightweight parent and one child event loop required')
    shutil.copy2(__file__,output/'driver-audit_integrated.py')
    report={'complete':True,'physics_equal':True,'histograms':len(actual['histograms']),
        'event_loops':actual['event_loops'],'heavy_parent_imports':heavy,
        'reference_sha256':digest(args.reference),'original_config_sha256':digest(original),
        'source_sha256':digest(Path(__file__)),'execution':result.as_dict(),
        'scope':'correctness of native systematic ML through lightweight orchestration; frozen reference payloads verified; not a performance comparison or portable staged bundle'}
    (output/'validation.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
