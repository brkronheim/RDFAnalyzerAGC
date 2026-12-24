#!/usr/bin/env python3
"""All nine AGC starter samples: normalized reconstruction and integrated ML."""
import argparse
import os
import json
from pathlib import Path
import statistics
import subprocess
import sys

from agc_compare import ANALYSIS,digest
from benchmark_inputs import DEFAULT_CHUNKSIZE


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory',type=Path,default=ANALYSIS/'datasets/v2-starter-files.json')
    parser.add_argument('--dataset',default='one-file-per-sample')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--python',type=Path,default=Path(sys.executable))
    parser.add_argument('--executable',type=Path)
    parser.add_argument('--python-module-directory',type=Path)
    parser.add_argument('--core-build-directory',type=Path)
    parser.add_argument('--reference',type=Path, required=True)
    parser.add_argument('--models',type=Path, required=True)
    parser.add_argument('--cpu',default=str(min(os.sched_getaffinity(0))))
    parser.add_argument('--repeats',type=int,default=3)
    parser.add_argument('--chunksize',type=int,default=DEFAULT_CHUNKSIZE)
    parser.add_argument('--strict',action='store_true')
    parser.add_argument('--native-booking',choices=('manual','helper'),default='manual')
    parser.add_argument('--live-provenance',action='store_true')
    args=parser.parse_args()
    if args.repeats<1 or args.chunksize<DEFAULT_CHUNKSIZE:parser.error('positive repeats and >=500k chunks required')
    files=json.loads(args.inventory.read_text())['datasets'][args.dataset]['files']
    groups={}
    for item in files:groups.setdefault((item['process'],item['variation']),[]).append(item)
    expected={('ttbar',label) for label in ('nominal','scaledown','scaleup','ME_var','PS_var')}|{
        (process,'nominal') for process in ('single_top_s_chan','single_top_t_chan','single_top_tW','wjets')}
    if set(groups)!=expected:raise ValueError('complete nine-sample starter mixture required')
    args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
    driver=ANALYSIS/'integrated/compare.py';driver_hash=digest(driver)
    info={'complete':False,'inventory':{'path':str(args.inventory.absolute()),'sha256':digest(args.inventory)},
        'driver_sha256':driver_hash,'source_sha256':digest(Path(__file__)),'cases':[],
        'scope':'nine selected starter samples; fresh per-dataset workers; reconstructed HT/trijet and integrated ML; selected-file event-count normalization; common64/keyed resolution; excludes fit/training and production calibrations'}
    report=args.output/'results.json';runtime=None
    for (process,variation),items in groups.items():
        if digest(driver)!=driver_hash:raise ValueError('comparison driver changed during campaign')
        name=process+'__'+variation;manifest=args.output/(name+'.json');manifest.write_text(json.dumps(items,indent=2))
        output=args.output/name
        command=[str(args.python.absolute()),str(driver),'--input-list',str(manifest),'--output',str(output),
            '--python',str(args.python.absolute()),'--reference',str(args.reference.absolute()),'--models',str(args.models.absolute()),
            '--cpu',args.cpu,'--repeats',str(args.repeats),'--chunksize',str(args.chunksize),
            '--systematics','--process',process,'--sample-variation',variation,'--reconstruction','--share-matrix','--prune-records']
        if args.executable:
            command += ['--executable', str(args.executable.resolve())]
        if args.core_build_directory:
            command += ['--core-build-directory', str(args.core_build_directory.resolve())]
        if runtime:
            command += ['--runtime-source', str(runtime)]
        elif args.python_module_directory:
            command += ['--python-module-directory', str(args.python_module_directory.resolve())]
        if args.strict:command.append('--strict')
        command += ['--native-booking',args.native_booking]
        if args.live_provenance:command.append('--live-provenance')
        with (args.output/(name+'.log')).open('w') as log:
            subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,check=True)
        result=json.loads((output/'results.json').read_text())
        if not result['complete']:raise ValueError('incomplete sample comparison')
        if runtime is None:runtime=output/'runtime'
        info['cases'].append({'process':process,'variation':variation,'events':result['input']['total_entries'],
            'histograms':len(result['runs'][0]['histograms']),'normalization':result['normalization'],
            'results':str(output/'results.json'),'command':command})
        report.write_text(json.dumps(info,indent=2));print(name+': all outputs match',flush=True)
    # Keep process/variation identities in the combined output; independent
    # alternative samples are not added into the nominal process contribution.
    samples=[json.loads(Path(case['results']).read_text()) for case in info['cases']]
    info['total_input_events']=sum(case['events'] for case in info['cases'])
    info['total_histogram_slices']=sum(case['histograms'] for case in info['cases'])
    info['aggregate_rates']={}
    for backend in ('core','python','coffea'):
        rates=[]
        for repeat in range(args.repeats):
            wall=sum(next(run['wall_s'] for run in sample['runs'] if run['backend']==backend and run['repeat']==repeat) for sample in samples)
            rates.append(info['total_input_events']/wall/1000)
        info['aggregate_rates'][backend]={'input_khz_per_repeat':rates,'median_input_khz':statistics.median(rates),
            'definition':'sum of selected input events / sum of fresh per-dataset worker wall times; coordinator validation excluded'}
    info['complete']=True;report.write_text(json.dumps(info,indent=2));print(json.dumps(info['aggregate_rates'],indent=2))


if __name__=='__main__':main()
