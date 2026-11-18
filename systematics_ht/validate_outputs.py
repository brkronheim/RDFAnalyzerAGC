#!/usr/bin/env python3
"""Compare saved native outputs with the shared fixture oracle; file-only."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'bamboo/systematics'))
from readiness import compare_outputs, validate
sys.path.insert(0, str(HERE))
from prepare_inputs import canonical_contract, manifest_inputs, sha256


def validate_pair(candidate, reference, manifest):
    _, contract = canonical_contract()
    if candidate.get('backend') not in ('core', 'bare'):
        raise ValueError('candidate must be an actual core/bare worker output')
    if type(candidate.get('event_loops')) is not int or candidate['event_loops'] != 1:
        raise ValueError('exactly one native event loop required')
    if reference.get('backend') not in ('stdlib-fixture-oracle', 'core', 'bare'):
        raise ValueError('independent fixture or native reference required')
    if reference.get('backend') != 'stdlib-fixture-oracle' and (
            type(reference.get('event_loops')) is not int or reference['event_loops'] != 1):
        raise ValueError('reference must also have exactly one native event loop')
    if candidate.get('backend') == reference.get('backend'):
        raise ValueError('independent backend/reference required')
    files = manifest_inputs(manifest)
    identity = sha256(manifest)
    urls = [item['url'] for item in files]
    expected = sum(item['entries'] for item in files)
    for document in (candidate, reference):
        validate(document)
        if document.get('contract_sha256') != contract:
            raise ValueError('native/shared contract identity differs')
        if document.get('input_manifest_sha256') != identity or document.get('input_urls') != urls:
            raise ValueError('ordered input identity differs')
        if document['counts']['input'] != expected:
            raise ValueError('observed input count differs from manifest entries')
    comparison = compare_outputs(candidate, reference)
    return {'scope': 'file-only native HT output comparison; no worker launched',
        'comparison': comparison, 'numerical_equal': comparison['equal'],
        'input_manifest_sha256': identity, 'contract_sha256': contract,
        'input_identity_scope': 'manifest membership/declared identities; actual input bytes not opened',
        'accepted_for_timing': False,
        'pending': 'actual binary/runtime/source proof and quiet-host sustained acceptance remain separate'}


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--reference', type=Path, required=True)
    parser.add_argument('--input-list', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = validate_pair(json.loads(args.candidate.read_text()), json.loads(args.reference.read_text()), args.input_list)
    result['candidate_sha256'] = sha256(args.candidate)
    result['reference_sha256'] = sha256(args.reference)
    with args.output.open('x') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    if not result['numerical_equal']:
        raise SystemExit('native full-output comparison failed')


if __name__ == '__main__':
    main()
