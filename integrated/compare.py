#!/usr/bin/env python3
"""Frozen-artifact integrated AGC ML comparisons and optional full row audits."""
import argparse
from datetime import datetime,timezone
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import sys

from common import HERE,AGC,REPO,BRANCHES
from benchmark_inputs import load_inputs,inspect_inputs,DEFAULT_CHUNKSIZE
from worker_config import bare_integrated_command, integrated_inputs, write_config, write_models
from agc_compare import compare,digest
from process_metrics import run_monitored
from runtime_artifacts import copy_verified,freeze_project_libraries,rdf_runtime_environment,freeze_python_frontend,runtime_hashes,runtime_matches
from sample_contract import CROSS_SECTIONS_PB,LUMINOSITY_INVERSE_PB,validate_reference
from git_provenance import capture_git_snapshot,native_snapshot_options
from replay_inputs import create_replay_inputs,replay_coverage,scale_payload


def input_identity(files):
    return {item['url']: (Path(item['url']).stat().st_ino,
            Path(item['url']).stat().st_size,Path(item['url']).stat().st_mtime_ns)
            for item in files if '://' not in item['url']}


def repeated_reference(reference,passes):
    result=scale_payload({**reference,'bookkeeping':reference.get('bookkeeping',{})},passes)
    if 'bookkeeping' not in reference:result.pop('bookkeeping')
    return result


