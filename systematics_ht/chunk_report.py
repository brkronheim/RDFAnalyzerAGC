#!/usr/bin/env python3
"""Offline immutable chunk-block report; no readers, runtime or workers."""
import argparse
from pathlib import Path
import statistics
import inspect
import stat

import chunk_block
import principal_report
import sustained_campaign as campaign


def decoder_sources():
    return {str(Path(path).resolve()):campaign.digest(path) for path in
        (__file__,chunk_block.__file__,principal_report.__file__,principal_report.principal_block.__file__,
            campaign.__file__,campaign.finite.__file__,inspect.getsourcefile(campaign.exact_coverage))}


def principal_evidence(driver_plan):
    prerequisite=driver_plan['principal_prerequisite']
    if campaign.digest(prerequisite['path']) != prerequisite['sha256']:
        raise ValueError('first principal plan changed')
    prior=campaign.read(prerequisite['path'])
    if prior.get('sustained_plan') != driver_plan['sustained_plan'] or prior.get('block') != 'principal-pair0':
        raise ValueError('first principal prerequisite differs')
    try:
        report=principal_report.report(prior)
    except (FileNotFoundError,ValueError,KeyError) as error:
        raise ValueError('chunk execution blocked: complete accepted first14 checkpoint/report required') from error
    if report.get('accepted') is not True or len(report.get('workers',[])) != 14:
        raise ValueError('chunk execution blocked: first14 report not accepted')
    return report


def replay_evidence(proof,plan,identity,artifacts):
    expected=campaign.finite.canonical_hash(dict(physical_files=plan['physical_files'],replay_manifest=plan['replay_manifest']))
    if (proof.get('schema')!='agc-ht10-tagged-replay-proof-v1' or proof.get('manifest_path')!=plan['replay_manifest_path']
            or proof.get('accepted') is not True or proof.get('actual_aliases_verified') is not True
            or proof.get('physical_bytes_verified') is not True or proof.get('identity_sha256')!=expected
            or proof.get('manifest_sha256')!=identity['sha256'] or campaign.digest(proof['proof_path'])!=proof['proof_sha256']):
        raise ValueError('immutable historical replay proof differs')
    published=campaign.read(proof['proof_path'])
    if published!={key:value for key,value in proof.items() if key not in ('proof_path','proof_sha256')}:
        raise ValueError('published replay proof envelope differs')
    for key in ('report','owned_step'):
        if campaign.digest(proof[key])!=proof[key+'_sha256']:
            raise ValueError('historical replay report/owned-step drift')
        artifacts[proof[key]]=proof[key+'_sha256']
    artifacts[proof['proof_path']]=proof['proof_sha256']
    report,step=campaign.read(proof['report']),campaign.read(proof['owned_step'])
    if (report.get('accepted') is not True or len(report.get('files',[]))!=6
            or step.get('accepted') is not True or step.get('phase')!='complete' or step.get('returncode')!=0
            or step.get('cleanup',{}).get('scope')!='owned session only'):
        raise ValueError('complete historical six-file owned byte proof required')
    physical=set()
    for row,item in zip(report['files'],plan['physical_files']):
        if (any(row.get(key)!=item[key] for key in ('url','bytes','sha256')) or row.get('entries_declared')!=item['entries']
                or row.get('before')!=row.get('after') or row.get('host_gate',{}).get('ready') is not True):
            raise ValueError('historical physical identity/coverage differs')
        witness=row.get('after')
        if (not isinstance(witness,dict) or set(witness)!={'dev','ino','mode','size','mtime_ns','ctime_ns'}
                or any(type(value)is not int for value in witness.values()) or not stat.S_ISREG(witness['mode'])
                or witness['size']!=item['bytes'] or (witness['dev'],witness['ino'])in physical):
            raise ValueError('complete distinct historical physical stat witnesses required')
        physical.add((witness['dev'],witness['ino']))


