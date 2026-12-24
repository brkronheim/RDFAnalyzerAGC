#!/usr/bin/env python3
"""Collect validated nine-sample outputs and inspect every slower RDF repetition."""
import argparse
import json
from pathlib import Path

from agc_compare import digest


def collect_histograms(cases,backend):
    output={}
    for case,sample in cases:
        run=next(run for run in sample['runs'] if run['backend']==backend and run['repeat']==0)
        for name,histogram in run['histograms'].items():
            first,separator,rest=name.partition('/')
            labels={'pt_scale_up','pt_res_up','scale_var_up','scale_var_down',
                    *(f'btag_var_{i}_{direction}' for i in range(4) for direction in ('up','down'))}
            varied=bool(separator) and first in labels
            variation=first if varied else 'nominal'
            observable=rest if varied else name
            if case['variation']!='nominal':
                if varied:raise ValueError('alternative samples must not include internal systematic slices')
                variation=case['variation']
            key=case['process']+'/'+variation+'/'+observable
            if key in output:raise ValueError('duplicate process/variation/observable contribution: '+key)
            output[key]=histogram
    return output


def main():
    import hist
    import numpy as np
    import uproot
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    suite=json.loads(args.suite.read_text())
    if not suite['complete'] or len(suite['cases'])!=9:raise ValueError('completed nine-sample suite required')
    cases=[(case,json.loads(Path(case['results']).read_text())) for case in suite['cases']]
    if any(not sample['complete'] for _,sample in cases):raise ValueError('incomplete sample outputs')
    backends = list(dict.fromkeys(run['backend'] for run in cases[0][1]['runs']))
    if any({run['backend'] for run in sample['runs']} != set(backends) for _, sample in cases):
        raise ValueError('inconsistent backend inventories across samples')
    args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
    info={'complete':False,'source_suite':{'path':str(args.suite.absolute()),'sha256':digest(args.suite)},
        'source_sha256':digest(Path(__file__)),'cases':suite['cases'],'aggregate_rates':suite['aggregate_rates'],
        'scope':'analysis-owned TH1D export of repetition0 validated physics; not a canonical framework metadata merge bundle',
        'slower_rdf_repetitions':[],'exports':[]}
    for case,sample in cases:
        for run in sample['runs']:
            if run['backend'] not in ('core','python') or 'coffea' not in backends:continue
            oracle=next(item for item in sample['runs'] if item['backend']=='coffea' and item['repeat']==run['repeat'])
            if run['wall_s']<=oracle['wall_s']:continue
            observations=[]
            if run['execute_s']<oracle['execute_s'] and run['setup_s']>oracle['setup_s']:
                observations.append('recorded initialization cost outweighs faster execution; ROOT initialization includes opening the initial input, while Coffea Runner opens inputs during execution')
            compiled=run.get('compilation',{}).get('numba_compile_s',0.)
            if compiled:observations.append(f'cold Numba compilation included: {compiled:.3f}s')
            if run['wall_s']-run['aggregate_cpu_s']>1.:
                observations.append('wall exceeds aggregate process CPU; network waits and host descheduling are not isolated by this difference')
            if not observations:observations.append('requires a focused profile; these aggregate timers do not establish a kernel cause')
            info['slower_rdf_repetitions'].append({'sample':case['process']+'__'+case['variation'],
                'backend':run['backend'],'repeat':run['repeat'],
                'rdf':{key:run.get(key) for key in ('throughput_khz','wall_s','aggregate_cpu_s','setup_s','execute_s','compilation','host_cpu_observation')},
                'coffea':{key:oracle.get(key) for key in ('throughput_khz','wall_s','aggregate_cpu_s','setup_s','execute_s','metrics')},
                'observations':observations})
    contract=cases[0][1]['contract'];features=contract['feature_names']
    for backend in backends:
        histograms=collect_histograms(cases,backend);path=args.output/(backend+'.root')
        with uproot.recreate(path) as target:
            target['agc_benchmark_contract']=json.dumps({'suite_sha256':info['source_suite']['sha256'],
                'backend':backend,'repeat':0,'scope':info['scope']})
            for name,payload in histograms.items():
                observable=name.split('/',2)[2]
                if observable.startswith('reco/'):bins,low,high=25,50.,550.
                else:
                    index=features.index(observable);bins,low,high=contract['bins'],contract['low'][index],contract['high'][index]
                histogram=hist.Hist.new.Reg(bins,low,high,name='observable').Weight()
                view=histogram.view(flow=True);view.value[:]=payload['sumw'];view.variance[:]=payload['sumw2']
                target[name]=histogram
        with uproot.open(path,handler=uproot.source.file.MultithreadedFileSource,num_workers=1) as source:
            for name,payload in histograms.items():
                np.testing.assert_array_equal(source[name].values(flow=True),payload['sumw'])
                np.testing.assert_array_equal(source[name].variances(flow=True),payload['sumw2'])
        info['exports'].append({'backend':backend,'path':str(path),'sha256':digest(path),'histograms':len(histograms)})
    lines=['# Full nine-sample AGC outputs','',
        'All process/variation outputs retain their identities. Alternative ttbar samples are separate slices. These are analysis-owned histogram exports; the separate canonical-merge campaign tests framework merge provenance.','',
        '| Sample | '+' | '.join(f'{backend} input kHz' for backend in backends)+' | Histograms |',
        '|---|'+'---:|' * (len(backends) + 1)]
    for case,sample in cases:
        lines.append('| '+case['process']+' / '+case['variation']+' | '+' | '.join(f'{sample["medians"][backend]["throughput_khz"]:.2f}' for backend in backends)+f' | {case["histograms"]} |')
    repetition_counts = sorted({sum(run['backend'] == backend for run in sample['runs'])
                                for _, sample in cases for backend in backends})
    chunk_sizes = sorted({sample['chunksize'] for _, sample in cases})
    lines += ['', f"Fresh worker trials per backend and sample: {', '.join(map(str, repetition_counts))}. "
              f"Requested chunk sizes: {', '.join(map(str, chunk_sizes))}. "
              'All counts, bins, flows and sumw2 validated. Shared CERN/cache/host conditions vary. '
              'Aggregate rates divide total input events by summed per-dataset worker wall time, excluding coordinator validation.', '',
              f'Every slower RDF repetition ({len(info["slower_rdf_repetitions"])}) is retained with phase/CPU/compiler observations in results.json. Initialization and execution timer boundaries differ between ROOT and Coffea; no pure network or kernel fraction is inferred from wall minus CPU.','']
    (args.output/'README.md').write_text('\n'.join(lines))
    info['complete']=True;(args.output/'results.json').write_text(json.dumps(info,indent=2))
    print(json.dumps({'exports':info['exports'],'slower_rdf_repetitions':len(info['slower_rdf_repetitions'])},indent=2))


if __name__=='__main__':main()
