"""Mocked accepted block artifacts only; no actual analysis or timed result."""
from pathlib import Path
import unittest
from unittest.mock import patch

import chunk_report
import sustained_campaign as campaign
import test_chunk_block as fixtures


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.helper=fixtures.ChunkTests(methodName='test_complete12worker_block_and_resume_never_reruns')
        self.helper.setUp();self.addCleanup(self.helper.doCleanups)
        original=self.helper.run_fake
        def full_step(*args,**options):
            state=original(*args,**options)
            state.update(phase='complete',cleanup={'scope':'owned session only'})
            (Path(args[1])/'state.json').write_text(campaign.json_text(state));return state
        self.helper.run_fake=full_step
        original_proof=self.helper.proof;checks=[]
        def published_proof():
            proof=original_proof();index=len(checks);checks.append(index)
            root=self.helper.root/'proofs';root.mkdir(exist_ok=True)
            report=root/('report-%d.json'%index);step=root/('step-%d.json'%index);path=root/('proof-%d.json'%index)
            rows=[]
            for i,item in enumerate(self.helper.plan['physical_files']):
                witness=dict(dev=1,ino=i+1,mode=0o100644,size=item['bytes'],mtime_ns=1,ctime_ns=1)
                rows.append(dict(item,entries_declared=item['entries'],before=witness,after=witness,host_gate={'ready':True}))
            report.write_text(campaign.json_text(dict(accepted=True,files=rows)))
            step.write_text(campaign.json_text(dict(accepted=True,phase='complete',returncode=0,cleanup={'scope':'owned session only'})))
            proof.update(schema='agc-ht10-tagged-replay-proof-v1',manifest_path=self.helper.plan['replay_manifest_path'],report=str(report),report_sha256=campaign.digest(report),
                owned_step=str(step),owned_step_sha256=campaign.digest(step))
            path.write_text(campaign.json_text(proof));return dict(proof,proof_path=str(path),proof_sha256=campaign.digest(path))
        self.helper.proof=published_proof
        self.plan=dict(sustained_plan=self.helper.plan,block='chunk-pair0',reporter_sha256=campaign.digest(chunk_report.__file__),source_sha256=chunk_report.decoder_sources())
        self.plan['plan_sha256']=campaign.finite.canonical_hash(self.plan)
        principal=self.helper.root/'principal-plan.json';principal.write_text('{}')
        self.plan['principal_prerequisite']=dict(path=str(principal),sha256=campaign.digest(principal))
        self.plan['plan_sha256']=campaign.finite.canonical_hash({key:value for key,value in self.plan.items() if key!='plan_sha256'})
        patched=patch.object(chunk_report,'principal_evidence',return_value=dict(artifact_sha256={}))
        patched.start();self.addCleanup(patched.stop)

    def test_report_revalidates_complete_artifacts_clocks_scopes_and_paired_ratios(self):
        self.helper.execute()
        result=chunk_report.report(self.plan)
        self.assertEqual(len(result['workers']),12);self.assertEqual(len(result['paired_chunk_ratios']),8)
        self.assertEqual(len(result['summaries']),6)
        self.assertEqual(result['paired_chunk_ratios'][0]['processing_khz_ratio'],1)
        self.assertTrue(all(row['processing_scope'] for row in result['workers']))
        first=Path(chunk_report.chunk_block.selected_jobs(self.helper.plan,'chunk-pair0')[0]['result']);first.write_text('{}')
        with self.assertRaisesRegex(ValueError,'evidence drift'):chunk_report.report(self.plan)

    def test_historical_postflight_evidence_or_decoder_drift_is_rejected(self):
        self.helper.execute()
        path=Path(self.helper.plan['replay_manifest_path']).parent/'blocks/chunk-pair0/CHECKPOINT.json'
        state=campaign.read(path)
        Path(state['replay_postflight']['report']).write_text('{}')
        with self.assertRaisesRegex(ValueError,'report/owned-step drift'):chunk_report.report(self.plan)
        self.plan['source_sha256'][str(Path(campaign.__file__).resolve())]='0'*64
        self.plan['plan_sha256']=campaign.finite.canonical_hash({key:value for key,value in self.plan.items() if key!='plan_sha256'})
        with self.assertRaisesRegex(ValueError,'decoder source'):chunk_report.report(self.plan)

    def test_partial_block_and_reporter_or_plan_drift_are_not_results(self):
        self.helper.execute()
        self.plan['reporter_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'reporter source'):chunk_report.report(self.plan)
        self.plan['reporter_sha256']=campaign.digest(chunk_report.__file__)
        self.plan['plan_sha256']=campaign.finite.canonical_hash({key:value for key,value in self.plan.items() if key!='plan_sha256'})
        path=Path(self.helper.plan['replay_manifest_path']).parent/'blocks/chunk-pair0/CHECKPOINT.json'
        state=campaign.read(path);state['phase']='deferred';path.write_text(campaign.json_text(state))
        with self.assertRaisesRegex(ValueError,'complete accepted'):chunk_report.report(self.plan)


if __name__=='__main__':unittest.main()
