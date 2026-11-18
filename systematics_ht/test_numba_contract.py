"""Stdlib planning/order guards; no NumPy/Numba/ROOT event execution."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
REPO = Path(os.environ.get('RDF_AGC_REPO_ROOT', HERE.parents[2])).resolve()
spec = importlib.util.spec_from_file_location('ht10_numba_frontend', HERE/'analysis.py')
frontend = importlib.util.module_from_spec(spec)
spec.loader.exec_module(frontend)
sys.path.insert(0, str(REPO/'core/python'))


class NumbaHtPlanningTests(unittest.TestCase):
    def test_default_description_uses_no_array_or_native_import(self):
        code = '''
import contextlib,io,json,runpy,sys
functions=runpy.run_path(sys.argv[1]);output=io.StringIO()
with contextlib.redirect_stdout(output):assert functions['main']([])==0
document=json.loads(output.getvalue())
assert not document['native_correctness_accepted'] and not document['accepted_for_timing']
assert not {'ROOT','rdfanalyzer','numpy','numba','yaml','awkward','coffea'}.intersection(sys.modules)
print(json.dumps(document))
'''
        result = subprocess.run([sys.executable, '-S', '-B', '-c', code, str(HERE/'analysis.py')],
                                capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)['contract'], json.loads((HERE/'contract.json').read_text()))

    @unittest.skipUnless(importlib.util.find_spec("rdfanalysis"), "requires the RDFAnalyzerCore Python frontend")
    def test_builder_preserves_filter_boundaries_terminal_weights_and_shared_booking(self):
        def forbidden(*args):
            raise AssertionError('planning must not execute custom physics')
        kernels = SimpleNamespace(__file__=str(HERE/'numba_kernels.py'),
            one_lepton=forbidden, scale_pt=forbidden, summarize=forbidden, btag_weights=forbidden)
        class Recorder:
            def __init__(self):
                self.calls = []
            def __getattr__(self, name):
                def record(*args, **kwargs):
                    self.calls.append((name, args, kwargs))
                    return self
                return record
        analysis = Recorder()
        with patch.dict(sys.modules, {'_agc_ht10_numba_kernels': kernels}):
            self.assertIs(frontend.build(analysis), analysis)
        calls = analysis.calls
        filters = [i for i, (name, _, _) in enumerate(calls) if name == 'filter']
        self.assertEqual(len(filters), 2)
        summaries = [i for i, (name, args, _) in enumerate(calls)
                     if name == 'define_numba_outputs' and args[0].column == 'sht_summary']
        self.assertTrue(filters[0] < summaries[0] < filters[1])
        registrations = [i for i, (name, _, _) in enumerate(calls) if name == 'register_variation']
        self.assertEqual(len(registrations), 9)
        self.assertTrue(all(i < filters[1] for i in registrations))
        weight = next(kwargs for name, args, kwargs in calls
                      if name == 'define_numba_outputs' and args[0].column == 'sht_weights')
        self.assertEqual(weight['return_type'], 'RVec<double>')
        output = next(args[0] for name, args, _ in calls
                      if name == 'define_numba_outputs' and args[0].column == 'sht_weights')
        self.assertTrue(output.nominal)
        self.assertEqual(calls[-1][0], 'histogram_batch')
        self.assertEqual(len(calls[-1][1][0]), 10)
        self.assertEqual([item['name'] for item in calls[-1][1][0]],
                         ['4j1b/'+label for label in frontend.description()['contract']['labels']])

    def test_shadow_kernel_and_invalid_run_setup_fail_before_backend_execution(self):
        with patch.dict(sys.modules, {'_agc_ht10_numba_kernels': SimpleNamespace(__file__='/unexpected.py')}):
            with self.assertRaisesRegex(ValueError, 'shadowed'):
                frontend.build(None)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            existing = root/'exists.json'
            existing.write_text('{}')
            for output in (existing, root/'missing/out.json'):
                with self.assertRaisesRegex(ValueError, 'fresh'):
                    frontend.run(root/'missing-inputs.json', output)
        with patch.object(frontend, 'run', side_effect=AssertionError('no execution')):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                frontend.main(['--run'])
            self.assertEqual(caught.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
