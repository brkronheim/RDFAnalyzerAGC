#!/usr/bin/env python3
"""Check final Bamboo correctness gates against accepted independent oracles.

No input data are reread here. Exact input content hashing belongs to campaign
preflight; this records the input-manifest identities used by each worker.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiled-results', type=Path, required=True)
    parser.add_argument('--dataframe-results', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root/'benchmarks'))
    from agc_compare import compare
    import numpy as np
    cases = [
        ('smoke', root/'results/20261105-simple-pocket-smoke-v2/r0-core/result.json',
         root/'results/20261105-simple-pocket-smoke-v2/inputs.json'),
        ('edge', root/'results/20261106-bamboo-edges/oracle.json',
         root/'results/20261106-bamboo-edges/inputs.json'),
        ('six', root/'results/20261105-simple-pocket-six/results.json',
         root/'results/20261105-simple-pocket-six/inputs.json'),
    ]
    checks = []
    for name, ref_path, inputs in cases:
        reference = json.loads(ref_path.read_text())
        if 'runs' in reference:
            assert reference['complete']
            reference = reference['runs'][0]
        for mode in ('compiled', 'dataframe'):
            directory = args.compiled_results if mode == 'compiled' else args.dataframe_results
            filename = 'smoke.json' if name == 'smoke' and mode == 'compiled' else f'{name}-{mode}.json'
            if name == 'smoke' and mode == 'dataframe':
                filename = 'smoke-dataframe.json'
            path = directory/filename
            result = json.loads(path.read_text())
            comparison = compare(reference, result)
            sums = {key: bool(np.isclose(result['bookkeeping'][key], value, rtol=1e-10, atol=1e-8))
                    for key, value in reference['bookkeeping'].items()}
            accepted = bool(comparison['equal'] and all(sums.values()) and result['event_loops'] == 1)
            checks.append({'case': name, 'backend': mode, 'equal': accepted,
                           'comparison': comparison, 'bookkeeping': sums,
                           'one_event_loop': result['event_loops'] == 1,
                           'input_manifest': str(inputs), 'input_manifest_sha256': digest(inputs),
                           'result': str(path), 'result_sha256': digest(path),
                           'reference': str(ref_path), 'reference_sha256': digest(ref_path)})
    report = {'complete': True, 'equal': all(c['equal'] for c in checks),
              'scope': 'correctness only; no throughput claim; inputs not rehashed in this check',
              'checks': checks}
    args.output.write_text(json.dumps(report, indent=2)+'\n')
    if not report['equal']:
        raise SystemExit('Bamboo acceptance failed')


if __name__ == '__main__':
    main()
