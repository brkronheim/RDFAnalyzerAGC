#!/usr/bin/env python3
"""Bamboo-generated compiled HT10: explicit build/reuse stages, plan by default."""
import argparse
import importlib.metadata
import json
from pathlib import Path
import subprocess
import time

from compiled_support import digest,load_inputs,validate_build_manifest,validate_native_output
from contract import contract_sha256,specification


def build(args):
    if args.build_dir.exists():raise FileExistsError('choose a fresh build directory')
    if importlib.metadata.version('bamboo-hep')!='1.1.0':raise ValueError('pinned bamboo-hep1.1.0 required')
    import bamboo
    if bamboo.__version__!='1.1.0':raise ValueError('Bamboo module/distribution version mismatch')
    from bamboo.root import gbl
    from bamboo.treedecorators import decorateNanoAOD,NanoAODDescription
    from analysis import define_plot
    from compiled_backend_ht import HT10CompiledBackend
    gbl.gROOT.SetBatch(True);gbl.ROOT.DisableImplicitMT()
    chain=gbl.TChain('Events')
    for url in load_inputs(args.input_list):
        if chain.Add(url)==0:raise ValueError('could not add compiled graph input: '+url)
    tree=decorateNanoAOD(chain,NanoAODDescription(collections=['nElectron','nMuon','nJet']))
    backend,no_selection=HT10CompiledBackend.create(tree,build_dir=args.build_dir)
    plot=define_plot(tree,no_selection)
    report=backend.buildGraph([plot]);report.update(bamboo_version=bamboo.__version__)
    # The build manifest remains the authoritative frozen graph/binary contract.
    (args.build_dir/'ht10-build.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


def run_compiled(args,*,started,build_report=None):
    manifest,binary=validate_build_manifest(args.build_dir)
    urls=load_inputs(args.input_list);input_hash=digest(args.input_list)
    root_output=args.output.with_suffix('.root').resolve()
    paths=(args.output,root_output,Path(str(root_output)+'.agc.json'),args.output.with_suffix('.input-files.txt'),args.output.with_suffix('.native.log'))
    if any(path.exists() for path in paths):raise FileExistsError('compiled output/log paths must be fresh')
    with paths[3].open('x') as stream:stream.write(''.join(url+'\n' for url in urls))
    command=[str(binary),'--tree=Events','--output='+str(root_output),'--input-files='+str(paths[3].resolve())]
    ready=time.perf_counter()
    with paths[4].open('x') as log:
        subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,check=True)
    completed=time.perf_counter()
    # Exports are outside the native loop clock. Recheck all frozen inputs and
    # startup resolution after the process to reject drift during the replay.
    after,_=validate_build_manifest(args.build_dir)
    if manifest!=after or input_hash!=digest(args.input_list):raise ValueError('compiled replay input/build drift')
    result=json.loads(paths[2].read_text());validate_native_output(result)
    result.update(bamboo_version=manifest['bamboo_version'],input_manifest_sha256=input_hash,input_urls=urls,
        setup_s=ready-started,execute_s=result['native_execute_s'],
        setup_clock_scope='Python worker prelaunch; includes compilation only for explicit build-run; native_setup_s is separate',
        worker_execute_and_export_s=completed-ready,worker_wall_s=completed-started,
        build_included=build_report is not None,build_s=manifest['build_s'] if build_report else 0.,
        build_manifest_sha256=digest(args.build_dir/'ht10-build.json'),executable_sha256=manifest['executable_sha256'],
        source_sha256=manifest['source_sha256'],scope='Bamboo generated standalone graph; HT10 correctness candidate, no native/timing acceptance implied',
        input_identity_scope='declared ordered manifest identity; actual dataset hashes require independent preflight')
    with args.output.open('x') as stream:json.dump(result,stream,indent=2);stream.write('\n')
    return result


def main():
    parser=argparse.ArgumentParser(allow_abbrev=False,description=__doc__)
    parser.add_argument('--input-list',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--build-dir',type=Path,required=True)
    parser.add_argument('--stage',choices=('build','run','build-run'),default='build-run')
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args();args.build_dir=args.build_dir.resolve()
    if not args.execute:
        print(json.dumps(dict(scope='plan only: no Bamboo/ROOT import, native compiler or event worker',
            stage=args.stage,contract=specification(),contract_sha256=contract_sha256(),build_dir=str(args.build_dir),
            input_list=str(args.input_list),output=str(args.output),native_correctness_accepted=False,accepted_for_timing=False),indent=2));return
    if args.output.exists():raise FileExistsError(args.output)
    started=time.perf_counter();report=build(args) if args.stage in ('build','build-run') else None
    if args.stage=='build':
        with args.output.open('x') as stream:json.dump(report,stream,indent=2);stream.write('\n')
    else:run_compiled(args,started=started,build_report=report)


if __name__=='__main__':main()
