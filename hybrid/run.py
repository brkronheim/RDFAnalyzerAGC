#!/usr/bin/env python3
"""Steer the compiled AGC simple analysis without importing ROOT or Numba."""
import argparse
import json
from pathlib import Path
import sys

from rdfworkflow import CMakeBuildSpec, CppAnalysisSpec


def main():
    repository=Path(__file__).resolve().parents[3]
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True,help='native analysis config; absolute input/asset paths recommended')
    parser.add_argument('--directory',type=Path,required=True,help='new output/log directory')
    parser.add_argument('--executable',type=Path,default=repository/'build/analyses/AGC/rdf-agc-simple')
    parser.add_argument('--build-directory',type=Path,default=repository/'build')
    parser.add_argument('--build',action='store_true',help='explicitly build the configured native target first')
    args=parser.parse_args()
    directory=args.directory.absolute();directory.mkdir(parents=True,exist_ok=False)
    builder=CMakeBuildSpec(str(args.build_directory),'rdf-agc-simple',parallel=2)
    spec=CppAnalysisSpec(str(args.executable),arguments=('{asset:config}','{output:summary}'),
        working_directory=str(directory),assets={'config':str(args.config.absolute())},
        outputs={'summary':str(directory/'summary.json')},build_spec=builder)
    if args.build:builder.build(directory/'build')
    result=spec.run(directory/'execution')
    print(json.dumps({'execution':result.as_dict(),
        'summary':json.loads((directory/'summary.json').read_text()),
        'heavy_parent_imports':sorted({'ROOT','rdfanalyzer','numpy','numba'}.intersection(sys.modules))},indent=2))


if __name__=='__main__':main()
