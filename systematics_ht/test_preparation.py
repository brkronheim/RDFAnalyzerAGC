"""Stdlib preparation/identity tests; no native/backend execution acceptance."""
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from prepare_inputs import canonical_contract, manifest_inputs, prepare, sha256
from validate_outputs import validate_pair
sys.path.insert(0, str(HERE.parent / 'bamboo/systematics'))
from contract import specification, contract_sha256, fixture_events, oracle


class Preparation(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='agc-systematics-ht-offline-')
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.manifest = self.directory / 'inputs.json'
        self.files = [{'url': '/nonexistent/ht-only.root', 'entries': 15, 'bytes': 123, 'sha256': '1' * 64}]
        self.manifest.write_text(json.dumps({'files': self.files}) + '\n')

    def document(self, backend='core'):
        document = oracle(fixture_events())
        document.update(backend=backend, event_loops=1, input_urls=[self.files[0]['url']],
            input_manifest_sha256=sha256(self.manifest))
        return document

    def test_canonical_contract_and_native_header_agree_with_bamboo_and_columnflow(self):
        document, identity = canonical_contract()
        self.assertEqual(document, specification())
        self.assertEqual(identity, contract_sha256())
        self.assertEqual(document, json.loads((HERE.parent / 'columnflow/systematics/specification.json').read_text()))

    def test_fixture_retains_migration_strict_boundaries_and_original_order(self):
        result = oracle(fixture_events())
        self.assertEqual(result['selected_event_indices'], {
            'nominal': [0, 3, 4, 9, 14], 'pt_scale_up': [0, 2, 4, 5, 9, 14]})
        self.assertEqual(result['counts'], {'input': 15, '4j1b/nominal': 5, '4j1b/pt_scale_up': 6})
        self.assertLess(result['histograms']['4j1b/btag_var_0_down']['sumw'][-1], 0)

    def test_preparation_launches_nothing_and_never_opens_nonexistent_dataset(self):
        before = set(sys.modules)
        with patch('subprocess.Popen', side_effect=AssertionError('no child allowed')) as launch:
            record = prepare(self.manifest, self.directory / 'plan', '/not-built/core', '/not-built/bare')
            launch.assert_not_called()
        self.assertFalse({'ROOT', 'uproot', 'awkward', 'coffea', 'numba', 'numpy'} & (set(sys.modules) - before))
        self.assertEqual(record['workers_launched'], 0)
        self.assertFalse(record['accepted_for_timing'])
        self.assertEqual(record['expected_input_events'], 15)
        self.assertEqual(record['input_urls'], [self.files[0]['url']])
        self.assertEqual(record['commands']['core'][-1], sha256(self.manifest))
        self.assertTrue(record['commands']['bare'][1].startswith('@'))
        from worker_config import read_config
        cfg = read_config(self.directory / 'plan/analysis.yaml')
        self.assertEqual(cfg['threads'], '1')
        self.assertEqual(cfg['enableSystematics'], 'true')
        self.assertEqual(cfg['enableSkim'], 'false')
        self.assertEqual(cfg['fileList'], '/nonexistent/ht-only.root')

    def test_preparation_refuses_existing_output(self):
        output = self.directory / 'existing'
        output.mkdir()
        (output / 'sentinel').write_text('preserve')
        with self.assertRaises(FileExistsError):
            prepare(self.manifest, output, '/not-built/core', '/not-built/bare')
        self.assertEqual((output / 'sentinel').read_text(), 'preserve')

    def test_manifest_rejects_ambiguous_paths_missing_identity_and_mixed_sources(self):
        for mutation in ('empty', 'comma', 'comment', 'newline', 'space', 'entries-bool', 'bytes-zero', 'hash', 'mixed'):
            with self.subTest(mutation=mutation):
                files = copy.deepcopy(self.files)
                if mutation == 'empty': files = []
                elif mutation == 'comma': files[0]['url'] += ',second.root'
                elif mutation == 'comment': files[0]['url'] += '#fragment'
                elif mutation == 'newline': files[0]['url'] += '\n'
                elif mutation == 'space': files[0]['url'] = ' ' + files[0]['url']
                elif mutation == 'entries-bool': files[0]['entries'] = True
                elif mutation == 'bytes-zero': files[0]['bytes'] = 0
                elif mutation == 'hash': files[0]['sha256'] = 'z' * 64
                else: files.append({**files[0], 'url': 'root://example.invalid/not-opened.root'})
                path = self.directory / (mutation + '.json')
                path.write_text(json.dumps({'files': files}))
                with self.assertRaises(ValueError): manifest_inputs(path)

    def test_header_drift_refuses_before_preparation(self):
        directory = self.directory / 'contract-drift'
        directory.mkdir()
        (directory / 'contract.json').write_bytes((HERE / 'contract.json').read_bytes())
        (directory / 'ContractIdentity.h').write_text('incorrect identity')
        with patch('prepare_inputs.HERE', directory):
            with self.assertRaisesRegex(ValueError, 'identity differs'): canonical_contract()

    def test_saved_output_validator_compares_full_payload_but_cannot_accept_timing(self):
        # This is synthetic JSON metadata validation, not a native result claim.
        candidate = self.document()
        reference = self.document('stdlib-fixture-oracle')
        record = validate_pair(candidate, reference, self.manifest)
        self.assertTrue(record['numerical_equal'])
        self.assertFalse(record['accepted_for_timing'])
        candidate['histograms']['4j1b/btag_var_0_down']['sumw2'][-1] += .1
        self.assertFalse(validate_pair(candidate, reference, self.manifest)['numerical_equal'])

    def test_validator_refuses_extra_loops_wrong_inputs_or_nonindependent_reference(self):
        for mutation in ('loops', 'urls', 'hash', 'events', 'reference'):
            with self.subTest(mutation=mutation):
                candidate, reference = self.document(), self.document('stdlib-fixture-oracle')
                if mutation == 'loops': candidate['event_loops'] = 2
                elif mutation == 'urls': candidate['input_urls'].reverse(); candidate['input_urls'].append('extra')
                elif mutation == 'hash': candidate['input_manifest_sha256'] = '0' * 64
                elif mutation == 'events': candidate['counts']['input'] += 1
                else: reference['backend'] = 'core'
                with self.assertRaises(ValueError): validate_pair(candidate, reference, self.manifest)


if __name__ == '__main__':
    unittest.main()
