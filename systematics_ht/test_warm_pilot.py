"""Mocked warm producer/consumer integration; no actual analysis or event file."""
from contextlib import redirect_stderr
import io
from pathlib import Path
import unittest
from unittest.mock import patch

import sustained_campaign as campaign
import warm_pilot as warm
import test_sustained_campaign as fixtures


def mock_phase(result, row, stdout, stderr, identity):
    return dict(schema='agc-ht10-root-loop-clock-v1', accepted=True,
        input_manifest_sha256=identity['sha256'], processed_entries=identity['entries'], loop_count=1,
        clock_source='public-root-info-log', log_sha256={str(stderr): campaign.digest(stderr)},
        event_loop_s=19.99, duration_guard_lower_bound_s=19.98, duration_guard_margin_s=.01)


class WarmTests(unittest.TestCase):
    def setUp(self):
        self.helper = fixtures.SustainedTests(methodName='test_default_metadata_plan_opens_no_datasets_or_output')
        self.helper.setUp();self.addCleanup(self.helper.doCleanups)
        self.root = self.helper.root
        self.output = self.root / 'warm-proposal'
        self.plan = warm.build_pilot_plan(self.helper.manifest, self.output, self.helper.calibration)
        self.readiness = dict(schema='agc-ht10-warm-producer-readiness-v1', accepted=True,
            plan_sha256=self.plan['plan_sha256'], source_sha256=warm.sources(),
            phase_parser_source=str(Path(__file__).resolve()), phase_parser_sha256=campaign.digest(__file__),
            mapping_requirements={})
        library = self.root / 'mock-phase-lib.so';library.write_text('mock, not loaded')
        for backend in ('bare', 'core', 'numba', 'bamboo', 'bamboo-compiled'):
            executable = self.root / ('mock-exe-' + backend);executable.write_text('mock, never run')
            self.readiness['mapping_requirements'][backend] = dict(executable=str(executable), executable_sha256=campaign.digest(executable),
                artifacts_sha256={str(library): campaign.digest(library)})
        self.calls = []

    def prepare_manifest(self):
        self.output.mkdir()
        Path(self.plan['replay_manifest_path']).write_text(campaign.json_text(self.plan['replay_manifest']))

    def proof(self):
        return dict(accepted=True, actual_aliases_verified=True, physical_bytes_verified=True,
            manifest_sha256=self.plan['replay_manifest_sha256'],
            identity_sha256=campaign.finite.canonical_hash(dict(physical_files=self.plan['physical_files'], replay_manifest=self.plan['replay_manifest'])))

    def guard(self):
        return dict(runtime_inventory=self.plan['calibration_runtime_inventory'], artifact_sha256=self.plan['artifact_sha256'])

    def process(self, command, work, timeout, *, gate, verify, sampler=None):
        job = next(row for row in self.plan['jobs'] if row['command'] == command)
        self.calls.append(job['id']);gate();before = verify()
        identity = dict(sha256=self.plan['replay_manifest_sha256'], urls=[row['url'] for row in self.plan['replay_manifest']['files']], entries=self.plan['logical_events'])
        result = fixtures.result_for(job, identity, self.plan['oracle'], self.plan['replay_manifest']['files'], 20.)
        Path(job['result']).write_text(campaign.json_text(result))
        work.mkdir();(work / 'stdout.log').write_text('');(work / 'stderr.log').write_text('mock parser proof only, not real ROOT')
        record = dict(accepted=True, phase='complete', returncode=0, process_wall_s=25.,
            rss_observed=True, peak_observed_tree_rss_kib=128, rss_scope='mocked only', guard_before=before, guard_after=verify(),
            host_gate=dict(ready=True, host=dict(accepted=True)), cleanup=dict(scope='owned session only'))
        mapping = self.readiness['mapping_requirements'].get(job['backend'])
        if mapping:
            record['selected_mappings_seen'] = [dict(executable=mapping['executable'], paths=list(mapping['artifacts_sha256']), pid=123)]
        (work / 'state.json').write_text(campaign.json_text(record))
        return record

    def execute(self, **changes):
        arguments = dict(gate=lambda: dict(ready=True, host=dict(accepted=True)), verify=self.guard,
            verify_replay=self.proof, phase_parser=mock_phase, process_runner=self.process, execution_policy=lambda: None)
        arguments.update(changes)
        return warm.run_pilot(self.plan, self.plan['plan_sha256'], self.readiness, **arguments)

    def test_default_plan_only_keeps_logical_denominator_and11variants(self):
        self.assertFalse(self.output.exists());self.assertFalse(self.plan['launch_supported'])
        self.assertEqual(len(self.plan['jobs']), 11)
        self.assertEqual(self.plan['physical_events'], 600000)
        self.assertEqual(self.plan['logical_events'], 1200000)
        self.assertEqual(self.plan['passes'], 2)
        self.assertEqual(self.plan['oracle']['histograms']['4j1b/nominal']['sumw2'][-1], .08)
        with patch('sys.argv', ['warm_pilot.py', '--input-list', '/not-opened', '--calibration-campaign', '/not-opened', '--output', '/not-created', '--run']), redirect_stderr(io.StringIO()), patch.object(warm, 'build_pilot_plan') as build:
            with self.assertRaises(SystemExit):warm.main()
            build.assert_not_called()

    def test_producer_consumer_full11point_logical_rate_and_runtime_identity(self):
        self.prepare_manifest()
        record = self.execute()
        self.assertTrue(record['accepted']);self.assertEqual(len(self.calls), 11)
        calibrated = campaign.calibration_record(self.helper.calibration, self.helper.manifest)
        adapted = campaign.pilot_record(self.output / 'warm-pilot.json', calibrated)
        self.assertEqual(adapted['logical_events'], 1200000)
        self.assertAlmostEqual(adapted['measurements']['bare']['events_per_s'], 1200000 / 19.98)
        self.assertIn('verified ROOT', adapted['measurements']['bare']['calibration_clock_scope'])
        self.assertIn('Runner', adapted['measurements']['coffea-1000000']['calibration_clock_scope'])
        self.assertEqual(record['runtime_inventory'], self.plan['calibration_runtime_inventory'])
        with self.assertRaises(FileExistsError):self.execute()
        self.assertEqual(len(self.calls), 11)

    def test_first_bounded_guard_can_prepare_fresh_replay_before_raw_manifest_check(self):
        checks = []
        def prepare_then_check():
            if not checks:
                self.prepare_manifest()
            checks.append(1)
            return self.proof()
        record = self.execute(verify_replay=prepare_then_check)
        self.assertTrue(record['accepted']);self.assertEqual(len(checks), 2)
        self.assertEqual(len(self.calls), 11)

    def test_missing_native_phase_clock_retains_failure_and_no_accepted_pilot(self):
        self.prepare_manifest()
        with self.assertRaises(ValueError):self.execute(phase_parser=lambda *_: None)
        self.assertEqual(len(self.calls), 1)
        self.assertFalse((self.output / 'warm-pilot.json').exists())
        self.assertEqual(campaign.read(self.output / 'PILOT_STATE.json')['phase'], 'failed')
        with self.assertRaises(FileExistsError):self.execute()
        self.assertEqual(len(self.calls), 1)

    def test_runtime_or_artifact_bool_without_inventory_is_rejected_before_child(self):
        self.prepare_manifest()
        with self.assertRaisesRegex(ValueError, 'inventory differs'):
            self.execute(verify=lambda: dict(runtime_verified_unchanged=True))
        self.assertEqual(self.calls, [])


if __name__ == '__main__':
    unittest.main()
