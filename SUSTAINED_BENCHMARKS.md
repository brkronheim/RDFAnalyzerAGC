# Sustained repeated-file benchmarks

The examples that use the historical environment wrapper require the
[original benchmark environment](BENCHMARK_PLAN.md#source-only-checkout).

The earlier single-pass six-file runs are latency/short-job baselines. They are
too short to establish production-duration throughput. This mode repeats the
ordered physical file list within **one** fresh worker and graph/Runner, so
imports, graph construction and Numba compilation happen once per measured job.
It does not add together independently initialized jobs or repeatedly process
already materialized arrays.

The user selected **at least 300 seconds of execution per worker**. The planner
uses the fastest observed calibration point plus 15% headroom to choose one
common integer pass count for every selected backend. Each final worker must
independently meet 300 seconds; numerical success alone does not pass the
duration gate. Three counterbalanced fresh-process repetitions are required.
Longer jobs use `--target-seconds 1800`, `3600` or `7200` with the same rules.

The active continuation is documented in
`CONTINUATION.md` (local artifact `results/20261106-sustained-validation/CONTINUATION.md`).
`parallel_compare.py --reuse-accepted-from <terminal-campaign>` retains verified
non-PocketCoffea repetitions in a fresh output directory and runs missing jobs.
It requires matching inputs, work, placement and runtimes apart from the reviewed
PocketCoffea precision/scheduler correction. Imported rows preserve their original
evidence and measurement context; failed PocketCoffea rows are never imported.

## Work and validation

- Unique physical files are checksummed once outside timing. Each ordered
  occurrence receives a distinct campaign-owned symlink name. Readers therefore
  see distinct work items even when ROOT UUIDs and event IDs repeat. No ROOT
  file is copied or modified.
- The explicit `agc-file-replay-v1` manifest retains source identity, pass index,
  file index and alias target. Ordinary manifests still reject duplicate physical
  inputs. Replay aliases are validated before/after processing.
- Counts, all histogram bins/flows, weight sums and **sumw2 scale by R**, the pass
  count. Error bars scale by sqrt(R). Tight floating comparison tolerances remain
  because ROOT exports error squared and reductions can round differently.
- Native paths must report exactly one event loop. Array paths must cover each
  alias with complete nonoverlapping input chunk ranges, including the source
  calibration stage of persisted ColumnFlow. A dropped duplicate fails validation.
- Chunk requests default to 1M here (always at least500k), with actual partitions
  retained. The same physical inputs/pass count are used across backends.
- One-second resource monitoring writes a time series to disk and records its
  own CPU cost separately. Native/source runtime hashes, worker CPU, sampled
  tree RSS, CPU/SMT observations, startup and execute kHz remain available.
  Whole-worker polling has up to one sampling interval of completion granularity.

This is repeated-data sustained processing, not unique-data ingestion: the same
approximately16GB of NFS files is revisited and filesystem/server caches can
help. Logical processed entries and bytes increase; unique physical bytes do
not. These tests complement larger unique datasets and remote-access tests.
No distributed/HL-LHC or full-AGC conclusion follows from the minimal-HT task.

## Commands

Use the matching ROOT/Python environment. Plan first with a fresh output name:

```bash
env ROOT_INCLUDE_PATH=/cvmfs/sft.cern.ch/lcg/releases/Boost/1.88.0-7f2c3/x86_64-el9-gcc11-opt/include \
  bash benchmarks/vjet_profile_20261029/with_env.sh /tmp/rdf-agc-env/bin/python \
  analyses/AGC/benchmarks/sustained_compare.py \
  --calibration-source \
    analyses/AGC/results/20261106-framework-resumed-six-v1/results.json \
    analyses/AGC/results/20261106-framework-resumed-chunks-v1/results.json \
  --validation-source analyses/AGC/results/20261106-framework-resumed-six-v1/results.json \
  --input-list analyses/AGC/results/20261106-framework-resumed-six-v1/inputs.json \
  --output analyses/AGC/results/sustained-five-minute-v1 \
  --target-seconds 300 --cpu 97 --plan-only
```

The plan records input passes, logical events, estimated per-backend duration,
total serial duration, calibration hashes and forwarded framework arguments.
Planning does not launch workers or reserve CPUs. To execute, omit `--plan-only`
and choose a fresh output name so neither its plan nor results overwrite old
evidence. A short worker fails duration acceptance; retain it, increase headroom
and rerun the comparison with a new shared pass count.

For a bounded deduplication/readiness check only:

```bash
env ROOT_INCLUDE_PATH=/cvmfs/sft.cern.ch/lcg/releases/Boost/1.88.0-7f2c3/x86_64-el9-gcc11-opt/include \
  bash benchmarks/vjet_profile_20261029/with_env.sh /tmp/rdf-agc-env/bin/python \
  analyses/AGC/benchmarks/framework_compare.py \
  --input-list analyses/AGC/results/20261106-framework-resumed-smoke-v1/inputs.json \
  --validation-source analyses/AGC/results/20261106-framework-resumed-smoke-v1/results.json \
  --output analyses/AGC/results/replay-readiness-v1 \
  --input-passes 3 --repeats 1 --smoke --chunksizes 1000000 --cpu 97
```

Short readiness is never a sustained performance measurement. Compiled Bamboo
build is separate; persisted ColumnFlow retains real task stages/materialized
Parquet and requires fresh stores and local IPC support. Its throughput scope
remains distinct from one-pass kernel processing. Many repeated file occurrences
also generate additional persisted artifacts; check the plan/disk budget.

The separate sustained clock A/B (RDFAnalyzerCore checkout, `benchmarks/ux_sustained_clock_20261106/README.md`)
reuses the frozen original/patched executable pair, applying the same repeated
workload and duration gate. It checks startup count, all file occurrence reports,
physics and metadata independently of the multi-framework comparison.

## Current execution record

The user subsequently authorized parallel workers across this host's NUMA nodes.
Four pinned framework lanes (80/81/84/85) now run concurrently; the clock A/B stays
on97. Repetitions rotate across both nodes, with no shared SMT cores. The
parallel execution record (local artifact `results/20261106-sustained-validation/PARALLEL_EXECUTION.md`)
describes the verified placement, independent CPU accounting, scheduling handoff
and concurrency limits. Shared-host parallel rates remain separately labeled.

2026-11-06: new replay/scale/coverage/calibration contracts and slow monitoring
are implemented. The reviewed 300-second,1M-chunk,eleven-backend plan selects
40passes,257,058,080entries/worker and33workers, estimated~6hours serially.
Cross-backend three-pass readiness passes all11modes; a two-pass clock pilot
passes physics and correctly fails the300s duration requirement. The sustained
suite is now RUNNING: six clock A/B workers followed, on acceptance, by33common
framework workers. Estimated~6.6hours total serially. No completed long-job
ranking is claimed. Live progress (local artifact `results/20261106-sustained-validation/PROGRESS.md`)
and execution/validation (local artifact `results/20261106-sustained-validation/README.md`) retain
the actual commands, PIDs and gates. The continuation record is
the UX status log (RDFAnalyzerCore checkout, `docs/USER_EXPERIENCE_STATUS.md`).
