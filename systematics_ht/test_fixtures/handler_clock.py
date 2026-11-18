"""Strict versioned benchmark RLogEntry capture; no fake default ROOT log prefix."""
import hashlib
import math
import re

VERSION='6.40.04'
PREFIX='RDF_BENCH_ROOT_PHASE_V1'
NUMBER=r'(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?'
START=re.compile(r'^Starting event loop number (\d+)\.$')
FINISH=re.compile(r'^Finished event loop number (\d+) \(('+NUMBER+r')s CPU, ('+NUMBER+r')s elapsed\)\.$')
JIT=re.compile(r'^Just-in-time compilation phase completed in ('+NUMBER+r') seconds\.$')


def parse_handler_log(text,root_version,expected_pid):
    if root_version!=VERSION or not isinstance(text,str) or type(expected_pid) is not int or expected_pid<=0:
        raise ValueError('matching ROOT6.40.04 log text and actual native PID required')
    active=False;finished=False;loop=None;cpu=None;elapsed=None;before=[];during=[]
    for line in text.splitlines():
        if not line.startswith(PREFIX+'\t'):
            if 'RDF_BENCH_ROOT_PHASE_' in line:raise ValueError('unknown/malformed benchmark phase version')
            continue
        fields=line.split('\t')
        if len(fields)!=5 or not fields[1].isdigit() or int(fields[1])!=expected_pid or fields[2]!='ROOT.RDF':
            raise ValueError('phase record inventory/native PID/channel differs')
        function,body=fields[3:]
        if body.startswith('Starting event loop number'):
            found=START.fullmatch(body)
            if found is None or active or finished or 'RLoopManager::Run(bool)' not in function:
                raise ValueError('exactly one well-formed phase begin required')
            loop=int(found[1]);active=True
            if loop!=0:raise ValueError('fresh native graph loop0 required')
        elif body.startswith('Finished event loop number'):
            found=FINISH.fullmatch(body)
            if found is None or not active or finished or int(found[1])!=loop or 'RLoopManager::Run(bool)' not in function:
                raise ValueError('matching single phase end required')
            cpu=float(found[2]);elapsed=float(found[3]);active=False;finished=True
            if not math.isfinite(cpu) or not math.isfinite(elapsed) or cpu<0 or elapsed<=0 or elapsed>7200:
                raise ValueError('bounded positive ROOT-reported loop clock required')
        elif body.startswith('Just-in-time compilation phase completed'):
            found=JIT.fullmatch(body)
            if found is None or finished or 'RLoopManager::Jit()' not in function:
                raise ValueError('well-ordered ROOT-reported JIT phase required')
            value=float(found[1])
            if not math.isfinite(value) or value<0 or value>7200:raise ValueError('invalid reported JIT clock')
            (during if active else before).append(value)
        else:raise ValueError('unknown captured phase message')
    if active or not finished:raise ValueError('one complete captured ROOT loop required')
    return dict(schema='rdf-root-rlogentry-loop-clock-v1',root_version=root_version,native_pid=expected_pid,
        format_verified=True,loop_number=loop,loop_count=1,event_loop_s=elapsed,event_loop_cpu_s=cpu,
        jit_before_run_reported_s=sum(before),jit_during_run_reported_s=sum(during),
        jit_messages_before_run=len(before),jit_messages_during_run=len(during),
        duration_guard_lower_bound_s=max(0.,elapsed-.01),duration_guard_margin_s=.01,
        clock_source='public-root-rlogentry-benchmark-handler',log_text_sha256=hashlib.sha256(text.encode()).hexdigest(),
        scope='captured public ROOT.RDF INFO entry payload with native PID; no wall/JIT subtraction; missing JIT messages do not prove no JIT',
        precision_scope='ROOT rendered clock with conservative10ms duration guard for bounded<=7200s workloads; not a clock accuracy claim')
