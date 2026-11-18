"""Native-free oracle/schema/source tests; no backend or dataset processing."""
import ast
import hashlib
import json
import tempfile
from unittest.mock import patch
import copy
import importlib.util
import math
from pathlib import Path
import sys
import unittest

from fixture import EVENT_ID_BRANCHES,event_ids
from array import array

from contract import COUNT_KEYS,HIST_KEYS,LABELS,contract_sha256,f32,fixture_events,oracle,selected_jets
from readiness import compare_outputs,validate,main as readiness_main


class SmallSystematicContract(unittest.TestCase):
    def test_fixture_manifest_reads_stat_size_without_calling_it(self):
        tree=ast.parse(Path(__file__).with_name('fixture.py').read_text())
        self.assertTrue(any(isinstance(node,ast.Attribute) and node.attr=='st_size' for node in ast.walk(tree)))
        self.assertFalse(any(isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=='st_size' for node in ast.walk(tree)))

    def test_nanoaod_unsigned_event_id_declarations_are_stable(self):
        self.assertEqual(EVENT_ID_BRANCHES,{'event':('Q','l'),'run':('I','i'),'luminosityBlock':('I','i')})
        self.assertEqual(array('Q').itemsize,8);self.assertEqual(array('I').itemsize,4)
        ids=[event_ids(i) for i in range(len(fixture_events()))]
        self.assertEqual([row['event'] for row in ids],list(range(1,16)))
        self.assertTrue(all(row['run']==1 and row['luminosityBlock']==1 for row in ids))
        for index in (-1,True,1.5):
            with self.subTest(index=index),self.assertRaises(ValueError):event_ids(index)

    def test_manual_migrations_and_exact_inventory(self):
        result=oracle(fixture_events())
        self.assertEqual(result['selected_event_indices']['nominal'],[0,3,4,9,14])
        self.assertEqual(result['selected_event_indices']['pt_scale_up'],[0,2,4,5,9,14])
        self.assertEqual(result['counts'],{'input':15,'4j1b/nominal':5,'4j1b/pt_scale_up':6})
        self.assertEqual(tuple(result['histograms']),HIST_KEYS)
        self.assertEqual(len(LABELS),10)
        self.assertEqual(sum(result['histograms']['4j1b/nominal']['sumw']),5.)
        self.assertEqual(sum(result['histograms']['4j1b/pt_scale_up']['sumw']),6.)
        validate(result)

    def test_float32_shift_and_unsorted_first_four_weights(self):
        event=fixture_events()[14]
        self.assertEqual([pt for pt,_ in selected_jets(event)],[40.,100.,60.,80.])
        self.assertEqual(selected_jets(event,True)[0][0],f32(f32(40.)*f32(1.03)))
        result=oracle([event]);cell=12 # HT280 -> [270,290)
        self.assertEqual(result['histograms']['4j1b/btag_var_0_up']['sumw'][cell],1.+.075*40./50.)
        self.assertEqual(result['histograms']['4j1b/btag_var_1_up']['sumw'][cell],1.+.075*100./50.)

    def test_generator_weights_only_change_bookkeeping(self):
        events=fixture_events();changed=copy.deepcopy(events)
        for event in changed:event['genWeight']=-100.
        before,after=oracle(events),oracle(changed)
        self.assertEqual(before['histograms'],after['histograms']);self.assertEqual(before['counts'],after['counts'])
        self.assertNotEqual(before['bookkeeping'],after['bookkeeping'])

    def test_signed_analytic_weight_and_overflow_variance(self):
        result=oracle([fixture_events()[9]])
        down=result['histograms']['4j1b/btag_var_0_down']
        self.assertAlmostEqual(down['sumw'][26],-.2)
        self.assertAlmostEqual(down['sumw2'][26],.04)
        self.assertEqual(result['histograms']['4j1b/nominal']['sumw'][0],0.)

    def test_full_output_comparison_rejects_each_axis_of_mismatch(self):
        reference=oracle(fixture_events());self.assertTrue(compare_outputs(reference,copy.deepcopy(reference))['equal'])
        for field in ('sumw','sumw2'):
            for cell in (0,8,26):
                changed=copy.deepcopy(reference);changed['histograms'][HIST_KEYS[-1]][field][cell]+=1.
                self.assertFalse(compare_outputs(changed,reference)['equal'])
        changed=copy.deepcopy(reference);changed['counts']['4j1b/nominal']-=1
        self.assertFalse(compare_outputs(changed,reference)['equal'])
        changed=copy.deepcopy(reference);changed['bookkeeping']['genweight_sum']+=1
        self.assertFalse(compare_outputs(changed,reference)['equal'])

    def test_rejects_inventory_shape_variance_and_nonfinite_values(self):
        reference=oracle(fixture_events())
        for edit in ('hash','count_bool','variance','nan','short','missing','extra'):
            changed=copy.deepcopy(reference)
            if edit=='hash':changed['contract_sha256']='other'
            elif edit=='count_bool':changed['counts']['input']=True
            elif edit=='variance':changed['histograms'][HIST_KEYS[0]]['sumw2'][0]=-1.
            elif edit=='nan':changed['histograms'][HIST_KEYS[0]]['sumw'][0]=math.nan
            elif edit=='short':changed['histograms'][HIST_KEYS[0]]['sumw'].pop()
            elif edit=='missing':changed['histograms'].pop(HIST_KEYS[-1])
            else:changed['histograms']['unexpected']=dict(sumw=[0.]*27,sumw2=[0.]*27)
            with self.subTest(edit=edit),self.assertRaises(ValueError):validate(changed)

    def test_file_only_cli_preserves_timing_rejection_and_input_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory=Path(temporary);manifest=directory/'inputs.json'
            manifest.write_text(json.dumps(dict(files=[dict(url='fixture-not-opened.root',entries=15,bytes=1,sha256='0'*64)])))
            reference=oracle(fixture_events());reference.update(input_manifest_sha256=hashlib.sha256(manifest.read_bytes()).hexdigest(),input_urls=['fixture-not-opened.root'])
            candidate=copy.deepcopy(reference);candidate.update(backend='bamboo-dataframe',bamboo_version='1.1.0',event_loops=1)
            source=directory/'candidate.json';expected=directory/'reference.json';output=directory/'comparison.json'
            source.write_text(json.dumps(candidate));expected.write_text(json.dumps(reference))
            command=['readiness.py','--candidate',str(source),'--reference',str(expected),'--input-list',str(manifest),'--reference-kind','fixture','--output',str(output)]
            with patch.object(sys,'argv',command):readiness_main()
            report=json.loads(output.read_text())
            self.assertTrue(report['numerical_equal']);self.assertFalse(report['native_oracle_accepted']);self.assertFalse(report['accepted_for_timing'])
            output.unlink();candidate['input_urls']=['wrong.root'];source.write_text(json.dumps(candidate))
            with patch.object(sys,'argv',command),self.assertRaisesRegex(ValueError,'identity'):readiness_main()
            candidate['input_urls']=reference['input_urls'];source.write_text(json.dumps(candidate));command[-3]='native'
            reference.update(backend='unknown-native',event_loops=1);expected.write_text(json.dumps(reference))
            with patch.object(sys,'argv',command),self.assertRaisesRegex(ValueError,'independent native'):readiness_main()

    def test_worker_import_and_sources_do_not_import_native_runtime(self):
        before=set(sys.modules)
        path=Path(__file__).with_name('analysis.py')
        spec=importlib.util.spec_from_file_location('bamboo_source_only_analysis',path)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        self.assertTrue(callable(module.define_plot))
        self.assertFalse(any(name=='ROOT' or name.startswith('bamboo') for name in set(sys.modules)-before))
        for name in ('analysis.py','contract.py','fixture.py','readiness.py','api_check.py'):
            ast.parse(Path(__file__).with_name(name).read_text())


if __name__=='__main__':unittest.main()
