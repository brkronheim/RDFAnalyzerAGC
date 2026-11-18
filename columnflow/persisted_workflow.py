#!/usr/bin/env python3
"""Run real historical ColumnFlow persisted tasks using explicit local inputs."""
import argparse
import hashlib
import inspect
import json
import os
from pathlib import Path
import sys
import time

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--input-list', type=Path, required=True)
p.add_argument('--output', type=Path, required=True)
p.add_argument('--oracle', type=Path, required=True)
p.add_argument('--chunksize', type=int, default=500000)
p.add_argument('--verify-input-sha256', action='store_true', help='untimed preflight full input checksum verification')
p.add_argument('--reuse', action='store_true', help='explicit cache-hit scenario, never fresh throughput')
args = p.parse_args()
if args.chunksize < 500000:
    p.error('requested chunks must be at least 500000 events')
os.environ['CF_BENCHMARK_INPUTS'] = str(args.input_list.resolve())
store = Path(os.environ['CF_STORE_LOCAL'])
if store.exists() and any(store.iterdir()) and not args.reuse:
    p.error('fresh workflow requires an empty store; use a fresh --work or explicit --reuse')
items = json.loads(args.input_list.read_text())['files']
oracle_document = json.loads(args.oracle.read_text())
expected_files = oracle_document.get('input', {}).get('files', [])
if expected_files:
    assert len(expected_files) == len(items), 'oracle input count differs'
for index, item in enumerate(items):
    path = Path(item['url'])
    assert '://' not in item['url'] and path.is_file(), item['url']
    assert path.stat().st_size == item['bytes'], ('input bytes differ', item['url'])
    if expected_files:
        for key in ('url', 'bytes', 'entries', 'sha256'):
            assert expected_files[index][key] == item[key], ('oracle input identity differs', key)
    if args.verify_input_sha256:
        digest = hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda: stream.read(8*1024*1024), b''):
                digest.update(block)
        assert digest.hexdigest() == item['sha256'], ('input checksum differs', item['url'])
identity = {'input_manifest_sha256': hashlib.sha256(args.input_list.read_bytes()).hexdigest(),
    'chunksize': args.chunksize,
    'adapter_sha256': {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
        for name in ('persisted_workflow.py', 'workflow_overlay.py', 'minimal_overlay.py', 'local-law.cfg')}}
identity_path = store.parent/'benchmark-input-identity.json'
if args.reuse:
    assert identity_path.is_file() and json.loads(identity_path.read_text()) == identity, 'reuse identity differs'
else:
    identity_path.write_text(json.dumps(identity, indent=2)+'\n')
started = time.perf_counter()
import law
law.config.set('analysis', 'chunked_io_chunk_size', str(args.chunksize))
# Explicit local adapter config. Original task run/requires/output implementations stay intact.
import luigi
import awkward as ak
import numpy as np
import uproot
from coffea.nanoevents import NanoAODSchema
from columnflow.tasks.external import GetDatasetLFNs
from columnflow.tasks.calibration import CalibrateEvents
from columnflow.tasks.selection import SelectEvents
from columnflow.tasks.reduction import ReduceEvents, MergeReductionStats, MergeReducedEvents
from columnflow.tasks.production import ProduceColumns
from columnflow.tasks.histograms import CreateHistograms
from columnflow.tasks.framework.mixins import ChunkedIOMixin
from columnflow.columnar_util import ChunkedIOHandler
import workflow_overlay
NanoAODSchema.warn_missing_crossrefs = False
classes = (CalibrateEvents, SelectEvents, ReduceEvents, MergeReducedEvents, ProduceColumns, CreateHistograms)
for cls in classes:
    cls.sandbox = None

# Resource-only I/O adapter: unmodified task bodies call this shared handler.
# Tasks often open Uproot files before constructing the handler, so also bound
# Uproot defaults here (one reader and trivial decompression/interpretation).
uproot.open.defaults.update(num_workers=1,
    decompression_executor=uproot.source.futures.TrivialExecutor(),
    interpretation_executor=uproot.source.futures.TrivialExecutor(),
    handler=uproot.source.file.MultithreadedFileSource)
