#!/usr/bin/env python3
"""File-only native worker preparation. Never open data or launch a worker."""
import argparse
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent

import sys
sys.path.insert(0, str(HERE.parent / "benchmarks"))
from worker_config import dump_config, write_config


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_contract():
    specification = json.loads((HERE / 'contract.json').read_text())
    identity = hashlib.sha256(json.dumps(specification, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    header = (HERE / 'ContractIdentity.h').read_text()
    if '"' + identity + '"' not in header:
        raise ValueError('contract JSON/header identity differs; regenerate before use')
    return specification, identity


def manifest_inputs(path):
    manifest = json.loads(Path(path).read_text())
    files = manifest.get('files')
    if not isinstance(files, list) or not files:
        raise ValueError('nonempty files manifest required')
    for item in files:
        if not isinstance(item, dict):
            raise ValueError('manifest file entries must be mappings')
        name = item.get('url')
        if not isinstance(name, str) or not name or name != name.strip() or any(c in name for c in '\n\r\x00,#'):
            raise ValueError('explicit URL must be representable unchanged in native fileList')
        if type(item.get('entries')) is not int or item['entries'] < 0:
            raise ValueError('declared nonnegative event entries required')
        if type(item.get('bytes')) is not int or item['bytes'] <= 0:
            raise ValueError('declared positive file byte count required')
        if not isinstance(item.get('sha256'), str) or re.fullmatch('[0-9a-f]{64}', item['sha256']) is None:
            raise ValueError('declared lowercase SHA256 required')
    if len({item['url'].startswith('root://') for item in files}) != 1:
        raise ValueError('mixed local/remote workloads must be separate')
    return files


def prepare(manifest, output, core_binary, bare_binary):
    manifest, output = Path(manifest).resolve(), Path(output).resolve()
    files = manifest_inputs(manifest)
    specification, contract = canonical_contract()
    identity = sha256(manifest)
    output.mkdir(parents=True, exist_ok=False)
    # Input URLs and hash are a controller-provided identity token. Workers
    # export their actual configured URLs; readiness compares ordered membership
    # and observed counts. No input-byte validation or data access happens here.
    urls = [item['url'] for item in files]
    (output / 'inputs.txt').write_text(''.join(name + '\n' for name in urls))
    options = {
        'fileList': ','.join(urls), 'treeList': 'Events', 'saveTree': 'Events',
        'threads': '1', 'enableSystematics': 'true', 'enableSkim': 'false',
        'enableCounters': 'true', 'batch': 'true',
        'saveFile': str(output / 'unused.root'), 'metaFile': str(output / 'metadata.root'),
    }
    write_config(options, output / 'analysis.yaml')
    sources = [HERE / name for name in ('Workload.h', 'Results.h', 'ContractIdentity.h', 'contract.json', 'core.cc', 'bare.cc', 'CMakeLists.txt', 'prepare_inputs.py')]
    sources.append(HERE.parent / 'src/AgcWorkload.h')
    record = {
        'status': 'source-prepared-native-unvalidated',
        'scope': 'HT-only original AGC10-state subset; no compilation/data access/worker launch',
        'schema': 'agc-4j1b-systematics-worker-plan-v1',
        'contract_sha256': contract, 'contract': specification,
        'input_manifest': str(manifest), 'input_manifest_sha256': identity,
        'input_urls': urls, 'expected_input_events': sum(item['entries'] for item in files),
        'input_identity_scope': 'declared manifest identities only; input bytes are not opened or rehashed',
        'native_sources_sha256': {str(path): sha256(path) for path in sources},
        'commands': {
            'core': [str(Path(core_binary).resolve()), str(output / 'analysis.yaml'), str(output / 'core.json'), identity],
            'bare': [str(Path(bare_binary).resolve()), '@' + str(output / 'inputs.txt'), str(output / 'bare.json'), identity],
        },
        'workers_launched': 0, 'accepted_for_timing': False,
        'pending': ['compile both native targets privately', 'fixture full-output/one-loop agreement',
                    'actual matching native executable/runtime identities', 'matched real-file correctness',
                    'quiet-host sustained campaign with >=300s per worker'],
    }
    (output / 'plan.json').write_text(json.dumps(record, indent=2) + '\n')
    return record


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument('--input-list', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--core-binary', type=Path, required=True)
    parser.add_argument('--bare-binary', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.input_list, args.output, args.core_binary, args.bare_binary), indent=2))


if __name__ == '__main__':
    main()
