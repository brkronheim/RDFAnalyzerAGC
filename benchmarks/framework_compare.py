#!/usr/bin/env python3
"""Frozen fresh-process minimal-HT comparisons across real framework adapters.

This is an explicitly small matched workload, not the complete AGC task. The
ColumnFlow persisted workflow is a different I/O scope and is reported separately.
Use --smoke only for readiness checks, never for a performance conclusion.
"""
import argparse
import importlib.metadata
import json
import math
import os
from pathlib import Path
import runpy
import shutil
import statistics
import subprocess
import sys
import time

from agc_compare import ANALYSIS, REPO, compare, digest
from benchmark_inputs import DEFAULT_CHUNKSIZE, inspect_inputs, load_inputs
from process_metrics import run_monitored
from runtime_artifacts import copy_verified, freeze_project_libraries, rdf_runtime_environment, freeze_python_frontend
from replay_inputs import create_replay_inputs, scale_payload, replay_coverage

NATIVE = ('core', 'python', 'hybrid', 'bare', 'bamboo-dataframe', 'bamboo-compiled')
ARRAY = ('coffea', 'legacy-coffea', 'pocket', 'columnflow-taf', 'columnflow-workflow')
BACKENDS = NATIVE + ARRAY
BRANCHES = ('genWeight', 'Jet_pt', 'Jet_eta', 'Jet_btagCSVV2', 'Jet_jetId',
    'Electron_pt', 'Electron_eta', 'Electron_cutBased', 'Electron_sip3d',
    'Muon_pt', 'Muon_eta', 'Muon_tightId', 'Muon_sip3d', 'Muon_pfRelIso04_all')
THREAD_ENV = {name: '1' for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS',
    'MKL_NUM_THREADS', 'NUMBA_NUM_THREADS', 'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS',
    'BLIS_NUM_THREADS', 'ROOT_MAX_THREADS', 'ARROW_NUM_THREADS')}


