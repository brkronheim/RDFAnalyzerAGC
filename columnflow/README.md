# ColumnFlow AGC comparison adapter

The historical commands require [local campaign artifacts](../BENCHMARK_PLAN.md#source-only-checkout)
and run from the RDFAnalyzerCore checkout root.

Updated 2026-11-06. Source/runtime preflight, the C1 TAF replay diagnostic, and
the **genuine persisted local ColumnFlow task chain** are implemented and pass
minimal-HT correctness gates. The historical project remains unchanged.
Controlled competitive timing is on hold while the shared host is busy.

## What actually runs

`freeze_reference.py` checks all five repository commits and tracked-source
cleanliness, then archives the project, its ColumnFlow/AGC gitlinks and nested
LAW/Order gitlinks. Source identities and tar checksums are in
the source lock (local artifact `results/20261106-columnflow-preflight/reference/manifest.json`).
`restore_reference.py` verifies those hashes before restoring independent trees.
No upstream `setup.sh` or sandbox setup script is executed.

`run_local.py preflight` imports the original config and its selectors/producers,
constructs a real `cf.SelectEvents(branch=0, workflow="local")`, and records its
declared requirement families. It does **not** resolve LFNs or call the task's
`requires`, `output`, `complete`, or `run` methods. `run_local.py help` invokes the
real LAW CLI using the fully qualified task class, without requiring a prebuilt
LAW index. Thus this proves import/CLI/task construction, not pipeline execution.

`run_local.py smoke` uses ColumnFlow's actual `ChunkedIOHandler`, decorated
`Selector`/`Producer`, dependency calls, `SelectionResult`, and framework object
collection materialization. `minimal_overlay.py` reuses the original electron
and muon selectors. Its explicit minimal-contract changes are:

- jets retain original input order and tags require strictly `btagCSVV2 > 0.5`;
- the final region requires exactly one tagged jet, at least four jets and
  exactly one accepted electron or muon;
- HT sums selected jet pT as float64, without trijet, ML or normalization work;
- one 25-bin HT histogram covers 50–550 GeV, unit weights, under/overflow and
  variances; all-input genWeight and sign sums are exported separately.

The original project remains unchanged: its broader selector accepts at least
one tag, sorts objects, and its full producers do additional work. This adapter
uses no event-physics code from the Coffea benchmark. It imports the shared
comparison/input helpers to preserve existing tolerances and input validation.
The actual hist filling in this diagnostic uses `hist`. The separate persisted
workflow below runs the original `CreateHistograms` task; the two scopes are
reported separately.

## Resource and environment contract

`local-law.cfg` inherits the original configuration but requests 500,000-event
chunks and one reader-pool thread, disables proxy enforcement and sets remote
filesystem/source lists to explicit `None`. LAW interprets an empty CSV option
as `['']`, which can initialize the default WLCG filesystem; an empty string is
therefore insufficient. Syntactically valid HTCondor/Slurm flavor values are
required during parameter parsing even for local tasks. They do not submit jobs.
The original sandbox identity is retained for task construction and never run.

The TAF replay additionally bounds the Uproot file source to one worker and uses
`TrivialExecutor` for decompression/interpretation. BLAS/OpenMP/Numba thread
variables are set to one. No remote discovery, credential acquisition, scheduler
daemon, Condor/Slurm submission, data modification or production-environment
installation is performed.

The independent `/tmp/rdf-columnflow-env-v1` uses Python 3.11.9. The original
ColumnFlow requirements pin Awkward 2.4.6, Uproot 5.1.2, PyArrow 13.0.0,
dask-awkward 2023.10.1 and Coffea 2023.10.0rc1 (actual commit
`5f7651aff69cf4fb19e5c7cbcb18be5fe9c89a91`). Its project adds XGBoost 1.7.6.
The old stack's unbounded transitives need explicit compatibility constraints:

- historical Coffea requires NumPy `<1.26`; NumPy 1.25.2 is used with Numba
  0.59.1 and SciPy 1.11.4;
- current Dask fails importing the pinned dask-awkward's
  `DataFrameTreeReduction`; Dask 2023.10.1 and dask-histogram 2023.10.0 work.

These are declared compatibility choices, not an inferred original lock.
Resolved packages, direct source URLs, interpreter identity, loaded-library
hashes and `pip check` are archived. The entire 1.1 GB venv is not archived;
source restoration was checked independently, not binary relocation of the venv.

## Reproduce locally

Start with the five source archives and their lock manifest. The commands
use a fresh Python 3.11 environment and keep the runtime and build dependencies
separate. The installer verifies the Coffea archive, restores the pinned LAW
and Order sources, builds their wheels in a disposable directory, installs the
[recorded runtime versions](requirements-py311.lock), and runs `pip check`.
Configure the package index or an offline wheelhouse through pip's environment
options.

```bash
CF_WORK=$(mktemp -d)
CF_LOCK=/path/to/columnflow-source-lock
CF_COFFEA="$CF_WORK/coffea-5f7651aff69cf4fb19e5c7cbcb18be5fe9c89a91.tar.gz"
curl --fail --location \
  https://codeload.github.com/CoffeaTeam/coffea/tar.gz/5f7651aff69cf4fb19e5c7cbcb18be5fe9c89a91 \
  --output "$CF_COFFEA"
python3.11 analyses/AGC/columnflow/setup_environment.py \
  --lock "$CF_LOCK" --coffea-archive "$CF_COFFEA" --output "$CF_WORK/venv"
python3 analyses/AGC/columnflow/restore_reference.py \
  --lock "$CF_LOCK" --output "$CF_WORK/reference"

python3 analyses/AGC/columnflow/run_local.py \
  --reference "$CF_WORK/reference" --python "$CF_WORK/venv/bin/python" \
  --work "$CF_WORK/probe" preflight --output "$CF_WORK/preflight.json"

python3 analyses/AGC/columnflow/systematics/run_array_tests.py \
  --lock "$CF_LOCK" --reference "$CF_WORK/reference" \
  --python "$CF_WORK/venv/bin/python" --work "$CF_WORK/array-tests"
```

For a matched local timing run use
[`framework_compare.py`](../benchmarks/framework_compare.py) with the same
input manifest and accepted oracle for every backend. Pass the isolated
framework CMake build with `--build-directory`, the pinned interpreter with
`--columnflow-python`, and its restored source tree with
`--columnflow-reference`. Run the TAF and persisted workflow rows independently
with `--backends columnflow-taf columnflow-workflow` alongside the selected
controls. Use `--smoke` for short readiness timings.

For the supplied six local files, use the same runner and:

```bash
smoke \
  --input-list analyses/AGC/results/20261105-simple-pocket-six/inputs.json \
  --oracle analyses/AGC/results/20261105-simple-pocket-six/results.json \
  --output /tmp/rdf-columnflow-six-new.json
```

`smoke` accepts one local `--input` instead of `--input-list`. It rejects remote
inputs and chunk requests below 500k. By default it checks manifest identity against the oracle and local file bytes;
full input hashing belongs to campaign preflight. The explicit
`--verify-input-sha256` option enables the old standalone checksum/branch
preflight. It applies unchanged shared tolerances (`rtol=1e-10`,
`atol=1e-8`). CLI probe timeouts are bounded to 300 seconds; larger future jobs
need a separately declared limit. No inference/model-training benchmark is
implemented by this minimal adapter.

## Accepted and remaining work

Evidence and failures (local artifact `results/20261106-columnflow-preflight/README.md`)
include successful source restore, runtime/CLI construction, two synthetic
boundary/chunk-invariance tests, 36,651-event smoke and six-file correctness.
The six-file TAF replay matches the native oracle for **6,426,452 input events,
61,260 selected events**, all histogram payloads and bookkeeping; 500k requests
produce 16 actual chunks. No kHz is reported because these concurrent
correctness probes are not controlled competitive timing runs.

The real persisted workflow now passes smoke, six-file, and synthetic boundary
validation. See the readiness evidence (local artifact `results/20261106-columnflow-ready-v1/README.md`).
The six-file chain matches 6,426,452 input and 61,260 selected events, all 27 HT
flow bins and variances, and all-input generator-weight/sign sums.

## Persisted local workflow

```bash
python3 analyses/AGC/columnflow/run_local.py \
  --reference /tmp/rdf-columnflow-reference-v1 \
  --python /tmp/rdf-columnflow-env-v1/bin/python \
  --work /tmp/rdf-columnflow-fresh-work workflow \
  --input-list analyses/AGC/results/20261105-simple-pocket-six/inputs.json \
  --oracle analyses/AGC/results/20261106-columnflow-preflight/six-oracle.json \
  --output /tmp/rdf-columnflow-workflow.json --chunksize 500000
```

This command needs local multiprocessing IPC for Luigi's Manager. A restricted
sandbox may block its local socket; no network scheduler or remote submission
is involved. Do not run competitive measurements until the user lifts the
shared-host timing hold.

`workflow_overlay.py` copies the original analysis configuration in memory and
maps the supplied files through the original `GetDatasetLFNs` hook and local
filesystem. It registers an identity calibrator that persists unchanged
`genWeight`, the matched minimal selector, and the existing minimal HT producer.
It sets unit histogram weights, one category/process, the 25-bin HT schema, and
only the needed reduced columns. The identity calibration is explicit additional
persistence work; it does not apply a new physical correction.

`persisted_workflow.py` submits the original task classes to an in-process local
Luigi scheduler, one worker, stage by stage:
`GetDatasetLFNs → CalibrateEvents → SelectEvents → ReduceEvents →
MergeReductionStats → MergeReducedEvents → ProduceColumns → CreateHistograms`.
Original `run`, `requires`, `output`, reduction and merge implementations are
preserved. A resource-only shared I/O adapter bounds chunks, reader pool, Uproot
reader threads and decompression/interpretation; task sandbox class attributes
are cleared in this isolated worker because its pinned environment is already
active. It never invokes upstream environment setup.

Each stage must produce complete targets. Fresh stores reject prior products
and unexpectedly cached stages. `--reuse` is a separate cache-hit scenario,
requires a matching input/adapter/chunk identity marker, and must never be
reported as fresh processing throughput. Task start/success events, original
source hashes, loaded modules, package versions, actual chunk boundaries,
verified I/O configuration, persisted product sizes/hashes and intermediate
Parquet bytes are exported.

`setup_s` measures imports/configuration. `execute_s` covers all local scheduler
builds through final persisted histograms, including repeated ROOT reads and
Parquet writes/reads/merges. `timing.workflow_wall_s` includes setup plus this
execution interval; all verification and optional input hashing are outside it.
The TAF replay's `execute_s` covers only its ROOT-to-histogram loop. Neither
metric is interchangeable with a single-loop RDF kernel time. External process
wall time includes startup and verification/export, and must be shown separately.
Only input events count once in any whole-workflow kHz denominator.

Still open: controlled serial 500k/1M/2M scans after the hold; a wholly
zero-selected dataset (the mixed fixture includes a zero-selected file);
remote CERN transport for persisted tasks; trijet, dependency-aware systematics,
ML, ATLAS and distributed scale. No AGC v2 integrated parity is claimed here.