original_io = ChunkedIOMixin.iter_chunked_io
chunks = []
io_configuration = []
task_execution = []
@luigi.Task.event_handler(luigi.Event.START)
def task_started(task):
    task_execution.append({'event': 'start', 'task_id': task.task_id, 'family': task.task_family,
        'wall_offset_s': time.perf_counter()-started, 'run_source': inspect.getsourcefile(type(task))})
@luigi.Task.event_handler(luigi.Event.SUCCESS)
def task_finished(task):
    task_execution.append({'event': 'success', 'task_id': task.task_id, 'family': task.task_family,
        'wall_offset_s': time.perf_counter()-started})
def bounded_io(self, *sources, **kwargs):
    kwargs.update(chunk_size=args.chunksize, pool_size=1)
    for value in original_io(self, *sources, **kwargs):
        pos = value[1]
        handler = self.chunked_io
        assert handler.chunk_size == args.chunksize and handler.pool_size == 1
        if pos.index == 0:
            for source in handler.source_objects:
                if isinstance(source, uproot.ReadOnlyDirectory):
                    rootfile = source.file
                    io_configuration.append({'task_id': self.task_id,
                        'source': type(rootfile.source).__name__,
                        'decompression_executor': type(rootfile.decompression_executor).__name__,
                        'interpretation_executor': type(rootfile.interpretation_executor).__name__,
                        'reader_workers': getattr(rootfile.source, '_num_workers', None)})
        root_sources = [source for source in handler.source_objects if isinstance(source, uproot.ReadOnlyDirectory)]
        source_file = str(root_sources[0].file.file_path) if len(root_sources) == 1 else None
        chunks.append({'task_id': self.task_id, 'family': self.task_family, 'file': source_file,
            'start': pos.entry_start, 'stop': pos.entry_stop, 'entries': pos.entry_stop-pos.entry_start})
        yield value
ChunkedIOMixin.iter_chunked_io = bounded_io

params = dict(analysis='workflow_overlay.analysis', config='minimal_local', dataset='tt_powheg',
    shift='nominal', version='minimal_local_v1')
nfiles = len(workflow_overlay.paths)
stages = []
all_tasks = []
def build_stage(name, tasks):
    for task in tasks:
        if hasattr(task, 'workflow'):
            assert task.workflow == 'local', task
        assert getattr(task, 'effective_sandbox', law.NO_STR) in (None, law.NO_STR), task
    cached = [task.complete() for task in tasks]
    if not args.reuse:
        assert not any(cached), ('unexpected cached fresh stage', name)
    before = time.perf_counter()
    ok = luigi.build(tasks, local_scheduler=True, workers=1, detailed_summary=True,
        log_level='INFO')
    wall = time.perf_counter()-before
    if not ok:
        raise RuntimeError(f'ColumnFlow stage {name} failed: {ok.summary_text}')
    assert all(task.complete() for task in tasks), name
    stage = {'name': name, 'wall_s': wall, 'tasks': [task.task_id for task in tasks],
        'cached_before': cached}
    stages.append(stage)
    all_tasks.extend(tasks)
    print('STAGE', json.dumps(stage), flush=True)

setup_s = time.perf_counter()-started
executing = time.perf_counter()
build_stage('lfns', [GetDatasetLFNs(**{k: v for k, v in params.items() if k != 'version'})])
for name, cls in [('calibration', CalibrateEvents), ('selection', SelectEvents), ('reduction', ReduceEvents)]:
    build_stage(name, [cls(**params, branch=i, workflow='local') for i in range(nfiles)])
build_stage('reduction_stats', [MergeReductionStats(**params)])
merge = MergeReducedEvents(**params, tree_index=-1, workflow='local')
build_stage('merge_reduced', [merge])
# The real merge stats determine these branches, without a hardcoded merge factor.
production = ProduceColumns(**params, workflow='local')
histograms = CreateHistograms(**params, workflow='local', variables=('ht',))
build_stage('production', [production])
build_stage('histograms', [histograms])
execute_s = time.perf_counter()-executing
workflow_wall = time.perf_counter()-started

