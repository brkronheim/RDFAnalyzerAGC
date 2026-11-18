"""Complete fake78worker filesystem reports; strict native readers are mocked.

These tests exercise aggregation/evidence guards, not actual physics or timings.
"""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import campaign_report as reporter
import sustained_campaign as campaign


class CampaignReportTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.reports={};jobs=[]
        for study,variants in (('principal',campaign.PRINCIPAL),('chunks',campaign.CHUNK_STUDY)):
            for pair in range(3):
                block=('principal' if study=='principal' else 'chunk')+'-pair'+str(pair)
                artifact=self.root/(block+'-evidence.json');artifact.write_text('{"mock_evidence":true}\n')
                rows=[]
                for direction in ('forward','reverse'):
                    for offset,variant in enumerate(variants):
                        name=block+'/'+direction+'/'+variant
                        chunksize=int(variant.rsplit('-',1)[1]) if variant.startswith(('coffea-','columnflow-')) else None
                        jobs.append(dict(id=name,study=study,pair=pair,variant=variant,direction=direction,chunksize=chunksize))
                        rate=(10 if study=='principal' else 1000)+offset+pair*10+(direction=='reverse')
                        rows.append(dict(job=name,variant=variant,pair=pair,direction=direction,processing_khz=rate,
                            process_khz=rate/2,verified_root_loop_khz=rate if chunksize is None else None,
                            processing_scope='native run window' if chunksize is None else 'array processing window',
                            duration_qualification='qualified mock window',peak_observed_tree_rss_kib=1024*(offset+1)))
                result=dict(schema='agc-ht10-'+('principal' if study=='principal' else 'chunk')+'-report-v1',
                    accepted=True,block=block,logical_events=237778724,workers=rows,
                    artifact_sha256={str(artifact):reporter.digest(artifact)})
                if study=='principal':
                    result['paired_core_bare_ratios']=[dict(direction=direction,core_over_bare_verified_loop_khz=1.1,
                        core_over_bare_processing_khz=1.2,core_over_bare_process_khz=1.3) for direction in ('forward','reverse')]
                else:
                    result['paired_chunk_ratios']=[dict(direction=direction,backend=backend,chunksize=chunk,reference_chunksize=1000000,
                        processing_khz_ratio=1,process_khz_ratio=1) for direction in ('forward','reverse')
                        for backend in ('coffea','columnflow') for chunk in (500000,2000000)]
                self.reports[block]=result
        self.sustained=dict(jobs=jobs,logical_events=237778724,common_passes=37,physical_events=6426452,plan_sha256='mock-sustained')
        self.first=self.reports['principal-pair0']
        queue=self.root/'first-queue';queue.mkdir()
        for name in ('STATE.json','REPORT.json','CAPTURE.json','ROOT_REVIEW.json','HOST_CONTEXT.json'):
            (queue/name).write_text('{}')
        self.plan=dict(output=str(self.root/'continuation'),first_principal_plan='mock-first-plan',plan_sha256='mock-followup',rows=[],
            first_queue=str(queue),metadata_sha256={})
        Path(self.plan['output']).mkdir()
        self.state=dict(schema='agc-ht10-followup-state-v1',accepted=True,phase='complete',plan_sha256='mock-followup',rows=[])
        for block in reporter.followup_driver.ORDER:
            path=self.root/(block+'-REPORT.json');path.write_text(campaign.json_text(self.reports[block]))
            self.plan['rows'].append(dict(block=block))
            self.state['rows'].append(dict(block=block,report=str(path),sha256=reporter.digest(path)))
        self.save_state()
        patches=[patch.object(reporter.followup_driver,'guard'),patch.object(reporter.followup_driver,'first_report',side_effect=lambda _:self.first),
            patch.object(reporter.followup_driver,'accepted_report',side_effect=lambda plan,row:self.reports[row['block']]),
            patch.object(reporter.followup_driver,'checked_plan',return_value=dict(sustained_plan=self.sustained)),
            patch.object(reporter.followup_driver,'sources',return_value={})]
        for item in patches:item.start();self.addCleanup(item.stop)

    def save_state(self):
        self.state['first_report_sha256']=campaign.finite.canonical_hash(self.first)
        (Path(self.plan['output'])/'STATE.json').write_text(campaign.json_text(self.state))

    def test_complete78_inventory_and_principal_chunk1m_are_separate_studies(self):
        result=reporter.report(self.plan)
        self.assertEqual(len(result['workers']),78);self.assertEqual(len(result['summaries']),13)
        self.assertEqual(len(result['paired_core_bare_ratios']),6);self.assertEqual(len(result['paired_chunk_ratios']),24)
        rows={(row['study'],row['variant']):row for row in result['summaries']}
        self.assertEqual(rows[('principal','coffea-1000000')]['workers'],6)
        self.assertLess(rows[('principal','coffea-1000000')]['processing_khz']['maximum'],100)
        self.assertGreater(rows[('chunks','coffea-1000000')]['processing_khz']['minimum'],1000)
        self.assertIsNone(rows[('chunks','coffea-1000000')]['verified_root_loop_khz'])
        text=reporter.markdown(result)
        self.assertIn('Seven-implementation principal study',text);self.assertIn('Independent array chunk-size study',text)
        self.assertIn('separate studies',text)

    def test_incomplete_continuation_cannot_yield_partial_report(self):
        self.state['rows'].pop();self.save_state()
        with self.assertRaisesRegex(ValueError,'complete accepted contiguous'):reporter.report(self.plan)
        with self.assertRaisesRegex(ValueError,'accepted complete'):reporter.markdown(dict(accepted=False))

    def test_changed_saved_report_and_rehashed_disagreement_fail_closed(self):
        row=self.state['rows'][0];path=Path(row['report']);path.write_text('{}')
        with self.assertRaisesRegex(ValueError,'bytes changed'):reporter.report(self.plan)
        row['sha256']=reporter.digest(path);self.save_state()
        with self.assertRaisesRegex(ValueError,'freshly revalidated'):reporter.report(self.plan)

    def test_duplicate_worker_is_rejected_even_with78_rows(self):
        self.first['workers'][1]=copy.deepcopy(self.first['workers'][0]);self.save_state()
        with self.assertRaisesRegex(ValueError,'unique exact study'):reporter.report(self.plan)

    def test_missing_or_duplicate_source_inventory_is_rejected(self):
        self.sustained['jobs'][-1]['id']=self.sustained['jobs'][0]['id']
        with self.assertRaisesRegex(ValueError,'complete78worker source'):reporter.report(self.plan)

    def test_wrong_study_pair_and_short_block_are_rejected(self):
        self.first['workers'][0]['pair']=1;self.save_state()
        with self.assertRaisesRegex(ValueError,'unique exact study'):reporter.report(self.plan)
        self.first['workers'].pop();self.save_state()
        with self.assertRaisesRegex(ValueError,'correctly scoped'):reporter.report(self.plan)

    def test_underlying_artifact_drift_is_rechecked_at_final_boundary(self):
        Path(next(iter(self.first['artifact_sha256']))).write_text('changed')
        with self.assertRaisesRegex(ValueError,'artifact drift'):reporter.report(self.plan)

    def test_first_report_change_and_strict_dependency_failure_reject(self):
        self.first['logical_events']+=1
        with self.assertRaisesRegex(ValueError,'unchanged first report'):reporter.report(self.plan)
        with patch.object(reporter.followup_driver,'first_report',side_effect=ValueError('strict oracle rejected')):
            with self.assertRaisesRegex(ValueError,'strict oracle'):reporter.report(self.plan)

    def test_paired_ratio_inventories_cannot_replace_missing_direction_with_duplicate(self):
        self.first['paired_core_bare_ratios'][1]['direction']='forward';self.save_state()
        with self.assertRaisesRegex(ValueError,'all paired'):reporter.report(self.plan)
        self.first['paired_core_bare_ratios'][1]['direction']='reverse';self.save_state()
        target=self.reports['chunk-pair0'];target['paired_chunk_ratios'][0]['reference_chunksize']=500000
        saved=self.state['rows'][2];Path(saved['report']).write_text(campaign.json_text(target));saved['sha256']=reporter.digest(saved['report']);self.save_state()
        with self.assertRaisesRegex(ValueError,'all paired'):reporter.report(self.plan)


if __name__=='__main__':unittest.main()
