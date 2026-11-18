# Numba return-layout performance investigation

This opt-in experiment investigates the recurring Python/Numba versus compiled
C++ gap in the minimal nominal 4j1b HT task. It changes neither the default
framework nor the existing vector-return analysis path. Results do not apply to
variable-length ML feature/candidate outputs without further work.

The installed ROOT 6.40.04 `_numbadeclare.py` shows an explicit container-return
bridge: Numba constructs the returned NumPy array; the wrapper allocates a C
buffer and copies into it (lines 305–320); generated C++ constructs the container
from that buffer and frees it (lines 455–484). Scalar returns bypass that
container-return allocation/copy path. The C++ minimal analysis directly returns
`std::array<double,2>`. This establishes a recurring bridge cost to test, not a
claim that it explains the whole measured performance gap.

The analysis now supports three authoring layouts through the existing API:

| Layout | Jet work and returned value | Selection |
|---|---|---|
| `vector` | Original Numba two-double NumPy result, returned as RVec | Project pass flag, then project HT |
| `scalar` | One Numba double, HT when accepted and -1 otherwise | HT >= 0 |
| `split` | Numba bool selection; after the cut, a Numba double HT | Bool filter before the HT definition |

All retain identical lepton/jet thresholds, exactly-one-tag/four-jet requirements,
input/selected counts, genWeight/sign sums and one HT histogram with flows and
sumw2. The scalar sentinel is valid for this contract because every selected jet
has strictly positive pT. It is not a generic prescription for arbitrary signed
observables. Split avoids returning a container and computes HT only after
selection, at the cost of a second jet pass for accepted events. Definitions and
filters remain freely interleaved. All custom physics is Python compiled by
Numba; no custom C++ kernel is called from Python.

## Evidence and sustained campaign

The kernel contract test exercises 300 collections, selection boundaries, empty
collections and nonfinite inputs. Three real three-pass workers on the supplied
sixth file match the original oracle, including sumw2 and bookkeeping:
`results/20261106-scalar-readiness-v1/results.json`. Their short rates are not
used as performance evidence.

The finite sustained comparison completed on CPU **80** under
`results/20261106-numba-layouts-sustained-v1/`. All three six-file calibration
workers and nine sustained workers pass. Calibration selected **33 common file passes**, 212,072,916 input
events per worker, with 30% headroom and three repetitions per layout. Measured
execute time reaches at least 300 seconds in every sustained worker. Total
execution was about one hour. The separate
systematic campaign stays on CPU 81; shared caches/NFS remain uncontrolled.

The calibration freezes the Python analysis, frontend, bindings, helpers and
project library closure. Sustained workers clone and verify that runtime. The
numerical oracle is the original accepted six-file subset, scaled linearly;
bookkeeping must also match between layouts. Input identities, one-loop behavior,
runtime hashes and duration gates remain required. Reporting separates execution
from setup and whole-worker throughput. No layout is promoted before the full
repeated comparison is accepted.

Inspect `campaign.json`, `PROGRESS.md`, `sustained/results.json`, per-worker logs
and resource samples. Its detached screen ended after successful completion.
The driver is `benchmarks/scalar_campaign.py`; the actual experiment options are
`simple/analysis.py --summary-layout vector|scalar|split` and
`benchmarks/simple_compare.py --backends python python-scalar python-split`.

## Next decisions

The sustained campaign is now **accepted, 9/9 workers**, with immutable runtime,
input, output and duration gates passing. Full accepted table and paired ratios (local artifact `results/20261106-numba-layouts-sustained-v1/SUMMARY.md`).
Vector/scalar/split median execute rates are 553.61/571.16/558.51 kHz. Paired
median time ratios are 0.955984 (scalar) and 0.973265 (split). Direction varies
across repetitions: scalar is effectively flat in one repetition and split is
slightly slower in one. Retain opt-in layouts; no automatic default change.
RSS medians are 958.7/927.9/932.1 MiB and include JIT/setup state, not just live
event buffers. Shared caches, other pinned jobs and isolated compilations
coexisted; these are not universal framework speedups.

The untimed allocation diagnostic (local artifact `results/20261106-numba-allocation-profile-v1/README.md`)
confirms 3,017 balanced NRT allocations/frees in the vector case versus zero in
scalar cases, for 3,017 lepton-passing events out of 36,651. Input views introduce
no NRT allocation here. This excludes C++/ROOT C-buffer allocations and does not
explain the whole throughput gap. The layout experiment reverses profile order
between repetitions; shared-host variation remains part of its interpretation.
The follow-up diagnostic (local artifact `results/20261106-numba-allocation-profile-v2/README.md`)
also verifies genuine native Numba CFunc callbacks for every kernel, excluding
ROOT's Python/ctypes fallback as the explanation in these cases.

A separate bool-column filter candidate (RDFAnalyzerCore checkout, `benchmarks/ux_filter_column_20261106/README.md`)
removes an expression-alias node through an opt-in Python API while retaining
native masks. Its finite comparison released after this experiment and now runs
on CPU 80, with matched-flag before-change/candidate modules and rotated positions.

After acceptance, compare paired execute times, worker rates, RSS and recurring
CPU cost. Keep startup/JIT separate; do not infer improvement from fraction-second
setup changes. Retain all layouts until the result is understood. Broader return
ownership/record bridges, general fixed-size result types and native public API
changes require their own design and performance/correctness review.
