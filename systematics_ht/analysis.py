#!/usr/bin/env python3
"""Independent Python/Numba HT10 graph. Default describes; native gates pending."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import time


HERE = Path(__file__).resolve().parent
AGC = HERE.parent


def description():
    contract = json.loads((HERE/'contract.json').read_text())
    digest = hashlib.sha256(json.dumps(contract, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return dict(backend='python-numba', contract=contract, contract_sha256=digest,
        scope='source-only HT10 candidate; no native/Numba correctness or timing acceptance',
        execution='native SystematicManager; Python/NumPy custom physics compiled by Numba',
        histogram_booking='explicit histogram_batch; requires matching private native capability',
        heavy_imports='only on explicit build/run', native_correctness_accepted=False,
        accepted_for_timing=False)


def build(analysis):
    name = '_agc_ht10_numba_kernels'
    if name in sys.modules:
        kernels = sys.modules[name]
        if Path(kernels.__file__).resolve() != HERE/'numba_kernels.py':
            raise ValueError('unexpected shadowed HT kernel module')
    else:
        spec = importlib.util.spec_from_file_location(name, HERE/'numba_kernels.py')
        kernels = importlib.util.module_from_spec(spec)
        sys.modules[name] = kernels
        try:
            spec.loader.exec_module(kernels)
        except BaseException:
            del sys.modules[name]
            raise
    from rdfanalysis import KernelOutputs
    analysis.count('input')
    # Basic scalar expressions use the existing framework expression interface.
    # Custom event algorithms are the Python functions in numba_kernels.py.
    analysis.define_nominal('sht_genweight', 'double(genWeight)')
    analysis.define_nominal('sht_sign', 'double((genWeight>0)-(genWeight<0))')
    analysis.sum('genweight_sum', 'sht_genweight')
    analysis.sum('genweight_sign_sum', 'sht_sign')
    analysis.define_nominal('sht_pt', 'Jet_pt')
    analysis.define_numba('sht_shifted_pt', kernels.scale_pt, ['Jet_pt'],
                         return_type='RVec<float>', nominal=True)
    analysis.register_variation('sht_pt', 'pt_scale_up', 'sht_shifted_pt')
    analysis.define_numba('sht_one_lepton', kernels.one_lepton,
        ['Electron_pt', 'Electron_eta', 'Electron_cutBased', 'Electron_sip3d',
         'Muon_pt', 'Muon_eta', 'Muon_tightId', 'Muon_sip3d', 'Muon_pfRelIso04_all'],
        return_type='bool', nominal=True)
    analysis.filter('one_lepton', 'sht_one_lepton')
    summary = KernelOutputs('sht_summary', ('accepted', 'ht', 'pt0', 'pt1', 'pt2', 'pt3'))
    analysis.define_numba_outputs(summary, kernels.summarize,
        ['sht_pt', 'Jet_eta', 'Jet_btagCSVV2', 'Jet_jetId'], return_type='RVec<double>')
    analysis.project('sht_accepted', summary['accepted'])
    analysis.project('sht_ht', summary['ht'])
    labels = description()['contract']['labels']
    weights = KernelOutputs('sht_weights', tuple(labels[2:]), nominal=True)
    analysis.define_numba_outputs(weights, kernels.btag_weights, ['sht_summary'], return_type='RVec<double>')
    analysis.define_nominal('sht_weight', '1.0')
    for label in labels[2:]:
        column = 'sht_weight_'+label
        analysis.project(column, weights[label])
        analysis.register_variation('sht_weight', label, column)
    analysis.filter('four_jets_one_tag', 'sht_accepted > 0.')
    analysis.histogram_batch([
        dict(name='4j1b/'+label, variable='sht_ht', bins=25, low=50, high=550,
             weight='sht_weight', variation='Nominal' if label == 'nominal' else label)
        for label in labels])
    return analysis


def run(input_list, output):
    output = Path(output)
    if output.exists() or not output.parent.is_dir():
        raise ValueError('output must be fresh with an existing parent directory')
    sys.path.insert(0, str(AGC/'benchmarks'))
    from benchmark_inputs import load_inputs
    files = [item['url'] for item in load_inputs(manifest=input_list)]
    # Preserve a caller-supplied private installation before checkout fallbacks.
    repo = Path(os.environ.get('RDF_AGC_REPO_ROOT', AGC.parents[1])).resolve()
    if 'rdfanalysis' not in sys.modules:
        if importlib.util.find_spec('rdfanalysis') is None:
            sys.path.append(str(repo/'core/python'))
        module = os.environ.get('RDF_AGC_PYTHON_MODULE_DIR')
        if module:
            sys.path.insert(0, module)
    started = time.perf_counter()
    from rdfanalysis import Analysis, AnalysisConfig
    analysis = Analysis(AnalysisConfig(files=files, output=str(output.parent/'unused.root'),
        skim=False, threads=1, systematics=True, options={
            'metaFile': str(output.parent/(output.stem+'.metadata.root')), 'batch': 'true',
            'enableCounters': 'true'}))
    build(analysis)
    ready = time.perf_counter()
    analysis.run()
    executed = time.perf_counter()
    payload = dict(schema='agc-4j1b-systematics-result-v1', backend='python-numba',
        contract_sha256=description()['contract_sha256'],
        input_manifest_sha256=hashlib.sha256(Path(input_list).read_bytes()).hexdigest(), input_urls=files,
        counts={key: analysis.counts[key] for key in ('input', '4j1b/nominal', '4j1b/pt_scale_up')},
        histograms={name: {field: histogram[field] for field in ('sumw', 'sumw2')}
                    for name, histogram in analysis.histograms.items()},
        bookkeeping=analysis.sums,
        setup_s=ready-started, execute_s=executed-ready,
        execute_khz=analysis.counts['input']/(executed-ready)/1000,
        event_loops=analysis.native.event_loops,
        imported_native_module=__import__('rdfanalyzer').__file__,
        kernel_backend='Numba nopython; Python/NumPy source, no custom C++ helper')
    if payload['event_loops'] != 1:
        raise RuntimeError('exactly one native event loop required')
    with output.open('x') as stream:
        json.dump(payload, stream, indent=2, allow_nan=False)
        stream.write('\n')
    return payload


def main(argv=None):
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--input-list', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    if not args.run:
        print(json.dumps(description(), indent=2))
        return 0
    if args.input_list is None or args.output is None:
        parser.error('--run requires --input-list and --output')
    run(args.input_list, args.output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
