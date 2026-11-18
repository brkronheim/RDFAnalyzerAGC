# Sustained weight and shape systematic comparisons

The historical commands require [local campaign artifacts](BENCHMARK_PLAN.md#source-only-checkout)
and run from the RDFAnalyzerCore checkout root.

From the RDFAnalyzerCore checkout root, activate the matching ROOT and Python
environment and supply the campaign inputs explicitly:

```bash
screen -S agc-systematics env RDF_AGC_PYTHON=/path/to/agc-env/bin/python \
  bash analyses/AGC/benchmarks/run_systematics.sh \
  --input-list /path/to/inputs.json --models /path/to/canonical-model-assets \
  --reference /path/to/pinned-agc-reference \
  --output analyses/AGC/results/systematics-sustained-new --cpu 81
```

Detach with **Ctrl-A, D** and reconnect with `screen -r agc-systematics`.
Choose a fresh output directory. The recovery campaign completed under
`results/20261106-systematics-background-v1/`: all twelve calibrations and
**36 sustained workers pass**, using eleven common file passes. Its screen has
exited. Read the accepted cost/diagnosis report (local artifact `results/20261106-systematics-background-v1/ANALYSIS.md`).
The earlier user launch and its
recovery diagnosis (local artifact `results/20261106-systematics-recovery-v1/README.md`) are preserved.

The recorded campaign used the six supplied local ttbar files (6,426,452 events), one
physical CPU at a time, 1,000,000 requested Coffea events/chunk, and three fresh
workers per backend/mode. Backends are compiled C++ RDFAnalyzerCore,
Python/Numba RDFAnalyzerCore, and modern Coffea/XGBoost. Python custom feature
and shift kernels are Numba; native framework managers handle corrections and BDTs.
Bamboo, ColumnFlow and PocketCoffea do not yet have matching adapters for this
integrated systematic/ML contract and are excluded from these timings.

## Workload

All modes include normalized ttbar weights, 20 winning-candidate ML feature
histograms, 4j1b HT and 4j2b trijet-mass histograms. ML starts from original
NanoAOD in the event loop: object selection, ordered jet assignments, feature
construction, opposite-event-parity BDT inference and winning-candidate selection.

| Mode | Weight slices | Shape states | Histograms |
|---|---|---|---:|
| nominal | normalized nominal | nominal | 22 |
| weights | nominal + eight b-tag slices | nominal | 198 |
| shapes | normalized nominal | nominal + two pT shifts | 66 |
| all | nominal + eight b-tag slices | nominal + two pT shifts | 242 |

The eight weights are the pinned AGC correctionlib `btag_var_0..3_up/down`
prescriptions, one Up/Down pair per selected leading-jet position. The shapes
are `pt_scale_up` (jet pT multiplied by float32 1.03) and `pt_res_up`
(event/run/lumi/jet-keyed Gaussian pT smearing with sigma 0.05 and seed 1741).
Mass and direction input fields are unchanged. These are the AGC exercise's
one-sided scale/resolution prescriptions, not a complete production JES/JER
uncertainty set. Smearing reproduces the prescribed distribution with a
deterministic common RNG, rather than upstream's global NumPy random sequence.

Both RDF implementations register varied input columns with SystematicManager.
Shape-dependent selections, reconstruction, features and model scores propagate
from the shifted jet-pT input; weight-only slices reuse nominal physics columns.
The combined output is nominal plus ten individual variations, with no Cartesian
product of shape and weight states. This matches the existing AGC contract.

## Sustained execution and acceptance

First, one single-pass comparison per mode calibrates all three backends and
provides a numerical oracle. The fastest observed execute time across all modes
determines a common repeated-file pass count with 30% planning headroom. Every
sustained worker processes that same ordered repeated input in one graph/Runner.
Actual execute time must be **at least 300 seconds per worker**. Startup, Numba
compilation and result export do not satisfy that duration gate.

There are 12 calibration workers and 36 sustained workers by default. Allow
several hours: the absolute lower bound for sustained execution alone is three
hours. The launcher prints a calibrated estimate before sustained processing.
Backend order alternates between repetitions. Worker timeouts default to two
hours each and can be increased with `--timeout SECONDS`.

Distinct ordered symlinks represent logical file occurrences; source files are
not copied or modified. The normalization denominator stays at the physical
single-pass event count. Counts, sumw and sumw2 must therefore all scale linearly
with the pass count, including negative correction weights and histogram flows.
Revisited page/server caches are uncontrolled: this measures sustained CPU and
reader behavior on repeated local/NFS data, not unique-data ingestion or WAN I/O.

Acceptance checks include histogram inventories/values/variances/flows, counts,
single RDF event loop, complete Coffea file/chunk coverage, duration, unchanged
frozen artifact hashes and unchanged physical-file stat identities. Every
sustained result is checked against its mode's scaled single-pass Coffea oracle.
Call-counter instrumentation and candidate-row snapshots are excluded
from the sustained output contract. A separate setup row audit checks event
identities, features, scores and winning assignments.

The first calibration freezes the executable, Python module/frontend closure,
analysis/helper sources, models, corrections and project dynamic libraries.
Subsequent cases use that frozen setup code and runtime. ROOT/compiler/system
libraries and installed Python packages remain environment-owned. Keep the
current CVMFS environment and `/tmp/rdf-agc-env`, `/tmp/rdf-agc-reference-v2.0.0`,
and `/tmp/rdf-agc-ml-input-final` available while running.

## Outputs and useful variants

`PROGRESS.md` and `campaign.json` record the active case and accepted median kHz.
Each case has `results.json` with active worker, per-worker times/rates, counts,
histograms, acceptance flags and hashes. Worker directories contain stdout,
stderr, configuration and one-second process-tree resource samples. Case-level
logs remain in the campaign root even after failure. The command exits nonzero
if a worker fails or acceptance is not satisfied. Future launches also save
worker/case log paths and print a bounded tail of the underlying worker stderr,
rather than leaving only the outer subprocess exception. Use a fresh directory
for another attempt. No resume behavior is claimed.

To run only the combined systematic comparison (three calibrations and nine
sustained workers), append `--modes all`. To choose an explicit output directory:

```bash
screen -S agc-systematics bash analyses/AGC/benchmarks/run_systematics.sh \
  analyses/AGC/results/my-systematics-run --cpu 81 --modes all
```

Change `--cpu` to another available idle core as needed. The default is separate
from the cache/prefetch campaign's CPU 97; its SMT sibling is also separate.

Setup evidence and limitations are recorded in
the readiness report (local artifact `results/20261106-systematics-readiness-v2/README.md`).
