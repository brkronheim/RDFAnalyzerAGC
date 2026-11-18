#!/usr/bin/env python3
"""Source-bound sequential continuation; metadata planning is the default.

No backend work starts before accepted first-principal evidence. The outer
actual-host supervisor is mandatory for a wall limit encompassing guards.
"""
import argparse
import fcntl
import os
from pathlib import Path
import time

import principal_driver
import principal_report
import principal_owned
import chunk_driver
import chunk_report
import sustained_campaign as campaign


ORDER=('principal-pair1','principal-pair2','chunk-pair0','chunk-pair1','chunk-pair2')
LIBRARY_ENV=dict(OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1')


class FirstPending(Exception):
    """First queue is still transitional; no numerical result is accepted."""


def sources():
    return {**principal_driver.sources(),**chunk_driver.sources(),
        str(Path(__file__).resolve()):campaign.digest(__file__)}


def module_for(block):
    return (principal_driver,principal_report) if block.startswith('principal-') else (chunk_driver,chunk_report)


def checked_plan(path):
    result=campaign.read(path)
    if campaign.finite.canonical_hash({key:value for key,value in result.items() if key!='plan_sha256'})!=result.get('plan_sha256'):
        raise ValueError('block whole-plan drift')
    return result


def build_plan(directory,output,deadline_s=64560):
    directory,output=Path(directory).resolve(),Path(output).resolve()
    if type(deadline_s)is not int or not 3600<=deadline_s<=86400:
        raise ValueError('finite3600..86400second outer-coordinated deadline required')
    first=directory/'PRINCIPAL_PAIR0_PLAN.json';prior=checked_plan(first)
    rows=[];metadata={str(first):campaign.digest(first)}
    first_queue=directory.parent/'principal-queue-v1'
    for name in ('CAPTURE.json','ROOT_REVIEW.json','HOST_CONTEXT.json','queue.py'):
        path=first_queue/name;metadata[str(path)]=campaign.digest(path)
    for block in ORDER:
        stem=block.upper().replace('-','_')
        path,ready=directory/(stem+'_PLAN.json'),directory/(stem+'_READINESS.json')
        plan=checked_plan(path);readiness=campaign.read(ready);driver,_=module_for(block)
        if plan.get('block')!=block or plan.get('sustained_plan')!=prior['sustained_plan'] or plan.get('source_sha256')!=driver.sources():
            raise ValueError('matching frozen block sources/common workload required')
        kind='principal' if block.startswith('principal-') else 'chunk'
        expected=dict(schema='agc-ht10-'+kind+'-driver-readiness-v1',accepted=True,plan_sha256=plan['plan_sha256'],
            source_sha256=plan['source_sha256'],scope='one reviewed '+kind+' paired block only')
        if readiness!=expected:raise ValueError('exact source-bound block readiness required')
        metadata.update({str(path):campaign.digest(path),str(ready):campaign.digest(ready)})
        rows.append(dict(block=block,plan=str(path),readiness=str(ready),plan_sha256=plan['plan_sha256'],
            deadline_s=plan['deadline_s'],cost=plan['cost']))
    result=dict(schema='agc-ht10-followup-plan-v1',output=str(output),first_principal_plan=str(first),
        first_principal_plan_sha256=prior['plan_sha256'],rows=rows,deadline_s=deadline_s,
        first_queue=str(first_queue),
        metadata_sha256=metadata,source_sha256=sources(),benchmark_library_env=LIBRARY_ENV,
        cost=dict(workers=sum(row['cost']['block_workers'] for row in rows),
            fast_processing_h=sum(row['cost']['block_fast_observation_projection_h'] for row in rows),
            slow_processing_h=sum(row['cost']['block_slow_observation_projection_h'] for row in rows),
            summed_block_deadlines_s=sum(row['deadline_s'] for row in rows),
            scope='observed processing projections exclude guards, hash passes, setup/export and first-block wait'),
        accepted_for_launch=False,prerequisite='first14 complete accepted strict immutable report; no first-block worker launched here',
        policy='sequential CPU82; boundary deferral stops; no failed/active implicit retry or failure skip',
        maximum_first_wait_s=9900,
        controller_affinity=dict(wait=[81],workers=[82],scope='only this owned continuation process changes affinity after first-queue completion'),
        outer_supervisor_required=True,scope='five remaining paired blocks only; first principal pair is external')
    result['plan_sha256']=campaign.finite.canonical_hash(result)
    return result


def guard(plan):
    if campaign.finite.canonical_hash({key:value for key,value in plan.items() if key!='plan_sha256'})!=plan.get('plan_sha256'):
        raise ValueError('followup whole-plan drift')
    if plan.get('source_sha256')!=sources():raise ValueError('followup selected source drift')
    for path,sha in plan['metadata_sha256'].items():
        if campaign.digest(path)!=sha:raise ValueError('saved block plan/readiness drift')


def first_report(plan):
    queue=Path(plan['first_queue'])
    try:state=campaign.read(queue/'STATE.json')
    except FileNotFoundError as error:raise FirstPending('first queue not started') from error
    if state.get('phase')in ('starting','running','reporting'):
        raise FirstPending('first queue still processing/reporting/cleaning')
    if state.get('phase')!='complete' or state.get('accepted')is not True:
        raise ValueError('first queue failed or has no accepted completion')
    try:
        host=campaign.read(queue/'HOST_CONTEXT.json');capture=campaign.read(queue/'CAPTURE.json');review=campaign.read(queue/'ROOT_REVIEW.json')
        if os.readlink('/proc/self/ns/pid')!=host['pid_namespace']:
            raise ValueError('same actual-host PID namespace required for absence audit')
        if (review.get('accepted_for_launch')is not True or review.get('capture_sha256')!=campaign.digest(queue/'CAPTURE.json')
                or review.get('plan_sha256')!=plan['first_principal_plan_sha256']):
            raise ValueError('first queue exact-source root review differs')
        for path,sha in capture['sha256'].items():
            if campaign.digest(path)!=sha:raise ValueError('first queue captured artifact drift')
        prior=checked_plan(plan['first_principal_plan'])
        if prior.get('plan_sha256')!=plan['first_principal_plan_sha256']:
            raise ValueError('first principal plan differs')
        report=principal_report.report(prior)
        if campaign.digest(queue/'REPORT.json')!=state.get('report_sha256') or campaign.read(queue/'REPORT.json')!=report:
            raise ValueError('first queue strict saved report differs')
        groups=state.get('owned_groups_now',{})
        if len(groups)<16 or any(value.get('absent')is not True for value in groups.values()):
            raise ValueError('first queue all14worker+twohash lifecycle records required')
        for kind in ('coordinator','reporter'):
            if (state.get(kind+'_returncode')!=0 or state.get(kind+'_final_cleanup',{}).get('sigkill_sent')is not False):
                raise ValueError('first queue successful coordinator/reporter cleanup required')
        for group in [state.get('process_group'),state.get('reporter_pid'),*(int(value)for value in groups)]:
            if type(group)is not int or group<=1:raise ValueError('explicit historical owned group required')
            try:os.killpg(group,0)
            except ProcessLookupError:pass
            else:raise ValueError('historical first queue owned group exists; no signalling or continuation')
        return report
    except (FileNotFoundError,KeyError) as error:
        raise ValueError('completed first queue evidence is missing or malformed') from error


def accepted_report(plan,row):
    _,reporter=module_for(row['block'])
    return reporter.report(checked_plan(row['plan']))


def transition_worker_affinity():
    before=sorted(os.sched_getaffinity(0))
    if before!=[81]:raise ValueError('owned continuation must wait on exactCPU81')
    os.sched_setaffinity(0,{82})
    after=sorted(os.sched_getaffinity(0))
    if after!=[82]:raise ValueError('owned continuation worker affinity transition failed')
    return dict(pid=os.getpid(),before=before,after=after,scope='this process only; after accepted first-queue groups/report')


def _validate(plan,reviewed_hash,readiness):
    guard(plan)
    if reviewed_hash!=plan['plan_sha256'] or readiness!=dict(schema='agc-ht10-followup-readiness-v1',accepted=True,
            plan_sha256=reviewed_hash,source_sha256=plan['source_sha256'],scope='five explicitly reviewed remaining paired blocks'):
        raise ValueError('matching saved continuation plan/readiness/hash required')
    if any(os.environ.get(key)!=value for key,value in LIBRARY_ENV.items()):
        raise ValueError('matched library environment must be explicit in continuation supervisor')
    if any(os.environ.get(key) for key in ('LD_PRELOAD','LD_DEBUG','RDF_BENCH_ROOT_PHASE_EXE')):
        raise ValueError('controller preload/diagnostic environment must be absent')


def run(plan,reviewed_hash,readiness,**options):
    _validate(plan,reviewed_hash,readiness)
    output=Path(plan['output']);output.mkdir(parents=True,exist_ok=True)
    # Kernel-held lock prevents two continuations dispatching the same boundary.
    # No stale lock cleanup or PID reuse inference is needed after interruption.
    with (output/'LOCK').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as error:raise ValueError('continuation is already owned by another process') from error
        try:return _run_locked(plan,reviewed_hash,readiness,**options)
        except BaseException as error:
            path=output/'STATE.json'
            if path.exists():
                state=campaign.read(path)
                if state.get('plan_sha256')==reviewed_hash and state.get('phase')!='failed':
                    state.update(phase='failed',accepted=False,error=repr(error));principal_owned.save(path,state)
            raise


def _run_locked(plan,reviewed_hash,readiness,*,clock=time.monotonic,sleep=time.sleep,wait_first_s=0):
    _validate(plan,reviewed_hash,readiness)
    if type(wait_first_s)is not int or not 0<=wait_first_s<=plan['maximum_first_wait_s']:
        raise ValueError('first-block metadata wait exceeds saved plan bound')
    output=Path(plan['output']);state_path=output/'STATE.json'
    if state_path.exists():
        state=campaign.read(state_path)
        if state.get('plan_sha256')!=reviewed_hash or state.get('phase')not in ('boundary','deferred','complete'):
            raise ValueError('failed/active/different continuation cannot implicitly resume')
        rows=state.get('rows',[])
        if [row['block'] for row in rows]!=list(ORDER[:len(rows)]):raise ValueError('accepted contiguous prefix required')
        for saved,row in zip(rows,plan['rows']):
            if campaign.digest(saved['report'])!=saved['sha256'] or campaign.read(saved['report'])!=accepted_report(plan,row):
                raise ValueError('accepted continuation report evidence drift')
        if state['phase']=='complete':
            if len(rows)!=len(ORDER) or state.get('accepted')is not True:
                raise ValueError('complete continuation requires all five accepted reports')
            return state
    else:
        state=dict(schema='agc-ht10-followup-state-v1',plan_sha256=reviewed_hash,phase='boundary',accepted=False,rows=[])
    started=clock();deadline=started+plan['deadline_s'];wait_until=min(deadline,started+wait_first_s)
    principal_owned.save(state_path,state)
    # No dataset reads, hashing or worker starts while waiting for first-block metadata.
    while True:
        guard(plan)
        try:
            predecessor=first_report(plan);break
        except (FirstPending,FileNotFoundError):
            pass
        if clock()>=wait_until:
            state.update(phase='deferred',reason='first14 accepted report is not yet available; no worker launched')
            principal_owned.save(state_path,state);return state
        sleep(min(30,wait_until-clock()))
    output.mkdir(parents=True,exist_ok=True)
    state['first_report_sha256']=campaign.finite.canonical_hash(predecessor)
    state['controller_affinity']=transition_worker_affinity()
    principal_owned.save(state_path,state)
    try:
        for row in plan['rows'][len(state['rows']):]:
            guard(plan)
            if campaign.finite.canonical_hash(first_report(plan))!=state['first_report_sha256']:
                raise ValueError('accepted first principal report evidence drift')
            if clock()+row['deadline_s']+60>=deadline:
                state.update(phase='deferred',reason='remaining global budget below next reviewed block deadline plus reserve');break
            driver,_=module_for(row['block'])
            state.update(phase='active',active_block=row['block']);principal_owned.save(state_path,state)
            result=driver.execute(checked_plan(row['plan']),row['plan_sha256'],campaign.read(row['readiness']))
            if result.get('accepted')is not True:
                if result.get('phase')=='deferred':
                    state.update(phase='deferred',active_block=None,reason='host boundary deferred inside '+row['block']);break
                raise ValueError('block did not return accepted completion')
            report=accepted_report(plan,row)
            if report.get('accepted')is not True:raise ValueError('strict block report not accepted')
            guard(plan)
            path=output/(row['block']+'-REPORT.json')
            if path.exists():raise FileExistsError('fresh accepted report path required')
            principal_owned.save(path,report)
            state['rows'].append(dict(block=row['block'],report=str(path),sha256=campaign.digest(path)))
            state.update(phase='boundary',active_block=None);principal_owned.save(state_path,state)
        else:
            state.update(phase='complete',accepted=True)
        return state
    except BaseException as error:
        state.update(phase='failed',accepted=False,error=repr(error));raise
    finally:
        state['invocation_elapsed_s']=clock()-started
        principal_owned.save(state_path,state)


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--directory',type=Path);parser.add_argument('--output',type=Path)
    parser.add_argument('--deadline',type=int,default=64560)
    parser.add_argument('--plan',type=Path);parser.add_argument('--readiness',type=Path)
    parser.add_argument('--reviewed-plan-sha256');parser.add_argument('--wait-first',type=int,default=0)
    parser.add_argument('--run',action='store_true');args=parser.parse_args()
    if args.run:
        if not(args.plan and args.readiness and args.reviewed_plan_sha256):parser.error('saved plan/readiness/reviewed hash required')
        print(campaign.json_text(run(campaign.read(args.plan),args.reviewed_plan_sha256,campaign.read(args.readiness),wait_first_s=args.wait_first)),end='')
    else:
        if not(args.directory and args.output):parser.error('planning requires directory and output')
        print(campaign.json_text(build_plan(args.directory,args.output,args.deadline)),end='')


if __name__=='__main__':main()
