#!/usr/bin/env python3
"""Untimed Callgrind diagnosis using frozen AGC workers, never throughput data.

Collect only RLoopManager::RunAndCheckFilters calls. Instrumentation starts after
Numba/analysis setup; metadata/finalization and ROOT JIT remain uncollected.
Valgrind may alter advertised CPU features, so instruction counts diagnose this
profile workload and do not substitute for sustained native timing.
"""
import argparse
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import signal
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
_ACTIVE_OUTPUT = None
sys.path.insert(0, os.environ.get('RDF_AGC_PROFILE_HELPERS', str(HERE)))
from runtime_artifacts import rdf_runtime_environment, runtime_matches
from agc_compare import compare


def instruction_total(path):
    """Use final accumulated costs; summary can be zero after collection toggles."""
    lines = Path(path).read_text().splitlines()
    events = [line.split()[1:] for line in lines if line.startswith('events:')]
    totals = [line.split()[1:] for line in lines if line.startswith('totals:')]
    if events != [['Ir']] or len(totals) != 1 or len(totals[0]) != 1:
        raise ValueError('expected one instruction-only Callgrind dump')
    value = int(totals[0][0])
    if value <= 0:
        raise ValueError('no event-loop instructions were collected')
    return value


def record_failure(output, error):
    """Record execution and postprocessing failures, retaining completed profiles."""
    path = Path(output)/'profile.json'
    try:
        state = json.loads(path.read_text())
    except (OSError, ValueError):
        state = {}
    if not isinstance(state, dict):state = {}
    state.update(status='failed', error=repr(error))
    for row in state.get('profiles', []) if isinstance(state.get('profiles', []), list) else []:
        if isinstance(row, dict) and row.get('status') == 'running':
            row.update(status='failed', error=repr(error))
    path.write_text(json.dumps(state, indent=2)+'\n')


def reuse_control(source, destination, expected, calibration_sha256):
    source = Path(source)
    recorded = json.loads((source.parent/'profile.json').read_text())
    if recorded.get('calibration_sha256') != calibration_sha256:
        raise ValueError('reused profile has a different calibration/runtime source')
    observed = json.loads((source/'analysis.json').read_text())
    def normalized(config):
        config = json.loads(json.dumps(config)); config.pop('output', None)
        config['options'].pop('metaFile', None)
        return config
    if normalized(observed) != normalized(expected):
        raise ValueError('reused profile configuration differs')
    instruction_total(source/'callgrind.out')
    for name in ('analysis.json', 'ready.json', 'result.json', 'callgrind.out', 'valgrind.log', 'stdout.log', 'stderr.log'):
        shutil.copy2(source/name, destination/name)


def worker(args):
    runtime = args.runtime.resolve()
    sys.path.insert(0, str(runtime/'analysis'))
    sys.path.insert(0, str(runtime/'frontend'))
    modules = runtime/('python-before' if args.profile == 'python-old' else 'python')
    sys.path.insert(0, str(modules))
    from rdfanalysis import Analysis, AnalysisConfig
    import ROOT
    from llvmlite import binding as llvm
    specification = importlib.util.spec_from_file_location('profile_agc_analysis', runtime/'analysis/analysis.py')
    analysis_module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(analysis_module)
    analysis = Analysis(AnalysisConfig.from_file(args.directory/'analysis.json'))
    analysis_module.build(analysis)
    assert analysis.native.event_loops == 0
    ready = dict(pid=os.getpid(), module=sys.modules['rdfanalyzer'].__file__,
                 root_version=ROOT.gROOT.GetVersion(), cpu_name=llvm.get_host_cpu_name(),
                 cpu_features=llvm.get_host_cpu_features().flatten())
    (args.directory/'ready.json').write_text(json.dumps(ready, indent=2)+'\n')
    deadline = time.monotonic()+300
    while not (args.directory/'go').exists():
        if time.monotonic() > deadline:
            raise TimeoutError('profiler did not enable instrumentation')
        time.sleep(.05)
    analysis.run()
    assert analysis.native.event_loops == 1
    (args.directory/'done').touch()
    while not (args.directory/'release').exists():
        if time.monotonic() > deadline+600:
            raise TimeoutError('profiler did not release results')
        time.sleep(.05)
    payload = dict(counts=analysis.counts, histograms=analysis.histograms, event_loops=analysis.native.event_loops)
    (args.directory/'result.json').write_text(json.dumps(payload, indent=2)+'\n')