def compare_rows(reference,candidate,label='Nominal'):
    import awkward as ak
    import numpy as np
    import uproot
    def read(path):
        with uproot.open(path,handler=uproot.source.file.MultithreadedFileSource,num_workers=1) as source:
            tree_name='Events' if label=='Nominal' else 'Events_'+label
            if tree_name in source:
                tree=source[tree_name]
                features,scores='agc_features','agc_scores'
            else:
                tree=source['Events'];features='agc_features_'+label;scores='agc_scores_'+label
            mask='agc_pass_'+label
            names=['source_entry','event',features,scores]+([mask] if mask in tree else [])
            raw=tree.arrays(names,library='ak')
            if mask in names:raw=raw[raw[mask]]
            arrays=ak.zip({'source_entry':raw.source_entry,'event':raw.event,
                          'agc_features':raw[features],'agc_scores':raw[scores]},depth_limit=1)
        return arrays[np.argsort(ak.to_numpy(arrays.source_entry))]
    a,b=read(reference),read(candidate)
    reasons=[]
    if not np.array_equal(ak.to_numpy(a.source_entry),ak.to_numpy(b.source_entry)):
        return {'equal':False,'differences':['selected entry identities differ']}
    if not np.array_equal(ak.to_numpy(a.event),ak.to_numpy(b.event)):
        reasons.append('event IDs differ')
    for field,width in [('agc_features',20),('agc_scores',1)]:
        if not np.array_equal(ak.to_numpy(ak.num(a[field])),ak.to_numpy(ak.num(b[field]))):
            reasons.append(field+' row counts differ')
    if reasons:return {'equal':False,'differences':reasons}
    af=ak.to_numpy(ak.flatten(a.agc_features));bf=ak.to_numpy(ak.flatten(b.agc_features))
    asc=ak.to_numpy(ak.flatten(a.agc_scores));bsc=ak.to_numpy(ak.flatten(b.agc_scores))
    if not np.all(np.isfinite(bf)) or not np.allclose(af,bf,rtol=2e-7,atol=2e-6):
        reasons.append('feature values differ')
    if not np.all(np.isfinite(bsc)) or not np.allclose(asc,bsc,rtol=2e-5,atol=2e-6):
        reasons.append('model scores differ')
    aw=ak.to_numpy(ak.argmax(a.agc_scores,axis=1));bw=ak.to_numpy(ak.argmax(b.agc_scores,axis=1))
    changed=np.flatnonzero(aw!=bw)
    if len(changed):reasons.append('winning candidate indices differ')
    return {'equal':not reasons,'differences':reasons,'selected_events':len(a),
            'permutation_rows':len(asc),'feature_max_abs_delta':float(np.max(abs(af-bf),initial=0)),
            'feature_exact_fraction':float(np.mean(af==bf)),
            'score_max_abs_delta':float(np.max(abs(asc-bsc),initial=0)),
            'changed_winners':len(changed)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-list',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--reference',type=Path, required=True)
    parser.add_argument('--models',type=Path, required=True)
    parser.add_argument('--python',type=Path,default=Path(sys.executable))
    parser.add_argument('--pocket-python',type=Path)
    parser.add_argument('--bare-executable', type=Path, help='same-kernel RDF executable for integrated reconstruction and BDT')
    parser.add_argument('--executable',type=Path,default=REPO/'build/analyses/AGC/rdf-agc-integrated')
    parser.add_argument('--core-build-directory',type=Path,help='Core build directory for freezing runtime libraries')
    parser.add_argument('--runtime-source',type=Path,help='reuse a completed comparison runtime; suite matrices automatically reuse their first integrated case')
    parser.add_argument('--python-module-directory',type=Path,help='explicit native module candidate for a fresh runtime only')
    parser.add_argument('--baseline-python-directory',type=Path,help='before-change native module for optional python-old profile')
    parser.add_argument('--validation-source',type=Path,help='completed results.json with the identical inputs/models and optional row snapshots; used as an external oracle')
    parser.add_argument('--repeats',type=int,default=3)
    parser.add_argument('--rotate-order',action='store_true',help='rotate backend positions across repetitions')
    parser.add_argument('--input-passes',type=int,default=1,help='one graph/Runner over distinct ordered local file aliases')
    parser.add_argument('--minimum-execute-seconds',type=float,default=0)
    parser.add_argument('--timeout',type=float,default=7200,help='per-worker timeout in seconds')
    parser.add_argument('--chunksize',type=int,default=DEFAULT_CHUNKSIZE)
    parser.add_argument('--threads',type=int,default=1)
    parser.add_argument('--cpu',default=str(min(os.sched_getaffinity(0))))
    parser.add_argument('--strict',action='store_true',help='use Core checked graph APIs')
    parser.add_argument('--native-booking',choices=('manual','helper'),default='manual')
    parser.add_argument('--native-setting', action='append', default=[],
                        help='candidate-specific native worker setting as KEY=VALUE')
    parser.add_argument('--audit-rows',action='store_true',help='same extra feature/score snapshot for every backend; separate output contract')
    parser.add_argument('--audit-original-precision',action='store_true')
    parser.add_argument('--systematics',action='store_true',help='normalized AGC ttbar ML with two pT shifts and eight correctionlib weight slices')
    parser.add_argument('--systematic-mode',choices=('all','shapes','weights','nominal'),default='all')
    parser.add_argument('--python-correction-booking',choices=('single','batch'),default='single',
                        help='explicit Python correction setup; batch requires a module exposing correction_batch')
    parser.add_argument('--process',choices=tuple(CROSS_SECTIONS_PB),default='ttbar')
    parser.add_argument('--sample-variation',default='nominal',help='alternative input sample label; runs only its normalized nominal graph')
    parser.add_argument('--normalization-entries',type=int,help='full group denominator when processing a disjoint shard')
    parser.add_argument('--book-genweights',action='store_true',help='record generator-weight and sign sums without changing normalization')
    parser.add_argument('--reconstruction',action='store_true',help='also book upstream4j1b HT and4j2b trijet mass before ML selection')
    parser.add_argument('--live-provenance',action='store_true',help='query current working-directory Git state in every RDF worker instead of using explicit staging-time context')
    parser.add_argument('--audit-calls',action='store_true',help='native feature-call instrumentation; untimed diagnostic contract')
    parser.add_argument('--share-matrix',action='store_true',help='opt-in shared feature matrix for both core BDT folds')
    parser.add_argument('--prune-records',action='store_true',help='opt-in declared-input records in Coffea/Pocket to avoid materializing unused fields')
    parser.add_argument('--backends',nargs='+',choices=('core','python','python-old','python-batch','bare','coffea','legacy-coffea','pocket'),default=['core','python','coffea'])
    args=parser.parse_args()
    if {'pocket', 'legacy-coffea'}.intersection(args.backends) and args.pocket_python is None:
        parser.error('--pocket-python is required for PocketCoffea and legacy Coffea')
    rdf_backends=('core','python','python-old','python-batch')
    if args.python_correction_booking=='batch' and (not args.systematics or args.sample_variation!='nominal' or args.systematic_mode not in ('all','weights')
            or not any(name.startswith('python') for name in args.backends)):
        parser.error('batch corrections require a Python backend and weight/all systematics')
    if args.runtime_source and (args.python_module_directory or args.baseline_python_directory):
        parser.error('module directory overrides require a fresh runtime; frozen runtimes cannot be replaced')
    if 'python-old' in args.backends and not (args.runtime_source or args.baseline_python_directory):
        parser.error('python-old requires --baseline-python-directory or a frozen runtime containing it')
    sample_source_hash=validate_reference(args.reference,AGC/'agc-reference.json')
    if args.sample_variation!='nominal':
        if not args.systematics:parser.error('alternative samples require --systematics for normalized outputs')
        if args.sample_variation not in ('scaledown','scaleup','ME_var','PS_var'):parser.error('unknown AGC alternative sample variation')
        if args.process!='ttbar':parser.error('AGC alternative samples are ttbar')
        args.systematic_mode='nominal'
    if 'bare' in args.backends and (not args.systematics or not args.reconstruction or not args.book_genweights
            or args.audit_rows or args.audit_calls or args.systematic_mode not in ('all', 'nominal')):
        parser.error('bare integrated RDF requires normalized reconstruction and generator sums, without row or call audits')
    if args.bare_executable is not None and ('bare' not in args.backends or args.runtime_source is not None):
        parser.error('a bare executable can only be added to a fresh bare runtime')
    if args.reconstruction and {'legacy-coffea','pocket'}.intersection(args.backends):
        parser.error('legacy/Pocket adapters do not yet book the reconstruction add-on')
    if args.systematics and args.audit_original_precision:parser.error('run original32 audit separately from the systematic campaign')
    if {'legacy-coffea','pocket'}.intersection(args.backends) and args.systematics:
        parser.error('legacy/Pocket adapters currently implement nominal processing')
    if args.repeats<1 or args.chunksize<1 or args.threads!=1 or len(set(args.backends))!=len(args.backends):
        parser.error('positive repetitions/chunks, unique backends, and currently one thread required')
    if args.input_passes<1 or not math.isfinite(args.minimum_execute_seconds) or args.minimum_execute_seconds<0 or not math.isfinite(args.timeout) or args.timeout<=args.minimum_execute_seconds:
        parser.error('positive passes, finite nonnegative minimum and larger finite timeout required')
    if args.input_passes>1 and args.audit_rows:
        parser.error('run row audits separately from sustained replay to bound output volume')
    if args.native_booking=='helper' and not args.systematics:
        parser.error('helper booking requires the explicitly normalized histogram contract')
    args.output=args.output.resolve();args.output.mkdir(parents=True,exist_ok=False)
    # A multi-case suite must not pick up an in-progress source/build change
    # between chunk sizes. Its first integrated case supplies every later one.
    suite_path=args.output.parent.parent/'suite.json'
    if args.runtime_source is None and suite_path.is_file():
        for case in json.loads(suite_path.read_text())['cases']:
            command=case['command']
            if any(str(value).endswith('/integrated/compare.py') for value in command):
                first=Path(command[command.index('--output')+1])
                if first.resolve()!=args.output:args.runtime_source=first/'runtime'
                break
    if args.runtime_source and (args.python_module_directory or args.baseline_python_directory or args.bare_executable):
        parser.error('artifact overrides cannot replace an automatically selected frozen suite runtime')
    items=load_inputs(manifest=args.input_list)
    book_genweights=args.book_genweights or 'pocket' in args.backends
    validated=inspect_inputs(items,[*BRANCHES,*(['genWeight'] if book_genweights else [])])
    physical_input=validated
    physical_identity=input_identity(physical_input['files'])
    if args.input_passes>1:
        validated=create_replay_inputs(physical_input,args.input_passes,args.output/'replay')
    items=validated['files']
    manifest=args.output/'inputs.json'
    manifest.write_text(json.dumps({**validated,'files':[{**item,'expected_entries':item['entries']} for item in validated['files']]},indent=2))
    validation_record=None
    if args.validation_source is not None:
        validation_record=json.loads(args.validation_source.read_text())
        if not validation_record.get('complete'):raise ValueError('validation source comparison is incomplete')
        if validation_record.get('input_passes',1)!=1:raise ValueError('external oracle must be a single-pass comparison')
        for first,second in zip(physical_input['files'],validation_record['input']['files'],strict=True):
            for key in ('url','sha256','entries','bytes'):
                if first.get(key)!=second.get(key):raise ValueError('validation source input differs: '+key)
    runtime=args.output/'runtime'
    source_record=None
    if args.runtime_source is not None:
        source_record=json.loads((args.runtime_source.parent/'results.json').read_text())
        if not source_record.get('complete'):raise ValueError('runtime source comparison is incomplete')
        shutil.copytree(args.runtime_source,runtime,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        if not runtime_matches(runtime,source_record['runtime_sha256']):
            raise ValueError('runtime source inventory/content changed')
    else:
        runtime.mkdir()
        copy_verified(args.executable,runtime/'rdf-agc-integrated')
        if 'bare' in args.backends:
            if args.bare_executable is None:
                parser.error('a fresh bare runtime requires --bare-executable')
            copy_verified(args.bare_executable, runtime/'rdf-agc-integrated-bare')
        (runtime/'python').mkdir()
        module_source=args.python_module_directory or REPO/'build/python'
        candidates=list(module_source.glob('rdfanalyzer*.so'))
        if len(candidates)!=1:raise ValueError('expected exactly one rdfanalyzer module in '+str(module_source))
        for p in candidates:copy_verified(p,runtime/'python'/p.name)
        if args.baseline_python_directory:
            candidates=list(args.baseline_python_directory.glob('rdfanalyzer*.so'))
            if len(candidates)!=1:raise ValueError('expected exactly one before-change module')
            (runtime/'python-before').mkdir()
            for p in candidates:copy_verified(p,runtime/'python-before'/p.name)
        shutil.copytree(HERE,runtime/'analysis',ignore=shutil.ignore_patterns('__pycache__'))
        (runtime/'agc/benchmarks').mkdir(parents=True)
        for source in (AGC/'benchmarks').glob('*.py'):shutil.copy2(source,runtime/'agc/benchmarks'/source.name)
        shutil.copy2(AGC/'agc-reference.json',runtime/'agc/agc-reference.json')
        (runtime/'frontend').mkdir()
        freeze_python_frontend(REPO,runtime/'frontend')
        (runtime/'models').mkdir()
    libraries=freeze_project_libraries(runtime,REPO,build_directory=args.core_build_directory)
    if source_record and 'dynamic_runtime' not in source_record:
        libraries['legacy_source_note']='source runtime did not freeze project dynamic libraries; this copy stages the current configured dependencies, not a reconstruction of the old closure'
    if args.share_matrix and 'bdtFlatRowsInputColumn' not in (runtime/'analysis/analysis.cc').read_text():
        raise ValueError('frozen analysis does not support shared feature matrices')
    binary=runtime/'rdf-agc-integrated';modules=runtime/'python';analysis_dir=runtime/'analysis'
    if 'bare' in args.backends and not (runtime/'rdf-agc-integrated-bare').is_file():
        raise ValueError('frozen runtime has no integrated bare executable')
    if 'python-old' in args.backends and not (runtime/'python-before').is_dir():raise ValueError('runtime lacks before-change module')
    if 'python-batch' in args.backends and 'agcHistogramBooking' not in (analysis_dir/'analysis.py').read_text():raise ValueError('runtime analysis lacks batch booking option')
    if args.python_correction_booking=='batch' and 'agcCorrectionBooking' not in (analysis_dir/'systematic_setup.py').read_text():
        raise ValueError('frozen runtime lacks explicit correction booking support')
    if args.reconstruction and b'agcReconstruction' not in binary.read_bytes():
        raise ValueError('frozen native executable does not implement reconstruction; rebuild/freeze a new runtime')
    if (args.process!='ttbar' or args.systematic_mode=='nominal') and b'agcProcess' not in binary.read_bytes():
        raise ValueError('frozen native executable does not support the sample-mixture contract')
    helper_root=runtime/'agc';frontend=runtime/'frontend';models=runtime/'models'
    corrections=None
    if args.systematics:
        relative='analyses/cms-open-data-ttbar/corrections.json'
        expected=json.loads((AGC/'agc-reference.json').read_text())['reference_files_sha256'][relative]
        source=args.reference/relative
        if digest(source)!=expected:raise ValueError('modified pinned correction payload')
        corrections=runtime/'corrections.json';shutil.copy2(source,corrections)
    # Replay is extra fills, not a larger normalization sample. Both sumw and
    # sumw2 must scale linearly against the single-pass oracle.
    denominator=physical_input['total_entries'] if args.normalization_entries is None else args.normalization_entries
    if args.normalization_entries is not None and (not args.systematics or denominator<physical_input['total_entries']):
        parser.error('an explicit normalization denominator requires systematics and must cover the supplied entries')
    normalization=CROSS_SECTIONS_PB[args.process]*LUMINOSITY_INVERSE_PB/denominator if args.systematics else 1.
    shape_labels=('Nominal','pt_scale_up','pt_res_up') if args.systematics and args.systematic_mode not in ('weights','nominal') else ('Nominal',)
    for fold in (() if source_record else ('even','odd')):
        for ext in ('json','txt'):
            source=args.models/f'model_{fold}.{ext}'
            expected=json.loads((args.models/'manifest.json').read_text())['assets'][source.name]
            if digest(source)!=expected:raise ValueError('model asset changed: '+source.name)
            shutil.copy2(source,models/source.name)
    bdt=args.output/'models.yaml'
    write_models(bdt, models)
    info={'complete':False,'created_utc':datetime.now(timezone.utc).isoformat(),'input':validated,'chunksize':args.chunksize,
          'contract':json.loads((analysis_dir/'config/contract.json').read_text()),'audit_rows':args.audit_rows,'cpu':args.cpu,'threads':1,
          'runtime_sha256':runtime_hashes(runtime),'dynamic_runtime':libraries,
          'sources':source_record['sources'] if source_record else {str(p.relative_to(AGC)):digest(p) for p in HERE.rglob('*') if p.suffix in ('.cc','.h','.py','.json','.txt','.yaml')},
          'framework_sources':source_record['framework_sources'] if source_record else {p:digest(REPO/p) for p in ('core/plugins/BDTManager/BDTManager.cc','core/python/rdfanalysis.py','core/python/bindings/python_bindings.cpp')},
          'runs':[],'scope':'nominal 4j2b integrated ML; unit weights; common float64 kinematics after float32 selection',
          'rate_definition':'all input NanoAOD events / whole-worker seconds / 1000; feature construction and inference included'}
    if source_record:
        info.update(runtime_source=str(args.runtime_source.resolve()),sources=source_record['sources'],framework_sources=source_record['framework_sources'])
    info['driver_sha256']=digest(Path(__file__))
    if args.python_module_directory or args.baseline_python_directory:
        info['native_module_origins']={'candidate':str((args.python_module_directory or REPO/'build/python').resolve()),
            'before_change':None if args.baseline_python_directory is None else str(args.baseline_python_directory.resolve()),
            'scope':'module bytes/import paths are verified; framework_sources records current source, not an assumed build origin for overridden modules'}
    elif source_record and source_record.get('native_module_origins'):
        info['native_module_origins']=source_record['native_module_origins']
    info.update(input_passes=args.input_passes,physical_input=physical_input,
                minimum_execute_seconds=args.minimum_execute_seconds)
    if validation_record:
        for key,value in [('systematic_mode',args.systematic_mode if args.systematics else None),('reconstruction_histograms',args.reconstruction),('sample',{'process':args.process,'variation':args.sample_variation})]:
            if validation_record.get(key)!=value:raise ValueError('external oracle contract differs: '+key)
        info['validation_source']={'path':str(args.validation_source.resolve()),'sha256':digest(args.validation_source)}
        for fold in ('even','odd'):
            for ext in ('json','txt'):
                key=f'models/model_{fold}.{ext}'
                if digest(runtime/key)!=validation_record['runtime_sha256'][key]:raise ValueError('validation model differs: '+key)
    if args.systematics:
        info['scope']='normalized '+args.process+' integrated ML; common64; declared systematic mode, keyed resolution and correctionlib weights'
        info['normalization']={'cross_section_pb':CROSS_SECTIONS_PB[args.process],'luminosity_inverse_pb':LUMINOSITY_INVERSE_PB,'denominator_events':denominator,'nominal_weight':normalization}
        info['resolution_contract']='unmodified pT/mass fields except shifted jet pT; event/run/lumi/jet keyed SplitMix64 Box-Muller seed1741, sigma0.05; matches prescribed distribution, not upstream global np.random sequence'
        info['corrections_sha256']=digest(corrections)
        info['systematic_mode']=args.systematic_mode
    info['strict_systematics']=args.strict
    info['native_booking']=args.native_booking
    info['feature_call_instrumentation']=args.audit_calls
    info['shared_feature_matrix']=args.share_matrix
    info['pruned_records']=args.prune_records
    info['sample']={'process':args.process,'variation':args.sample_variation}
    info['sample_normalization_source_sha256']=sample_source_hash
    info['reconstruction_histograms']=args.reconstruction
    info['python_correction_booking']=args.python_correction_booking
    git_snapshot=None
    if not args.live_provenance:
        if source_record and source_record.get('analysis_git_snapshot'):
            git_snapshot={**source_record['analysis_git_snapshot'],'origin':'reused frozen source Git context'}
        else:
            git_snapshot=capture_git_snapshot(REPO)
            if source_record:git_snapshot['origin']='caller checkout context; legacy source has no Git snapshot, exact artifact hashes remain authoritative'
        info['analysis_git_snapshot']=git_snapshot
    info['provenance_mode']='live discovery in each RDF worker' if args.live_provenance else 'explicit caller-owned context, collection excluded from worker rates and recorded separately'
    for repeat in range(args.repeats):
        order=(args.backends[repeat%len(args.backends):]+args.backends[:repeat%len(args.backends)]
               if args.rotate_order else args.backends if repeat%2==0 else args.backends[::-1])
        for backend in order:
            info['active']={'repeat':repeat,'backend':backend,'started_utc':datetime.now(timezone.utc).isoformat()}
            (args.output/'results.json').write_text(json.dumps(info,indent=2))
            directory=args.output/f'r{repeat}-{backend}';directory.mkdir()
            result=directory/'result.json';skim=directory/'candidates.root'
            options={'bdtConfig':str(bdt),'bdtInputLayout':'flatRows',**integrated_inputs(analysis_dir/'config'),
                     'enableCounters':'true','batch':'true','metaFile':str(directory/'metadata.root')}
            if args.systematics:options.update(agcMlSystematics='true',agcMlSystematicMode=args.systematic_mode,agcNormalization=repr(normalization),agcCorrections=str(corrections),correctionScalarOutputType='double')
            options['agcProcess']=args.process
            if git_snapshot:options.update(native_snapshot_options(git_snapshot))
            if args.reconstruction:options['agcReconstruction']='true'
            if args.audit_calls:options['agcAuditCalls']='true'
            if args.share_matrix:options['bdtFlatRowsInputColumn']='agc_features'
            if book_genweights:options['agcBookGenWeights']='true'
            save_columns=['source_entry','event','agc_features','agc_scores']
            if args.systematics:
                save_columns+=['agc_pass_'+label for label in shape_labels]
                save_columns+=[base+'_'+label for label in shape_labels if label!='Nominal' for base in ('agc_features','agc_scores')]
            if backend=='core':
                config=directory/'analysis.yaml'
                settings={**options,'fileList':','.join(i['url'] for i in items),'saveFile':str(skim),'saveTree':'Events','treeList':'Events','threads':'1',
                          'enableSystematics':str(args.systematics).lower(),'enableSkim':str(args.audit_rows).lower()}
                if args.audit_rows:
                    cols=directory/'columns.yaml';write_config(save_columns, cols)
                    settings['saveConfig']=str(cols)
                if args.strict:settings['strictSystematics']='true'
                if args.native_booking=='helper':settings['agcNativeHistogramHelper']='true'
                for override in args.native_setting:
                    key, separator, value = override.partition('=')
                    if not separator or key not in {
                        'agcHistogramBank', 'bdtNodeLayout', 'agcFoldScores', 'agcRawRanking',
                        'rootInputBackend', 'treeCacheSizeMB', 'treeCacheStats', 'treeCachePrefetchNextFile',
                        'treeCacheEnabled', 'treeCacheAsyncPrefetch', 'treeCacheAsyncOpenNext',
                    }:
                        raise ValueError('unknown native optimization setting: ' + override)
                    settings[key] = value
                write_config(settings, config)
                command=[str(binary),'{}'.format(config),str(result)]
            elif backend == 'bare':
                command = bare_integrated_command(runtime/'rdf-agc-integrated-bare', runtime, options,
                                                 [item['url'] for item in items], directory)
            elif backend.startswith('python'):
                if backend=='python-batch':options['agcHistogramBooking']='batch'
                if args.python_correction_booking=='batch':options['agcCorrectionBooking']='batch'
                config=directory/'analysis.json'
                config.write_text(json.dumps({'files':[i['url'] for i in items],'output':str(skim),'threads':1,
                    'systematics':args.systematics,'skim':args.audit_rows,
                    'save_columns':save_columns if args.audit_rows else None,'options':options,
                    **({'strict_systematics':True} if args.strict else {})},indent=2))
                command=[str(args.python),str(analysis_dir/'analysis.py'),'--config',str(config),'--output',str(result)]
            else:
                interpreter=args.pocket_python if backend in ('pocket','legacy-coffea') else args.python
                script='pocket_analysis.py' if backend=='pocket' else 'coffea_analysis.py'
                command=[str(interpreter),str(analysis_dir/script),'--input-list',str(manifest),'--reference',str(args.reference),
                         '--models',str(models),'--output',str(result),'--chunksize',str(args.chunksize)]
                if args.audit_rows:command+=['--audit-output',str(skim)]
                if args.systematics:command+=['--systematics','--systematic-mode',args.systematic_mode,'--normalization',repr(normalization),'--corrections',str(corrections)]
                if backend in ('coffea','legacy-coffea'):
                    command+=['--process',args.process]
                    if args.reconstruction:command+=['--reconstruction']
                if book_genweights and backend!='pocket':command+=['--book-genweights']
                if args.prune_records:command+=['--prune-records']
            command=['taskset','-c',args.cpu,*command]
            selected_modules=runtime/'python-before' if backend=='python-old' else modules
            environment=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',
                                    RDF_AGC_PYTHON_MODULE_DIR=str(selected_modules),RDF_AGC_FRONTEND_DIR=str(frontend),
                                    RDF_AGC_REPO_ROOT=str(REPO),RDF_AGC_ANALYSIS_DIR=str(helper_root))
            if backend in rdf_backends:environment=rdf_runtime_environment(runtime,environment)
            measured=run_monitored(command,directory,environment,timeout=args.timeout,cpu_list=args.cpu,
                                   sample_interval_s=1,sample_log=True,
                                   library_directory=runtime/'lib' if backend in rdf_backends else None)
            run={**json.loads(result.read_text()),**measured,'repeat':repeat,'backend':backend,'command':command}
            if run['counts']['input']!=validated['total_entries']:raise RuntimeError('input count mismatch')
            if (backend in rdf_backends or backend == 'bare') and run['event_loops']!=1:raise RuntimeError('expected one RDF loop')
            if backend.startswith('python') and run.get('binding_module'):
                if Path(run['binding_module']).resolve().parent!=selected_modules.resolve():raise RuntimeError('unexpected imported native module')
                if run.get('histogram_booking')!=('batch' if backend=='python-batch' else 'single'):raise RuntimeError('unexpected histogram booking mode')
                if run.get('correction_booking','single')!=args.python_correction_booking:raise RuntimeError('unexpected correction booking mode')
            elif backend in ('python-old','python-batch'):raise RuntimeError('runtime analysis lacks module/booking verification')
            if backend=='coffea':run['coverage']=replay_coverage(items,run['chunks'])
            run['duration_qualified']=run['execute_s']>=args.minimum_execute_seconds
            if backend=='core' and args.audit_calls:
                audit=run['dependency_audit']
                if audit['feature_calls']!=audit['one_lepton_events']*audit['feature_definitions']:
                    raise RuntimeError('unexpected feature reevaluation; inspect dependency audit')
            run.update(throughput_khz=validated['total_entries']/run['wall_s']/1000,
                       execute_throughput_khz=validated['total_entries']/run['execute_s']/1000)
            info['runs'].append(run)
            (args.output/'results.json').write_text(json.dumps(info,indent=2))
            print(f'{repeat} {backend}: {run["throughput_khz"]:.2f} input kHz',flush=True)
    references=validation_record['runs'] if validation_record else info['runs']
    reference=next((r for r in references if r['backend']=='coffea'),references[0])
    if validation_record:reference=repeated_reference(reference,args.input_passes)
    info['comparisons']=[{'backend':r['backend'],'repeat':r['repeat'],**compare(reference,r)} for r in info['runs']]
    if book_genweights:
        from math import isclose
        keys = {'genweight_sum', 'genweight_sign_sum'}
        expected = reference.get('bookkeeping', {})
        for run, check in zip(info['runs'], info['comparisons'], strict=True):
            actual = run.get('bookkeeping', {})
            if set(actual) != keys or set(expected) != keys or not all(
                    isclose(actual[name], expected[name], rel_tol=1e-10, abs_tol=1e-8) for name in keys):
                check['equal'] = False
                check['differences'].append('generator-weight bookkeeping differs')
    if args.audit_rows:
        root=args.validation_source.parent if validation_record else args.output
        ref=root/f'r{reference["repeat"]}-{reference["backend"]}'/'candidates.root'
        info['row_comparisons']=[{'backend':r['backend'],'repeat':r['repeat'],'variation':label,
            **compare_rows(ref,args.output/f'r{r["repeat"]}-{r["backend"]}'/'candidates.root',label)}
            for r in info['runs'] for label in shape_labels]
    if args.audit_original_precision:
        directory=args.output/'original32';directory.mkdir()
        command=['taskset','-c',args.cpu,str(args.python),str(analysis_dir/'coffea_analysis.py'),'--input-list',str(manifest),
                 '--reference',str(args.reference),'--models',str(models),'--output',str(directory/'result.json'),
                 '--chunksize',str(args.chunksize),'--precision','original32','--audit-output',str(directory/'candidates.root')]
        run_monitored(command,directory,dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',
            RDF_AGC_REPO_ROOT=str(REPO),RDF_AGC_ANALYSIS_DIR=str(helper_root)),1800)
        original=json.loads((directory/'result.json').read_text())
        info['original32_histogram_audit']=compare(original,reference)
        if args.audit_rows:info['original32_row_audit']=compare_rows(directory/'candidates.root',ref)
    info['medians']={b:{k:statistics.median(r[k] for r in info['runs'] if r['backend']==b) for k in
                       ('wall_s','throughput_khz','execute_throughput_khz','sampled_tree_peak_rss_mib')} for b in args.backends}
    info['complete']=all(r['equal'] for r in info['comparisons']) and all(r['equal'] for r in info.get('row_comparisons',[]))
    info['active']=None
    info['duration_qualified']=all(r['duration_qualified'] for r in info['runs'])
    info['runtime_verified_unchanged']=runtime_matches(runtime,info['runtime_sha256'])
    info['physical_input_stat_identity_unchanged']=physical_identity==input_identity(physical_input['files'])
    info['performance_accepted']=all(info[key] for key in ('complete','duration_qualified','runtime_verified_unchanged','physical_input_stat_identity_unchanged'))
    (args.output/'results.json').write_text(json.dumps(info,indent=2))
    if not info['complete']:raise RuntimeError('integrated outputs differ; inspect results.json')
    if not info['performance_accepted']:raise RuntimeError('duration or immutable-artifact gate failed; inspect results.json')
    print(json.dumps(info['medians'],indent=2))


if __name__=='__main__':main()
