# HT-only weight/shape systematics controls

The examples that use the historical environment wrapper require the
[original benchmark environment](../BENCHMARK_PLAN.md#source-only-checkout).

**Current checkpoint,2026-11-08 05:57UTC:** all seven implementations, including
compiled Bamboo, pass real-six finite and warm controls. Seventeen of78 sustained
workers are accepted; the first14 strict report passes. Pair1 stopped after3
accepted workers at a second prelaunch host-load deferral; no next worker step
exists. A fresh actual-host29-group audit and23-test source review preceded the
new q3 successor launch05:56:05UTC, preserving the same plan and gates. Its NDv3
waiter launched05:56:27UTC and waits for both full HT releases before any native
work. No failed/interrupted/active/partial worker retry or host-gate relaxation
is permitted. All actual workers retain37passes/
237,778,724 logical events and independent>=300s processing gates.
See current monitor (local artifact `results/20261107-ht-systematics-preparation/recovery-v1/monitor-v2/LIVE_CAMPAIGN.md`)
and execution state (local artifact `results/20261107-ht-systematics-preparation/CURRENT_STATUS.md`).
Keep captured sources fixed; do not duplicate supervisors. Earlier source-stage
statements below are historical. The [comparison caveats](COMPARISON_CAVEATS.md)
distinguish equal physics outputs from different actual computational work.

**Finite six-backend correctness is accepted** on the common local 15-event
fixture. The saved full-output comparison (local artifact `results/20261107-ht-systematics-preparation/private-v5/SIX_BACKEND_CORRECTNESS.json`)
checks compiled RDFAnalyzerCore, bare ROOT RDF, independent Python/Numba
RDFAnalyzerCore, modern Coffea Runner, Bamboo DataframeBackend and historical
ColumnFlow TAF/ChunkedIO. Each agrees with the independent stdlib oracle on all
three counts, all ten histograms' 27 flow-inclusive sumw/sumw2 cells and both
preselection bookkeeping sums, at rtol 1e-10 / atol 1e-8. Every backend observes
15 input events, 5 nominal selections and 6 shifted selections. The actual
fixture bytes, raw manifest identity and ordered input URLs are checked.

This is a small correctness result; these fixture times establish no throughput
ranking. Later real-file correctness is accepted as described above, while the
complete sustained comparison is still running.
The [next comparison gates](COMPARISON_PLAN.md) define the six-file oracle,
chunk scans, replay validation, duration calibration and controlled campaign
needed before reporting a performance comparison.

## Evidence and immutable versions

The native acceptance (local artifact `results/20261107-ht-systematics-preparation/private-v5/NATIVE_ACCEPTANCE.json`)
records actual core/bare execution and full-output comparisons. Both native
executables were privately compiled in
private-v3 (local artifact `results/20261107-ht-systematics-preparation/private-v3/native/BUILD_STATE.json`),
reusing captured framework archives for core; bare links ROOT libraries only.
Native reuse evidence (local artifact `results/20261107-ht-systematics-preparation/private-v5/NATIVE_REUSE.json`)
checks the seven C++/contract/header identities against the v5 source snapshot,
so no recompile was needed for later Python/schema-only fixes.

The accepted fixture and Python/Numba, Coffea and ColumnFlow sources are frozen
in private-v5 (local artifact `results/20261107-ht-systematics-preparation/private-v5/FROZEN_SOURCES.json`).
Bamboo DataframeBackend uses the subsequent
private-v6 source snapshot (local artifact `results/20261107-ht-systematics-preparation/private-v6/FROZEN_SOURCES.json`)
against the same v5 fixture; its successful
worker state (local artifact `results/20261107-ht-systematics-preparation/private-v5/steps/bamboo-v2/state.json`)
retains that distinction. Earlier failed attempts are preserved. In particular,
the v1 native declaration/fixture-writer failures and the original v5 Bamboo
attempt do not become successful by changing their frozen evidence.

Core, bare, Python/Numba and Bamboo each report exactly one actual ROOT event
loop. Coffea reports one delivered 15-event Runner chunk with 500k requested
chunk size. ColumnFlow reports one ordered ChunkedIO manifest pass, with actual
coverage, source worker 1, pool 1 and synchronous executors. These reader-pass
records are not interchangeable with ROOT's loop counter. The independent
ColumnFlow array-suite evidence (local artifact `results/20261107-ht-systematics-preparation/columnflow-array-v1/ARRAY_READINESS.json`)
remains a separate synthetic-array/TAF check; persisted ColumnFlow shift/task
workflows are outside this acceptance.

An additional Bamboo FullyCompiledBackend has also been built and executed on
the same fixture. Its
build record (local artifact `results/20261107-ht-systematics-preparation/compiled-bamboo-v1/build-report.json`)
and successful execution state (local artifact `results/20261107-ht-systematics-preparation/compiled-bamboo-v1/run-step/state.json`)
preserve generated code, executable/runtime identities and separate build/run
phases. Its separate
complete numerical acceptance (local artifact `results/20261107-ht-systematics-preparation/compiled-bamboo-v1/NATIVE_ACCEPTANCE.json`)
also passes against the oracle and all six original implementations, including
counts, every sumw/sumw2 cell, bookkeeping, actual fixture bytes and input IDs.
This validates another Bamboo execution mode on the fixture, without adding a
timing claim. Coffea/ColumnFlow coverage retains its reader-specific meaning.

[PREPARATION_STATUS.json](PREPARATION_STATUS.json) is the preserved initial
source-only checkpoint. Its uncompiled/unvalidated fields and old source hashes
are historical, not the current acceptance state. It is intentionally unchanged.

## Declared workload

[contract.json](contract.json) is semantically identical to the shared
Bamboo/ColumnFlow specification. Its canonical sorted/compact SHA256 is
`da35661aae084986bbdfb0efd4535269c8dc507e95e962000671d4e76fad765e`.
[ContractIdentity.h](ContractIdentity.h) embeds that identity, checked by the
file-only preparer. These constants specify the benchmark, rather than
production-analysis defaults.

Jets require float32 pT > 30 GeV, |eta| < 2.4, jetId bit 4; at least four selected
jets and exactly one selected CSVv2 > .5 tag. Lepton selection follows the original
AGC `oneLepton` strict cuts. Input-order selected pT values are summed sequentially
in double. Shape pT is float32(original pT × float32(1.03)), followed by full
jet/region reselection. Nominal and shape have unit weight. Eight independent
nominal-kinematics weights are
`1 +/- .075 * double(firstFourSelectedNominalPt[index]) / 50`.
No luminosity, cross section or generator weight enters the histograms;
preselection genWeight/sign sums are separate bookkeeping.

The ten histogram keys are `4j1b/nominal`, `4j1b/pt_scale_up` and
`4j1b/btag_var_{0..3}_{up,down}`, each with 25 bins over 50–550 GeV and 27
flow-inclusive sumw/sumw2 cells. Counts export only input, nominal 4j1b and shifted
4j1b. The fixture exercises shape-only acceptance, shape rejection from a new
second tag, strict cut equalities, unordered selected pT and negative analytic
weights in overflow. Standard unsigned event/run/lumi and schema-only phi/mass/
charge fields support actual NanoAODSchema behavior without changing the oracle.
No 4j2b/trijet, ML, resolution RNG, calibrated corrections, weight×shape products
or additional shape variations are computed.

## Implementations

[core.cc](core.cc) uses actual RDFAnalyzerCore `Analyzer`, `Define`, `Filter` and
`SystematicManager` propagation. The shape is registered on Jet_pt; derived
summary/HT and selection masks follow it. A union filter preserves migrations;
histograms consume their corresponding masks. Terminal nominal weight
definitions/mappings reuse nominal kinematics. One nominal selected node serves
nominal plus eight weight histograms; one shifted node serves the shape.

[bare.cc](bare.cc) uses ROOT directly with explicit nominal/shape branches and
the same [compiled physics helpers](Workload.h), without framework link
dependencies. The header reuses original AGC lepton cuts without calling the
full-task summary or trijet computation. Both executables assert one event loop
and separate setup from execute/materialization.

[analysis.py](analysis.py) defaults to stdlib-only contract description. Explicit
`--run --input-list MANIFEST --output FRESH_JSON` builds the independent Numba
graph. All custom physics algorithms are Python/NumPy functions in
[numba_kernels.py](numba_kernels.py); none calls a C++ physics helper from Python.
SystematicManager propagates the pT shift through the summary, HT and acceptance.
Eight terminal nominal weight fields are registered before the final filter.
Explicit `histogram_batch` shares resolved selections and requires the loaded
module's optional capability. Numba result allocation/projection costs belong
to this implementation. The accepted run uses the matching private frontend and
module under `benchmarks/ux_packed_slot_layout_20261107/python-v2/`, with actual
import paths recorded; source fallback does not replace the selected frontend.

[The Coffea worker](../benchmarks/ht_systematics_coffea.py) uses genuine pinned
Coffea 2026.9.0 Runner/ProcessorABC. Its default `--mode describe` imports no array
packages or files. Explicit run mode requires chunks of at least 500k and records
actual coverage; the accepted fixture used one iterative/source worker and
synchronous decompression/interpretation. Bamboo uses its own automatic nuisance
graph, and ColumnFlow its dedicated historical TAF/ChunkedIO worker.

## Reproducing finite acceptance

The finite sequential runbook (local artifact `results/20261107-ht-systematics-preparation/README.md`)
preserves exact source-capture, private compilation, fixture, worker and full
saved-output comparison commands. Its original pending/not-launched prose is
historical preparation context; use the versioned records above for current
status. Choose fresh output paths and preserve existing snapshots/results.

The queue and host gate (local artifact `results/20261107-ht-systematics-preparation/check_gates.py`)
requires both original queues complete and accepted, then observes CPU26/82 at
most 5% nonidle and aggregate up physical non-loopback NIC traffic at most
10 MiB/s over five seconds. The
finite guarded runner (local artifact `results/20261107-ht-systematics-preparation/guarded_run.py`)
defaults to plan-only; explicit execution freezes/guards source identities,
records PID/argv/logs/status, bounds each child and reaps only its owned process
group. Quiet observations do not reserve shared caches, storage or bandwidth.
Nothing in this README queues another run or launches a sustained campaign.

[prepare_inputs.py](prepare_inputs.py) is file-only: it records configs, ordered
URLs, manifest identity, declared entries, source hashes and exact native argv.
It neither opens ROOT files nor launches workers. The native CLI accepts a
controller-provided manifest SHA token, validates its form and exports actual
configured URLs; it does not parse/hash the manifest internally.
[validate_outputs.py](validate_outputs.py) performs complete native comparisons.
Actual input-byte validation is a separate staging/audit step, as performed for
the accepted fixture. Future real files need their own identity verification.

## Alternative future CMake build

The accepted private native compilation reused captured archives and compiled
only these two new translation units. A full CMake build is an alternative for
future integration, **not necessary for the accepted fixture and not queued**.
AGC includes `add_subdirectory(systematics_ht)`; this directory declares
`EXCLUDE_FROM_ALL` targets `rdf-agc-systematics-ht` and
`rdf-agc-systematics-ht-bare`. The opt-in targets remain unchanged. There are no
new public C++ contracts or CMS extension dependencies.

For a later quiet window, the following example uses a fresh private build and
the existing local ONNX payload; verify dependency/compiler/runtime identities
before choosing it. It must not reconfigure a shared campaign build:

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh cmake -S . \
  -B benchmarks/ux_agc_systematics_ht_PRIVATE/build \
  -DCMAKE_BUILD_TYPE=Release -DRDF_ANALYSES=AGC -DBUILD_TESTS=OFF \
  -DRDF_BUILD_EXTENSIONS=OFF -DUSE_CUDA=OFF -DONNXRUNTIME_USE_CUDA=OFF \
  -DONNXRUNTIME_ROOT_DIR=/path/to/onnxruntime-linux-x64-1.24.1
bash benchmarks/vjet_profile_20261029/with_env.sh nice -n 19 taskset -c 83 \
  cmake --build benchmarks/ux_agc_systematics_ht_PRIVATE/build --parallel 1 \
  --target rdf-agc-systematics-ht rdf-agc-systematics-ht-bare
```

These alternative commands have not been executed here. Targets would appear
under the private tree's `analyses/AGC/systematics_ht/` directory. No dependency
installation/download or broad rebuild is implied. Real-file agreement, complete
coverage, frozen runtimes and at least 300 execute seconds per worker remain
required before any sustained performance claim.


## Real local six-file finite acceptance

The independently audited real-six campaign now passes all eleven rows across
seven implementations, with500k/1M/2M array chunk scans. Every row processes
6,426,452events and selects61,260nominal/63,830shifted. Full histogram flows,
signed contents, Sumw2, bookkeeping, input byte/stat identity and exact array
range coverage agree; native graphs run once and all owned groups are reaped.
Independent acceptance (local artifact `results/20261107-ht-systematics-preparation/local-real-queue-v1/independent-audit-v1/ACCEPTANCE.json`).
The six files occupy15.876GB on local XFS after byte-verified rate-limited
staging from NFS. The short worker windows have
provisional kHz/calibration scopes (local artifact `results/20261107-ht-systematics-preparation/local-real-queue-v1/coarse-calibration-v1/README.md`),
not sustained timing acceptance. Actual ROOT-loop phase capture, warm multipass
calibration and>=300seconds per reported worker remain required.

### Running the offline tests

From the AGC checkout, run `python -m unittest discover -s systematics_ht -v`.
The wiring tests use temporary inputs and inert gate files. The parser in
`test_fixtures/handler_clock.py` is a copy of the ROOT 6.40.04 benchmark
handler parser used to check synthetic log records. Production execution still
validates the parser and gate identities recorded in the selected campaign.

Set `RDF_AGC_REPO_ROOT` to a compatible RDFAnalyzerCore checkout to include the
frontend planning test. Tests that exercise a historical ROOT activation
profile or recorded log corpus require those artifacts in the framework
checkout. Discovery reports skips when those optional prerequisites are absent.
