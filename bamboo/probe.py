#!/usr/bin/env python3
"""Capture the isolated Bamboo runtime and actual backend factory contract."""
import argparse
import hashlib
import importlib.metadata as metadata
import inspect
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys


def sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--source-archive', required=True, type=Path)
    args = parser.parse_args()
    import ROOT
    import bamboo
    from bamboo import dataframebackend as backend
    from bamboo.root import gbl
    # Import may emit Cling errors while reporting success. Exercise the Boost-
    # dependent native type explicitly so missing range headers cannot pass.
    if gbl.rdfhelpers.IndexRange['unsigned int'](3).size() != 3:
        raise RuntimeError('Bamboo native range helper failed')
    directory = Path(bamboo.__file__).parent
    packages = {d.metadata['Name']: d.version for d in metadata.distributions()}
    headers = os.environ.get('ROOT_INCLUDE_PATH', '').split(os.pathsep)
    root_libraries = {}
    root_library_directory = Path(subprocess.check_output(['root-config', '--libdir'], text=True).strip())
    for name in ('libCore.so', 'libROOTDataFrame.so', 'libcppyy.so', 'libCling.so'):
        path = root_library_directory / name
        if path.is_file():
            root_libraries[str(path.resolve())] = sha256(path)
    toolchain = {}
    for name in ('c++', 'cmake', 'root-config'):
        tool = shutil.which(name)
        if tool:
            output = subprocess.check_output([tool, '--version'], text=True, stderr=subprocess.STDOUT)
            toolchain[name] = {'path': str(Path(tool).resolve()), 'version': output.strip()}
    cpu = {}
    for line in Path('/proc/cpuinfo').read_text().splitlines():
        if ':' in line:
            key, value = (part.strip() for part in line.split(':', 1))
            if key in ('model name', 'flags') and key not in cpu:
                cpu[key] = value
    report = {
        'complete': True, 'date': '2026-11-06', 'scope': 'installation/native feature probe, not throughput',
        'python': {'executable': sys.executable, 'version': sys.version, 'base_prefix': sys.base_prefix},
        'platform': platform.platform(), 'root': {'version': ROOT.gROOT.GetVersion(), 'path': ROOT.__file__,
                                                 'library_sha256': root_libraries},
        'bamboo': {'version': bamboo.__version__, 'path': str(directory),
                   'source_archive_sha256': sha256(args.source_archive),
                   'release_git_commit': '20c01999681cea0d6561c1c540271c130453e8c9',
                   'official_head_at_probe': 'ce07bd52afa6ddd7fd7d1aa3a36a6ffd90ad36c8',
                   'installed_file_sha256': {str(p.relative_to(directory)): sha256(p)
                       for p in sorted(directory.rglob('*')) if p.is_file() and '__pycache__' not in p.parts}},
        'packages': packages, 'tools': toolchain, 'cpu': cpu,
        'ROOT_INCLUDE_PATH': headers,
        'boost': {'version': '1.88.0', 'path': headers[0],
                  'version_header_sha256': sha256(Path(headers[0]) / 'boost/version.hpp')},
        'backend_factory_source': inspect.getsource(backend.getBackend),
        'backends': {
            'dataframe': {'class': backend.DataframeBackend.__name__, 'native_range_probe': 'passed',
                          'minimal_ht': 'smoke validated; see sibling results'},
            'lazy': {'available_as_distinct_backend': False,
                     'reason': '1.1.0 getBackend only specializes debug/compiled; lazy falls back to default'},
            'compiled': {'class': backend.FullyCompiledBackend.__name__, 'implementation_present': True,
                         'minimal_ht': 'not executed; scalar bookkeeping/export adapter pending'},
        },
    }
    args.output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
