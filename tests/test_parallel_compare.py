"""Parallel placements must preserve repetitions and avoid shared SMT cores."""
from pathlib import Path
import copy
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'benchmarks'))
from parallel_compare import make_jobs, topology, reuse_accepted, save
from framework_compare import BACKENDS, snapshot_hashes


class ParallelContracts(unittest.TestCase):
    def reuse_fixture(self, root):
        source, target = root/'previous', root/'next'
        source.mkdir(); target.mkdir()
        (source/'runtime').mkdir(); (source/'build-bamboo').mkdir()
        (source/'runtime'/'native').write_text('frozen')
        oracle = {'counts': {'input': 257058080, 'selected': 2450400},
                  'histograms': {'ht': {'sumw': [0.]*27, 'sumw2': [0.]*27}},
                  'bookkeeping': {'genweight_sum': 257058080., 'genweight_sign_sum': 257058080.}}
        (source/'worker').mkdir()
        row = dict(copy.deepcopy(oracle), backend='core', repeat=0, requested_chunksize=None,
                   cpu=80, numa_node=0, execute_s=350., event_loops=1)
        save(source/'worker/worker-result.json', row)
        job = {'backend': 'core', 'repeat': 0, 'chunk': None, 'status': 'accepted',
               'directory': str(source/'worker'), 'cpu': 80, 'numa_node': 0, 'index': 0}
        save(source/'state.json', {'status': 'failed', 'jobs': [job]})
        old = {'readiness_only': False, 'input_passes': 40, 'unique_input': {'files': []},
               'input': {'total_entries': 257058080}, 'cpus': [80], 'topology': {'80': {'numa_node': 0}},
               'thread_environment': {'OMP_NUM_THREADS': '1'},
               'runtime_sha256': snapshot_hashes(source/'runtime'), 'compiled_bamboo_sha256': {},
               'runs': [row]}
        save(source/'results.json', old); save(source/'inputs.json', {'files': []})
        # load_inputs enforces nonempty input manifests: reuse an ordinary tiny file.
        data = source/'input.root';data.write_bytes(b'fixture')
        save(source/'inputs.json', {'files': [{'url': str(data)}]})
        info = copy.deepcopy(old);info['runs'] = [];info['minimum_execute_seconds'] = 300.
        info['topology'] = {80: {'numa_node': 0}}
        state = {'jobs': [dict(job, status='queued', directory=str(target/'worker'))]}
        return source, state, info, oracle

    def test_reuse_retains_validated_evidence_without_rerunning(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, state, info, oracle = self.reuse_fixture(Path(tmp))
            self.assertEqual(reuse_accepted(source, state, info, oracle), 1)
            self.assertEqual(state['jobs'][0]['status'], 'accepted')
            self.assertTrue(info['runs'][0]['reused'])
            self.assertIn('source_worker_sha256', info['runs'][0])

    def test_reuse_rejects_runtime_mutation_and_low_duration(self):
        for change in ('source', 'native', 'duration'):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                source, state, info, oracle = self.reuse_fixture(Path(tmp))
                if change == 'source': (source/'runtime/native').write_text('changed')
                elif change == 'native': info['runtime_sha256']['native'] = 'new hash'
                else: info['minimum_execute_seconds'] = 400.
                with self.assertRaises(ValueError): reuse_accepted(source, state, info, oracle)

    def test_reuse_never_imports_pocket_after_precision_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, state, info, oracle = self.reuse_fixture(Path(tmp))
            state['jobs'][0]['backend'] = 'pocket'
            self.assertEqual(reuse_accepted(source, state, info, oracle), 0)
            self.assertEqual(state['jobs'][0]['status'], 'queued')

    def test_repetitions_rotate_across_both_numa_nodes(self):
        cpus = [80, 81, 84, 85]
        topo = {cpu: {'numa_node': index % 2} for index, cpu in enumerate(cpus)}
        rows = make_jobs(list(BACKENDS), [1_000_000], 3, cpus, Path('/tmp/parallel-contract'), topo)
        self.assertEqual(len(rows), 33)
        self.assertEqual(len({row['directory'] for row in rows}), 33)
        for backend in BACKENDS:
            selected = [row for row in rows if row['backend'] == backend]
            self.assertEqual({row['repeat'] for row in selected}, {0, 1, 2})
            self.assertEqual(len({row['cpu'] for row in selected}), 3)
            self.assertEqual({row['numa_node'] for row in selected}, {0, 1})
            self.assertEqual({row['status'] for row in selected}, {'queued'})

    def test_reserved_cores_and_smt_siblings_cannot_be_reused(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for cpus, node in [((0, 1), 0), ((2, 3), 1)]:
                for cpu in cpus:
                    directory = root/f'cpu{cpu}'
                    (directory/'topology').mkdir(parents=True)
                    (directory/'topology/thread_siblings_list').write_text(f'{cpus[0]}-{cpus[1]}')
                    (directory/f'node{node}').mkdir()
            with patch('parallel_compare.os.sched_getaffinity', return_value={0, 1, 2, 3}), \
                 patch('parallel_compare.Path', side_effect=lambda path: root/Path(path).name):
                with self.assertRaisesRegex(ValueError, 'SMT'):
                    topology([0, 1])
                with self.assertRaisesRegex(ValueError, 'reserved'):
                    topology([2], [2])
                with self.assertRaisesRegex(ValueError, 'SMT'):
                    topology([2], [3])
                with self.assertRaisesRegex(ValueError, 'unique'):
                    topology([0, 0])
                info = topology([0, 2])
                self.assertEqual({item['numa_node'] for item in info.values()}, {0, 1})


if __name__ == '__main__':
    unittest.main()
