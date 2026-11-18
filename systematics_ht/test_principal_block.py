"""Mocked14worker controller semantics only; no native/analysis/dataset activity."""
from contextlib import redirect_stderr
import copy
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import principal_block as block
import sustained_campaign as sustained
import test_sustained_campaign as fixtures


def mock_phase_parser(result, row, stdout, stderr, identity):
    return dict(schema='agc-ht10-root-loop-clock-v1', accepted=True,
        input_manifest_sha256=identity['sha256'], processed_entries=identity['entries'], loop_count=1,
        clock_source='public-root-info-log', log_sha256={str(stderr): block.sha(stderr)}, event_loop_s=350., duration_guard_lower_bound_s=349.99, duration_guard_margin_s=.01)


class PrincipalTests(unittest.TestCase):
    def setUp(self):
        self.helper = fixtures.SustainedTests(methodName='test_default_metadata_plan_opens_no_datasets_or_output')
        self.helper.setUp();self.addCleanup(self.helper.doCleanups)
        self.root = self.helper.root
        pilot = self.helper.make_pilot()
        self.plan = sustained.build_plan(self.helper.manifest, self.root / 'block-proposal', self.helper.calibration, pilot)
        path = Path(self.plan['replay_manifest_path']);path.parent.mkdir();path.write_text(sustained.json_text(self.plan['replay_manifest']))
        self.readiness = dict(schema='agc-ht10-principal-adapter-readiness-v1', accepted=True,
            plan_sha256=self.plan['plan_sha256'], adapter_source_sha256=block.adapter_sources(),
            phase_parser_source=str(Path(__file__).resolve()), phase_parser_sha256=block.sha(__file__))
        library = self.root / 'mock-lib.so';library.write_text('mock artifact, never loaded')
        self.readiness['mapping_requirements'] = {}
        for backend in ('bare', 'core', 'numba', 'bamboo', 'bamboo-compiled'):
            executable = self.root / ('mock-executable-' + backend);executable.write_text('mock executable, never run')
            self.readiness['mapping_requirements'][backend] = dict(executable=str(executable), executable_sha256=block.sha(executable),
                artifacts_sha256={str(library): block.sha(library)})
        self.calls = []
        self.identity = dict(sha256=self.plan['replay_manifest_sha256'], urls=[r['url'] for r in self.plan['replay_manifest']['files']], entries=self.plan['logical_events'])

    def proof(self):
        return dict(accepted=True, manifest_sha256=self.identity['sha256'], actual_aliases_verified=True, physical_bytes_verified=True,
            identity_sha256=sustained.finite.canonical_hash(dict(physical_files=self.plan['physical_files'], replay_manifest=self.plan['replay_manifest'])))

    def run_fake(self, command, work, timeout, *, gate, verify, sampler=None):
        row = next(row for row in self.plan['jobs'] if row['command'] == command)
        self.calls.append(row['id'])
        gate();before = verify()
        work.mkdir()
        (work / 'stdout.log').write_text('mock process, no analysis executed')
        (work / 'stderr.log').write_text('mock ROOTphase proof, not actual ROOT')
        result = fixtures.result_for(row, self.identity, self.plan['oracle'], self.plan['replay_manifest']['files'], 350.)
        Path(row['result']).write_text(sustained.json_text(result))
        state = dict(accepted=True, returncode=0, process_wall_s=360., rss_observed=True,
            peak_observed_tree_rss_kib=128, rss_scope='mocked only', guard_before=before, guard_after=verify())
        mapping = self.readiness['mapping_requirements'].get(row['backend'])
        if mapping is not None:
            state['selected_mappings_seen'] = [dict(executable=mapping['executable'], paths=list(mapping['artifacts_sha256']), pid=123)]
        (work / 'state.json').write_text(sustained.json_text(state))
        return state

    def execute(self, runner=None):
        return block.run_block(self.plan, 'principal-pair0', self.plan['plan_sha256'], self.readiness,
            gate=lambda: dict(ready=True, host=dict(accepted=True)), verify=lambda: dict(
                runtime_inventory=self.plan['calibration_runtime_inventory'], artifact_sha256=self.plan['calibration_artifact_sha256']),
            verify_replay=self.proof, phase_parser=mock_phase_parser,
            process_runner=runner or self.run_fake, execution_policy=lambda: None)

    def test_stable_but_uncalibrated_runtime_inventory_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'inventory differs'):
            block.run_block(self.plan, 'principal-pair0', self.plan['plan_sha256'], self.readiness,
                gate=lambda: dict(ready=True, host=dict(accepted=True)), verify=lambda: dict(selected='unchanged'),
                verify_replay=self.proof, phase_parser=mock_phase_parser,
                process_runner=self.run_fake, execution_policy=lambda: None)
        self.assertFalse(self.calls)
        self.assertFalse((Path(self.plan['replay_manifest_path']).parent / 'blocks').exists())

    def test_complete14worker_block_and_resume_never_reruns(self):
        result = self.execute()
        self.assertTrue(result['accepted']);self.assertTrue(result['semantic_acceptance'])
        self.assertEqual(len(result['rows']), 14);self.assertEqual(len(self.calls), 14)
        again = self.execute()
        self.assertEqual(again, result);self.assertEqual(len(self.calls), 14)
        # Immutable result drift invalidates even completed block resume.
        row = block.selected_jobs(self.plan, 'principal-pair0')[0]
        Path(row['result']).write_text('{}')
        with self.assertRaisesRegex(ValueError, 'immutable worker drift'):self.execute()
        self.assertEqual(len(self.calls), 14)

    def test_host_boundary_deferral_resumes_only_unaccepted_suffix(self):
        attempted = []
        def runner(command, work, timeout, **kwargs):
            attempted.append(1)
            if len(attempted) == 3:
                raise block.owned_process.HostDeferred('mock busy host before launch')
            return self.run_fake(command, work, timeout, **kwargs)
        first = self.execute(runner)
        self.assertEqual(first['phase'], 'deferred');self.assertEqual(len(first['rows']), 2)
        second = self.execute(runner)
        self.assertTrue(second['accepted']);self.assertEqual(len(self.calls), 14)
        self.assertEqual(len(set(self.calls)), 14)

    def test_missing_metrics_and_failed_rows_never_resume(self):
        def no_rss(command, work, timeout, **kwargs):
            result = self.run_fake(command, work, timeout, **kwargs)
            result['rss_observed'] = False
            return result
        with self.assertRaisesRegex(ValueError, 'wall/RSS'):self.execute(no_rss)
        with self.assertRaisesRegex(ValueError, 'failed/interrupted'):self.execute()
        self.assertEqual(len(self.calls), 1)

    def test_clock_format_runtime_libraries_must_match_target_mappings(self):
        with patch.object(mock_phase_parser, 'phase_root_libraries', {'/different/libCore.so': 'a' * 64}, create=True):
            with self.assertRaisesRegex(ValueError, 'mapped ROOT libraries differ'):
                block.validate_ready(self.plan, self.plan['plan_sha256'], self.readiness, mock_phase_parser)

    def test_plan_readiness_and_chunk_scope_fail_before_callbacks(self):
        bad = copy.deepcopy(self.plan);bad['worker_timeout_s'] = 1000
        with self.assertRaisesRegex(ValueError, 'drift hash'):
            block.validate_ready(bad, bad['plan_sha256'], self.readiness, mock_phase_parser)
        with self.assertRaisesRegex(ValueError, 'chunk execution'):
            block.selected_jobs(self.plan, 'chunks-pair0')
        missing = dict(self.readiness);missing['accepted'] = False
        with self.assertRaisesRegex(ValueError, 'readiness'):
            block.validate_ready(self.plan, self.plan['plan_sha256'], missing, mock_phase_parser)
        with patch('sys.argv', ['principal_block.py', '--plan', '/not-opened.json', '--run']), redirect_stderr(io.StringIO()), patch.object(block.campaign, 'read') as read:
            with self.assertRaises(SystemExit):block.main()
            read.assert_not_called()


if __name__ == '__main__':
    unittest.main()
