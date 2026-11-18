#!/usr/bin/env python3
"""Plan-only by default; explicitly stage six checksummed files at bounded rate.

No ROOT, datasets, source stat or target stat is touched by metadata_plan(). The
explicit foreground manager owns one bounded copy process group; it never
installs packages, builds libraries, starts benchmarks or detaches itself.
"""
import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import time
import uuid

HERE = Path(__file__).resolve().parent
AGC = HERE.parent
PREP = AGC/'results/20261107-ht-systematics-preparation'
MIB = 1024**2
GIB = 1024**3
MAX_RATE = 8*MIB
WINDOW_BYTES = 256*MIB
BLOCK_BYTES = MIB
RESERVE_BYTES = 64*GIB
MAX_SECONDS = 7200


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False)+'\n').encode()


def digest_file(path, check=lambda: None):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        while True:
            check()
            block = stream.read(BLOCK_BYTES)
            if not block:
                break
            result.update(block)
    return result.hexdigest()


def metadata_plan(input_list, output, rate_mib=8., timeout=MAX_SECONDS, *, preparation=PREP):
    """Read only the small manifest/helper identity; never query dataset paths."""
    input_list, output = Path(input_list).absolute(), Path(output).absolute()
    if output.parent != Path('/tmp') or not output.name.startswith('rdf-agc-ht10-local-'):
        raise ValueError('fresh direct /tmp/rdf-agc-ht10-local-* directory required')
    if '..' in output.parts or any(c in str(output) for c in '\n\r\0,#'):
        raise ValueError('representable unambiguous target directory required')
    if type(rate_mib) not in (int, float) or not math.isfinite(rate_mib) or not 0 < rate_mib <= 8:
        raise ValueError('file-byte rate must be >0 and at most8MiB/s')
    if type(timeout) is not int or not 30 <= timeout <= MAX_SECONDS:
        raise ValueError('overall timeout must be30..7200seconds')
    raw = input_list.read_bytes()
    document = json.loads(raw)
    files = document.get('files') if isinstance(document, dict) else None
    if not isinstance(files, list) or len(files) != 6 or 'replay' in document:
        raise ValueError('exactly six physical declared inputs, not a replay manifest, required')
    rows = []
    for index, item in enumerate(files):
        if not isinstance(item, dict):
            raise ValueError('manifest files must be objects')
        url = item.get('url')
        if (type(url) is not str or '://' in url or not Path(url).is_absolute()
                or '..' in Path(url).parts or any(c in url for c in '\n\r\0,#')):
            raise ValueError('absolute representable local source URLs required')
        if (type(item.get('bytes')) is not int or item['bytes'] <= 0
                or type(item.get('entries')) is not int or item['entries'] < 0):
            raise ValueError('declared positive bytes/nonnegative integer entries required')
        sha = item.get('sha256')
        if type(sha) is not str or len(sha) != 64 or any(c not in '0123456789abcdef' for c in sha):
            raise ValueError('declared lowercase SHA256 required')
        rows.append(dict(source_url=url, bytes=item['bytes'], entries=item['entries'], sha256=sha,
                         target=str(output/f'{index:02d}-{Path(url).name}')))
    if len({item['source_url'] for item in rows}) != 6:
        raise ValueError('six distinct source URLs required')
    total = sum(item['bytes'] for item in rows)
    preparation = Path(preparation).absolute()
    gate_manifest = preparation/'private-v6/FROZEN_SOURCES.json'
    gate_directory = preparation/'private-v6/source/analyses/AGC/results/20261107-ht-systematics-preparation'
    plan = dict(schema='agc-ht10-local-stage-plan-v1', input_manifest=str(input_list),
        input_manifest_sha256=hashlib.sha256(raw).hexdigest(), output=str(output), files=rows,
        total_bytes=total, total_entries=sum(item['entries'] for item in rows),
        rate_bytes_per_s=rate_mib*MIB, rate_scope='file bytes; one1MiB burst maximum, no credit after gates/blocked reads; not NFS/kernel/network QoS',
        block_bytes=BLOCK_BYTES, gate_window_bytes=WINDOW_BYTES,
        required_free_bytes=2*total+RESERVE_BYTES, reserve_bytes=RESERVE_BYTES,
        timeout_s=timeout, gate_manifest=str(gate_manifest), gate_directory=str(gate_directory),
        gate_manifest_sha256=hashlib.sha256(gate_manifest.read_bytes()).hexdigest(),
        source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        execution='explicit managed foreground copy only; no ROOT/build/install/event/timing',
        network_scope='<=8MiB/s file bytes; actual NIC gate observes background after5sidle; NFS readahead/protocol bytes are not capped',
        source_stat_scope='dev/inode/mode/size/mtime_ns/ctime_ns before/after; excludes read-induced atime',
        dataset_opened=False, dataset_stat_called=False, files_copied=0)
    plan['plan_sha256'] = hashlib.sha256(json_bytes(plan)).hexdigest()
    return plan


