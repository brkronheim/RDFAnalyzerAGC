#!/usr/bin/env python3
"""Bounded-child payload: local input byte checks, never an event reader."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import os
import stat
import sys


def identity(value):
    """Ignore read-induced atime, retain identity/content-change indicators."""
    return {name: getattr(value, 'st_' + name)
            for name in ('dev', 'ino', 'mode', 'size', 'mtime_ns', 'ctime_ns')}


def digest(path, expected_identity=None):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        if expected_identity is not None and identity(os.fstat(stream.fileno())) != expected_identity:
            raise ValueError('opened input identity changed: ' + str(path))
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(block)
        if expected_identity is not None and identity(os.fstat(stream.fileno())) != expected_identity:
            raise ValueError('opened input changed during hashing: ' + str(path))
    return result.hexdigest()


def check(files, gate):
    if len(files) != 6 or len({str(Path(item['url']).resolve()) for item in files}) != 6:
        raise ValueError('six distinct physical local targets required')
    rows, physical = [], set()
    for item in files:
        if '://' in item['url'] or not Path(item['url']).is_absolute():
            raise ValueError('absolute local inputs required')
        host = gate(True)
        path = Path(item['url'])
        before = identity(path.stat())
        if not stat.S_ISREG(before['mode']) or before['size'] != item['bytes']:
            raise ValueError('actual input type/size differs: ' + str(path))
        key = (before['dev'], before['ino'])
        if key in physical:
            raise ValueError('six distinct physical dev/inode pairs required')
        physical.add(key)
        if digest(path, before) != item['sha256']:
            raise ValueError('actual input size/SHA differs: ' + str(path))
        after = identity(path.stat())
        if before != after:
            raise ValueError('input changed during hashing: ' + str(path))
        rows.append(dict(url=item['url'], bytes=item['bytes'], sha256=item['sha256'],
                         entries_declared=item['entries'], host_gate=host, before=before, after=after))
    return rows


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('--input-list', type=Path, required=True)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--gate-helper', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    if not args.run:
        print(json.dumps(dict(scope='plan only; explicit --run performs six local byte checks', input_list=str(args.input_list))))
        return
    if digest(args.input_list) != args.manifest_sha256:
        raise ValueError('raw input manifest changed')
    module_spec = importlib.util.spec_from_file_location('frozen_input_hash_gate', args.gate_helper)
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    rows = check(json.loads(args.input_list.read_text())['files'], module.require_ready)
    if digest(args.input_list) != args.manifest_sha256:
        raise ValueError('raw input manifest changed during check')
    with args.output.open('x') as stream:
        json.dump(dict(accepted=True, scope='actual bytes/size only; entry counts remain declared until event coverage', files=rows), stream, indent=2)
        stream.write('\n')


if __name__ == '__main__':
    main()
