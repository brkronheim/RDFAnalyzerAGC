#!/usr/bin/env python3
"""Diagnostic replay of a frozen Coffea worker, retaining materialized columns.

The wrapper observes Runner metrics; it does not modify physics or timed results.
Use a separate output folder. Its measurements are diagnostic, not suite medians.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime',type=Path,required=True)
    parser.add_argument('--input-list',type=Path,required=True)
    parser.add_argument('--reference',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--chunksize',type=int,default=500_000)
    parser.add_argument('--prune-records',action='store_true')
    args=parser.parse_args()
    args.runtime=args.runtime.resolve();args.output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(args.runtime/'analysis'))
    os.environ['RDF_AGC_ANALYSIS_DIR']=str(args.runtime/'agc')
    from coffea import processor
    original=processor.Runner
    columns=[]
    class ObservedRunner(original):
        def __call__(self,*arguments,**options):
            result,metrics=super().__call__(*arguments,**options)
            raw=list(map(str,metrics.get('columns',[])))
            normalized=sorted({name.removesuffix('-data').removesuffix('-offsets') for name in raw})
            columns.append({'columns':sorted(raw),'normalized_columns':normalized,
                            'bytesread':int(metrics.get('bytesread',0)),
                            'entries':int(metrics.get('entries',0))})
            return result,metrics
    processor.Runner=ObservedRunner
    source=args.runtime/'analysis/coffea_analysis.py'
    try:
        worker=runpy.run_path(str(source))['worker']
        worker(SimpleNamespace(reference=args.reference,models=args.runtime/'models',
            input_list=args.input_list,output=args.output/'result.json',chunksize=args.chunksize,
            precision='common64',audit_output=None,systematics=False,systematic_mode='all',book_genweights=True,
            prune_records=args.prune_records))
    finally:processor.Runner=original
    (args.output/'columns.json').write_text(json.dumps({'diagnostic':True,'frozen_source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
        'python':sys.executable,'metrics':columns},indent=2)+'\n')


if __name__=='__main__':main()
