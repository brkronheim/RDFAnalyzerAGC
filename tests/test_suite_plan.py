import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from run_suite import main


class SuitePlanTests(unittest.TestCase):
    def test_extra_cases_keep_venv_interpreter_and_explicit_scheduler_limits(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);interpreter=root/'venv-python'
            interpreter.symlink_to(sys.executable)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['plan','--output',str(root/'plan'),'--cases','simple','storage','partitions','distributed',
                    '--cms-inputs',str(root/'inputs.json'),'--session-reference',str(root/'oracle.json'),
                    '--pocket-python',str(interpreter),'--partition-runtime',str(root/'runtime'),
                    '--partition-reference',str(root/'reference.json'),'--reference',str(root/'upstream'),'--python',str(interpreter),
                    '--dask-python',str(interpreter),'--memory-limit','2GiB']),0)
            record=json.loads((root/'plan/suite.json').read_text())
            self.assertEqual(len(record['cases']),4)
            for case in record['cases']:self.assertEqual(case['command'][0],str(interpreter))
            command=record['cases'][-1]['command']
            self.assertEqual(command[command.index('--executor')+1],'dask')
            self.assertEqual(command[command.index('--chunksize')+1],'500000')
            self.assertEqual(command[command.index('--memory-limit')+1],'2GiB')
            self.assertEqual(command[command.index('--reference')+1],str(root/'upstream'))
            self.assertFalse(record['complete'])


if __name__=='__main__':unittest.main()
