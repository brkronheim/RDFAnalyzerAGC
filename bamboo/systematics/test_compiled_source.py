"""Native-free compiled adapter guards; fabricated executables/results only."""
import ast
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType,SimpleNamespace
import unittest
from unittest.mock import patch

from compiled_support import (compare_saved,digest,export_definitions,load_inputs,
    runtime_libraries,scalar_definitions,validate_build_manifest,validate_native_output)
from contract import LABELS,contract_sha256,fixture_events,oracle


class CompiledSource(unittest.TestCase):
    def test_exact_histogram_labels_and_generated_contract(self):
        names={label:'ht' if label=='nominal' else 'ht__'+label for label in LABELS}
        text='\n'.join(export_definitions(names))
        self.assertIn(contract_sha256(),text)
        self.assertEqual(text.count('4j1b/'),10)
        for label in LABELS:self.assertIn(json.dumps('4j1b/'+label),text)
        bad=dict(names);bad.pop('pt_scale_up')
        with self.assertRaises(ValueError):export_definitions(bad)
        with self.assertRaises(ValueError):export_definitions(dict.fromkeys(LABELS,'duplicate'))

    def test_counts_book_both_actual_generated_acceptance_nodes(self):
        text='\n'.join(scalar_definitions('df3','df7'))
        self.assertIn('results.selectedCount = df3.Count()',text)
        self.assertIn('results.shiftedCount = df7.Count()',text)
        self.assertIn('results.inputCount = df0.Count()',text)
        self.assertEqual(text.count('scalars.emplace_back'),5)
        for node in ('df3; injected()','bad.node','df-1','ROOT::df',None):
            with self.subTest(node=node),self.assertRaises(ValueError):scalar_definitions(node,'df7')

    def test_rejects_remote_or_line_injected_inputs_preserves_order(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'inputs.json'
            path.write_text(json.dumps({'files':[{'url':'/local/b.root'},{'url':'/local/a.root'}]}))
            self.assertEqual(load_inputs(path),['/local/b.root','/local/a.root'])
            for urls in ([],['root://host/file'],['/local/file\nother'],['/local/file\r'],[None]):
                path.write_text(json.dumps(urls))
                with self.subTest(urls=urls),self.assertRaises(ValueError):load_inputs(path)

    def test_runtime_resolution_preserves_alias_hash_and_rejects_missing(self):
        with tempfile.TemporaryDirectory() as temporary:
            library=Path(temporary)/'lib.so';library.write_text('fixture')
            completed=SimpleNamespace(stdout=f'lib.so => {library} (0x12)\n',stderr='')
            with patch('compiled_support.subprocess.run',return_value=completed):
                self.assertEqual(runtime_libraries(Path('/unused')),{'lib.so':dict(path=str(library),sha256=digest(library))})
            with patch('compiled_support.subprocess.run',return_value=SimpleNamespace(stdout='lib.so => not found',stderr='')):
                with self.assertRaises(ValueError):runtime_libraries(Path('/unused'))

    def test_binary_sources_generated_files_version_and_runtime_drift_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            build=Path(temporary);binary=build/'bambooExecutor';binary.write_text('not executable')
            source=build/'fixture-source.py';source.write_text('fixture')
            generated=build/'main.cc';generated.write_text('fixture')
            runtime={'libfixture.so':dict(path='/fixture',sha256='0'*64)}
            record=dict(schema='bamboo-compiled-ht10-build-v1',complete=True,bamboo_version='1.1.0',
                contract_sha256=contract_sha256(),executable_sha256=digest(binary),source_sha256={str(source):digest(source)},
                generated_sha256={'main.cc':digest(generated)},runtime_libraries=runtime)
            def save(value): (build/'ht10-build.json').write_text(json.dumps(value))
            save(record)
            with patch('compiled_support.runtime_libraries',return_value=runtime):validate_build_manifest(build)
            for field,value in [('bamboo_version','0.0.0'),('executable_sha256','bad'),('contract_sha256','bad'),
                                ('source_sha256',{str(source):'bad'}),('generated_sha256',{'main.cc':'bad'}),('runtime_libraries',{})]:
                changed=copy.deepcopy(record);changed[field]=value;save(changed)
                with self.subTest(field=field),patch('compiled_support.runtime_libraries',return_value=runtime),self.assertRaises(ValueError):validate_build_manifest(build)

    def test_complete_signed_output_and_independent_reference_comparison(self):
        reference=oracle(fixture_events());reference.update(input_manifest_sha256='a'*64,input_urls=['fixture.root'])
        candidate=copy.deepcopy(reference);candidate.update(backend='bamboo-compiled',event_loops=1,native_setup_s=.1,native_execute_s=.1)
        validate_native_output(candidate);self.assertTrue(compare_saved(candidate,reference)['equal'])
        changed=copy.deepcopy(candidate);changed['histograms']['4j1b/btag_var_0_down']['sumw2'][26]+=1
        self.assertFalse(compare_saved(changed,reference)['equal'])
        for field,value in [('backend','bare'),('event_loops',True),('event_loops',2),('native_execute_s',float('nan'))]:
            changed=copy.deepcopy(candidate);changed[field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):validate_native_output(changed)
        changed=copy.deepcopy(candidate);changed['input_urls']=['wrong.root']
        with self.assertRaisesRegex(ValueError,'identity'):compare_saved(changed,reference)

    def test_runner_import_is_native_free_and_sources_parse(self):
        before=set(sys.modules);path=Path(__file__).with_name('compiled_analysis.py')
        spec=importlib.util.spec_from_file_location('source_only_compiled_runner',path)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        self.assertTrue(callable(module.run_compiled))
        self.assertFalse(any(name=='ROOT' or name.startswith('bamboo') for name in set(sys.modules)-before))
        for name in ('compiled_analysis.py','compiled_backend_ht.py','compiled_support.py','compiled_readiness.py'):
            ast.parse(Path(__file__).with_name(name).read_text())

    def test_renamed_template_output_matches_upstream_cmake_without_native_import(self):
        # Mock only the external base emitter; invoke the actual new override and
        # existing parent's CMake compatibility hook with temporary file output.
        class FakeBase:
            def _writeWithSubstitution(self,skeletonFile,placeholder):
                (Path(self.tmpDir)/Path(skeletonFile).name).write_text('fixture emitted source')
        package=ModuleType('bamboo');package.__path__=[]
        backend=ModuleType('bamboo.dataframebackend');backend.FullyCompiledBackend=FakeBase
        backend.makeHistoName=lambda plot,variation='nominal':plot.name if variation=='nominal' else plot.name+'__'+variation
        with patch.dict(sys.modules,{'bamboo':package,'bamboo.dataframebackend':backend}):
            path=Path(__file__).with_name('compiled_backend_ht.py');spec=importlib.util.spec_from_file_location('mocked_compiled_adapter',path)
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            with tempfile.TemporaryDirectory() as temporary:
                obj=module.HT10CompiledBackend.__new__(module.HT10CompiledBackend);obj.tmpDir=temporary;obj.cleanupTmp=False
                obj._writeWithSubstitution(module.HT10CompiledBackend.skeleton_cpp,'// BAMBOO_INSERT')
                self.assertTrue((Path(temporary)/'main.cc').is_file())
                self.assertFalse((Path(temporary)/'compiled_ht10_main.cc').exists())


if __name__=='__main__':unittest.main()
