#!/usr/bin/env python3
"""HT-only original AGC shape/weight subset through a genuine modern Coffea Runner.

Default: describe using the standard library. Native/array readiness and matched
benchmark timing are separate explicit gates; this worker supplies no scheduler.
"""
import argparse
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import sys
import time

from benchmark_inputs import DEFAULT_CHUNKSIZE, load_inputs, uproot_options


LABELS = ('nominal', 'pt_scale_up') + tuple(
    f'btag_var_{index}_{direction}' for index in range(4) for direction in ('up', 'down'))


def describe():
    return dict(schema='agc-ht-systematics-description-v1', backend='coffea',
        scope='original matched AGC v2 histogram subset, 4j1b HT only',
        labels=list(LABELS), bins=dict(bins=25, low=50, high=550, flows=True),
        counts=['input', '4j1b/nominal', '4j1b/pt_scale_up'],
        nominal_weight='one; genWeight/luminosity/cross-section not applied',
        shape='Jet_pt multiplied by float32(1.03), with object reselection',
        weights='1 +/- 0.075 * double(first-four nominal selected Jet_pt) / 50',
        precision='float32 inputs/cuts/shape product; double HT/weights/histograms',
        selected_order='input collection order; no sorting',
        nominal_kinematics_reused_for_weights=True, cartesian_expansion=False,
        chunksize_default=DEFAULT_CHUNKSIZE, minimum_chunksize=500_000,
        required_coffea_version='2026.9.0',
        excluded=['4j2b/trijet', 'resolution shift', 'correctionlib', 'ML',
                  'generator alternatives', 'statistical fit', 'distributed execution'],
        acceptance='source prepared; backend fixture/oracle/one-pass and sustained acceptance remain separate')


def processor_instance():
    """Construct the actual ProcessorABC only on explicitly requested execution."""
    import awkward as ak
    import numpy as np
    import hist
    from coffea import processor

    class HtSystematics(processor.ProcessorABC):
        def process(self, events):
            histograms = {label: hist.Hist.new.Reg(25, 50, 550, name='ht').Weight()
                          for label in LABELS}
            result = dict(histograms=histograms, counts={'input': len(events)},
                          chunk_entries={str(len(events)): 1})
            generator_weights = ak.to_numpy(events.genWeight).astype(np.float64, copy=False)
            result['bookkeeping'] = dict(
                genweight_sum=float(np.sum(generator_weights, dtype=np.float64)),
                genweight_sign_sum=float(np.sum(np.sign(generator_weights), dtype=np.float64)))
            e, m = events.Electron, events.Muon
            electrons = ((e.pt > np.float32(30)) & (abs(e.eta) < np.float32(2.1)) &
                         (e.cutBased == 4) & (e.sip3d < np.float32(4)))
            muons = ((m.pt > np.float32(30)) & (abs(m.eta) < np.float32(2.1)) & m.tightId &
                     (m.sip3d < np.float32(4)) & (m.pfRelIso04_all < np.float32(.15)))
            leptons = (ak.sum(electrons, axis=1) + ak.sum(muons, axis=1)) == 1
            source = events.Jet[leptons]
            # A minimal record prevents unrelated geometry/tagger materialization.
            jets = ak.zip({name: source[name] for name in ('pt', 'eta', 'btagCSVV2', 'jetId')})
            for label, scale in (('nominal', np.float32(1)), ('pt_scale_up', np.float32(1.03))):
                pt = ak.values_astype(jets.pt, np.float32) * scale
                selected = ((pt > np.float32(30)) & (abs(jets.eta) < np.float32(2.4)) &
                            ((jets.jetId & 4) != 0))
                selected_pt = pt[selected]
                tags = ak.sum(jets.btagCSVV2[selected] > np.float32(.5), axis=1)
                accepted = (ak.num(selected_pt, axis=1) >= 4) & (tags == 1)
                local_pt = ak.values_astype(selected_pt[accepted], np.float64)
                ht = ak.to_numpy(ak.sum(local_pt, axis=1))
                result['counts']['4j1b/'+label] = len(ht)
                histograms[label].fill(ht=ht, weight=np.ones(len(ht), dtype=np.float64))
                if label == 'nominal':
                    for index in range(4):
                        values = ak.to_numpy(local_pt[:, index])
                        for sign, direction in ((1, 'up'), (-1, 'down')):
                            weight = 1. + sign * .075 * values / 50.
                            histograms[f'btag_var_{index}_{direction}'].fill(ht=ht, weight=weight)
            return result

        def postprocess(self, accumulator):
            return accumulator

    return HtSystematics()