# Read persisted outputs only after the measured source-to-final-output interval.
from collections import defaultdict
stats = defaultdict(float)
for i in range(nfiles):
    task = SelectEvents(**params, branch=i, workflow='local')
    for key, value in task.output()['stats'].load(formatter='json').items():
        stats[key] += value
h = None
for branch in histograms.get_branch_tasks().values():
    hist = branch.output()['hists'].load(formatter='pickle')['ht']
    current = hist[{name: sum for name in ('category','process','shift')}]
    h = current if h is None else h+current
counts = {'input': int(stats['num_events']), 'selected': int(stats['num_events_selected'])}
import importlib.metadata
output = {'setup_s': setup_s, 'execute_s': execute_s,
    'timing_scope': 'execute_s: all fresh local CF scheduler builds, persisted ROOT-to-Parquet-to-histogram workflow; excludes imports/input validation/output verification',
    'packages': {name: importlib.metadata.version(name) for name in ('coffea','awkward','uproot','pyarrow','numpy','law','order')},
    'imported_modules': {name: getattr(sys.modules.get(name), '__file__', None) for name in ('columnflow','law','workflow_overlay','minimal_overlay','coffea')},
    'backend': 'columnflow-historical-persisted',
    'contract': 'minimalHT25bins50-550/unitweights/exactly1strictbtag',
    'counts': counts, 'bookkeeping': {'genweight_sum': stats['sum_mc_weight'],
        'genweight_sign_sum': stats['sum_mc_weight_sign']},
    'histograms': {'ht': {'sumw': h.values(flow=True).tolist(), 'sumw2': h.variances(flow=True).tolist()}},
    'input': json.loads(args.input_list.read_text()), 'requested_chunksize': args.chunksize,
    'reader_pool_size': 1, 'actual_chunks': chunks, 'staged_workflow': True,
    'io_configuration': io_configuration, 'task_execution': task_execution,
    'input_validation': {'manifest_matches_oracle': bool(expected_files), 'bytes_checked': True,
        'sha256_checked_this_process': args.verify_input_sha256, 'excluded_from_workflow_wall': True},
    'timing': {'workflow_wall_s': workflow_wall, 'events_per_second_khz': counts['input']/workflow_wall/1000,
        'scope': 'imports/config plus all local scheduler builds through final persisted histograms; excludes verification',
        'scenario': 'reuse' if args.reuse else 'fresh'}, 'stages': stages,
    'task_sources': {cls.task_family: {'path': inspect.getsourcefile(cls),
        'sha256': hashlib.sha256(Path(inspect.getsourcefile(cls)).read_bytes()).hexdigest()}
        for cls in (*classes, GetDatasetLFNs, MergeReductionStats)},
    'task_ids': [task.task_id for task in all_tasks],
    'products': [{'path': str(path), 'bytes': path.stat().st_size,
        'sha256': hashlib.sha256(path.read_bytes()).hexdigest()} for path in sorted(store.rglob('*')) if path.is_file()],
    'complete': False}
output['intermediate_bytes'] = sum(item['bytes'] for item in output['products']
    if item['path'].endswith('.parquet'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'benchmarks'))
from agc_compare import compare
oracle = oracle_document
if 'runs' in oracle:
    oracle = oracle['runs'][0]
for key, value in counts.items():
    assert oracle['counts'][key] == value, (key, oracle['counts'][key], value)
for key, value in output['bookkeeping'].items():
    assert np.isclose(oracle['bookkeeping'][key], value, rtol=1e-10, atol=1e-8), (key, value)
output['comparison'] = compare(oracle, output)
assert output['comparison']['equal'], output['comparison']
output['complete'] = True
output['oracle'] = {'path': str(args.oracle.resolve()), 'sha256': hashlib.sha256(args.oracle.read_bytes()).hexdigest()}
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(json.dumps(output, indent=2)+'\n')
print(json.dumps({key: output[key] for key in ('counts','bookkeeping','timing','intermediate_bytes','comparison','complete')}, indent=2))
