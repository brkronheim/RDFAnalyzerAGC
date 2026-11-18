#!/usr/bin/env python3
"""Normalize actual Bamboo results against the existing matched HT oracle."""
import argparse
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result', type=Path, required=True)
    parser.add_argument('--reference', type=Path, required=True)
    parser.add_argument('--input-list', type=Path, required=True)
    parser.add_argument('--reference-input-list', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'benchmarks'))
    from agc_compare import compare, digest
    from benchmark_inputs import inspect_inputs, load_inputs
    import numpy as np
    result = json.loads(args.result.read_text())
    reference = json.loads(args.reference.read_text())
    input_identity = inspect_inputs(load_inputs(manifest=args.input_list), [
        'genWeight', 'Jet_pt', 'Jet_eta', 'Jet_btagCSVV2', 'Jet_jetId',
        'Electron_pt', 'Electron_eta', 'Electron_cutBased', 'Electron_sip3d',
        'Muon_pt', 'Muon_eta', 'Muon_tightId', 'Muon_sip3d', 'Muon_pfRelIso04_all'])
    expected_files = load_inputs(manifest=args.reference_input_list)
    for actual, expected in zip(input_identity['files'], expected_files, strict=True):
        for key in ('url', 'entries', 'bytes', 'sha256'):
            if actual[key] != expected[key]:
                raise ValueError('Input differs from reference: ' + key)
    if 'runs' in reference:
        if not reference.get('complete'):
            raise ValueError('Reference campaign must be complete')
        reference = reference['runs'][0]
    comparison = compare(reference, result)
    comparison['bookkeeping'] = {name: bool(np.isclose(result['bookkeeping'][name], value, rtol=1e-10, atol=1e-8))
                                  for name, value in reference['bookkeeping'].items()}
    comparison['one_event_loop'] = result['event_loops'] == 1
    comparison['input_entries'] = result['counts']['input'] == input_identity['total_entries']
    comparison['equal'] = comparison['equal'] and all(comparison['bookkeeping'].values()) and comparison['one_event_loop'] and comparison['input_entries']
    args.output.write_text(json.dumps({
        'complete': True, 'scope': 'correctness only; no competitive rates',
        'result_sha256': digest(args.result), 'reference_sha256': digest(args.reference),
        'reference': str(args.reference.resolve()), 'comparison': comparison,
        'input': input_identity,
    }, indent=2) + '\n')
    if not comparison['equal']:
        raise SystemExit('Bamboo result differs from reference')


if __name__ == '__main__':
    main()
