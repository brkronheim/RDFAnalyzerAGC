import os
from pathlib import Path
import sys
import tempfile
import subprocess
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from runtime_artifacts import copy_verified,freeze_project_libraries,rdf_runtime_environment,freeze_python_frontend,runtime_hashes,runtime_matches


class RuntimeArtifactTests(unittest.TestCase):
    def test_runtime_inventory_detects_added_code_but_ignores_generated_bytecode(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);(root/'module.py').write_text('value = 1')
            expected=runtime_hashes(root)
            (root/'__pycache__').mkdir();(root/'__pycache__/module.pyc').write_bytes(b'generated')
            self.assertTrue(runtime_matches(root,expected))
            (root/'shadow.py').write_text('unexpected code')
            self.assertFalse(runtime_matches(root,expected))
            (root/'shadow.py').unlink();(root/'module.py').write_text('value = 2')
            self.assertFalse(runtime_matches(root,expected))
            with self.assertRaises(ValueError):runtime_matches(root,{'../outside':'untrusted'})

    def test_frozen_frontend_imports_without_checkout_fallback_or_heavy_runtime(self):
        override = os.environ.get('RDF_AGC_REPO_ROOT')
        if override:
            repository = Path(override).expanduser().resolve()
            self.assertTrue(
                (repository / 'core/python/rdfanalysis.py').is_file(),
                'RDF_AGC_REPO_ROOT must point to an RDFAnalyzerCore checkout',
            )
        else:
            repository = next(
                (parent for parent in Path(__file__).resolve().parents
                 if (parent / 'core/python/rdfanalysis.py').is_file()),
                None,
            )
            if repository is None:
                self.skipTest('Set RDF_AGC_REPO_ROOT to an RDFAnalyzerCore checkout')
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'frontend';target.mkdir()
            (target/'native-binding.so').write_text('preserve existing native file')
            hashes=freeze_python_frontend(repository,target)
            self.assertIn('rdfsettings.py',hashes)
            self.assertIn('rdfmodules.py',hashes)
            code='''import pathlib,sys
import rdfanalysis,rdfsettings,rdfmodules,rdfvalidation,rdfdeclarations,rdfcolumns
root=pathlib.Path(sys.path[1]).resolve()
assert all(pathlib.Path(module.__file__).parent.resolve()==root for module in
 (rdfanalysis,rdfsettings,rdfmodules,rdfvalidation,rdfdeclarations,rdfcolumns))
assert not {'ROOT','rdfanalyzer','numpy','numba','coffea'}.intersection(sys.modules)
'''
            result=subprocess.run([sys.executable,'-S','-c',code],cwd=directory,
                env=dict(os.environ,PYTHONPATH=str(target)),capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual((target/'native-binding.so').read_text(),'preserve existing native file')
            with self.assertRaisesRegex(ValueError,'overwrite'):freeze_python_frontend(repository,target)

    def test_frontend_closure_rejects_concurrent_changes_after_an_earlier_copy(self):
        from runtime_artifacts import copy_verified as original
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);source=root/'repo/core/python';source.mkdir(parents=True)
            (source/'a.py').write_text('x = 1\n');(source/'rdfanalysis.py').write_text('import a\n')
            def changed(first,second):
                result=original(first,second)
                if Path(first).name=='rdfanalysis.py':(source/'a.py').write_text('x = 2\n')
                return result
            with patch('runtime_artifacts.copy_verified',side_effect=changed):
                with self.assertRaisesRegex(RuntimeError,'source changed'):
                    freeze_python_frontend(root/'repo',root/'staged')

    def test_stage_rejects_source_replacement(self):
        import shutil
        original=shutil.copy2
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'source';target=Path(directory)/'copy'
            source.write_bytes(b'original')
            def changed(first,second):
                original(first,second)
                source.write_bytes(b'changed during build')
            with patch('runtime_artifacts.shutil.copy2',side_effect=changed):
                with self.assertRaisesRegex(RuntimeError,'changed during staging'):
                    copy_verified(source,target)

    def test_environment_is_scoped_and_preserves_external_preload(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime=Path(directory);(runtime/'lib').mkdir()
            for name in ('libRDFXrdAdaptor.so','libonnxruntime.so.1'):(runtime/'lib'/name).touch()
            original={'LD_PRELOAD':'/external/profiler.so','LD_LIBRARY_PATH':'/external/lib'}
            result=rdf_runtime_environment(runtime,original)
            self.assertEqual(original['LD_PRELOAD'],'/external/profiler.so')
            self.assertEqual(result['LD_PRELOAD'].split(':')[-1],original['LD_PRELOAD'])
            self.assertEqual(result['LD_LIBRARY_PATH'],str(runtime/'lib')+':/external/lib')
            (runtime/'lib/libRDFXrdAdaptor.so').unlink()
            with self.assertRaisesRegex(ValueError,'incomplete'):
                rdf_runtime_environment(runtime,original)

    def test_private_build_selects_its_own_configured_libraries(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            private = root / 'private-build'
            private.mkdir()
            runtime = root / 'runtime'
            runtime.mkdir()
            (private / 'CMakeCache.txt').write_text('RDF_ENABLE_XRD_ADAPTOR:BOOL=OFF\n')
            report = freeze_project_libraries(runtime, root / 'repository', build_directory=private)
            self.assertEqual(report['build_directory'], str(private))
            self.assertEqual(report['files'], {})
            self.assertEqual(rdf_runtime_environment(runtime, {}).get('LD_PRELOAD'), None)

    def test_core_build_without_optional_libraries(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);repository=root/'repository';runtime=root/'runtime'
            (repository/'build').mkdir(parents=True);runtime.mkdir()
            (repository/'build/CMakeCache.txt').write_text('RDF_ENABLE_XRD_ADAPTOR:BOOL=OFF\nONNXRUNTIME_LIBRARY:FILEPATH=ONNXRUNTIME_LIBRARY-NOTFOUND\n')
            info=freeze_project_libraries(runtime,repository)
            self.assertFalse(info['files'])
            environment=rdf_runtime_environment(runtime,{'LD_PRELOAD':'/external/profiler.so'})
            self.assertEqual(environment['LD_PRELOAD'],'/external/profiler.so')


if __name__=='__main__':unittest.main()
