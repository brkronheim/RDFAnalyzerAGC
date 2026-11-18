"""Stdlib front-door guards; array/native physics acceptance remains separate."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


AGC = Path(__file__).resolve().parents[1]
WORKER = AGC/'benchmarks/ht_systematics_coffea.py'
sys.path.insert(0, str(WORKER.parent))
spec = importlib.util.spec_from_file_location('ht_systematics_coffea', WORKER)
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


class CoffeaHtSystematicsFrontDoorTests(unittest.TestCase):
    def test_description_matches_shared_labels_and_performs_no_native_import_or_input_open(self):
        code = '''
import contextlib,io,json,runpy,sys
from pathlib import Path
from unittest.mock import patch
functions=runpy.run_path(sys.argv[1])
output=io.StringIO()
with patch.object(Path,'open',side_effect=AssertionError('default must not open inputs')),contextlib.redirect_stdout(output):
 assert functions['main']([])==0
document=json.loads(output.getvalue())
assert document['chunksize_default']>=500000
assert not {'ROOT','rdfanalyzer','numpy','numba','yaml','awkward','coffea','hist','uproot'}.intersection(sys.modules)
print(json.dumps(document))
'''
        result = subprocess.run([sys.executable, '-S', '-B', '-c', code, str(WORKER)],
            env={'PATH': '/usr/bin:/bin', 'PYTHONPATH': str(WORKER.parent)},
            text=True, capture_output=True, check=True)
        description = json.loads(result.stdout)
        contract = json.loads((AGC/'systematics_ht/contract.json').read_text())
        self.assertEqual(description['labels'], contract['labels'])
        self.assertEqual(description['counts'], ['input', '4j1b/nominal', '4j1b/pt_scale_up'])
        self.assertFalse(description['cartesian_expansion'])

    def test_invalid_chunks_outputs_and_affinity_fail_before_native_import_or_manifest_acquisition(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch.object(worker, 'load_inputs', side_effect=AssertionError('no manifest read')):
                for size in (True, 0, -1, 100_000, 500_000.):
                    with self.subTest(chunksize=size), self.assertRaisesRegex(ValueError, 'chunksize'):
                        worker.run(root/'missing.json', root/'out.json', chunksize=size)
                existing = root/'exists.json'
                existing.write_text('{}')
                for output in (existing, root/'missing-parent/out.json'):
                    with self.assertRaisesRegex(ValueError, 'fresh'):
                        worker.run(root/'missing.json', output)
                with patch.object(worker.os, 'sched_getaffinity', return_value={0}):
                    for cpu in (True, 1, -1, '0'):
                        with self.subTest(cpu=cpu), self.assertRaisesRegex(ValueError, 'cpu'):
                            worker.run(root/'missing.json', root/'out.json', cpu=cpu)

    def test_run_cli_requires_explicit_arguments_and_chunk_floor_before_execution(self):
        with patch.object(worker, 'run', side_effect=AssertionError('no backend execution')):
            for arguments in (['--mode', 'run'],
                              ['--mode', 'run', '--input-list', 'missing', '--output', 'missing', '--chunksize', '999']):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                    worker.main(arguments)
                self.assertEqual(caught.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
