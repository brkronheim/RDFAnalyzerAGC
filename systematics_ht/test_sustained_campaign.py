"""Offline metadata/mocked-result tests; no event data, aliases or child workers."""
from contextlib import redirect_stdout, redirect_stderr
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import sustained_campaign as sustained
import local_correctness as finite
from test_local_correctness import catalog, oracle, write


def use_test_gate_sources(case, driver, root):
    # Driver wiring tests hash these files but must never execute a campaign gate.
    gates = root / "gate-source-fixture"
    gates.mkdir()
    helper = gates / "check_gates.py"
    for path in (helper, gates / "guarded_run.py"):
        path.write_text("raise AssertionError('test gate must never run')\n")
    for key, value in (("GATE_DIRECTORY", gates), ("GATE_HELPER", helper)):
        patcher = patch.object(driver, key, value)
        patcher.start()
        case.addCleanup(patcher.stop)


def step(path):
    write(path, dict(accepted=True, phase='complete', returncode=0,
        host_gate=dict(ready=True, host=dict(accepted=True)), cleanup=dict(scope='owned session only')))


def compiled_catalog(root, prep):
    write(prep / 'compiled-bamboo-v1/NATIVE_ACCEPTANCE.json', dict(accepted=True,
        counts={'input': 15, '4j1b/nominal': 5, '4j1b/pt_scale_up': 6}, event_loops=1,
        comparisons={'fixture': dict(equal=True)}))
    write(prep / 'all-backend-replay-v1/bamboo-controls/REPLAY_ACCEPTANCE.json', dict(accepted=True,
        workers={'bamboo-compiled': dict(counts={'input': 30, '4j1b/nominal': 10, '4j1b/pt_scale_up': 12},
            event_loops=1, comparison=dict(equal=True), same_executable_as_15event_acceptance=True)}))
    write(prep / 'compiled-bamboo-v1/FROZEN_SOURCES.json', dict(source_root=str(root), files_sha256={}))
    write(prep / 'compiled-bamboo-v1/run-step/state.json', dict(accepted=True, returncode=0,
        command=['python', '/frozen/run_frozen.py', '--manifest', '/frozen/compiled.json', '--record', '/old/guard.json',
            '--', 'python', '/frozen/compiled_analysis.py', '--stage', 'run', '--execute', '--build-dir', '/frozen/build',
            '--input-list', '/old/input.json', '--output', '/old/result.json']))


def result_for(row, identity, reference, items, elapsed):
    result = copy.deepcopy(reference)
    result.update(backend=finite.BACKENDS[row['backend']], setup_s=2., execute_s=elapsed)
    if row['chunksize'] is None:
        result['event_loops'] = 1
    else:
        result.update(requested_chunksize=row['chunksize'], complete=True, input_passes=1,
            actual_chunks=[dict(filename=item['url'], file=item['url'], start=0, stop=item['entries'], entries=item['entries']) for item in items])
    return result


class SustainedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.manifest, self.prep = catalog(self.root)
        document = finite.read_json(self.manifest)
        for item in document['files']:
            item['entries'] = 100000
        write(self.manifest, document)
        compiled_catalog(self.root, self.prep)
        original = finite.metadata_plan
        self.finite_builder = lambda source, output, **kwargs: original(source, output, preparation=self.prep, **kwargs)
        self.patch = patch.object(sustained.finite, 'metadata_plan', side_effect=self.finite_builder)
        self.patch.start();self.addCleanup(self.patch.stop)
        self.calibration = self.make_calibration()

    def make_calibration(self):
        plan = self.finite_builder(self.manifest, self.root / 'calibration', chunksizes=sustained.ARRAY_CHUNKS, include_bamboo_compiled=True)
        items = plan['files']
        identity = dict(sha256=plan['input_manifest_sha256'], urls=[item['url'] for item in items], entries=600000)
        reference = oracle(identity)
        state = dict(accepted=True, phase='complete', plan=plan, rows=[], runtime_inventory={'/pinned/python': dict(sha256='a' * 64)})
        for index, row in enumerate(plan['rows']):
            result = result_for(row, identity, reference, items, 10. + index)
            write(Path(row['result']), result)
            state['rows'].append(dict(name=row['name'], comparison=dict(equal=True), result_sha256=finite.digest(row['result'])))
            step(Path(plan['output']) / 'steps' / row['name'] / 'state.json')
        for phase in ('preflight', 'postflight'):
            write(Path(plan['output']) / f'input-{phase}.json', dict(accepted=True, files=items))
            step(Path(plan['output']) / 'steps' / ('hash-' + phase) / 'state.json')
        path = self.root / 'calibration/CAMPAIGN.json';write(path, state)
        return path

    def make_pilot(self, passes=2):
        calibration = sustained.calibration_record(self.calibration, self.manifest)
        document = sustained.planned_replay(calibration['files'], passes, self.root / 'pilot-aliases-not-created')
        path = self.root / 'pilot-inputs.json';path.write_text(sustained.json_text(document))
        identity = dict(sha256=finite.digest(path), urls=[item['url'] for item in document['files']], entries=600000 * passes)
        reference = sustained.scaled_oracle(calibration['oracle'], passes, identity)
        record = dict(schema='agc-ht10-warm-pilot-v1', accepted=True, runtime_verified_unchanged=True,
            source_input_manifest_sha256=calibration['identity']['sha256'], input_manifest=str(path),
            input_manifest_sha256=identity['sha256'], logical_events=identity['entries'], actual_alias_identities_verified=True, runs=[])
        for index, row in enumerate(calibration['plan']['rows']):
            result = result_for(row, identity, reference, document['files'], 10. + index)
            output = self.root / 'pilot-results' / (row['name'] + '.json');write(output, result)
            owned = self.root / 'pilot-steps' / row['name'] / 'state.json';step(owned)
            phase = None
            if row['chunksize'] is None:
                log = self.root / 'pilot-steps' / row['name'] / 'stderr.log'
                log.write_text('mock independent loop proof; no ROOT/event worker executed')
                phase = dict(schema='agc-ht10-root-loop-clock-v1', accepted=True,
                    input_manifest_sha256=identity['sha256'], processed_entries=identity['entries'], loop_count=1,
                    clock_source='public-root-info-log', log_sha256={str(log): finite.digest(log)},
                    event_loop_s=10. + index, duration_guard_lower_bound_s=9.99 + index, duration_guard_margin_s=.01)
            record['runs'].append(dict(name=row['name'], accepted=True, result=str(output), result_sha256=finite.digest(output), owned_step=str(owned), phase_clock=phase))
        record['runtime_inventory'] = calibration['runtime_inventory']
        artifacts = dict(calibration['plan']['native_binary_sha256'])
        artifacts.update({item['path']: item['sha256'] for item in calibration['plan']['source_manifests']})
        artifacts.update(calibration['plan']['controller_dependency_sha256'])
        artifacts[calibration['plan']['coverage_worker']['path']] = calibration['plan']['coverage_worker']['sha256']
        record['artifact_sha256'] = artifacts
        record_path = self.root / 'pilot.json';write(record_path, record)
        return record_path

    def test_default_metadata_plan_opens_no_datasets_or_output(self):
        # Forbid array runtimes during planning even when a different test imported one.
        blocked_imports = patch.dict(sys.modules, dict.fromkeys(("ROOT", "coffea", "awkward", "numpy")))
        blocked_imports.start()
        self.addCleanup(blocked_imports.stop)
        output = self.root / 'not-created'
        original_open = Path.open
        urls = {item['url'] for item in finite.manifest_metadata(self.manifest)}
        def guarded(path, *args, **kwargs):
            if str(path) in urls:
                raise AssertionError('dataset opened')
            return original_open(path, *args, **kwargs)
        with patch.object(Path, 'open', guarded):
            plan = sustained.build_plan(self.manifest, output)
        self.assertFalse(output.exists());self.assertFalse(plan['launch_supported'])
        self.assertEqual(plan['phase'], 'calibration-required');self.assertEqual(plan['jobs'], [])
        self.assertEqual(plan['lower_bound_cost']['total_workers'], 78)
        self.assertEqual(plan['lower_bound_cost']['total_h'], 6.5)

    def test_launch_fails_before_planning_or_side_effects(self):
        with patch('sys.argv', ['sustained_campaign.py', '--output', str(self.root / 'none'), '--run']), redirect_stderr(io.StringIO()), patch.object(sustained, 'build_plan') as build:
            with self.assertRaises(SystemExit) as error:
                sustained.main()
            self.assertEqual(error.exception.code, 2);build.assert_not_called()
        self.assertFalse((self.root / 'none').exists())

    def test_calibration_singlepass_clocks_not_setup_and_guarded_full_outputs(self):
        record = sustained.calibration_record(self.calibration, self.manifest)
        self.assertEqual(len(record['measurements']), 11)
        self.assertEqual(record['measurements']['bare']['events_per_s'], 60000.)
        self.assertEqual(record['measurements']['bare']['denominator_scope'], 'one complete physical six-file pass')
        state = finite.read_json(self.calibration)
        path = Path(state['plan']['rows'][0]['result']);result = finite.read_json(path);result['histograms']['4j1b/nominal']['sumw2'][-1] += 1;write(path, result)
        with self.assertRaisesRegex(ValueError, 'immutable calibration'):
            sustained.calibration_record(self.calibration, self.manifest)

    def test_tiny_fixture_and_missing_points_rejected_as_production_calibration(self):
        document = finite.read_json(self.manifest)
        for item in document['files']:item['entries'] = 15
        write(self.manifest, document)
        with self.assertRaisesRegex(ValueError, 'tiny fixture'):
            sustained.calibration_record(self.calibration, self.manifest)

    def test_common_factor_fastest_row_and_bounded_inventory(self):
        self.assertEqual(sustained.common_factor([dict(events_per_s=200000.), dict(events_per_s=60000.)], 600000), 115)
        for invalid in (299, True, float('nan')):
            with self.assertRaises(ValueError):sustained.common_factor([dict(events_per_s=1)], 600000, invalid)
        with self.assertRaises(ValueError):sustained.common_factor([dict(events_per_s=1e12)], 1)

    def test_warm_multipass_uses_logical_rate_and_full_scaled_oracle(self):
        pilot = self.make_pilot()
        record = sustained.calibration_record(self.calibration, self.manifest)
        measured = sustained.pilot_record(pilot, record)
        self.assertEqual(measured['logical_events'], 1200000)
        self.assertAlmostEqual(measured['measurements']['bare']['events_per_s'], 1200000 / 9.99)
        self.assertIn('logical', measured['measurements']['bare']['denominator_scope'])
        malformed = finite.read_json(pilot);malformed['logical_events'] = 600000;write(pilot, malformed)
        with self.assertRaisesRegex(ValueError, 'logical-event'):
            sustained.pilot_record(pilot, record)

    def test_timeout_projection_keeps_slow_observation_despite_fast_warm_rate(self):
        projection = sustained.duration_projection([
            dict(events_per_s=1000., setup_s=2., native_setup_s=3.),
            dict(events_per_s=100000., setup_s=1., native_setup_s=None)], 10000000)
        self.assertEqual(projection['fast_processing_s'], 100.)
        self.assertEqual(projection['slow_processing_s'], 10000.)
        self.assertEqual(projection['known_timeout_projection_s'], 10005.)

    def test_paired_rotations_balance_average_positions_and_pair_order(self):
        orders = sustained.paired_orders(sustained.PRINCIPAL)
        self.assertEqual(len(orders), 6)
        for index in range(0, 6, 2):
            self.assertEqual(orders[index]['names'], list(reversed(orders[index + 1]['names'])))
        for name in sustained.PRINCIPAL:
            self.assertEqual(sum(order['names'].index(name) for order in orders) / 6, 3.)

    def test_full_plan78matched_jobs_principal_and_scan_separate(self):
        pilot = self.make_pilot()
        output = self.root / 'sustained-not-created'
        plan = sustained.build_plan(self.manifest, output, self.calibration, pilot)
        self.assertFalse(output.exists());self.assertFalse((output / 'replay-aliases').exists())
        self.assertFalse(plan['launch_supported']);self.assertEqual(plan['phase'], 'source-plan-ready')
        self.assertEqual(len(plan['jobs']), 78)
        self.assertEqual(sum(job['study'] == 'principal' for job in plan['jobs']), 42)
        self.assertEqual(sum(job['study'] == 'chunks' for job in plan['jobs']), 36)
        self.assertEqual(len({job['id'] for job in plan['jobs']}), 78)
        self.assertEqual(len({job['logical_events'] for job in plan['jobs']}), 1)
        self.assertTrue(all(job['estimated_execute_s'] >= 300 * 1.15 for job in plan['jobs']))
        self.assertEqual(plan['common_passes'], 70)
        self.assertEqual(plan['oracle']['histograms']['4j1b/nominal']['sumw2'][-1], .04 * 70)
        compiled = next(job for job in plan['jobs'] if job['backend'] == 'bamboo-compiled')
        self.assertIn('/frozen/build', compiled['command'])
        self.assertNotIn('/old/guard.json', compiled['command'])
        self.assertIn('intentionally absent', plan['blockers'][0])

    def test_missing_warm_pilot_is_explicitly_provisional(self):
        plan = sustained.build_plan(self.manifest, self.root / 'none', self.calibration)
        self.assertEqual(plan['phase'], 'warm-pilot-required')
        self.assertTrue(any('warm pilot' in blocker for blocker in plan['blockers']))

    def test_actual_duration_gate_cannot_be_satisfied_by_setup(self):
        record = sustained.calibration_record(self.calibration, self.manifest)
        row = next(row for row in record['plan']['rows'] if row['backend'] == 'core')
        result = result_for(row, record['identity'], record['oracle'], record['files'], 299.)
        result['setup_s'] = 10000.
        with self.assertRaisesRegex(ValueError, 'processing duration below'):
            sustained.verify_sustained_result(result, row, record['oracle'], record['identity'], record['files'], 300, 10300)
        result['execute_s'] = 300.
        with self.assertRaisesRegex(ValueError, 'independent ROOT'):
            sustained.verify_sustained_result(result, row, record['oracle'], record['identity'], record['files'], 300, 10300)
        log = self.root / 'mock-phase.log';log.write_text('mock parser proof only, not a real ROOT phase measurement')
        phase = dict(schema='agc-ht10-root-loop-clock-v1', accepted=True,
            input_manifest_sha256=record['identity']['sha256'], processed_entries=600000,
            loop_count=1, clock_source='public-root-info-log', log_sha256={str(log): finite.digest(log)}, event_loop_s=300.02, duration_guard_lower_bound_s=300.01, duration_guard_margin_s=.01)
        result['execute_s'] = 300.02
        metrics = sustained.verify_sustained_result(result, row, record['oracle'], record['identity'], record['files'], 300, 10300, phase)
        self.assertAlmostEqual(metrics['execute_khz'], 600000 / 300.02 / 1000)
        self.assertAlmostEqual(metrics['process_khz'], 600000 / 10300 / 1000)
        with self.assertRaisesRegex(ValueError, 'whole-process'):
            sustained.verify_sustained_result(result, row, record['oracle'], record['identity'], record['files'], 300, 299, phase)

    def test_array_duration_acceptance_also_requires_exact_ranges(self):
        record = sustained.calibration_record(self.calibration, self.manifest)
        row = next(row for row in record['plan']['rows'] if row['name'] == 'coffea-1000000')
        result = result_for(row, record['identity'], record['oracle'], record['files'], 300.)
        result['actual_chunks'][0]['start'] = 1
        with self.assertRaises(ValueError):
            sustained.verify_sustained_result(result, row, record['oracle'], record['identity'], record['files'], 300, 320)


if __name__ == '__main__':
    unittest.main()