def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def snapshot_hashes(root):
    return {str(path.relative_to(root)):digest(path) for path in root.rglob('*')
        if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc'}


def check_input_stats(expected):
    for path, identity in expected.items():
        state = Path(path).stat()
        if (state.st_size, state.st_mtime_ns, state.st_ino) != identity:
            raise RuntimeError('local input changed after checksum preflight: '+path)


def host_metadata(cpu):
    topology=Path(f'/sys/devices/system/cpu/cpu{cpu}/topology')
    def text(path):
        return path.read_text().strip() if path.is_file() else None
    model=next((line.split(':',1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines()
        if line.startswith('model name')),None)
    return {'cpu_model':model,'logical_cpus':os.cpu_count(),'allowed_affinity':sorted(os.sched_getaffinity(0)),
        'selected_cpu':cpu,'selected_core_id':text(topology/'core_id'),
        'selected_package_id':text(topology/'physical_package_id'),
        'selected_smt_siblings':text(topology/'thread_siblings_list'),
        'loadavg':text(Path('/proc/loadavg')),'memory':{line.split(':',1)[0]:line.split(':',1)[1].strip()
            for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith(('MemTotal:','MemAvailable:'))},
        'exclusivity':'affinity-constrained shared host; no CPU reservation, sibling activity or cache-control guarantee'}


def runtime_metadata():
    """Record isolated dependencies and actual imported module locations."""
    names = ('ROOT', 'rdfanalyzer', 'rdfanalysis', 'rdfworkflow', 'coffea',
        'pocket_coffea', 'bamboo', 'columnflow', 'awkward', 'uproot', 'numpy', 'hist', 'law', 'order', 'urllib3')
    return {'interpreter': sys.executable, 'version': sys.version,
        'packages': sorted(({'name': item.metadata['Name'], 'version': item.version,
            'location': str(item.locate_file('')), 'direct_url': item.read_text('direct_url.json')}
            for item in importlib.metadata.distributions()), key=lambda item: item['name'].lower()),
        'loaded_modules': {name: str(getattr(sys.modules[name], '__file__', None))
            for name in names if name in sys.modules},
        'affinity': sorted(os.sched_getaffinity(0)),
        'native_include_environment': {name: os.environ.get(name) for name in ('ROOT_INCLUDE_PATH', 'CPLUS_INCLUDE_PATH')},
        'thread_environment': {name: os.environ.get(name) for name in THREAD_ENV}}


def array_worker(argv):
    """Run the existing real processor adapters with bounded Uproot executors.

    Uproot4 legacy Runner does not accept the modern uproot_options argument.
    Applying this at its public open boundary covers both versions and preserves
    their genuine Runner/schema/processor/Pocket lifecycle.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument('--script', type=Path, required=True)
    parser.add_argument('arguments', nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    import uproot
    from coffea.nanoevents import NanoEventsFactory
    original_open, original_events = uproot.open, NanoEventsFactory.events
    io_records, chunks = [], []

    def bounded_open(*positional, **kwargs):
        kwargs.update(num_workers=1,
            decompression_executor=uproot.source.futures.TrivialExecutor(),
            interpretation_executor=uproot.source.futures.TrivialExecutor())
        source = original_open(*positional, **kwargs)
        rootfile = getattr(source, 'file', source)
        record = {'source': type(rootfile.source).__name__, 'source_requested_workers': 1,
            'decompression_executor': type(rootfile.decompression_executor).__name__,
            'interpretation_executor': type(rootfile.interpretation_executor).__name__}
        if record not in io_records:
            io_records.append(record)
        return source

    def observed_events(self, *positional, **kwargs):
        events = original_events(self, *positional, **kwargs)
        metadata = getattr(events, 'metadata', {})
        record = {'entries': len(events), **{name: metadata[name] for name in
            ('filename', 'entrystart', 'entrystop') if name in metadata}}
        # One factory call per real Runner work item; do not infer balanced chunks
        # from the requested size (the legacy Runner rounds file partitions).
        chunks.append(record)
        return events

    uproot.open, NanoEventsFactory.events = bounded_open, observed_events
    arguments = args.arguments[1:] if args.arguments[:1] == ['--'] else args.arguments
    sys.argv = [str(args.script), *arguments]
    runpy.run_path(str(args.script), run_name='__main__')
    output = Path(arguments[arguments.index('--output') + 1])
    result = json.loads(output.read_text())
    result.update(io_configuration=io_records, actual_chunks=chunks,
        runtime=runtime_metadata(), io_policy='public Uproot open boundary; one source worker and synchronous decompression/interpretation')
    if not io_records or not chunks:
        raise RuntimeError('array worker did not observe genuine Uproot/Runner chunks')
    if sum(chunk['entries'] for chunk in chunks) != result['counts']['input']:
        raise RuntimeError('observed Runner chunks do not cover the input exactly once')
    if '--input-list' in arguments:
        path = Path(arguments[arguments.index('--input-list') + 1])
        document = json.loads(path.read_text())
        if isinstance(document, dict) and 'replay' in document:
            result['replay_coverage'] = replay_coverage(load_inputs(manifest=path), chunks)
    save(output, result)


def hybrid_worker(argv):
    """A stdlib-only parent steering the same separately compiled analysis."""
    parser = argparse.ArgumentParser()
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    from rdfworkflow import CppAnalysisSpec
    start = time.perf_counter()
    native = args.output.with_name('native-result.json')
    spec = CppAnalysisSpec(str(args.executable), ('{asset:config}', '{output:summary}'),
        working_directory=str(args.output.parent), assets={'config': str(args.config)},
        outputs={'summary': str(native)})
    spec.run(args.output.parent/'controller')
    result = json.loads(native.read_text())
    result.update(controller_s=time.perf_counter()-start, runtime=runtime_metadata(),
        controller_scope='stdlib Python CppAnalysisSpec prepare, hash, child launch and completion; native setup/execute timings retained')
    if any(name in sys.modules for name in ('ROOT', 'rdfanalyzer', 'numpy', 'numba')):
        raise RuntimeError('hybrid steering imported an event runtime')
    save(args.output, result)


def schedule(backends, chunksizes, repeats):
    """Rotate all backend/scan points; native paths run once per repetition."""
    points = [(backend, chunk) for backend in backends
        for chunk in (chunksizes if backend in ARRAY else (None,))]
    result = []
    for repeat in range(repeats):
        # A half-list rotation plus reversal changes both early/late positions.
        offset = (repeat * max(1, len(points)//repeats)) % len(points)
        order = points[offset:] + points[:offset]
        if repeat % 2:
            order.reverse()
        result.extend((repeat, backend, chunk) for backend, chunk in order)
    return result


def validate_payload(reference, candidate):
    result = compare(reference, candidate)
    if set(reference['bookkeeping']) != set(candidate['bookkeeping']):
        result['differences'].append('bookkeeping inventories differ')
    for name, value in reference['bookkeeping'].items():
        if name not in candidate['bookkeeping'] or not math.isclose(
                value, candidate['bookkeeping'][name], rel_tol=1e-10, abs_tol=1e-8):
            result['differences'].append('bookkeeping differs: ' + name)
    result['equal'] = not result['differences']
    if any(len(hist[field]) != 27 for hist in candidate['histograms'].values() for field in ('sumw', 'sumw2')):
        raise ValueError('minimal HT must include 25 bins plus both flow bins')
    return result


def oracle_from(path, validated, mirrored=False):
    source = json.loads(path.read_text())
    if source.get('complete') is not True:
        raise ValueError('completed accepted comparison reference required')
    records = source['input']['files']
    if len(records) != len(validated['files']):
        raise ValueError('reference input inventory differs')
    for expected, actual in zip(records, validated['files'], strict=True):
        keys = ('bytes', 'entries', 'adler32') if mirrored else ('url', 'sha256', 'bytes', 'entries')
        for key in keys:
            if key not in expected or key not in actual or expected[key] != actual[key]:
                raise ValueError('reference input differs: ' + key)
    reference = source['runs'][0]
    if 'selected' in reference['counts']:
        return {key: reference[key] for key in ('counts', 'histograms', 'bookkeeping')}
    raise ValueError('reference must be the accepted minimal-HT comparison, including bookkeeping')


def freeze_runtime(destination, native_directory, python_directory, columnflow_reference=None, *, bootstrap=None, build_directory=None):
    destination.mkdir()
    for name in ('rdf-agc-simple', 'rdf-agc-simple-bare'):
        source = native_directory/name
        if source.is_file():
            copy_verified(source, destination/name)
    python = destination/'python'
    python.mkdir()
    for path in python_directory.glob('rdfanalyzer*.so'):
        copy_verified(path, python/path.name)
    # Copy the complete frontend closure rather than the obsolete single-file
    # rdfanalysis snapshot; newer modules import declarations/settings/modules.
    freeze_python_frontend(REPO,python)
    copy_verified(ANALYSIS/'python/kernels.py', python/'kernels.py')
    for name in ('simple', 'bamboo', 'columnflow', 'src'):
        shutil.copytree(ANALYSIS/name, destination/name,
            ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    helpers = destination/'benchmarks'
    helpers.mkdir()
    for helper in Path(__file__).parent.glob('*.py'):
        copy_verified(helper, helpers/helper.name)
    if columnflow_reference is not None:
        shutil.copytree(columnflow_reference, destination/'columnflow-reference',
            ignore=shutil.ignore_patterns('.git', '__pycache__', '*.pyc'))
    copy_verified(ANALYSIS/'CMakeLists.txt',destination/'AGC-CMakeLists.txt')
    for name in ('NOTICE','agc-reference.json'):
        copy_verified(ANALYSIS/name,destination/name)
    if bootstrap is not None:
        shutil.copytree(bootstrap,destination/'bootstrap',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    libraries = freeze_project_libraries(destination, REPO, build_directory=build_directory)
    return libraries


def environment(runtime, backend, work):
    result = dict(os.environ, **THREAD_ENV)
    work.mkdir(parents=True, exist_ok=True)
    cache=work/'numba-cache'
    cache.mkdir(exist_ok=False)
    result['NUMBA_CACHE_DIR']=str(cache)
    result['PYTHONPATH'] = os.pathsep.join(map(str, (runtime/'python', runtime/'benchmarks')))
    # ROOT's environment-owned ABI Python directory is needed by the native
    # binding. Keep only explicitly supplied bootstrap/ROOT paths, never a
    # production checkout frontend that could mask an incomplete snapshot.
    if os.environ.get('ROOTSYS'):
        result['PYTHONPATH'] += os.pathsep + str(Path(os.environ['ROOTSYS'])/'lib')
    bootstrap = runtime/'bootstrap'
    if bootstrap.is_dir():
        result['PYTHONPATH'] += os.pathsep + str(bootstrap)
    if backend.startswith('columnflow'):
        helper = runtime/'columnflow/run_local.py'
        values = runpy.run_path(str(helper))['environment'](runtime/'columnflow-reference', work)
        values.update(THREAD_ENV)
        cf=runtime/'columnflow-reference/modules/columnflow'
        values['PYTHONPATH'] = os.pathsep.join((result['PYTHONPATH'],str(cf/'modules/law'),
            str(cf/'modules/order'),values['PYTHONPATH']))
        values['NUMBA_CACHE_DIR']=str(cache)
        result = values
    if backend in ('core', 'python', 'hybrid'):
        result = rdf_runtime_environment(runtime, result)
    return result


def native_config(directory, validated):
    settings = {'fileList': ','.join(item['url'] for item in validated['files']),
        'saveFile': str(directory/'unused.root'), 'metaFile': str(directory/'metadata.root'),
        'saveTree': 'Events', 'treeList': 'Events', 'threads': '1', 'enableSkim': 'false',
        'enableSystematics': 'false', 'enableCounters': 'true', 'batch': 'true'}
    config = directory/'analysis.txt'
    config.write_text(''.join(f'{name}={value}\n' for name, value in settings.items()))
    python_config = directory/'analysis.json'
    save(python_config, {'files': [item['url'] for item in validated['files']],
        'output': str(directory/'unused.root'), 'skim': False, 'systematics': False,
        'options': {key: settings[key] for key in ('metaFile', 'batch', 'enableCounters')}})
    return config, python_config


def command_for(backend, chunk, args, runtime, manifest, oracle, directory, bamboo_build):
    result = directory/'result.json'
    config, python_config = native_config(directory, args.validated)
    helper = runtime/'benchmarks/framework_compare.py'
    if backend == 'core':
        return [str(runtime/'rdf-agc-simple'), str(config), str(result)]
    if backend == 'bare':
        files = ','.join(item['url'] for item in args.validated['files'])
        if args.input_passes > 1:
            file_list = directory/'input-files.txt'
            file_list.write_text(''.join(item['url']+'\n' for item in args.validated['files']))
            files = '@'+str(file_list)
        return [str(runtime/'rdf-agc-simple-bare'), files, str(result)]
    if backend == 'python':
        return [str(args.python), str(runtime/'simple/analysis.py'), '--config', str(python_config), '--output', str(result)]
    if backend == 'hybrid':
        return [str(args.python), '-S', str(helper), '_hybrid-worker', '--executable', str(runtime/'rdf-agc-simple'),
            '--config', str(config), '--output', str(result)]
    if backend in ('coffea', 'legacy-coffea', 'pocket'):
        interpreter = args.legacy_python if backend in ('legacy-coffea', 'pocket') else args.python
        return [str(interpreter), str(helper), '_array-worker', '--script', str(runtime/'simple/array_analysis.py'), '--',
            '--input-list', str(manifest), '--output', str(result), '--chunksize', str(chunk), *(['--pocket'] if backend == 'pocket' else [])]
    if backend.startswith('bamboo-'):
        mode = backend.removeprefix('bamboo-')
        return [str(args.bamboo_python), *(['-S'] if mode=='compiled' else []),
            str(runtime/'bamboo/minimal_ht.py'), '--input-list', str(manifest),
            '--output', str(result), '--backend', mode,
            *(['--stage', 'run', '--build-dir', str(bamboo_build)] if mode == 'compiled' else [])]
    if backend == 'columnflow-taf':
        return [str(args.columnflow_python), str(runtime/'columnflow/minimal_ht.py'), '--input-list', str(manifest),
            '--output', str(result), '--oracle', str(oracle), '--chunksize', str(chunk)]
    if backend == 'columnflow-workflow':
        # The persisted adapter has a separate CLI and fresh store per worker;
        # never silently replace it with the TAF-only diagnostic.
        return [str(args.columnflow_python), str(runtime/'columnflow/persisted_workflow.py'),
            '--input-list', str(manifest), '--output', str(result),
            '--oracle', str(oracle), '--chunksize', str(chunk)]
    raise ValueError('unsupported backend: ' + backend)


def preflight(args):
    required = {'core': args.native_directory/'rdf-agc-simple', 'hybrid': args.native_directory/'rdf-agc-simple',
        'bare': args.native_directory/'rdf-agc-simple-bare', 'python': args.python,
        'coffea': args.python, 'legacy-coffea': args.legacy_python, 'pocket': args.legacy_python,
        'bamboo-dataframe': args.bamboo_python, 'bamboo-compiled': args.bamboo_python,
        'columnflow-taf': args.columnflow_python, 'columnflow-workflow': args.columnflow_python}
    if args.bootstrap is not None and not args.bootstrap.is_dir():
        raise ValueError('--bootstrap must be a directory')
    runtime_options = {'legacy-coffea': '--legacy-python', 'pocket': '--legacy-python',
        'bamboo-dataframe': '--bamboo-python', 'bamboo-compiled': '--bamboo-python',
        'columnflow-taf': '--columnflow-python', 'columnflow-workflow': '--columnflow-python'}
    for backend in args.backends:
        if required[backend] is None:
            raise ValueError(f'{backend} requires {runtime_options[backend]}')
        if not required[backend].is_file():
            raise ValueError(f'{backend} runtime unavailable: {required[backend]}')
        if backend.startswith('columnflow') and (args.columnflow_reference is None or not args.columnflow_reference.is_dir()):
            raise ValueError('selected ColumnFlow requires an explicit restored reference directory')
    if 'columnflow-workflow' in args.backends and not (ANALYSIS/'columnflow/persisted_workflow.py').is_file():
        raise ValueError('persisted ColumnFlow workflow adapter unavailable; do not substitute TAF replay')
    if any(backend in args.backends for backend in ('core', 'hybrid', 'python')):
        if not list(args.python_directory.glob('rdfanalyzer*.so')):
            raise ValueError('native Python extension unavailable in requested Python runtime')


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ['_array-worker']:
        return array_worker(argv[1:])
    if argv[:1] == ['_hybrid-worker']:
        return hybrid_worker(argv[1:])
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--input-list', type=Path, required=True)
    parser.add_argument('--validation-source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--python', type=Path, default=Path(sys.executable))
    parser.add_argument('--legacy-python', type=Path)
    parser.add_argument('--bamboo-python', type=Path)
    parser.add_argument('--columnflow-python', type=Path)
    parser.add_argument('--columnflow-reference', type=Path)
    parser.add_argument('--bootstrap', type=Path, help='optional Python bootstrap directory to freeze')
    parser.add_argument('--build-directory', type=Path, default=REPO/'build',
                        help='configured build containing CMakeCache.txt and native runtime libraries')
    parser.add_argument('--native-directory', type=Path)
    parser.add_argument('--python-directory', type=Path)
    parser.add_argument('--cpu', type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--chunksizes', type=int, nargs='+', default=[500_000, 1_000_000, 2_000_000])
    parser.add_argument('--backends', choices=BACKENDS, nargs='+', default=list(BACKENDS))
    parser.add_argument('--smoke', action='store_true', help='allow one repetition; readiness only')
    parser.add_argument('--mirrored-inputs', action='store_true', help='require matching entries/bytes/actual Adler32 instead of identical local URLs/SHA256')
    parser.add_argument('--timeout', type=float, default=1800)
    parser.add_argument('--input-passes', type=int, default=1,
        help='explicit local file replay in one graph/Runner; physical inputs hashed once')
    parser.add_argument('--minimum-execute-seconds', type=float, default=0,
        help='require every measured worker execute interval to meet this duration')
    parser.add_argument('--monitor-interval', type=float, default=.05,
        help='resource sample interval; use 1 second for sustained jobs')
    args = parser.parse_args(argv)
    args.build_directory = args.build_directory.absolute()
    if args.native_directory is None:
        args.native_directory = args.build_directory/'analyses/AGC'
    if args.python_directory is None:
        args.python_directory = args.build_directory/'python'
    if args.repeats < (1 if args.smoke else 3):
        parser.error('at least three fresh-process repeats required, or use explicitly labeled --smoke')
    if not args.chunksizes or min(args.chunksizes) < DEFAULT_CHUNKSIZE or len(set(args.chunksizes)) != len(args.chunksizes):
        parser.error('unique requested chunksizes of at least 500000 events required')
    if len(set(args.backends)) != len(args.backends):
        parser.error('duplicate selected backends')
    if args.input_passes < 1 or not math.isfinite(args.minimum_execute_seconds) or args.minimum_execute_seconds < 0:
        parser.error('positive input passes and finite nonnegative minimum duration required')
    if not math.isfinite(args.timeout) or args.timeout <= args.minimum_execute_seconds:
        parser.error('timeout must be finite and exceed the minimum duration')
    if not math.isfinite(args.monitor_interval) or not .05 <= args.monitor_interval <= 10:
        parser.error('monitor interval must be between .05 and 10 seconds')
    if args.cpu not in os.sched_getaffinity(0):
        parser.error('requested CPU is outside current allowed affinity')
    args.output = args.output.absolute()
    if args.output.exists():
        parser.error('output exists; choose a fresh campaign directory')
    preflight(args)
    items = load_inputs(manifest=args.input_list)
    if any(item['url'].startswith('root://') for item in items) and any(name.startswith('columnflow') for name in args.backends):
        parser.error('historical ColumnFlow adapter currently supports local explicit inputs only')
    args.validated = inspect_inputs(items, BRANCHES, checksums=args.mirrored_inputs)
    unique_inputs = args.validated
    input_stats={item['url']:(Path(item['url']).stat().st_size,Path(item['url']).stat().st_mtime_ns,
        Path(item['url']).stat().st_ino) for item in items if not item['url'].startswith('root://')}
    oracle = oracle_from(args.validation_source, args.validated, args.mirrored_inputs)
    args.output.mkdir(parents=True, exist_ok=False)
    runtime = args.output/'runtime'
    libraries = freeze_runtime(runtime, args.native_directory, args.python_directory,
        args.columnflow_reference if any(name.startswith('columnflow') for name in args.backends) else None,
        bootstrap=args.bootstrap, build_directory=args.build_directory)
    frozen_hashes=snapshot_hashes(runtime)
    if args.input_passes > 1:
        args.validated = create_replay_inputs(unique_inputs, args.input_passes, args.output/'replay-inputs')
        oracle = scale_payload(oracle, args.input_passes)
    manifest, oracle_path = args.output/'inputs.json', args.output/'oracle.json'
    save(manifest, args.validated)
    save(oracle_path, oracle)
    for name in ('python', 'legacy_python', 'bamboo_python', 'columnflow_python'):
        if (interpreter := getattr(args, name)) is not None:
            setattr(args, name, interpreter.absolute())
    points = schedule(args.backends, args.chunksizes, args.repeats)
    info = {'complete': False, 'smoke_only': args.smoke, 'input': args.validated,
        'unique_input': unique_inputs, 'input_passes': args.input_passes,
        'minimum_execute_seconds': args.minimum_execute_seconds,
        'monitor_interval_s': args.monitor_interval,
        'contract': 'nominal AGC minimal 4j1b HT: exactly one lepton and strict b tag,25 bins50–550GeV+flows,unit weights,float64 HT,all-input genweight/sign sums',
        'comparison_scope': 'local/explicit input ROOT processing with one physical CPU budget; no exclusivity claim; ColumnFlow persisted workflow has additional Parquet I/O and orchestration',
        'reference': {'path': str(args.validation_source.absolute()), 'sha256': digest(args.validation_source)},
        'backends': args.backends, 'requested_chunksizes': args.chunksizes,
        'cpu': args.cpu, 'thread_environment': THREAD_ENV, 'dynamic_runtime': libraries,
        'host_start':host_metadata(args.cpu),'runtime_sha256':frozen_hashes,
        'source_revision':subprocess.check_output(['git','-C',str(REPO),'rev-parse','HEAD'],text=True).strip(),
        'source_identity':'commit is provenance only; frozen per-file hashes describe this dirty checkout',
        'configured_build_cache_sha256':digest(args.build_directory/'CMakeCache.txt'),
        'jit_cache_policy':'fresh empty campaign-owned NUMBA_CACHE_DIR per worker/probe; no persistent disk-cache reuse; ROOT.Numba process cache starts empty in every fresh worker',
        'extra_outputs':'RDFAnalyzerCore native/Python/hybrid lifecycle also writes metadata/counters; bare ROOT/Bamboo produce only declared histograms/bookkeeping; full worker and execute scopes are both retained',
        'schedule': [{'repeat': r, 'backend': b, 'requested_chunksize': c} for r,b,c in points],
        'runs': [], 'builds': [], 'environment_probes': {},
        'timing_definition': 'wall_s: fresh process including imports/setup/JIT/controller/execute/export; execute_s: adapter-reported event execution scope; compiled build is separate; rates use input entries exactly once',
        'native_build_scope': 'pre-existing separately compiled native binaries; toolchain build cost not remeasured by this processing campaign'}
    results = args.output/'results.json'
    save(results, info)
    # Snapshot dependency environments before any competitive processing.
    probe_names = {'core': args.python, 'python': args.python, 'hybrid': args.python, 'bare': args.python,
        'coffea': args.python, 'legacy-coffea': args.legacy_python, 'pocket': args.legacy_python,
        'bamboo-dataframe': args.bamboo_python, 'bamboo-compiled': args.bamboo_python,
        'columnflow-taf': args.columnflow_python, 'columnflow-workflow': args.columnflow_python}
    for backend in args.backends:
        directory = args.output/('probe-'+backend); directory.mkdir()
        modules = ('ROOT', 'rdfanalyzer') if backend in ('core', 'python') else (
            ('bamboo', 'ROOT') if backend.startswith('bamboo') else ('columnflow', 'coffea') if backend.startswith('columnflow') else
            ('pocket_coffea', 'coffea') if backend == 'pocket' else ('coffea',) if backend in ARRAY else ())
        native_probe = ([
            'importlib.import_module("bamboo.root").loadBambooExtensions()',
            'assert bool(importlib.import_module("bamboo.root").gbl.gInterpreter.Declare('
            '"static_assert(sizeof(rdfhelpers::IndexRange<unsigned int>) > 0);")), '
            '"Bamboo native helper unavailable; configure Boost ROOT_INCLUDE_PATH as documented"'
        ] if backend.startswith('bamboo') else [])
        code = ';'.join(['import importlib,json', 'from framework_compare import runtime_metadata',
            *('importlib.import_module('+repr(name)+')' for name in modules),
            *native_probe,
            'print(json.dumps(runtime_metadata()))'])
        measured = run_monitored(['taskset', '-c', str(args.cpu), str(probe_names[backend]), '-c', code],
            directory, environment(runtime, backend, directory/'work'), args.timeout, cpu_list=str(args.cpu),
            library_directory=runtime/'lib' if backend in ('core', 'python') else None)
        metadata = json.loads((directory/'stdout.log').read_text().splitlines()[-1])
        info['environment_probes'][backend] = {**metadata, 'metrics': measured}
        save(results, info)
    bamboo_build = args.output/'build-bamboo'
    if 'bamboo-compiled' in args.backends:
        directory = args.output/'bamboo-first-build'; directory.mkdir()
        command = ['taskset','-c',str(args.cpu), str(args.bamboo_python), str(runtime/'bamboo/minimal_ht.py'),
            '--input-list',str(manifest),'--output',str(directory/'result.json'), '--backend','compiled',
            '--stage','build','--build-dir',str(bamboo_build)]
        measured = run_monitored(command, directory, environment(runtime, 'bamboo-compiled', directory/'work'),
            args.timeout, cpu_list=str(args.cpu))
        info['builds'].append({'backend':'bamboo-compiled','command':command, **measured,
            'result':json.loads((directory/'result.json').read_text())})
        save(results, info)
    for index, (repeat, backend, chunk) in enumerate(points):
        # Detect symlink retargeting without hashing the physical inputs R times.
        if args.input_passes > 1:
            load_inputs(manifest=manifest)
        check_input_stats(input_stats)
        directory = args.output/f'{index:03d}-r{repeat}-{backend}'
        if chunk is not None:
            directory = directory.with_name(directory.name+f'-c{chunk}')
        directory.mkdir()
        command = ['taskset','-c',str(args.cpu), *command_for(backend,chunk,args,runtime,manifest,oracle_path,directory,bamboo_build)]
        info['active_worker'] = {'index': index, 'repeat': repeat, 'backend': backend,
            'requested_chunksize': chunk, 'directory': str(directory), 'command': command}
        save(results, info)
        measured = run_monitored(command, directory, environment(runtime, backend, directory/'work'), args.timeout,
            cpu_list=str(args.cpu), library_directory=runtime/'lib' if backend in ('core','python','hybrid') else None,
            sample_interval_s=args.monitor_interval, sample_log=args.monitor_interval >= .5)
        check_input_stats(input_stats)
        result = json.loads((directory/'result.json').read_text())
        comparison = validate_payload(oracle,result)
        if not comparison['equal']:
            raise RuntimeError(f'{backend} output differs: {comparison}')
        if backend in NATIVE and result.get('event_loops') != 1:
            raise RuntimeError(f'{backend}: exactly one native event loop required')
        adapter_execute = result.get('execute_s')
        execute = result.get('native_execute_s',adapter_execute)
        if not isinstance(execute,(int,float)) or not math.isfinite(execute) or execute <= 0:
            raise RuntimeError(f'{backend}: positive finite execute_s required')
        timing_scope = ('native generated ROOT::RDF::RunGraphs trigger only; native process startup/setup/export excluded'
            if 'native_execute_s' in result else result.get('timing_scope',
            'Analyzer.run including lifecycle/metadata output' if backend in ('core','python','hybrid') else
            'native lazy graph trigger' if backend in ('bare','bamboo-dataframe') else
            'real Coffea Runner including chunk open/read/schema/processing/merge'))
        run = {**result, **measured, 'backend':backend,'repeat':repeat,'requested_chunksize':chunk,
            'command':command, 'directory':str(directory), 'comparison':comparison,
            'execute_s':execute,'adapter_execute_s':adapter_execute,'execute_timing_scope':timing_scope,
            'throughput_khz':args.validated['total_entries']/measured['wall_s']/1000,
            'execute_throughput_khz':args.validated['total_entries']/execute/1000,
            'io_scope': 'persisted multistage ROOT+Parquet workflow' if backend=='columnflow-workflow' else 'explicit ROOT-input processing'}
        run['duration_qualified'] = execute >= args.minimum_execute_seconds
        run['input_passes'] = args.input_passes
        if args.input_passes > 1 and backend in ARRAY:
            chunks = result.get('actual_chunks', [])
            if backend == 'columnflow-workflow':
                chunks = [row for row in chunks if row.get('family', '').split('.')[-1] == 'CalibrateEvents']
            run['replay_coverage'] = replay_coverage(args.validated['files'], chunks)
        if backend in ('core','python','hybrid'):
            names=json.loads((runtime/'lib/runtime-libraries.json').read_text())['required_sonames']
            observed={Path(path).name for path in measured['observed_project_libraries']}
            # Frozen required preloads must be visible in a sampled processing
            # process; helper-native child mappings are included in the monitor.
            if set(names)-observed:
                raise RuntimeError('required frozen project library was not observed: '+str(set(names)-observed))
        info['runs'].append(run); save(results,info)
        print(f'{index+1}/{len(points)} r{repeat} {backend} chunk={chunk}: {run["throughput_khz"]:.2f} input kHz, '
            f'{execute:.1f}s execute, duration={run["duration_qualified"]}, outputs match',flush=True)
    keys=('throughput_khz','execute_throughput_khz','wall_s','aggregate_cpu_s','sampled_tree_peak_rss_mib')
    info['medians']={}
    for backend,chunk in dict.fromkeys((backend,chunk) for _,backend,chunk in points):
        group=[run for run in info['runs'] if run['backend']==backend and run['requested_chunksize']==chunk]
        label=backend+(f'/c{chunk}' if chunk else '')
        info['medians'][label]={key:statistics.median(run[key] for run in group) for key in keys}
        info['medians'][label]['repeats']=len(group)
    final_hashes=snapshot_hashes(runtime)
    check_input_stats(input_stats)
    if final_hashes != frozen_hashes:
        raise RuntimeError('frozen source/runtime changed during probes or processing')
    info['runtime_verified_unchanged']=True
    if args.input_passes > 1:
        load_inputs(manifest=manifest)
    info['host_finish']=host_metadata(args.cpu)
    if bamboo_build.exists():
        info['compiled_artifact_sha256']={str(path.relative_to(bamboo_build)):digest(path)
            for path in bamboo_build.rglob('*') if path.is_file()}
    info.pop('active_worker', None)
    info['duration_qualified'] = all(row['duration_qualified'] for row in info['runs'])
    info['performance_accepted'] = not args.smoke and info['duration_qualified']
    info['complete']=True; save(results,info)
    if not info['duration_qualified']:
        raise SystemExit('Duration gate failed; retain these records and rerun with more input passes')


if __name__ == '__main__':
    main()
