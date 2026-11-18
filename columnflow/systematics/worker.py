#!/usr/bin/env python3
"""Plan-only by default; --run executes the genuine local ColumnFlow HT10 reader."""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys
import time

from contract_data import CANONICAL_PATH, CONTRACT_SHA256
from worker_contract import Accumulator, ChunkCoverage, load_manifest, verify_local_files

HERE = Path(__file__).resolve().parent


def parser():
    result = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    result.add_argument("--input-list", type=Path, required=True)
    result.add_argument("--output", type=Path, required=True)
    result.add_argument("--chunksize", type=int, default=500000)
    result.add_argument("--verify-input-sha256", action="store_true", help="untimed input hashing before execution")
    result.add_argument("--run", action="store_true", help="explicitly enable array imports and input processing")
    return result


def plan(args):
    if args.chunksize < 500000:
        raise ValueError("requested chunks must be at least500000 events")
    files, identity = load_manifest(args.input_list)
    return dict(format="columnflow-ht10-plan-v1", execute=args.run,
                contract_sha256=CONTRACT_SHA256, input_manifest_sha256=identity,
                input_urls=[item["url"] for item in files],
                declared_entries=sum(item["entries"] for item in files),
                requested_chunksize=args.chunksize, reader_pool_size=1,
                source_workers=1, decompression="TrivialExecutor", interpretation="TrivialExecutor",
                output=str(args.output.absolute()), verify_input_sha256=args.verify_input_sha256,
                array_imports_in_plan=False, timing_ready=False)


def execute(args):
    if args.output.exists():
        raise ValueError("output already exists; choose a fresh result file")
    preflight_start = time.perf_counter()
    files, identity = load_manifest(args.input_list)
    verify_local_files(files, args.verify_input_sha256)
    preflight_s = time.perf_counter() - preflight_start

    setup_start = time.perf_counter()
    import awkward as ak
    import numpy as np
    import uproot
    import columnflow
    import coffea
    from coffea.nanoevents import NanoAODSchema
    from columnflow.columnar_util import ChunkedIOHandler
    import kernel
    import minimal_overlay
    from agc.selection import default as original_selectors
    for module, environment in ((columnflow, "CF_BASE"), (original_selectors, "AGC_BASE")):
        base = os.environ.get(environment)
        if not base or not Path(module.__file__).resolve().is_relative_to(Path(base).resolve()):
            raise RuntimeError("loaded module is outside explicit pinned " + environment)
    NanoAODSchema.warn_missing_crossrefs = False
    analysis = kernel.SystematicHTKernel()
    accumulation = Accumulator()
    coverage = ChunkCoverage(files)
    io_configurations = []
    setup_s = time.perf_counter() - setup_start

    executing = time.perf_counter()
    for occurrence, item in enumerate(files):
        with ChunkedIOHandler(item["url"], source_type="coffea_root", chunk_size=args.chunksize, pool_size=1,
            open_options={"handler": uproot.source.file.MultithreadedFileSource, "num_workers": 1,
                          "decompression_executor": uproot.source.futures.TrivialExecutor(),
                          "interpretation_executor": uproot.source.futures.TrivialExecutor()},
            read_columns=kernel.READ_COLUMNS, read_options={"schemaclass": NanoAODSchema},
            iter_message="") as reader:
            rootfile = reader.source_objects[0].file
            configuration = dict(occurrence=occurrence, source=type(rootfile.source).__name__,
                source_workers=getattr(rootfile.source, "_num_workers", None),
                decompression_executor=type(rootfile.decompression_executor).__name__,
                interpretation_executor=type(rootfile.interpretation_executor).__name__,
                chunk_size=reader.chunk_size, pool_size=reader.pool_size)
            if configuration != dict(occurrence=occurrence, source="MultithreadedFileSource", source_workers=1,
                decompression_executor="TrivialExecutor", interpretation_executor="TrivialExecutor",
                chunk_size=args.chunksize, pool_size=1):
                raise RuntimeError("actual reader configuration differs: " + repr(configuration))
            io_configurations.append(configuration)
            for events, position in reader:
                coverage.add(occurrence, int(position.entry_start), int(position.entry_stop), len(events))
                accumulation.add(analysis.process(events), len(events))
    chunks = coverage.finish()
    execute_s = time.perf_counter() - executing

    verification_started = time.perf_counter()
    result = accumulation.result()
    if result["counts"]["input"] != sum(item["entries"] for item in files):
        raise RuntimeError("processed input count differs from manifest")
    modules = dict(columnflow=columnflow, coffea=coffea, awkward=ak, numpy=np, uproot=uproot,
                   kernel=kernel, minimal_overlay=minimal_overlay, original_selectors=original_selectors)
    result.update(complete=True, event_loops=1, input_passes=1,
        event_loop_scope="one ChunkedIO input pass over ordered manifest occurrences; not ROOT RDF GetNRuns",
        input_manifest_sha256=identity, input_urls=[item["url"] for item in files], input={"files": files},
        input_sha256_rechecked=args.verify_input_sha256, requested_chunksize=args.chunksize,
        actual_chunks=chunks, actual_io_configuration=io_configurations,
        read_columns=sorted(kernel.READ_COLUMNS), setup_s=setup_s, execute_s=execute_s, preflight_s=preflight_s,
        execute_khz=result["counts"]["input"] / execute_s / 1000.0,
        timing_scope="execute_s includes ChunkedIO open/read/close, TAF selection/features, all10histograms, accumulation and coverage checks; excludes preflight hashing/imports/export",
        staged_workflow=False, execution_scope="historical ColumnFlow TAF event-kernel replay; persisted shifts unimplemented",
        python=sys.version, executable=sys.executable,
        modules={name: {"path": module.__file__, "version": getattr(module, "__version__", None)}
                 for name, module in modules.items()},
        packages={name: importlib.metadata.version(name) for name in ("coffea", "awkward", "numpy", "uproot", "pyarrow", "law", "order")},
        source_sha256={str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                       for path in (HERE / "worker.py", HERE / "worker_contract.py", HERE / "kernel.py",
                                    HERE / "contract_data.py", Path(minimal_overlay.__file__), CANONICAL_PATH)},
        native_oracle_accepted=False, accepted_for_timing=False)
    result["verification_export_setup_s"] = time.perf_counter() - verification_started
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return result


def main():
    arguments = parser()
    args = arguments.parse_args()
    try:
        planned = plan(args)
    except (OSError, ValueError) as error:
        arguments.error(str(error))
    if not args.run:
        print(json.dumps(planned, indent=2))
        return 0
    result = execute(args)
    print(json.dumps({key: result[key] for key in ("counts", "setup_s", "execute_s", "execute_khz", "complete")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
