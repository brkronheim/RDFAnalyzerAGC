# Bamboo AGC adapter and isolated runtime

The examples that use the historical environment wrapper require the
[original benchmark environment](../BENCHMARK_PLAN.md#source-only-checkout).

Updated: 2026-11-06. B0 now has an installed, pinned runtime/native feature
probe. The B1 **dataframe and compiled** minimal HT adapters are implemented.
Both execute real Bamboo physics and have smoke, six-file and threshold-fixture
correctness gates. Controlled competitive timing belongs to the common campaign;
`bambooRun` orchestration, systematics, trijet reconstruction, inference and ATLAS
remain subsequent work.

This is actual Bamboo object expressions, selections and `Plot.make1D`, not a
renamed bare-RDF implementation. Python builds Bamboo's graph; its native RDF
nodes execute the event physics. Input/selected counts and two scalar generator
bookkeeping sums use native RDF actions on that same graph, matching the other
minimal adapters' action contract. This is an analysis execution comparison,
not the complete Bamboo task/plotting/merging workflow. No custom C++ physics
helper is shared with RDFAnalyzerCore or its Python/Numba implementation.

## Version and installation evidence

- PyPI package `bamboo-hep==1.1.0`, the latest release listed by the successful
  package-index query during this work. The similarly named `bamboo` package is
  unrelated. Official release tag `v1.1.0` resolves to commit
  `20c01999681cea0d6561c1c540271c130453e8c9`.
- Unmodified source archive SHA-256:
  `11f79c7f6fbbda9774c2a8212d028cb84fd8cd7ea644bf0c2c44efebf08c3531`.
  The archive, index/tag queries, install reports and actual CLI help are saved
  in the probe evidence (local artifact `results/20261106-bamboo-probe/`).
- New virtual environment `/tmp/rdf-bamboo-env-20261106`; Python 3.12.11,
  ROOT 6.40.04, GCC 11.5.0, Boost 1.88.0 from existing read-only CVMFS packages.
  The compiler and CMake actually found in PATH, Python base prefix, installed
  package lock, all Bamboo file hashes and principal ROOT library hashes are
  in `probe.json` (local artifact `results/20261106-bamboo-probe/probe.json`).
  This does not vendor the complete CVMFS runtime or lock every OS library.
  The Bamboo package, its native libraries, distribution metadata and authoring/
  validation sources are copied into the probe's `runtime/` and `source/` trees.
  A relocated native probe (local artifact `results/20261106-bamboo-probe/probe-frozen.json`)
  and edge replay (local artifact `results/20261106-bamboo-edges/comparison-frozen.json`)
  also pass using that frozen Bamboo copy and the locked dependency environment.
- Official repository HEAD at probe time was
  `ce07bd52afa6ddd7fd7d1aa3a36a6ffd90ad36c8`; **that HEAD was not installed**.
  Documentation version labels differ across pages. Installed source and its
  factory implementation determine these results.

The initial isolated build failed because newer setuptools removes
`pkg_resources`, which this release imports. Pinning setuptools 75.8.2 and
setuptools-scm 8.2.0, then disabling build isolation, builds the unmodified
release. Omitting setuptools-scm instead yielded inconsistent `0.0.0`
metadata; the failure is retained. An import also initially emitted Cling
errors about missing Boost iterator headers without raising a Python error.
The working runtime supplies the existing Boost include directory and explicitly
exercises Bamboo's native `IndexRange` helper, so an import-only false success
is not the acceptance criterion. No production or existing benchmark environment
was changed. The discarded initial system-Python 3.9 bootstrap was replaced by
a separate Python 3.12 venv matching ROOT; it was not used for event processing.

To reproduce in a **new** environment, from the repository root:

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  bash analyses/AGC/bamboo/setup_environment.sh /tmp/my-new-bamboo-env
```

The script refuses to modify an existing environment. It uses the repository's
ROOT-compatible `.venv/bin/python` only as the venv creator; set
`RDF_BAMBOO_BASE_PYTHON` to another matching base interpreter if needed. Build
requirements install first because setuptools-scm is required during source
metadata generation. [The lock](requirements-lock.txt) includes the source URL
and checksum; pip installation reports preserve resolved artifact hashes.

## Backend support is explicit

| Requested mode | Verified release behavior | Current adapter |
|---|---|---|
| `dataframe` / default | `DataframeBackend`, delayed graph construction | Smoke, six files and edge fixture validated |
| `lazy` | Same `DataframeBackend` fallback in the release's factory | No separate timing row; adapter rejects the misleading distinct label |
| `compiled` | Actual `FullyCompiledBackend` emits and builds the standalone graph | Scalar actions, native JSON export, persistent build and build-excluded replay implemented |

The factory source is embedded in the original probe. Compiled execution now
uses the release backend through the adapter described below; the original
probe report remains an immutable record of the earlier installation stage.

## Matched physics and results

The [common minimal contract](../simple/README.md) is one selected electron or
muon, at least four quality jets, exactly one CSVv2 tag, unit histogram weights,
25 HT bins from 50 to 550 GeV, plus flows and variances. Both generator sums are
booked before the selection. No calibration, ML or nuisance slices are included.
HT accumulates jet pT in double precision, and noninteger float branch thresholds
explicitly use `op.c_float(..., typeName='float')`. Bamboo 1.1.0's default
`c_float` represents a double constant; the explicit type matters at equality.

| Correctness input | Input events | Selected | Result |
|---|---:|---:|---|
| Existing CMS smoke | 36,651 | 322 | Passed (local artifact `results/20261106-bamboo-smoke/comparison.json`) |
| Six original local ttbar files, 15,876,140,320 bytes | 6,426,452 | 61,260 | Passed (local artifact `results/20261106-bamboo-six-local/comparison.json`) |
| Synthetic NanoAOD edge fixture | 17 | 3 | Bamboo passed (local artifact `results/20261106-bamboo-edges/comparison.json`), native RDFAnalyzerCore passed (local artifact `results/20261106-bamboo-edges/native-comparison.json`) |

Every input/selected count, both generator bookkeeping sums, all 27
flow-inclusive bin contents and variances match, with the existing comparison
tolerance `rtol=1e-10`, `atol=1e-8`. Each RDF worker executes one event loop.
The real inputs were freshly rehashed and checked for bytes, entries, order and
SHA-256 against the accepted minimal campaign manifests; user data are read-only.
The fixture covers empty arrays, strict pT/eta/isolation boundaries, jet ID,
tag equality/multiplicity, double-lepton rejection, overflow, and signed/zero
generator weights. Its manual accepted event indices are `[1, 10, 13]` and
both independent implementations agree. This is not complete randomized
coverage, a full CMS calibration validation, or evidence about variations.

The first fixture used uproot's signed default collection counters, which fail
this Bamboo release's `IndexRange<size_t>{count}` generated initializer due to
narrowing. That failed fixture/log is preserved under
`results/20261106-bamboo-edges-pilot`. The final fixture uses actual NanoAOD
unsigned counters. The real inputs already have that schema. General signed
counter support is not claimed or silently patched in the external framework.

These are correctness jobs on a shared machine, without a counterbalanced
resource-controlled comparison. Raw worker setup/execution times are diagnostic
fields only. **No competitive throughput, RSS, remote I/O or framework ranking
is established.** The next performance campaign must repeat the accepted
backends together with monitored whole-worker input kHz and execution input kHz,
resource budgets, frozen artifacts and equivalent inputs; do not compare these
raw times with historical campaign absolute rates. Array backends keep at least
500k requested chunks by default; Bamboo's ROOT cluster partitioning is a
separate control, not an equivalent chunk-size option.

## Reproduce the worker and validation

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  env ROOT_INCLUDE_PATH=/cvmfs/sft.cern.ch/lcg/releases/Boost/1.88.0-7f2c3/x86_64-el9-gcc11-opt/include \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  /tmp/rdf-bamboo-env-20261106/bin/python analyses/AGC/bamboo/minimal_ht.py \
  --input-list analyses/AGC/results/20261105-simple-pocket-smoke-v2/inputs.json \
  --output /tmp/new-bamboo-ht.json
bash benchmarks/vjet_profile_20261029/with_env.sh \
  /tmp/rdf-agc-env/bin/python analyses/AGC/bamboo/validate_result.py \
  --result /tmp/new-bamboo-ht.json \
  --reference analyses/AGC/results/20261105-simple-pocket-smoke-v2/r0-core/result.json \
  --input-list analyses/AGC/results/20261105-simple-pocket-smoke-v2/inputs.json \
  --reference-input-list analyses/AGC/results/20261105-simple-pocket-smoke-v2/inputs.json \
  --output /tmp/new-bamboo-ht-comparison.json
```

Validation uses the existing separate NumPy/uproot comparison environment, not
an added dependency in the Bamboo worker. For six files use its accepted
`20261105-simple-pocket-six/inputs.json` and `results.json`. Hashing is outside
worker processing and may pre-read local data; cache residency is uncontrolled.
For an edge replay run `create_edge_fixture.py --output /tmp/new-edges` with the
existing ROOT-compatible interpreter, then run and validate against the generated
`oracle.json` and `inputs.json`. No remote job submission is needed.

Sources consulted: [official installation](https://bamboo-hep.readthedocs.io/en/latest/install.html),
[user guide](https://bamboo-hep.readthedocs.io/en/latest/userguide.html),
[backend documentation](https://bamboo-hep.readthedocs.io/en/latest/advanced.html),
[official source at the tested tag](https://gitlab.cern.ch/cp3-cms/bamboo/-/tree/v1.1.0).

## Next bounded tasks

1. Run dataframe and compiled workers in the common counterbalanced campaign,
   keeping first-use build and already-built execution separate.
2. Add the real `bambooRun` analysis/config/task lifecycle for workflow/reuse
   costs separately from the current processing worker.
3. Extend to all CMS trijet/systematic slices, original-event inference and
   ATLAS only after their independent numerical contracts pass.


## Persistent compiled execution

[compiled_backend.py](compiled_backend.py) subclasses the installed release's
`FullyCompiledBackend`. Bamboo generates **all selection and HT physics**.
Additional native `Count` and double `Sum` actions reproduce the scalar contract
of the dataframe adapter. The instrumented executor exports the ROOT histogram,
scalar `TParameter` products and JSON. All lazy actions run in one RDF event
loop, verified with native `GetNRuns()`.

The PyPI installation omits `bamboo/data` templates needed by this experimental
backend. [compiled/upstream_v1_1_0](compiled/upstream_v1_1_0/) preserves exact
release templates and license; [compiled/main.cc](compiled/main.cc) is an explicit
adapter derivative. Besides scalar/timing/output instrumentation, its compatibility
changes are an explicit TFile include and deriving the unused Snapshot result
alias from the current ROOT API. Header initialization uses the backend's own
`_addGenEntries` hook to expand its default header names; this release otherwise
leaves literal `#include "hdr"` placeholders. The generated CMake prepends the
local archived FindFilesystem module and supplies the existing Boost root.
The installed Bamboo package is not modified. These are adapter compatibility
fixes, not a claim that an unmodified wheel's standalone mode works unaided.
Failed attempts and final acceptance outputs are retained separately in
ready results (local artifact `results/20261106-bamboo-ready-v3/`).

Build once, keeping the output directory new:

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  env ROOT_INCLUDE_PATH=/cvmfs/sft.cern.ch/lcg/releases/Boost/1.88.0-7f2c3/x86_64-el9-gcc11-opt/include \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  /tmp/rdf-bamboo-env-20261106/bin/python analyses/AGC/bamboo/minimal_ht.py \
  --backend compiled --stage build --build-dir /tmp/new-bamboo-compiled \
  --input-list analyses/AGC/results/20261105-simple-pocket-six/inputs.json \
  --output /tmp/new-bamboo-build.json
```

Reuse that executable in a fresh process:

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  env OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  /tmp/rdf-bamboo-env-20261106/bin/python -S analyses/AGC/bamboo/minimal_ht.py \
  --backend compiled --stage run --build-dir /tmp/new-bamboo-compiled \
  --input-list analyses/AGC/results/20261105-simple-pocket-six/inputs.json \
  --output /tmp/new-bamboo-reuse.json
```

`--stage run` needs only the Python standard library in its controller: it does
not import Bamboo, ROOT, NumPy or Numba. The executable links the actual Bamboo
and ROOT libraries. The output stem must be new because native ROOT output is
created, never overwritten. `--stage build-run` includes construction/build in
setup, useful for an explicit first-use measurement. `--stage build` builds but
does not process events. Build CPU and peak compiler-child RSS are separate
fields; this RSS is not simultaneous aggregate memory across a process tree.
The build manifest records generated source, executable, authoring sources and
resolved shared library SHA-256 values. Build directory caches refer to original
absolute locations; already-built execution relocates, while rebuilding requires
a fresh directory. No dataset-content hashing occurs in the timed worker.

`execute_s` for compiled reuse is the complete executable subprocess wall time,
including native startup, input opening, graph setup, event loop and output
serialization. `native_execute_s` is the embedded RunGraphs interval only.
The dataframe `execute_s` includes its JIT/event-loop trigger. Neither should be
confused with the common harness's whole-worker latency or its monitored process
tree memory. Compilation is excluded only for explicit reuse rows. The release's
standalone executor checks `std::filesystem::exists` on every input and therefore
is currently a **local-input** adapter; XRootD support is not claimed.