def wait_for(path, process, deadline):
    while not path.exists():
        if process.poll() is not None:
            raise RuntimeError(f'profile worker exited {process.returncode}; inspect {path.parent}')
        if time.monotonic() > deadline:
            raise TimeoutError('profile worker deadline expired: '+str(path))
        time.sleep(.1)


def main():
    global _ACTIVE_OUTPUT
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--campaign', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--cpu', type=int, default=81)
    parser.add_argument('--worker', action='store_true')
    parser.add_argument('--runtime', type=Path)
    parser.add_argument('--directory', type=Path)
    parser.add_argument('--profile', choices=('python-old', 'python', 'python-batch'))
    parser.add_argument('--reuse-control', type=Path, help='reuse a completed matching control worker after a reporting-only failure')
    args = parser.parse_args()
    if args.worker:
        worker(args)
        return
    if args.campaign is None or args.output is None:
        parser.error('--campaign and --output required')
    calibration = args.campaign.resolve()/'calibration-weights'
    source = json.loads((calibration/'results.json').read_text())
    if not source.get('performance_accepted'):
        raise ValueError('accepted six-file calibration required')
    runtime = calibration/'runtime'
    if not runtime_matches(runtime, source['runtime_sha256']):
        raise ValueError('frozen runtime differs')
    args.output = args.output.resolve(); args.output.mkdir(parents=True, exist_ok=False)
    _ACTIVE_OUTPUT = args.output
    archived = args.output/'worker-driver.py'; shutil.copy2(__file__, archived)
    state = dict(schema='agc-histogram-instruction-profile-v1', status='running', cpu=args.cpu, profiles=[],
                 driver_sha256=hashlib.sha256(archived.read_bytes()).hexdigest(),
                 calibration_sha256=hashlib.sha256((calibration/'results.json').read_bytes()).hexdigest(),
                 scope='one physical sixth file; only event-filter/action dispatch collected; instrumented instruction counts, never timing evidence')
    reference = None
    reference_metadata = None
    for name in ('python-old', 'python', 'python-batch'):
        directory = args.output/name; directory.mkdir()
        config = json.loads((calibration/'r0-python/analysis.json').read_text())
        config.update(files=[source['physical_input']['files'][-1]['url']], output=str(directory/'unused.root'))
        config['options'].update(metaFile=str(directory/'metadata.root'),
                                 agcHistogramBooking='batch' if name == 'python-batch' else 'single')
        (directory/'analysis.json').write_text(json.dumps(config, indent=2)+'\n')
        environment = rdf_runtime_environment(runtime, dict(os.environ, OMP_NUM_THREADS='1',
            OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1', RDF_AGC_ANALYSIS_DIR=str(runtime/'agc'),
            RDF_AGC_PROFILE_HELPERS=str(runtime/'agc/benchmarks')))
        prefix = directory/'vgdb'
        command = ['taskset', '-c', str(args.cpu), 'valgrind', '--tool=callgrind', '--instr-atstart=no',
            '--collect-atstart=no', '--toggle-collect=*RLoopManager::RunAndCheckFilters*',
            '--vgdb-prefix='+str(prefix), '--callgrind-out-file='+str(directory/'callgrind.out'),
            '--log-file='+str(directory/'valgrind.log'), sys.executable, str(archived),
            '--worker', '--runtime', str(runtime), '--directory', str(directory), '--profile', name]
        reused = args.reuse_control if name == 'python-old' else None
        row = dict(profile=name, command=None if reused else command, status='running')
        if reused:row['reused_from']=str(reused.resolve())
        state['profiles'].append(row)
        (args.output/'profile.json').write_text(json.dumps(state, indent=2)+'\n')
        deadline = time.monotonic()+900
        if reused:
            reuse_control(reused, directory, config, state['calibration_sha256'])
        else:
            with (directory/'stdout.log').open('w') as stdout, (directory/'stderr.log').open('w') as stderr:
                process = subprocess.Popen(command, cwd=directory, env=environment, stdout=stdout, stderr=stderr,
                                           start_new_session=True)
                try:
                    wait_for(directory/'ready.json', process, deadline)
                    subprocess.run(['callgrind_control', '--vgdb-prefix='+str(prefix), '--instr=on', str(process.pid)],
                                   check=True, stdout=stdout, stderr=stderr, timeout=30)
                    (directory/'go').touch()
                    wait_for(directory/'done', process, deadline)
                    subprocess.run(['callgrind_control', '--vgdb-prefix='+str(prefix), '--instr=off', str(process.pid)],
                                   check=True, stdout=stdout, stderr=stderr, timeout=30)
                    (directory/'release').touch()
                    process.wait(timeout=max(1, deadline-time.monotonic()))
                    if process.returncode:
                        raise RuntimeError('profile worker failed; inspect '+str(directory))
                except BaseException as error:
                    if process.poll() is None:
                        os.killpg(process.pid, signal.SIGKILL); process.wait()
                    row.update(status='failed', error=repr(error)); state['status']='failed'
                    (args.output/'profile.json').write_text(json.dumps(state, indent=2)+'\n')
                    raise
        result = json.loads((directory/'result.json').read_text())
        if result['counts']['input'] != source['physical_input']['files'][-1]['entries']:
            raise ValueError('profile input coverage differs')
        metadata=json.loads((directory/'ready.json').read_text())
        expected_modules=runtime/('python-before' if name=='python-old' else 'python')
        if Path(metadata['module']).resolve().parent != expected_modules.resolve():
            raise ValueError('unexpected native module in profile')
        if reference_metadata is None:reference_metadata=metadata
        if any(metadata[key]!=reference_metadata[key] for key in ('root_version','cpu_name','cpu_features')):
            raise ValueError('profile ROOT/CPU target differs from control')
        instructions=instruction_total(directory/'callgrind.out')
        if reference is None:
            reference = result
        agreement = compare(reference, result)
        row.update(status='accepted' if agreement['equal'] else 'failed', comparison=agreement,
                   counts=result['counts'], metadata=metadata, event_instructions=instructions)
        if not agreement['equal']:
            state['status']='failed'
            (args.output/'profile.json').write_text(json.dumps(state, indent=2)+'\n')
            raise ValueError('instrumented physics outputs differ')
        with (directory/'annotation.txt').open('w') as log:
            subprocess.run(['callgrind_annotate', '--inclusive=yes', '--threshold=99', str(directory/'callgrind.out')],
                           stdout=log, stderr=subprocess.STDOUT, check=True, timeout=60)
        (args.output/'profile.json').write_text(json.dumps(state, indent=2)+'\n')
    if not runtime_matches(runtime, source['runtime_sha256']):
        raise ValueError('frozen runtime changed while profiling')
    state['status']='complete'
    (args.output/'profile.json').write_text(json.dumps(state, indent=2)+'\n')


if __name__ == '__main__':
    try:
        main()
    except BaseException as error:
        if _ACTIVE_OUTPUT is not None:
            try:record_failure(_ACTIVE_OUTPUT, error)
            except OSError as reporting_error:print('Could not record profile failure: '+str(reporting_error), file=sys.stderr)
        raise