def fsync_directory(path):
    descriptor = os.open(str(path), os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def durable_json(path, value):
    """Atomically replace only our progress/state file; never dataset outputs."""
    path = Path(path)
    temporary = path.parent/('.'+path.name+'.'+uuid.uuid4().hex+'.tmp')
    with temporary.open('xb') as stream:
        stream.write(json_bytes(value));stream.flush();os.fsync(stream.fileno())
    os.replace(temporary, path)
    fsync_directory(path.parent)


def fresh_json(path, value):
    """Publish a complete JSON without overwriting any existing final name."""
    path = Path(path)
    temporary = path.parent/('.'+path.name+'.'+uuid.uuid4().hex+'.tmp')
    with temporary.open('xb') as stream:
        stream.write(json_bytes(value));stream.flush();os.fsync(stream.fileno())
    os.link(temporary, path)  # Atomic no-replace publication on the same filesystem.
    temporary.unlink();fsync_directory(path.parent)


def stat_identity(value):
    return {name:getattr(value, 'st_'+name) for name in ('dev','ino','mode','size','mtime_ns','ctime_ns')}


def target_filesystem(path):
    """Read Linux mount metadata only at explicit execution time."""
    best = None
    for line in Path('/proc/self/mountinfo').read_text().splitlines():
        fields = line.split();separator = fields.index('-')
        mount = Path(fields[4].replace('\\040',' ').replace('\\134','\\'))
        try:
            Path(path).relative_to(mount)
        except ValueError:
            continue
        if best is None or len(mount.parts)>best[0]:
            best=(len(mount.parts),fields[separator+1],str(mount))
    if best is None:
        raise ValueError('target mount metadata unavailable')
    return dict(filesystem=best[1], mountpoint=best[2])


def load_gate(plan):
    """Verify frozen gate code before importing it; no library/event imports."""
    manifest=Path(plan['gate_manifest'])
    if digest_file(manifest)!=plan['gate_manifest_sha256']:
        raise ValueError('frozen gate manifest changed')
    record=json.loads(manifest.read_text())
    directory=Path(plan['gate_directory']);root=Path(record['source_root'])
    for name in ('check_gates.py','guarded_run.py'):
        path=directory/name;relative=str(path.relative_to(root))
        if digest_file(path)!=record['files_sha256'].get(relative):
            raise ValueError('frozen gate helper changed: '+name)
    sys.path.insert(0,str(directory))
    spec=importlib.util.spec_from_file_location('local_staging_frozen_gate',directory/'check_gates.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return lambda:module.require_ready(True)


class Pacer:
    """One-block burst only; waiting/blocked reads never earns catch-up credit."""
    def __init__(self, rate, clock, sleep):
        self.rate,self.clock,self.sleep=rate,clock,sleep
        self.next_read=clock()

    def before_read(self, size, check):
        check()
        delay=max(0.,self.next_read-self.clock())
        if delay:
            self.sleep(delay)
        check()
        self.next_read=self.clock()+size/self.rate

    def reset(self):
        self.next_read=self.clock()


def stage_files(plan, *, gate, clock=time.monotonic, sleep=time.sleep,
                disk_usage=shutil.disk_usage, mount_reader=target_filesystem,
                block_bytes=BLOCK_BYTES, window_bytes=WINDOW_BYTES):
    """Copy engine; dependency injection is used only for tiny stdlib tests."""
    output=Path(plan['output']);started=clock();deadline=started+plan['timeout_s']-20
    state=dict(schema='agc-ht10-local-stage-progress-v1',phase='starting',accepted=False,
        bytes_copied=0,total_bytes=plan['total_bytes'],completed=[],source_proofs=[],
        plan_sha256=plan['plan_sha256'],deadline_s=plan['timeout_s'],partial_files_retained_on_failure=True)
    def check():
        if clock()>=deadline:
            raise TimeoutError('staging deadline reached; preserve partials')
    def progress(phase=None):
        if phase is not None:state['phase']=phase
        elapsed=max(0.,clock()-started);rate=state['bytes_copied']/elapsed if elapsed else 0.
        state.update(elapsed_s=elapsed,observed_file_bytes_per_s=rate,
            eta_s=(plan['total_bytes']-state['bytes_copied'])/rate if rate else None)
        durable_json(output/'PROGRESS.json',state)
    def observe(label):
        check();state['active_gate']=label;progress('host-gate')
        observation=gate();check()
        if observation.get('ready') is not True or observation.get('host',{}).get('accepted') is not True:
            raise RuntimeError('host gate busy/unobservable; copy deferred')
        state['last_host_gate']=observation;state['active_gate']=None
        progress('copying');pacer.reset()
    output.mkdir(mode=0o700,parents=False,exist_ok=False)
    pacer=Pacer(plan['rate_bytes_per_s'],clock,sleep)
    window=0
    try:
        progress()
        mount=mount_reader(output)
        if mount.get('filesystem')!='xfs':
            raise ValueError('require observed local XFS target; got '+repr(mount))
        state['target_mount']=mount
        free=disk_usage(output).free
        state['free_bytes_before']=free
        if free<plan['required_free_bytes']:
            raise ValueError('target free space below2xinput+64GiB')
        observe('before-first-source-open')
        physical=set();initial_stats={}
        for item in plan['files']:
            check();observed=stat_identity(Path(item['source_url']).stat())
            if not stat.S_ISREG(observed['mode']) or observed['size']!=item['bytes']:
                raise ValueError('source is not regular or declared size differs')
            identity=(observed['dev'],observed['ino'])
            if identity in physical:
                raise ValueError('six distinct physical source files required')
            physical.add(identity);initial_stats[item['source_url']]=observed
        state['source_preflight']=initial_stats
        staged=[]
        for index,item in enumerate(plan['files']):
            check();source=Path(item['source_url']);target=Path(item['target'])
            if target.parent!=output:
                raise ValueError('target escaped fresh staging directory')
            partial=output/('.'+target.name+'.partial')
            state.update(active_file=index,source_url=str(source),target=str(target),partial=str(partial),file_bytes=0)
            progress('source-preflight')
            before=stat_identity(source.stat())
            if before!=initial_stats[str(source)]:
                raise ValueError('source changed after initial identity preflight')
            proof=dict(source_url=str(source),before=before,sha256_expected=item['sha256'])
            state['source_proofs'].append(proof)
            copied=0;hasher=hashlib.sha256()
            with source.open('rb',buffering=0) as reader, partial.open('xb',buffering=0) as writer:
                if stat_identity(os.fstat(reader.fileno()))!=before:
                    raise ValueError('opened source identity differs')
                while copied<item['bytes']:
                    size=min(block_bytes,item['bytes']-copied,window_bytes-window)
                    pacer.before_read(size,check)
                    block=reader.read(size);check()
                    if not block:
                        raise ValueError('source ended before declared bytes')
                    view=memoryview(block)
                    while view:
                        check();written=writer.write(view)
                        if written is None or written<=0:
                            raise OSError('local target write made no progress')
                        view=view[written:]
                    hasher.update(block);copied+=len(block);window+=len(block)
                    state['bytes_copied']+=len(block);state['file_bytes']=copied
                    progress('copying')
                    if window==window_bytes:
                        writer.flush();os.fsync(writer.fileno())
                        observe('after256MiB-window');window=0
                writer.flush();os.fsync(writer.fileno())
                proof['opened_after']=stat_identity(os.fstat(reader.fileno()))
            if copied!=item['bytes'] or hasher.hexdigest()!=item['sha256']:
                raise ValueError('copied bytes/checksum differs from declared identity')
            proof['copy_sha256']=hasher.hexdigest()
            progress('target-verification')
            if digest_file(partial,check)!=item['sha256'] or partial.stat().st_size!=item['bytes']:
                raise ValueError('local target readback differs')
            proof['path_after']=stat_identity(source.stat())
            if proof['opened_after']!=before or proof['path_after']!=before:
                raise ValueError('source identity changed during copy/verification')
            # A hard link is atomic and refuses existing targets; no rename overwrite.
            os.link(partial,target);partial.unlink();fsync_directory(output)
            staged.append(dict(url=str(target),entries=item['entries'],bytes=item['bytes'],
                               sha256=item['sha256'],staging_source_url=str(source)))
            state['completed'].append(dict(url=str(target),bytes=copied,sha256=item['sha256']))
            progress('file-complete')
            if disk_usage(output).free<RESERVE_BYTES:
                raise ValueError('target reserve fell below64GiB')
        observe('after-final-partial-window')
        final=dict(files=staged,total_entries=plan['total_entries'],total_bytes=plan['total_bytes'],
            staging=dict(schema='agc-ht10-local-stage-v1',complete=True,source_manifest=plan['input_manifest'],
                source_manifest_sha256=plan['input_manifest_sha256'],plan_sha256=plan['plan_sha256'],
                source_proofs=state['source_proofs'],target_mount=state['target_mount'],
                scope='byteidentical local staging only;declared event counts retained,not ROOTinspected',
                rate_scope=plan['rate_scope']))
        check();fresh_json(output/'inputs.json',final)
        state.update(accepted=True,manifest=str(output/'inputs.json'));progress('complete')
        return state
    except BaseException as error:
        state['error']=repr(error);progress('failed')
        raise


def assert_execution_policy():
    if os.sched_getaffinity(0)!={82} or os.getpriority(os.PRIO_PROCESS,0)<19:
        raise RuntimeError('explicit staging must run nice19 taskset-c82')
    observed=subprocess.run(['ionice','-p',str(os.getpid())],capture_output=True,text=True,check=True,timeout=10)
    if observed.stdout.strip()!='idle':
        raise RuntimeError('explicit staging must run ionice-c3')


def run_managed(plan, reviewed_hash):
    copied=dict(plan);expected=copied.pop('plan_sha256')
    if hashlib.sha256(json_bytes(copied)).hexdigest()!=expected or reviewed_hash!=expected:
        raise ValueError('reviewed current plan hash required')
    assert_execution_policy()
    if digest_file(plan['input_manifest'])!=plan['input_manifest_sha256']:
        raise ValueError('manifest changed since plan review')
    if digest_file(Path(__file__))!=plan['source_sha256']:
        raise ValueError('staging helper changed since plan review')
    output=Path(plan['output'])
    if output.exists():
        raise FileExistsError('fresh staging directory required; existing evidence is never resumed/overwritten')
    # External control evidence does not reserve/create the final target directory.
    control=output.with_name(output.name+'-control');control.mkdir(mode=0o700,exist_ok=False)
    fresh_json(control/'PLAN.json',plan)
    child=None;record=dict(accepted=False,phase='starting',plan_sha256=expected,timeout_s=plan['timeout_s'])
    def interrupted(signum,frame):raise KeyboardInterrupt('foreground staging interrupted: '+str(signum))
    old={name:signal.signal(name,interrupted) for name in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP)}
    started=time.monotonic()
    try:
        with (control/'stdout.log').open('x') as stdout,(control/'stderr.log').open('x') as stderr:
            command=[sys.executable,'-B',str(Path(__file__).resolve()),'--copy-child',str(control/'PLAN.json')]
            child=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr,start_new_session=True,
                env=dict(os.environ,RDF_AGC_HT10_STAGE_CHILD=expected))
            record.update(phase='copying',pid=child.pid,process_group=child.pid,command=command)
            durable_json(control/'STATE.json',record)
            code=child.wait(timeout=max(1.,plan['timeout_s']-20-(time.monotonic()-started)))
            if code:raise RuntimeError('copy child returned '+str(code))
            progress=json.loads((output/'PROGRESS.json').read_text())
            if progress.get('accepted') is not True or progress.get('phase')!='complete':
                raise ValueError('child did not export complete staging acceptance')
            if digest_file(plan['input_manifest'])!=plan['input_manifest_sha256'] or digest_file(Path(__file__))!=plan['source_sha256']:
                raise ValueError('controller input/source changed')
            record.update(accepted=True,phase='complete')
    except BaseException as error:
        record.update(phase='failed',error=repr(error));raise
    finally:
        try:
            if child is not None:
                # No unrelated process is signalled, even if the leader already exited.
                cleanup=dict(sigterm_sent=False,sigkill_sent=False)
                record['cleanup']=cleanup
                try:os.killpg(child.pid,signal.SIGTERM);cleanup['sigterm_sent']=True
                except ProcessLookupError:pass
                until=time.monotonic()+5
                while time.monotonic()<until:
                    child.poll()
                    try:os.killpg(child.pid,0)
                    except ProcessLookupError:break
                    time.sleep(.1)
                try:os.killpg(child.pid,signal.SIGKILL);cleanup['sigkill_sent']=True
                except ProcessLookupError:pass
                child.wait(timeout=5)
                record['returncode']=child.returncode
        except BaseException as error:
            record.update(accepted=False,phase='failed',cleanup_error=repr(error))
            raise
        finally:
            try:durable_json(control/'STATE.json',record)
            finally:
                for name,handler in old.items():signal.signal(name,handler)


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--input-list',type=Path,default=AGC/'results/20261105-integrated-systematics-six-nfs/inputs.json')
    parser.add_argument('--output',type=Path)
    parser.add_argument('--preparation',type=Path,default=PREP,help='reviewed gate bundle directory (required for detached source captures)')
    parser.add_argument('--rate-mib',type=float,default=8.)
    parser.add_argument('--timeout',type=int,default=MAX_SECONDS)
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--reviewed-plan-sha256')
    parser.add_argument('--copy-child',type=Path,help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.copy_child is not None:
        if args.run or args.output is not None:parser.error('internal child mode cannot combine public arguments')
        plan=json.loads(args.copy_child.read_text());assert_execution_policy()
        copied=dict(plan);expected=copied.pop('plan_sha256')
        if hashlib.sha256(json_bytes(copied)).hexdigest()!=expected:
            raise ValueError('internal child plan changed')
        if os.environ.get('RDF_AGC_HT10_STAGE_CHILD')!=plan['plan_sha256']:
            raise RuntimeError('copy child must be launched by its managed foreground parent')
        if digest_file(Path(__file__))!=plan['source_sha256'] or digest_file(plan['input_manifest'])!=plan['input_manifest_sha256']:
            raise ValueError('child source/manifest drift')
        def interrupted(signum,frame):raise KeyboardInterrupt('ownedcopychild interrupted: '+str(signum))
        for name in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):signal.signal(name,interrupted)
        stage_files(plan,gate=load_gate(plan));return 0
    if args.output is None:parser.error('--output is required')
    plan=metadata_plan(args.input_list,args.output,args.rate_mib,args.timeout,preparation=args.preparation)
    if not args.run:
        print(json.dumps(plan,indent=2));return 0
    run_managed(plan,args.reviewed_plan_sha256);return 0


if __name__=='__main__':
    raise SystemExit(main())
