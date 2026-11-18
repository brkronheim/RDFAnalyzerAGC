# Analysis Grand Challenge comparison

This repository contains the source, contracts and comparison harnesses for a
matched histogram-processing subset of the
[IRIS-HEP Analysis Grand Challenge](https://iris-hep.org/projects/agc.html)
CMS Open Data task 2 (v2.0.0).

- For a fresh checkout, start with [Build and run](#build-and-run) and the
  [source-only checkout guide](BENCHMARK_PLAN.md#source-only-checkout).
- For dataset manifests and input preparation, see [Datasets](DATASETS.md).
- For the recorded comparisons and their limits, see the
  [benchmark report](PERFORMANCE_REPORT.md). Dated references under
  `results/` refer to historical local evidence outside the source export.

The [sustained systematic campaign](SUSTAINED_SYSTEMATICS.md) provides a `screen`
launcher for nominal, weight-only, shape-only and combined comparisons with
event-loop ML, one-million-event Coffea chunks and a five-minute execution gate.
The [Numba return-layout experiment](NUMBA_LAYOUT_EXPERIMENT.md) investigates
recurring container-return allocation/copy costs with opt-in scalar/split graphs
and an independent sustained comparison.

The native C++ RDFAnalyzerCore, Python/Numba
RDFAnalyzerCore, bare-RDF control and modern Coffea adapter use the same input
file and histogram contract.
The [Bamboo and ColumnFlow comparison plan](FRAMEWORK_COMPARISON_PLAN.md)
tracks the requested additional frameworks, matched physics and full workflow
comparisons, environment pins and acceptance gates. [Bamboo's dataframe adapter](bamboo/README.md)
and [ColumnFlow's TAF replay](columnflow/README.md) match the minimal HT smoke
and six-file reference. The sustained minimal-HT comparison now includes Bamboo's
dataframe and compiled backends, ColumnFlow TAF replay and its real persisted
local task workflow: all 33 workers pass the common output and five-minute
execution gates. See the [accepted comparison and limits](PERFORMANCE_REPORT.md#sustained-minimal-ht-framework-comparison-2026-11-06).
These adapters have not yet been ported to the complex systematic/ML workloads;
the persisted ColumnFlow row includes materialization and task-stage work.
New [HT-only systematic candidates](systematics_ht/README.md) extend the comparison
to one pT shape with reselection and eight analytic weight slices, with dedicated
native/bare, Python/Numba, Coffea, Bamboo dataframe/generated-compiled and
ColumnFlow sources. All seven pass the shared15event oracle and30event replay;
the finite coordinator passes90event/six-copy integration across eleven rows,
including500k/1M/2M array chunks. The real local six-file campaign also passes
all eleven rows:6,426,452input events,61,260nominal and63,830shifted selections,
complete outputs, range coverage, identities and owned cleanup. The historical
local checkpoint
`results/20261107-ht-systematics-preparation/CURRENT_STATUS.md` records the
separate sustained-duration and independent phase-clock gates.
These controls are distinct from accepted nominal timings and integrated ML.
ColumnFlow starts from its existing AGC project; the
[pinned reference and v2 gap audit](COLUMNFLOW_REFERENCE_AUDIT.md) records what
can be reused and what must be adapted, including its unfinished ML producer.
The [systematic coverage and wiring](SYSTEMATICS.md) distinguishes automatic
dependency propagation from explicitly booked weight/final-observable slices.
The [additional I/O and CPU-scaling comparisons](ADDITIONAL_BENCHMARKS.md) use
the upstream branch recipes and equal 1/2/4/8-core processing budgets.
The [graph and ML-overhead experiments](GRAPH_EXPERIMENTS.md) compare bundled,
split and hoisted reconstruction; grouped models; output sinks; and packed inputs.

A separate [ML inference benchmark](ML_BENCHMARK.md) evaluates the supplied v2
jet-assignment models through RDFAnalyzerCore's C++ and Python BDTManager paths
and Coffea/XGBoost, using exact upstream feature rows and both event-parity folds.
Streaming canonical preparation now covers all six real ttbar files: 136,365
selected events and 7,587,132 permutation rows, without repeating physics events.

The [integrated ML comparison](integrated/README.md) also starts from original
NanoAOD: independent C++ and Numba features feed the existing core BDT manager
inside the event loop. Nominal and two object-shift states, normalization and
eight correctionlib weight slices are validated on all six files. A real
released PocketCoffea Configurator/BaseProcessor/HistManager implementation and
a plain legacy-Coffea control are included. Common64 precision is explicit;
the original32 audit records one changed winner rather than claiming exact parity.

In the companion RDFAnalyzerCore checkout, `docs/AGC_DEVELOPMENT_LOG.md` is
the local development record. Its `docs/PYTHON_AUTHORING.md` covers worker
sessions, inspection and persistent histograms. Its
`docs/PYTHON_INSTALLATION.md` covers ABI preflight and the suite runner.
The optional CMS checkout's `extensions/cms/docs/PYTHON_AUTHORING.md` covers
typed settings for native correction managers.

The [ATLAS HZZ benchmark](atlas/README.md) is also implemented in native C++,
Python/Numba, Coffea and bare RDF. All twelve supplied files passed checksum
and histogram validation in the recorded comparison. Pass your local directory
with `atlas/compare.py --inputs`. Its
direct-TTree comparison includes normalization, negative weights, mass/weight
variations and an ATLAS-specific Coffea chunk scan. The documented common
float64 kinematic contract avoids float32 coordinate-rounding bin migrations;
ServiceX extraction and statistical fits remain separate work.

The task is pinned to upstream
[v2.0.0](https://github.com/iris-hep/analysis-grand-challenge/tree/c37bf595519089fb1f20272721c705a20cd34d24),
commit `c37bf595519089fb1f20272721c705a20cd34d24`. The
[reference manifest](agc-reference.json) lists included/excluded features and
arithmetic choices. The local adapter uses Coffea 2026.9.0 and implements the matched subset;
it does not execute the upstream notebook.
Upstream timings and differently configured pipelines are not used as speed
comparisons. The [ROOT AGC implementation](https://github.com/root-project/analysis-grand-challenge)
is another reference; the bare-RDF control here shares the local compiled
physics functions to measure framework overhead with identical algorithms.

The v2 selections require lepton and jet pT above 30 GeV, lepton eta/ID/impact
parameter/isolation cuts, and jet eta and tight-lepton-veto ID. The processor
uses the jet ID bit `(jetId & 4) != 0`; prose describing `jetId == 6` is less
general. Float32 selection boundaries match the input columns. The pinned
version documentation still contains WIP labels. Use the executable release
behavior as the reference. The historical local directory
`results/20261104-v1.4.0/` contains the earlier v1.4.0 measurements.

## Layout

- `src/analysis.cc`: executable, native/bare graphs, histogram contract and metrics.
- `src/AgcWorkload.h`: selected jets, regions and highest-pT tagged trijet reconstruction.
- `python/analysis.py`: Python graph using the typed frontend.
- `python/kernels.py`: pure Python/NumPy kernels compiled by Numba; no custom C++ helpers are called.
- `benchmarks/agc_compare.py`: synthetic fixture, iterative/Futures Coffea adapters, matched thread/worker timing and numerical comparison.
- `benchmarks/parallel_scan.py`: equal CPU-budget IMT/Futures scans, chunk-size sweep and process-tree resource measurements.
- `benchmarks/python_warm_scan.py`: repeated-graph diagnostic for Python startup amortization and Numba signature reuse.
- `io/`, `src/io.cc`: exact upstream branch recipes, payload reductions and four-front-end comparisons.
- `benchmarks/phase_hooks.cc`: optional diagnostic ROOT JIT/run timers.
- `src/inference.cc`, `python/inference.py`: C++/Python graphs using core BDTManager.
- `src/inference_kernel.cc`, `benchmarks/ml_kernel_compare.py`: separate preloaded-matrix evaluator diagnostic, using the same compiled FastForest objects and XGBoost models.
- `benchmarks/prepare_ml.py`, `benchmarks/prepare_ml_stream.py`, `benchmarks/ml_compare.py`: eager/streaming canonical preparation and inference comparison.
- `integrated/`: original-event ML, systematic propagation, modern/legacy/Pocket adapters and row audits.
- `simple/`: minimal nominal AGC4j1b HT C++/Numba/Coffea/Pocket authoring comparison.
- `benchmarks/run_suite.py`: environment-checked matrix planning/execution.
- `benchmarks/session_compare.py`, `benchmarks/partition_compare.py`: disjoint reuse, local partition/retry and reduction experiments.
- `atlas/`: independent HZZ C++/Numba/Coffea frontends, pinned upstream oracle and comparison runner.
- `tests/test_compare.py`: failed-comparison detection for flows, variances and selection.
- `tests/test_workload.cc`: boundary selections and reconstruction equivalence to the original vector algorithm.

AGC is a separate source checkout. Place it at `analyses/AGC` inside
RDFAnalyzerCore before configuring CMake. Commands below run from the framework
root. Put generated ROOT inputs and run directories outside both source trees.

Verified larger input sets, endpoint checks and copying instructions are in
[Datasets and next comparisons](DATASETS.md).

## Build and run

Use a compatible RDFAnalyzerCore checkout with its documented ROOT environment.
From the framework root, configure and build the native workload.

```bash
cmake -S . -B build -DRDF_ANALYSES=AGC
cmake --build build --target rdf-agc-benchmark -j4
```

The explicit target is excluded from ordinary `all` builds. It does not require
the CMS extension: this task uses simplified uncertainty prescriptions rather than
the CMS calibration stack. A generic core-only build can run it as well.

Create a benchmark environment for the pinned Python 3.12 dependencies. The
RDF Python backend also needs ROOT and the native bindings built for the
interpreter passed to `--rdf-python`. Use that interpreter in the matching
ROOT environment.

```bash
AGC_WORK=$(mktemp -d)
python3.12 -m venv "$AGC_WORK/venv"
AGC_COFFEA_PYTHON="$AGC_WORK/venv/bin/python"
"$AGC_COFFEA_PYTHON" -m pip install -r analyses/AGC/requirements-modern-py312.lock
```

Run the native and Coffea comparison with synthetic input. Add
`--input /path/to/local-agc.root` for a local ROOT file. To include the RDF
Python backend, add `python` to `--backends` and pass
`--rdf-python /path/to/framework-python`.

```bash
"$AGC_COFFEA_PYTHON" analyses/AGC/benchmarks/agc_compare.py run \
  --backends bare core coffea \
  --output "$AGC_WORK/comparison" \
  --coffea-python "$AGC_COFFEA_PYTHON" \
  --repeats 3
```

All timed Coffea runners default to **500,000 requested events per chunk**.
Use `--chunksize` to override this; reported actual chunks can differ because
the Runner balances file partitions. Default chunk scans use 500k/1M/2M.

Choose available CPUs. By default the comparison uses one native
thread and one Coffea iterative worker. `--threads N --cpu CPU_LIST` uses N
RDF threads and N Coffea Futures workers on the same affinity; allocate N
distinct physical cores. `--coffea-executor futures` also measures one-worker
Futures startup. The dedicated scaling scan checks physical-core topology. Python imports the rebuilt native module
from `build/python`; `--rdf-python` must match its Python ABI and have Numba/CFFI.
Runs reverse backend order on alternating
repetitions. A fresh output directory is required. Without `--input`, the harness
generates 100,000 deterministic schema-compatible events and labels them
**synthetic**; those do not establish real-data or production performance.

A small official sample is entry 5 in `ttbar.nominal.files` of the pinned
`analyses/cms-open-data-ttbar/nanoaod_inputs.json`: the file ending
`ext3-v1_00000_0005.root`, containing 36,651 events. Record its public URL with
`--input-origin`. Download once before timing, using the site's trusted grid
CA directory when needed; the harness hashes the local bytes. All backends
then use those same bytes. Local Coffea reads explicitly use Uproot's
`MultithreadedFileSource` with one worker; the site's default asynchronous
filesystem source stalled during validation.

Optional phase attribution:

```bash
g++ -O2 -std=c++17 -shared -fPIC \
  analyses/AGC/benchmarks/phase_hooks.cc -ldl -o "$AGC_WORK/agc-phase-hooks.so"
# Add --phase-hooks "$AGC_WORK/agc-phase-hooks.so" to the run command.
```

The timers interpose matching ROOT RLoopManager symbols only in the benchmark
children. They are diagnostic, version-sensitive, and never installed into ROOT
or production. Preserve uninstrumented comparisons for performance conclusions.

## Campaign inputs and environments

Use `--help` on a case driver for its required paths. Supply the pinned AGC
reference checkout with `--reference` and prepared inference assets with
`--models` where requested. The ttbar campaign accepts the local data directory
via `--local-dir`. The framework comparison takes explicit interpreter paths
for selected legacy Coffea/PocketCoffea, Bamboo and ColumnFlow backends. It also
takes a restored `--columnflow-reference` for ColumnFlow and an optional
`--bootstrap` directory to freeze with the runtime. The parallel comparison
requires an explicit `--cpus` list. Use `--reserved-cpus` to exclude cores
reserved on the benchmark host.

`run_suite.py plan` writes a command manifest without opening inputs or
starting workers. For sustained integrated systematics, run the launcher from
an activated, ABI-matched ROOT environment with a fresh output directory.

```bash
RDF_AGC_PYTHON=/path/to/framework-python \
  bash analyses/AGC/benchmarks/run_systematics.sh \
  --output "$AGC_WORK/systematics" --input-list /path/to/inputs.json \
  --reference /path/to/agc-v2.0.0 --models /path/to/prepared-models
```

The campaign-specific HT staging and replay tools require their reviewed gate
bundles and host admission settings. When invoking a detached staging source
capture, pass its reviewed bundle with `--preparation`.

## Output and interpretation

`results.json` records sources, executable/input hashes, ROOT and Python package
versions, current framework commit/diff, CPU/wall time, peak RSS and raw results.
Each run keeps its exact command, native configuration and stdout/stderr.
The comparison checks 20 histogram slices, including underflow/overflow and
sumw2, input counts and per-region nominal/shifted counts. Native graphs must
execute exactly one event loop. Comparison failures make the suite fail.
Python records import and Numba compilation costs separately. Cold worker
latency includes compilation; native C++ compilation happens before timing.
Do not interpret cold startup as steady-state kernel throughput. The Python
frontend caches each kernel/signature in process and preserves its native
owners. It uses native vector projections to avoid separate JIT kernels for
extracting every result/weight element.

Measure reuse with a fresh Python process and subsequent graphs in that process:

```bash
mkdir -p "$AGC_WORK/warm"
/path/to/framework-python analyses/AGC/python/analysis.py \
  --input /path/to/local-agc.root --output "$AGC_WORK/warm/result.json" \
  --repeat-in-process 3
```

Each graph must produce identical output; `warm_runs` records setup, execution,
CPU deltas and compilation/cache statistics. These are persistent-process
measurements, not fresh-worker startup times. Run in the same ROOT environment
and set the same CPU affinity/thread environment for timing comparisons.

For an alternating native A/B test, freeze the old executable before rebuilding,
then select `--backends core-baseline core --baseline-executable /path/to/old-exe`.
Both executables must implement the same output contract. The harness records
their hashes and checks output agreement before accepting the comparison.

Nominal normalization is unity. Stochastic resolution changes, alternative
generator samples, W+jets-specific weights, ServiceX, statistical inference,
distributed execution and PocketCoffea are not included in the event-processing
comparison. ML inference is measured separately on canonical upstream feature
rows; the event-processing comparison runs with ML disabled. Both native backends
use the same typed ROOT TH1D actions; this does not compare NDHistogramManager
storage against Hist. Core retains its normal counting/provenance lifecycle.
Do not generalize a small-file startup result to large distributed campaigns.

For slower cases, identify setup/JIT, input, reconstruction, histogram or
reduction costs before changing code. Freeze baseline executables and configs,
alternate A/B order, and require output agreement. The initial investigation
identified unnecessary inferred-type histogram JIT and small mask-union JIT;
compiled histogram types and compiled small unions address those costs.

Run contract tests with:

```bash
"$AGC_COFFEA_PYTHON" -m unittest discover -s analyses/AGC/tests -v
cmake --build build --target testAgcWorkload -j4
ctest --test-dir build -R 'Agc(Workload|ComparisonContract)Test' --output-on-failure
```

For Python test discovery from a standalone AGC checkout, run
`python -m unittest discover -s tests -v` from the AGC root. Set
`RDF_AGC_REPO_ROOT` to the companion framework checkout to include the
frontend-freezing integration test. The integrated Coffea reduction test
requires Coffea. Run the legacy bookkeeping tests with the environment from
`requirements-pocket-py311.lock`.

Detailed measurements and limits are collected in [the benchmark report](PERFORMANCE_REPORT.md).
The historical local six-file summary `results/20261104-ttbar-complete-summary.md`
reports whole-process and execution throughput in **kHz**, including the Coffea chunk scan.
The [campaign plan](BENCHMARK_PLAN.md) provides runnable six-file local/CERN tests,
copy/checksum validation, the ATLAS HZZ port specification and remaining AGC comparisons.

## Attribution

The analysis definitions and benchmark idea come from IRIS-HEP AGC. See its
[documentation](https://agc.readthedocs.io/en/latest/) and
[recommended citations](https://agc.readthedocs.io/en/latest/#more-information-references).
The local implementations are adapted for matched arithmetic, unit normalization
and a restricted deterministic workload. The upstream license is reproduced
in [NOTICE](NOTICE).

Original benchmark code is available under the [MIT License](LICENSE).
The [third-party notices](NOTICE) identify upstream adaptations and their terms.
