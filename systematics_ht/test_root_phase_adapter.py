"""Saved ROOT INFO text only; no ROOT import, event worker or dataset read."""
from pathlib import Path
import tempfile
import unittest

import root_phase_adapter as adapter
import sustained_campaign as campaign


@unittest.skipUnless(adapter.READINESS.is_file(), "requires the archived ROOT logging readiness record and corpus")
class PhaseAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.parser = adapter.make_phase_parser(campaign.digest(adapter.READINESS))
        self.stdout = self.root / 'stdout.log';self.stdout.write_text('')
        self.stderr = self.root / 'stderr.log'
        self.corpus = (adapter.READINESS.parent / 'step/stderr.log').read_text()
        self.stderr.write_text(self.corpus)
        self.result = dict(counts=dict(input=5), event_loops=1)
        self.row = dict(backend='core', result=str(self.root / 'result.json'))
        self.identity = dict(sha256='a' * 64, entries=5)

    def test_saved_corpus_wraps_independent_loop_clock_without_subtraction(self):
        result = self.parser(self.result, self.row, self.stdout, self.stderr, self.identity)
        self.assertEqual(result['event_loop_s'], 3.79086e-05)
        self.assertGreater(result['parsed_clock']['jit_during_run_reported_s'], .5)
        self.assertEqual(result['duration_guard_lower_bound_s'], 0.)
        self.assertEqual(result['log_sha256'][str(self.stderr)], campaign.digest(self.stderr))
        self.assertEqual(result['processed_entries'], 5)
        self.assertTrue(self.parser.phase_root_libraries)
        self.assertTrue(any(path.endswith('libCore.so') for path in self.parser.phase_root_libraries))

    def test_wrong_count_missing_or_extra_loop_logs_rejected(self):
        with self.assertRaises(ValueError):
            self.parser(dict(counts=dict(input=4), event_loops=1), self.row, self.stdout, self.stderr, self.identity)
        self.stderr.write_text('no loop was logged')
        with self.assertRaises(ValueError):self.parser(self.result, self.row, self.stdout, self.stderr, self.identity)
        self.stderr.write_text(self.corpus);self.stdout.write_text('Starting event loop number0')
        with self.assertRaisesRegex(ValueError, 'outside'):
            self.parser(self.result, self.row, self.stdout, self.stderr, self.identity)

    def test_compiled_bamboo_reads_actual_native_child_log(self):
        self.row['backend'] = 'bamboo-compiled'
        native = Path(self.row['result']).with_suffix('.native.log');native.write_text(self.corpus)
        self.stderr.write_text('parent only, no graph')
        result = self.parser(self.result, self.row, self.stdout, self.stderr, self.identity)
        self.assertEqual(set(result['log_sha256']), {str(native)})
        with self.assertRaises(ValueError):adapter.make_phase_parser('0' * 64)


if __name__ == '__main__':
    unittest.main()
