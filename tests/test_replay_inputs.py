"""Repeated physical files must stay distinct work and retain correct variance."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'benchmarks'))
from benchmark_inputs import load_inputs
from replay_inputs import create_replay_inputs, scale_payload, replay_coverage, calibrated_passes
from framework_compare import check_input_stats, main as framework_main


class ReplayContracts(unittest.TestCase):
    def inputs(self, root):
        records = []
        for index, size in enumerate((3, 7)):
            path = root/f'source-{index}.root'
            path.write_bytes(b'x'*size)
            records.append({'url': str(path), 'entries': size, 'bytes': size, 'sha256': str(index)*64})
        return {'files': records, 'total_entries': 10, 'total_bytes': 10}

    def test_aliases_preserve_order_and_ordinary_dedup_guard(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            base = self.inputs(root)
            replay = create_replay_inputs(base, 3, root/'replay')
            manifest = root/'inputs.json'
            manifest.write_text(json.dumps(replay))
            loaded = load_inputs(manifest=manifest)
            self.assertEqual(replay['total_entries'], 30)
            self.assertEqual(len({row['url'] for row in loaded}), 6)
            self.assertEqual([row['replay_file_index'] for row in loaded], [0, 1]*3)
            self.assertEqual(len({Path(row['url']).resolve() for row in loaded}), 2)
            # The same aliases without explicit replay metadata still canonicalize
            # and reject duplicated physical inputs.
            manifest.write_text(json.dumps({'files': loaded}))
            with self.assertRaisesRegex(ValueError, 'duplicate'):
                load_inputs(manifest=manifest)

    def test_alias_retarget_order_and_metadata_mutation_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            replay = create_replay_inputs(self.inputs(root), 2, root/'replay')
            manifest = root/'inputs.json'
            for change in ('order', 'identity', 'target'):
                document = copy.deepcopy(replay)
                if change == 'order':
                    document['files'].reverse()
                elif change == 'identity':
                    document['files'][0]['sha256'] = 'wrong'
                else:
                    path = Path(document['files'][0]['url'])
                    path.unlink();path.symlink_to(replay['replay']['source_files'][1]['url'])
                manifest.write_text(json.dumps(document))
                with self.assertRaises(ValueError):
                    load_inputs(manifest=manifest)

    def test_counts_beyond_uint32_and_variance_scale_linearly(self):
        original = {'counts': {'input': 2**32+7, 'selected': 3},
                    'histograms': {'ht': {'sumw': [-2., 0., 5.], 'sumw2': [4., 0., 13.]}},
                    'bookkeeping': {'genweight_sum': -1.25, 'genweight_sign_sum': -2}}
        result = scale_payload(original, 9)
        self.assertEqual(result['counts']['input'], (2**32+7)*9)
        self.assertEqual(result['histograms']['ht']['sumw2'], [36., 0., 117.])
        self.assertEqual(result['bookkeeping']['genweight_sum'], -11.25)
        self.assertEqual(original['histograms']['ht']['sumw2'][2], 13.)
        self.assertEqual(json.loads(json.dumps(result)), result)
        for factor in (True, 0, -1, 1.5):
            with self.assertRaises(ValueError):scale_payload(original, factor)

    def test_coverage_catches_deduplication_and_repeated_chunks(self):
        items = [{'url': '/replay/a', 'entries': 10}, {'url': '/replay/b', 'entries': 10}]
        chunks = [{'filename': path, 'entrystart': start, 'entrystop': stop, 'entries': stop-start}
                  for path in ('/replay/a', '/replay/b') for start, stop in ((0, 6), (6, 10))]
        self.assertTrue(replay_coverage(items, chunks)['complete'])
        for bad in (chunks[:2], chunks+chunks[:1], [dict(chunks[0], entrystart=1)]+chunks[1:]):
            with self.assertRaises(ValueError):replay_coverage(items, bad)

    def test_fastest_calibration_point_sets_common_work(self):
        calibration = {'complete': True, 'runtime_verified_unchanged': True,
                       'input': {'total_entries': 1000}, 'runs': [
                           {'backend': name, 'requested_chunksize': chunk, 'execute_s': elapsed,
                            'counts': {'input': 1000}, 'comparison': {'equal': True}}
                           for name, chunk, elapsed in (('core', None, 1.), ('coffea', 500000, 2.))]}
        self.assertEqual(calibrated_passes(calibration, ['core', 'coffea'], [500000], 300), 345)
        with self.assertRaisesRegex(ValueError, 'missing calibration'):
            calibrated_passes(calibration, ['core', 'pocket'], [500000], 300)
        calibration['runs'][0]['counts']['input'] = 999
        with self.assertRaisesRegex(ValueError, 'denominator'):
            calibrated_passes(calibration, ['core'], [500000], 300)

    def test_last_worker_same_size_source_mutation_is_detectable(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)/'source.root'
            path.write_bytes(b'old')
            state = path.stat()
            expected = {str(path): (state.st_size, state.st_mtime_ns, state.st_ino)}
            check_input_stats(expected)
            replacement = path.with_suffix('.new')
            replacement.write_bytes(b'new')
            replacement.replace(path)
            with self.assertRaisesRegex(RuntimeError, 'changed after checksum'):
                check_input_stats(expected)

    def test_controlled_long_arguments_cannot_use_abbreviations(self):
        # An unknown shortened flag must fail argument parsing before native
        # preflight, even if all required flags are otherwise syntactically valid.
        arguments = ['--input-list', 'x', '--validation-source', 'x', '--output', 'x',
                     '--minimum-execute-sec=0']
        with patch('framework_compare.preflight', side_effect=AssertionError('must not reach preflight')):
            with self.assertRaises(SystemExit) as error:
                framework_main(arguments)
            self.assertEqual(error.exception.code, 2)

    def test_replay_alias_directory_rejects_csv_delimiters_before_creation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            inputs = self.inputs(root)
            directory = root/'bad,alias'
            with self.assertRaisesRegex(ValueError, 'comma'):
                create_replay_inputs(inputs, 2, directory)
            self.assertFalse(directory.exists())


if __name__ == '__main__':
    unittest.main()
