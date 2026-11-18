"""Cache benchmark must prove the requested behavior, not merely set flags."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'benchmarks'))
from core_io_compare import cache_settings, validate_cache


def log(async_value=1, size=33554432):
    return '\n'.join(
        f'[InputCache] reading statistics reason=file-boundary-or-end file_index={i} file={name} backend=TFile\n'
        f'[InputCache] file={name} bytes={size} async={async_value} legacy_async_reading={async_value} async_open_next_file={async_value}\n'
        f'[InputCache] async next-file open skipped: unsupported URL {name}'
        for i,name in enumerate(('/a.root','/b.root')))


class CoreIOContracts(unittest.TestCase):
    def test_profiles_isolate_cache_policy_from_async(self):
        baseline=cache_settings('baseline');sync=cache_settings('cache_sync');async_=cache_settings('cache_async')
        self.assertEqual(baseline['treeCacheEnabled'],'0')
        self.assertNotIn('treeCacheSizeMB', baseline)
        self.assertEqual(sync['treeCacheSizeMB'], async_['treeCacheSizeMB'])
        differences={key for key in sync if sync[key]!=async_[key]}
        self.assertEqual(differences, {'treeCacheAsyncPrefetch','treeCacheAsyncOpenNext'})
        for profile in (baseline,sync,async_):
            self.assertEqual(profile['treeCacheStats'],'1')
            self.assertEqual(profile['treeCachePrefetchNextFile'],'0')

    def test_observed_async_and_complete_coverage_required(self):
        aliases=['/a.root','/b.root']
        observation=validate_cache(log(),aliases,'cache_async')
        self.assertEqual(observation['reported_occurrences'],2)
        self.assertFalse(observation['next_file_async_open_exercised'])
        with self.assertRaisesRegex(ValueError,'asynchronous prefetch'):
            validate_cache(log(0),aliases,'cache_async')
        with self.assertRaisesRegex(ValueError,'missing file-occurrence'):
            validate_cache(log(),[*aliases,'/c.root'],'cache_async')

    def test_wrong_cache_size_or_missing_local_skip_rejected(self):
        with self.assertRaisesRegex(ValueError,'cache size'):
            validate_cache(log(size=45000000),['/a.root','/b.root'],'cache_async')
        with self.assertRaisesRegex(ValueError,'skip was not observed'):
            validate_cache(log().replace('async next-file open skipped: unsupported URL','unrelated'),
                           ['/a.root','/b.root'],'cache_async')


if __name__ == '__main__':
    unittest.main()