def report(driver_plan):
    if driver_plan.get('reporter_sha256') != campaign.digest(__file__):
        raise ValueError('reporter source differs from reviewed driver plan')
    if campaign.finite.canonical_hash({key:value for key,value in driver_plan.items() if key != 'plan_sha256'}) != driver_plan.get('plan_sha256'):
        raise ValueError('driver whole-plan drift')
    decoders=decoder_sources()
    for path,sha in decoders.items():
        expected={value for name,value in driver_plan.get('source_sha256',{}).items() if Path(name).name==Path(path).name}
        if expected!={sha}:raise ValueError('borrowed report decoder source differs from reviewed driver')
    plan, block = driver_plan['sustained_plan'], driver_plan['block']
    if campaign.finite.canonical_hash({key:value for key,value in plan.items() if key != 'plan_sha256'}) != plan.get('plan_sha256'):
        raise ValueError('sustained whole-plan drift')
    jobs = chunk_block.selected_jobs(plan, block)
    checkpoint_path = Path(plan['replay_manifest_path']).parent / 'blocks' / block / 'CHECKPOINT.json'
    checkpoint = campaign.read(checkpoint_path)
    if (checkpoint.get('accepted') is not True or checkpoint.get('semantic_acceptance') is not True
            or checkpoint.get('phase') != 'complete' or checkpoint.get('plan_sha256') != plan['plan_sha256']
            or [item['job'] for item in checkpoint.get('rows', [])] != [job['id'] for job in jobs]):
        raise ValueError('complete accepted contiguous12worker block required; partial/failed rows are not timed results')
    identity = dict(sha256=plan['replay_manifest_sha256'], urls=[item['url'] for item in plan['replay_manifest']['files']], entries=plan['logical_events'])
    prior_report=principal_evidence(driver_plan)
    artifacts = {str(checkpoint_path):campaign.digest(checkpoint_path),
        driver_plan['principal_prerequisite']['path']:driver_plan['principal_prerequisite']['sha256'],
        **prior_report['artifact_sha256']}
    replay_evidence(checkpoint.get('replay_proof',{}),plan,identity,artifacts)
    replay_evidence(checkpoint.get('replay_postflight',{}),plan,identity,artifacts)
    if checkpoint['replay_proof']['report']==checkpoint['replay_postflight']['report']:
        raise ValueError('distinct historical pre/post byte checks required')
    workers=[]
    for saved, job in zip(checkpoint['rows'],jobs):
        accepted = campaign.read(saved['acceptance'])
        if (campaign.digest(saved['acceptance']) != saved['sha256'] or accepted.get('accepted') is not True
                or accepted.get('job') != job['id'] or accepted.get('plan_sha256') != plan['plan_sha256']
                or campaign.digest(job['result']) != accepted['result_sha256']
                or campaign.digest(accepted['step']) != accepted['step_sha256']):
            raise ValueError('immutable accepted worker evidence drift')
        result = campaign.read(job['result'])
        step=campaign.read(accepted['step'])
        if (step.get('accepted') is not True or step.get('phase')!='complete' or step.get('returncode')!=0
                or step.get('rss_observed') is not True or step.get('peak_observed_tree_rss_kib')!=accepted['peak_observed_tree_rss_kib']
                or step.get('process_wall_s')!=accepted['metrics']['process_wall_s']
                or step.get('cleanup',{}).get('scope')!='owned session only'):
            raise ValueError('accepted owned wall/RSS/cleanup record differs')
        metrics = campaign.verify_sustained_result(result, job, plan['oracle'], identity, plan['replay_manifest']['files'],
            plan['minimum_execute_s'], accepted['metrics']['process_wall_s'], accepted['phase_clock'])
        if metrics != accepted['metrics']:
            raise ValueError('saved/recomputed qualified metrics differ')
        artifacts.update({saved['acceptance']:saved['sha256'],job['result']:accepted['result_sha256'],accepted['step']:accepted['step_sha256']})
        for path,sha in (accepted.get('phase_clock') or {}).get('log_sha256',{}).items():artifacts[path]=sha
        workers.append(dict(job=job['id'],variant=job['variant'],direction=job['direction'],pair=job['pair'],
            processing_khz=metrics['execute_khz'],process_khz=metrics['process_khz'],verified_root_loop_khz=metrics['verified_root_loop_khz'],
            processing_s=metrics['execute_s'],root_loop_s=metrics['verified_root_loop_s'],process_wall_s=metrics['process_wall_s'],
            setup_s=metrics['setup_s'],setup_scope=result.get('setup_clock_scope','backend-reported setup scope'),
            processing_scope=metrics['execute_scope'],duration_qualification=metrics['duration_qualification'],
            peak_observed_tree_rss_kib=accepted['peak_observed_tree_rss_kib'],rss_scope=accepted['rss_scope']))
    summaries={}
    for variant in campaign.CHUNK_STUDY:
        rows=[row for row in workers if row['variant']==variant]
        summaries[variant]={key:dict(median=statistics.median(row[key] for row in rows),minimum=min(row[key] for row in rows),maximum=max(row[key] for row in rows))
            for key in ('processing_khz','process_khz','peak_observed_tree_rss_kib')}
    ratios=[]
    for direction in ('forward','reverse'):
        rows={row['variant']:row for row in workers if row['direction']==direction}
        for backend in ('coffea','columnflow'):
            reference=rows[backend+'-1000000']
            for chunksize in (500000,2000000):
                row=rows[backend+'-'+str(chunksize)]
                ratios.append(dict(direction=direction,backend=backend,chunksize=chunksize,reference_chunksize=1000000,
                    processing_khz_ratio=row['processing_khz']/reference['processing_khz'],process_khz_ratio=row['process_khz']/reference['process_khz']))
    return dict(schema='agc-ht10-chunk-report-v1',accepted=True,driver_plan_sha256=driver_plan['plan_sha256'],
        reporter_sha256=campaign.digest(__file__),block=block,logical_events=identity['entries'],workers=workers,
        summaries=summaries,paired_chunk_ratios=ratios,artifact_sha256=artifacts,
        decoder_sha256=decoders,
        scope='revalidation of recorded accepted immutable physics/coverage/duration evidence; no new execution/runtime observation',
        limitations=['one chunk-study paired block only, not all3chunkpairs or the full78worker campaign','backend processing windows retain distinct scopes; not all are isolated kernel clocks',
            'replayed physical inputs are logical occurrences, not independent events or unique-data ingestion','sampled RSS is not continuous maximum or PSS'])


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--driver-plan',type=Path,required=True)
    args=parser.parse_args();print(campaign.json_text(report(campaign.read(args.driver_plan))),end='')


if __name__=='__main__':main()
