#!/usr/bin/env python3
"""No-event import/config/task inspection; never invokes a run or discovery method."""
import argparse
import hashlib
import importlib.metadata
import inspect
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
import law
import columnflow
from columnflow.columnar_util import ChunkedIOHandler
from agc.config.analysis_agc import analysis_agc
from agc.selection.default import electron_selection,muon_selection,jet_selection,event_selection,default
from agc.production.features import features
from columnflow.tasks.selection import SelectEvents
from columnflow.tasks.reduction import ReduceEvents
from columnflow.tasks.production import ProduceColumns
from columnflow.tasks.histograms import CreateHistograms

chunk=law.config.get_expanded_int('analysis','chunked_io_chunk_size')
pool=law.config.get_expanded_int('analysis','chunked_io_pool_size')
signature=inspect.signature(ChunkedIOHandler)
assert chunk==500000 and pool==1
assert signature.parameters['chunk_size'].default==chunk
assert signature.parameters['pool_size'].default==pool
assert law.config.get_expanded_boolean('analysis','skip_ensure_proxy')
assert not law.config.get_expanded('outputs','wlcg_file_systems',[],split_csv=True)
cfg=analysis_agc.get_config('cms_opendata_2015_agc_limited')
# Construct a real native task and inspect declared direct dependency identities only.
# Do not call requires(), output(), complete(), iter_nano_files(), or run(): those may discover inputs.
task=SelectEvents(version='c0_local_probe',branch=0,workflow='local')
assert task.workflow=='local'
packages={dist.metadata['Name']:dist.version for dist in importlib.metadata.distributions()}
result={'format':'columnflow-agc-preflight-v1','python':sys.version,'executable':sys.executable,
    'base_executable':str(Path(sys.executable).resolve()),'platform':platform.platform(),
    'packages':packages,'columnflow':{'version':columnflow.__version__,'file':columnflow.__file__},
    'law':{'version':law.__version__,'file':law.__file__},
    'analysis':analysis_agc.name,'config':cfg.name,'datasets':cfg.datasets.names(),
    'task':{'family':task.task_family,'id':task.task_id,'workflow':task.workflow,'sandbox':task.sandbox,
        'declared_requirements':{key:value.get_task_family() for key,value in task.reqs.items()}},
    'known_stage_families':[cls.get_task_family() for cls in (SelectEvents,ReduceEvents,ProduceColumns,CreateHistograms)],
    'effective':{'chunksize':chunk,'pool_size':pool,'handler_chunksize_default':signature.parameters['chunk_size'].default,
        'handler_pool_default':signature.parameters['pool_size'].default,'skip_ensure_proxy':True,
        'remote_filesystems':[],'thread_environment':{key:os.environ.get(key) for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMBA_NUM_THREADS')}},
    'source_functions':{cls.__name__:inspect.getsourcefile(cls) for cls in (electron_selection,muon_selection,jet_selection,event_selection,default,features)},
    'event_processing':False,'remote_submission':False,'credential_discovery':False,
    'task_graph_scope':'class-level direct requirements only; resolved LFN/task graph not executed'}
native_paths=sorted({line.split()[-1] for line in Path('/proc/self/maps').read_text().splitlines()
    if len(line.split())>=6 and line.split()[-1].startswith('/') and '.so' in line.split()[-1]})
result['loaded_native_libraries']=[{'path':name,'sha256':hashlib.sha256(Path(name).read_bytes()).hexdigest()}
    for name in native_paths if Path(name).is_file()]
result['interpreter_sha256']=hashlib.sha256(Path(sys.executable).resolve().read_bytes()).hexdigest()
args.output.write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