def run(input_list, output, *, chunksize=DEFAULT_CHUNKSIZE, cpu=None):
    if type(chunksize) is not int or chunksize < 500_000:
        raise ValueError('chunksize must be an integer of at least500000')
    output = Path(output)
    if output.exists() or not output.parent.is_dir():
        raise ValueError('output must be fresh with an existing parent directory')
    if cpu is not None:
        if type(cpu) is not int or cpu not in os.sched_getaffinity(0):
            raise ValueError('cpu must belong to the available affinity set')
        os.sched_setaffinity(0, {cpu})
    for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
        os.environ[name] = '1'
    items = load_inputs(manifest=input_list)
    contract_file = Path(__file__).resolve().parents[1]/'systematics_ht/contract.json'
    contract = json.loads(contract_file.read_text())
    if contract.get('schema') != 'agc-4j1b-systematics-v1' or tuple(contract.get('labels', ())) != LABELS:
        raise ValueError('shared HT systematics contract differs from this implementation')
    contract_hash = hashlib.sha256(json.dumps(contract, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    files = [item['url'] for item in items]
    if len({url.startswith('root://') for url in files}) != 1:
        raise ValueError('choose all-local or all-remote inputs; mixed sources are not timed together')
    started = time.perf_counter()
    if importlib.metadata.version('coffea') != '2026.9.0':
        raise ValueError('this new adapter requires the pinned modern Coffea2026.9.0 environment')
    from coffea import processor
    from coffea.nanoevents import NanoAODSchema
    import uproot
    NanoAODSchema.warn_missing_crossrefs = False
    worker = processor_instance()
    runner = processor.Runner(executor=processor.IterativeExecutor(), schema=NanoAODSchema,
                              chunksize=chunksize, savemetrics=True)
    options = dict(uproot_options(files[0]),
                   decompression_executor=uproot.source.futures.TrivialExecutor(),
                   interpretation_executor=uproot.source.futures.TrivialExecutor())
    ready = time.perf_counter()
    result, metrics = runner({'agc': files}, worker, treename='Events', uproot_options=options)
    executed = time.perf_counter()
    if sum(int(size)*count for size, count in result['chunk_entries'].items()) != result['counts']['input']:
        raise RuntimeError('actual Runner chunk inventory must cover all input entries')
    payload = dict(schema='agc-4j1b-systematics-result-v1', backend='coffea',
        contract_sha256=contract_hash, input_manifest_sha256=hashlib.sha256(Path(input_list).read_bytes()).hexdigest(),
        input_urls=files, bookkeeping=result['bookkeeping'],
        counts=result['counts'], histograms={
            '4j1b/'+label: dict(sumw=result['histograms'][label].values(flow=True).tolist(),
                               sumw2=result['histograms'][label].variances(flow=True).tolist())
            for label in LABELS}, chunk_entries=result['chunk_entries'], requested_chunksize=chunksize,
        setup_s=ready-started, execute_s=executed-ready,
        execute_khz=result['counts']['input']/(executed-ready)/1000,
        execute_scope='one genuine Coffea Runner call: opening/schema/chunks/processor/reduction',
        packages={name: importlib.metadata.version(name) for name in ('coffea', 'awkward', 'numpy', 'hist', 'uproot')},
        metrics={key: value for key, value in metrics.items()
                 if type(value) in (int, float) and math.isfinite(value)})
    # Numerical acceptance is an explicit external oracle, not a successful exit.
    with output.open('x') as stream:
        json.dump(payload, stream, indent=2, allow_nan=False)
        stream.write('\n')
    return payload


def main(argv=None):
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument('--mode', choices=('describe', 'run'), default='describe')
    parser.add_argument('--input-list', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--chunksize', type=int, default=DEFAULT_CHUNKSIZE)
    parser.add_argument('--cpu', type=int)
    args = parser.parse_args(argv)
    if args.mode == 'describe':
        print(json.dumps(describe(), indent=2))
        return 0
    if args.input_list is None or args.output is None:
        parser.error('--mode run requires --input-list and --output')
    if args.chunksize < 500_000:
        parser.error('chunksize must be at least500000')
    run(args.input_list, args.output, chunksize=args.chunksize, cpu=args.cpu)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
