import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from process_metrics import run_monitored


class WorkerMemoryLimitTests(unittest.TestCase):
    def test_excess_rss_terminates_and_reaps_worker(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory=Path(temporary);pidfile=directory/'pid'
            code="import os,sys,time; from pathlib import Path; Path(sys.argv[1]).write_text(str(os.getpid())); allocated=bytearray(64*1024*1024); time.sleep(10)"
            with self.assertRaisesRegex(RuntimeError,'RSS exceeded'):
                run_monitored([sys.executable,'-c',code,str(pidfile)],directory,os.environ.copy(),5,max_rss_mib=32)
            pid=int(pidfile.read_text())
            with self.assertRaises(ProcessLookupError):os.kill(pid,0)


if __name__=='__main__':unittest.main()
