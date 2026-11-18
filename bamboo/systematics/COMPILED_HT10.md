# Generated compiled Bamboo HT10 source candidate

The examples that use the historical environment wrapper require the
[original benchmark environment](../../BENCHMARK_PLAN.md#source-only-checkout).

[COMPILED_SOURCE_READINESS.json](COMPILED_SOURCE_READINESS.json) records8 passing
stdlib guards at nice19 CPU83. The new runner's default build/run plans import
neither Bamboo nor ROOT. That source-only checkpoint preceded the later
private native fixture acceptance (local artifact `results/20261107-ht-systematics-preparation/compiled-bamboo-v1/README.md`):
actual serial compilation and a separate already-built15-event process now match
all ten histograms/counts/bookkeeping across six independent implementations and
the fixture oracle, in one ROOT event loop. Sustained/timing acceptance remains
false. The frozen original source-only record remains historical evidence.
Existing canonical contracts, fixture, dataframe analysis, compiled minimal
adapter and queue/helper inventories were not edited by this implementation.

## Actual backend and scope

[compiled_analysis.py](compiled_analysis.py) imports the current dataframe
analysis's `define_plot()` when explicitly building. The actual pinned Bamboo1.1.0
`FullyCompiledBackend` generates every selection, weight, pT variation, HT
expression and all10 histogram actions. No custom C++ analysis kernel substitutes
for those expressions. This also picks up the explicit nominal unit weight in
the lepton selection, required to avoid the pinned backend's implicit-unit-weight
parent lookup failure; it preserves unit histogram normalization.

[compiled_backend_ht.py](compiled_backend_ht.py) inherits the accepted nominal
compiled adapter's initializer/CMake compatibility hooks. It overrides only
bookkeeping, export-template selection and the build report, bypassing the
nominal adapter's single-slice `buildGraph`. Actual Bamboo still emits/compiles
the graph. Three native Counts cover input, nominal accepted and shifted
accepted events; double generator sums/sign sums attach before selection.
All five lazy scalar handles join the same native graph as the10 histograms.

[compiled_ht10_main.cc](compiled_ht10_main.cc) derives from the archived nominal
executor template and performs only scalar/output instrumentation. It checks
one event loop, exactly10 uniquely named histograms, expected25-bin50–550GeV
axes, and serializes all27 cells per slice including flows/sumw2. A generated
name map avoids depending on the backend's variation iteration order. The
common contract hash is embedded in generated code. The physical HT10 contract
and JSON interchange remain unchanged.

The PyPI release omits compiled-backend templates; the adapter reuses the
existing archived v1.1.0 CMake/FindFilesystem sources. It retains the existing
TFile/Snapshot API compatibility fixes and header initialization hook. A new
basename adapter moves the generated `compiled_ht10_main.cc` to `main.cc`, as
required by upstream CMake. Build parallelism stays1. Compile commands and
CMakeCache are exported and hashed. External package files stay unchanged;
base template attributes are overridden in this process only.

## Artifact and clock boundaries

- `--stage build --execute`: create a fresh private build, report compiler CPU
  time/build wall time/lifetime maximum single-child RSS, save generated source,
  compile commands/cache and executable hashes. Compilation does not establish
  physics correctness. CMake/native helper output follows the existing backend;
  an outer guarded runner should retain its complete stdout/stderr.
- `--stage run --execute`: verify existing source/template/generated-file/
  executable identities and resolved DT_NEEDED paths/content before execution;
  recheck them afterward. Reuses the executable without importing Bamboo/ROOT
  into the Python controller or compiling another graph.
- `native_setup_s` measures native chain/graph setup; `native_execute_s` measures
  `RunGraphs` including native action finalization. Export happens afterward.
  `setup_s` is Python prelaunch time (includes build only for explicit build-run),
  and `worker_execute_and_export_s` includes the entire native subprocess. These
  are distinct measurements; do not add overlapping fields or compare them as
  interchangeable benchmark clocks.
- Resolved startup-library hashing is not actual loaded-map or later `dlopen`
  proof. Dataset identity is the declared ordered manifest; independent actual
  byte/hash/entry preflight remains required before real-data comparisons.
- Inputs are local only, matching the existing nominal standalone executor's
  filesystem checks. This extension makes no remote-input/backend claim.

[compiled_readiness.py](compiled_readiness.py) reuses the full count/histogram/
bookkeeping comparator, validates compiled native clocks/one loop and matching
ordered input identity. It requires a recognized independent reference and
never accepts timing. A direct core result and the accepted Bamboo dataframe
result should both be compared after the first15-event replay.

## Freeze inventory and deferred argv

Freeze these six new code files plus this source-readiness record:

```
compiled_analysis.py
compiled_backend_ht.py
compiled_support.py
compiled_readiness.py
compiled_ht10_main.cc
test_compiled_source.py
COMPILED_SOURCE_READINESS.json
```

Preserve their relative directory beside the current `analysis.py`, `contract.py`
and `readiness.py`. Retain parent `bamboo/compiled_backend.py` and
`bamboo/compiled/upstream_v1_1_0/{CMakeLists.txt,FindFilesystem.cmake}`. Copying the
existing small archived template directory/license together is simplest.
The actual build manifest hashes the specific imported graph/helper/template
sources; any earlier borrowed-source observation in source readiness is a
snapshot, not a guarantee that later root-owned fixes are already captured.

Wait for the current native/core/Numba/Coffea/Bamboo/ColumnFlow15-event correctness
sequence to finish and the root's CPU/NIC gates to release the node. The following
are exact future commands, **not commands executed for this acceptance**. Set
`HT10_COMPILED_SOURCE` to the frozen `bamboo/systematics` directory and
`HT10_COMPILED_OUT` to a newly created empty private output directory. Reuse the
same accepted15-event fixture manifest and independent reference JSON:

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  env ROOT_INCLUDE_PATH=/cvmfs/sft.cern.ch/lcg/releases/Boost/1.88.0-7f2c3/x86_64-el9-gcc11-opt/include \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 CMAKE_BUILD_PARALLEL_LEVEL=1 \
  nice -n 19 taskset -c 82 /tmp/rdf-bamboo-env-20261106/bin/python -B \
  "$HT10_COMPILED_SOURCE/compiled_analysis.py" --stage build --execute \
  --input-list "$HT10_FIXTURE_MANIFEST" --build-dir "$HT10_COMPILED_OUT/build" \
  --output "$HT10_COMPILED_OUT/build-report.json"

bash benchmarks/vjet_profile_20261029/with_env.sh \
  env ROOT_INCLUDE_PATH=/cvmfs/sft.cern.ch/lcg/releases/Boost/1.88.0-7f2c3/x86_64-el9-gcc11-opt/include \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  nice -n 19 taskset -c 82 /tmp/rdf-bamboo-env-20261106/bin/python -B \
  "$HT10_COMPILED_SOURCE/compiled_analysis.py" --stage run --execute \
  --input-list "$HT10_FIXTURE_MANIFEST" --build-dir "$HT10_COMPILED_OUT/build" \
  --output "$HT10_COMPILED_OUT/result.json"

python -B "$HT10_COMPILED_SOURCE/compiled_readiness.py" \
  --candidate "$HT10_COMPILED_OUT/result.json" --reference "$HT10_CORE_REFERENCE" \
  --output "$HT10_COMPILED_OUT/core-comparison.json"
```

Drop `--execute` to print a plan with no native imports/compilers/workers. A
second already-built process replay must use fresh result/log filenames and the
same build manifest. After complete fixture equality, inspect actual generated
branches to confirm weight-only reuse and shape-dependent acceptance. Then
validate real smoke/six-file tiers before matched sustained timing. The fixture
correctness run itself supplies no production-throughput measurement.
