#!/usr/bin/env python3
"""Launch bounded local probes against a frozen historical ColumnFlow reference."""
import argparse
import os
from pathlib import Path
import subprocess
import sys


def environment(reference, work):
    reference=reference.resolve();work=work.resolve();work.mkdir(parents=True,exist_ok=True)
    cf=reference/'modules/columnflow'
    # Explicit configuration only. Do not source either repository's setup.sh.
    env=dict(os.environ)
    env.update(AGC_BASE=str(reference),AGC_SRC_BASE=str(reference/'modules/analysis-grand-challenge'),
        CF_BASE=str(cf),CF_REPO_BASE=str(reference),CF_STORE_LOCAL=str(work/'store'),
        CF_WORKER_KEEP_ALIVE='False',CF_SCHEDULER_HOST='localhost',CF_SCHEDULER_PORT='8082',CF_DATA=str(work),CF_JOB_BASE=str(work/'jobs'),CF_LOCAL_SCHEDULER='True',
        AGC_BUNDLE_CMSSW='False',LAW_HOME=str(work/'law'),
        LAW_CONFIG_FILE=str(Path(__file__).with_name('local-law.cfg').resolve()),
        OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',NUMBA_NUM_THREADS='1',
        PYTHONPATH=os.pathsep.join(map(str,[reference,cf,Path(__file__).parent.resolve()])),
        MPLCONFIGDIR=str(work/'matplotlib'))
    return env


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference',type=Path,required=True)
    parser.add_argument('--python',type=Path,required=True)
    parser.add_argument('--work',type=Path,required=True)
    parser.add_argument('probe',choices=['preflight','help','smoke','test','workflow','fixture'])
    parser.add_argument('extra',nargs=argparse.REMAINDER)
    args=parser.parse_args();env=environment(args.reference,args.work)
    script=Path(__file__).parent.resolve()
    if args.probe=='preflight':command=[str(args.python),str(script/'runtime_probe.py'),*args.extra]
    elif args.probe=='help':command=[str(args.python.parent/'law'),'run','columnflow.tasks.selection.SelectEvents','--help']
    elif args.probe=='fixture':command=[str(args.python),str(script/'workflow_fixture.py'),*args.extra]
    elif args.probe=='workflow':command=[str(args.python),str(script/'persisted_workflow.py'),*args.extra]
    elif args.probe=='test':command=[str(args.python),str(script/'test_overlay.py'),*args.extra]
    else:command=[str(args.python),str(script/'minimal_ht.py'),*args.extra]
    print('COMMAND:',repr(command),flush=True)
    result=subprocess.run(command,env=env,cwd=args.work,timeout=3600 if args.probe=='workflow' else 300)
    return result.returncode

if __name__=='__main__':sys.exit(main())
