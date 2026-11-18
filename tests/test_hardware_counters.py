"""Own-thread PMU accounting and descriptor cleanup; never alter kernel policy."""
import ctypes
import errno
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from hardware_counters import ThreadHardwareCounters


class HardwareCounterTests(unittest.TestCase):
    def test_live_group_has_positive_counts_and_releases_descriptors(self):
        try:counter=ThreadHardwareCounters()
        except (OSError,NotImplementedError) as error:self.skipTest(str(error))
        with counter:
            counter.start()
            with self.assertRaises(RuntimeError):counter.start()
            value=sum(index*index for index in range(10000))
            record=counter.stop()
            self.assertGreater(value,0)
            self.assertGreater(record['raw_counts']['cycles'],0)
            self.assertGreater(record['raw_counts']['instructions'],0)
            self.assertGreater(record['time_running_ns'],0)
            with self.assertRaises(RuntimeError):counter.stop()
        self.assertEqual(counter._fds,[])
        with self.assertRaises(RuntimeError):counter.start()

    def test_partial_open_failure_closes_already_acquired_descriptors(self):
        library=Mock();library.syscall.side_effect=[17,-1]
        with patch('hardware_counters.platform.system',return_value='Linux'), \
             patch('hardware_counters.platform.machine',return_value='x86_64'), \
             patch('hardware_counters.ctypes.CDLL',return_value=library), \
             patch('hardware_counters.os.close') as close:
            ctypes.set_errno(errno.EMFILE)
            with self.assertRaises(OSError):ThreadHardwareCounters()
            close.assert_called_once_with(17)


if __name__=='__main__':unittest.main()
