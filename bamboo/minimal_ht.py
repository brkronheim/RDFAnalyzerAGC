#!/usr/bin/env python3
"""Actual Bamboo expressions and Plot for the matched nominal AGC HT subset.

Bamboo physics expressions execute through its dataframe or fully compiled
backend. Compiled build and already-built execution can be measured separately.
The old lazy label aliases dataframe in this release and is not a distinct mode.
"""
import argparse
import json
from pathlib import Path
import time


def define_plot(t, no_selection):
    from bamboo import treefunctions as op
    from bamboo.plots import Plot, EquidistantBinning

    electrons = op.select(t.Electron, lambda el: op.AND(
        el.pt > 30., op.abs(el.eta) < op.c_float(2.1, typeName='float'),
        el.cutBased == 4, el.sip3d < 4.))
    muons = op.select(t.Muon, lambda mu: op.AND(
        mu.pt > 30., op.abs(mu.eta) < op.c_float(2.1, typeName='float'),
        mu.tightId, mu.sip3d < 4., mu.pfRelIso04_all < op.c_float(.15, typeName='float')))
    one_lepton = no_selection.refine(
        'lepton', cut=op.rng_len(electrons) + op.rng_len(muons) == 1)
    jets = op.select(t.Jet, lambda jet: op.AND(
        jet.pt > 30., op.abs(jet.eta) < op.c_float(2.4, typeName='float'),
        (jet.jetId & 4) != 0))
    tags = op.select(jets, lambda jet: jet.btagCSVV2 > .5)
    accepted = one_lepton.refine(
        '4j1b', cut=op.AND(op.rng_len(jets) >= 4, op.rng_len(tags) == 1))
    ht = op.rng_sum(jets, lambda jet: op.static_cast('double', jet.pt),
                    start=op.c_float(0., typeName='double'))
    return Plot.make1D('ht', ht, accepted, EquidistantBinning(25, 50., 550.))


def run_compiled(args, build_report=None, process_start=None):
    start = process_start if process_start is not None else time.perf_counter()
    import subprocess
    import hashlib
    def sha256(path):
        with Path(path).open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    build_dir = args.build_dir.resolve()
    report = json.loads((build_dir/'agc-build.json').read_text())
    executable = build_dir/'bambooExecutor'
    if sha256(executable) != report['executable_sha256']:
        raise ValueError('Compiled executable differs from build manifest')
    manifest = json.loads(args.input_list.read_text())
    files = manifest['files'] if isinstance(manifest, dict) else manifest
    files = [item['url'] if isinstance(item, dict) else item for item in files]
    output_root = args.output.with_suffix('.root').resolve()
    if output_root.exists():
        raise FileExistsError(output_root)
    file_list = args.output.with_suffix('.input-files.txt')
    with file_list.open('x') as stream:
        stream.write(''.join(str(path)+'\n' for path in files))
    ready = time.perf_counter()
    completed = subprocess.run([str(executable), '--tree=Events',
        '--output='+str(output_root), '--input-files='+str(file_list)],
        check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    end = time.perf_counter()
    args.output.with_suffix('.native.log').write_text(completed.stdout)
    result = json.loads(Path(str(output_root)+'.agc.json').read_text())
    result.update({
        'setup_s': ready-start, 'execute_s': end-ready,
        'backend': 'compiled', 'backend_class': 'AgcCompiledBackend(FullyCompiledBackend)',
        'bamboo_version': '1.1.0', 'build_included': build_report is not None,
        'build_s': report['build_s'] if build_report is not None else 0.,
        'build_cpu_s': report['build_cpu_s'] if build_report is not None else 0.,
        'build_peak_rss_kib': report['build_peak_rss_kib'] if build_report is not None else 0,
        'build_manifest': str(build_dir/'agc-build.json'),
        'executable_sha256': report['executable_sha256'],
        'scope': 'Bamboo generated standalone executable with scalar bookkeeping; not bambooRun workflow',
    })
    args.output.write_text(json.dumps(result, indent=2)+'\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-list', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--backend', choices=['dataframe', 'compiled'], default='dataframe')
    parser.add_argument('--stage', choices=['build', 'run', 'build-run'], default='build-run')
    parser.add_argument('--build-dir', type=Path)
    args = parser.parse_args()
    if args.backend == 'compiled' and args.build_dir is None:
        parser.error('compiled backend requires --build-dir')
    if args.backend == 'dataframe' and args.stage != 'build-run':
        parser.error('dataframe uses --stage build-run')
    if args.backend == 'compiled' and args.stage == 'run':
        return run_compiled(args)
    start = time.perf_counter()
    from bamboo.root import gbl
    from bamboo.treedecorators import decorateNanoAOD, NanoAODDescription
    from bamboo.dataframebackend import getBackend
    import bamboo

    gbl.gROOT.SetBatch(True)
    if gbl.ROOT.IsImplicitMTEnabled():
        gbl.ROOT.DisableImplicitMT()
    manifest = json.loads(args.input_list.read_text())
    files = manifest['files'] if isinstance(manifest, dict) else manifest
    chain = gbl.TChain('Events')
    for item in files:
        if chain.Add(item['url'] if isinstance(item, dict) else item) == 0:
            raise ValueError('Input could not be added to Events chain')
    tree = decorateNanoAOD(chain, NanoAODDescription(
        collections=['nElectron', 'nMuon', 'nJet']))
    if args.backend == 'compiled':
        from compiled_backend import AgcCompiledBackend
        backend, no_selection = AgcCompiledBackend.create(tree, build_dir=args.build_dir)
    else:
        backend, no_selection = getBackend(tree, name=args.backend)
    plot = define_plot(tree, no_selection)
    if args.backend == 'compiled':
        build_report = backend.buildGraph([plot])
        if args.stage == 'build':
            args.output.write_text(json.dumps(build_report, indent=2)+'\n')
            return
        return run_compiled(args, build_report=build_report, process_start=start)
    backend.buildGraph([plot])
    # Scalar bookkeeping uses native RDF actions on Bamboo's actual graph;
    # event physics above is entirely Bamboo, without custom C++ kernels.
    count_input = backend.rootDF.Count()
    count_selected = backend.selDFs['4j1b'].fdnd.df.Count()
    genweight = backend.rootDF.Define('agc_genweight', 'double(genWeight)').Sum['double']('agc_genweight')
    signs = backend.rootDF.Define('agc_sign', 'double((genWeight > 0)-(genWeight < 0))').Sum['double']('agc_sign')
    ready = time.perf_counter()
    backend.runGraph()
    end = time.perf_counter()
    hist = backend.getResults(plot)[0]
    result = {
        'counts': {'input': int(count_input.GetValue()), 'selected': int(count_selected.GetValue())},
        'bookkeeping': {'genweight_sum': float(genweight.GetValue()), 'genweight_sign_sum': float(signs.GetValue())},
        'histograms': {'ht': {'sumw': [float(hist.GetBinContent(i)) for i in range(27)],
                              'sumw2': [float(hist.GetBinError(i)) ** 2 for i in range(27)]}},
        'event_loops': int(backend.rootDF.GetNRuns()), 'setup_s': ready-start,
        'execute_s': end-ready, 'backend': args.backend,
        'backend_class': type(backend).__name__, 'bamboo_version': bamboo.__version__,
        'scope': 'Bamboo expressions/Plot with RDF scalar bookkeeping; local worker, not bambooRun task orchestration',
    }
    args.output.write_text(json.dumps(result, indent=2) + '\n')


if __name__ == '__main__':
    main()
