# Matched minimal-HT comparison harness

The examples that use the historical environment wrapper require the
[original benchmark environment](../BENCHMARK_PLAN.md#source-only-checkout).

Updated 2026-11-07. Readiness, the eleven-way short campaign and chunk scan, and
the subsequent 33-worker sustained minimal-HT comparison are complete. Current
acceptance is tracked in [the execution checkpoint](../BENCHMARK_EXECUTION_STATUS.md)
and the sustained analysis (local artifact `results/20261106-sustained-validation/ANALYSIS.md`).
The commands below are reproduction templates, not outstanding jobs to restart.
New production/network pressure has deferred WAN and broader dataset campaigns;
consult the UX checkpoint (RDFAnalyzerCore checkout, `docs/USER_EXPERIENCE_STATUS.md`) before launching.

`framework_compare.py` runs genuine adapters for RDFAnalyzerCore C++, Python
with Numba, stdlib Python steering the same separately compiled executable,
direct ROOT RDataFrame, modern Coffea, legacy Coffea, PocketCoffea, Bamboo
dataframe and generated standalone compiled code, ColumnFlow historical TAF
replay, and ColumnFlow's persisted local task workflow. A selected unavailable
mode fails explicitly; the persisted workflow never falls back to TAF replay.

The workload is the accepted small nominal AGC 4j1b HT contract, not the full
AGC v2 workload. All paths must match input and selected counts, all 27 HT
values and variances including flow bins, and all-input genWeight/sign sums.
Input order, entries, bytes and local SHA256 are checked against the accepted
oracle before timing. Remote mirrors require explicit `--mirrored-inputs` and
matching entries, bytes and remotely queried Adler32. Historical ColumnFlow
adapters currently accept local inputs only.

## Measurement and runtime boundaries

The harness freezes both native controls, the complete current top-level Python
frontend dependency closure and native extension, all adapter/helper sources,
the ColumnFlow reference when selected, the urllib3 compatibility bootstrap,
and the configured project dynamic libraries. It records initial file hashes
before probes and verifies they did not change after processing. Dependencies
owned by ROOT, the compiler, system or isolated framework virtual environments
remain external; actual import paths and installed distribution metadata are
recorded for every selected environment. Compiled Bamboo additionally records
its generated program, executable hash and linked-library identities.

Every worker and its helpers inherit one CPU affinity, thread controls of one,
and a fresh empty campaign-owned `NUMBA_CACHE_DIR`. No disk-cache warmup is
performed. ROOT/Numba process caches start empty in each fresh Python worker.
Coffea versions and Pocket retain their real Runner, schema and processor
lifecycles. A recorded public `uproot.open` adapter enforces one source worker
and synchronous decompression/interpretation across the old and new APIs; it
also records actual work-item chunk boundaries. Requested chunks are at least
500k; file partition rounding means actual chunks can differ from the request.

The default is three fresh processes at each selected point in rotated and
reversed order. Native paths run once per repetition, independently of the
array chunk scan. Whole-worker input kHz includes imports, setup, JIT, execution
and export. Execute kHz uses the adapter's explicit execution interval; the
compiled Bamboo graph trigger is taken from `native_execute_s`, with its native
subprocess interval retained as `adapter_execute_s`. RDFAnalyzerCore execution
also includes its existing metadata/counter lifecycle. These are transparent
scope differences, not evidence of identical execution boundaries.

The persisted ColumnFlow workflow additionally writes and rereads Parquet and
executes local scheduler/task stages. It is labeled separately; its throughput
denominator is original input entries once, never a sum over stage passes.
Stage times, intermediate bytes and product identities remain available.
Compiled Bamboo's first build is measured separately from already-built runs;
pre-existing RDFAnalyzerCore and direct ROOT binary build costs are not
remeasured by this processing harness.

Process-tree CPU, sampled aggregate RSS, descendant project-library mappings,
CPU model/topology, load average, and selected CPU/SMT sibling activity are
recorded. RSS double-counts shared pages and 50ms sampling can miss short peaks.
Affinity is not a CPU reservation. Input hashing warms local data; cache state
and activity from other users remain uncontrolled. No automatic fairness or
universal performance claim is made.

## Reproduction commands

Use fresh output paths. The existing environment wrapper supplies ROOT and the
compiler ABI. Bamboo graph generation needs the pinned Boost include directory.
The persisted historical ColumnFlow scheduler needs local multiprocessing IPC;
in this sandbox that requires the permitted elevated local-IPC execution path.
No remote jobs or scheduler daemons are submitted.

First run an integration readiness check after all adapters have stopped
changing. `--smoke` explicitly prevents treating this as a repeated campaign:

```bash
env ROOT_INCLUDE_PATH=/cvmfs/sft.cern.ch/lcg/releases/Boost/1.88.0-7f2c3/x86_64-el9-gcc11-opt/include \
  bash benchmarks/vjet_profile_20261029/with_env.sh \
  /tmp/rdf-agc-env/bin/python analyses/AGC/benchmarks/framework_compare.py \
  --input-list analyses/AGC/results/20261105-simple-pocket-smoke-v2/inputs.json \
  --validation-source analyses/AGC/results/20261105-simple-pocket-smoke-v2/results.json \
  --output analyses/AGC/results/20261106-framework-ready-next \
  --cpu 95 --chunksizes 500000 --repeats 1 --smoke
```

Then use the same command prefix for the six-file campaign, replacing the last
four argument lines with:

```bash
  --input-list analyses/AGC/results/20261105-simple-pocket-six/inputs.json \
  --validation-source analyses/AGC/results/20261105-simple-pocket-six/results.json \
  --output analyses/AGC/results/20261106-framework-six-next \
  --cpu 95 --chunksizes 500000 --repeats 3
```

The remaining array chunk points can be a separate run, using those same six
inputs/reference and a new output directory:

```bash
  --backends coffea legacy-coffea pocket columnflow-taf columnflow-workflow \
  --cpu 95 --chunksizes 1000000 2000000 --repeats 3
```

Together the main campaign and scan cover 500k/1M/2M. Check frozen source/runtime
hashes and environment identities before combining points from separate runs.
An optional CERN access campaign must explicitly select the remote-capable
backends and provide a checksum-matched mirror manifest; remote timing is not
implied by the local campaign.

## Completed checks and remaining acceptance

Six focused contracts cover: native-vs-array scan scheduling; exact input or
explicit-mirror identity; flow/variance/bookkeeping mismatch detection; isolated
fresh worker caches; and observing a library loaded only by a controller's
native descendant; and detecting changed frozen code while ignoring bytecode
caches. Before the hold, a seven-backend 36,651-event readiness
smoke completed with matching payloads and one native loop for core C++,
Python/Numba, hybrid, bare ROOT, modern Coffea, legacy Coffea and Pocket. Its
durable archive is
`20261106-framework-harness-ready-v1` (local artifact `results/20261106-framework-harness-ready-v1/README.md`);
it preserves the original `/tmp/rdf-framework-harness-smoke-v1` paths and is a
readiness check, not a competitive campaign. The final source-closure and host
metadata refinements were added afterward and have focused contract coverage.

Bamboo's two adapters and the persisted/TAF ColumnFlow adapters have their own
separate readiness evidence. The final eleven-way integration, six-file repeated
measurements and chunk scan subsequently passed; the
[execution checkpoint](../BENCHMARK_EXECUTION_STATUS.md) retains their exact paths.
The separate sustained campaign accepts 33/33 workers, each with 40 ordered passes
over the same six files and at least300 execution seconds. It ran concurrently
on distinct physical cores across NUMA nodes, unlike the serial short campaign
described above. Its rates must retain that shared-host context. Broader complex
Bamboo/ColumnFlow systematic, ML, ATLAS and remote comparisons remain planned.
Changes to a frozen runtime must cause a failure rather than silently mix code
versions. Slower RDF cases retain the phase-level investigations and unresolved
attribution in the sustained analysis; no universal ranking follows.
