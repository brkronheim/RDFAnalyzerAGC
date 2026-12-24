# Remote AGC and published implementations

The historical remote run used Core commit
`423daba36b6ac02c39800c140e787e36ffc2845a`. Its diff against the qualified
runtime at `25207cd605a59b087b5712db85047b0bb1291c7f` changes five files
under `docs/`. The older independent AGC results retain their
[original candidate pin](DEVELOPMENT_VALIDATION.md). The remote campaign uses a
fresh Core-only CPU SDK built from the final commit. CMake installs the SDK
and Python binding into one prefix. The loaded binding and ONNX library
were checked against that prefix. Standard ROOT XRootD access is enabled
through ROOT 6.40.04. The optional Core XRootD adaptor and the CMS extension
are outside this measured configuration. Use the [Core 1.2 build recipe](REPRODUCING.md) for current runs.
[SDK and worker fingerprints](../evidence/remote/sdk-artifacts.json).

## Analysis contracts

| Lane | Source | Physics and execution |
| --- | --- | --- |
| Controlled reconstruction and BDT | This project, final Core SDK | CMS task 2 single lepton, two reconstruction regions, selection based on the jet ID bit, common64 kinematics, count normalization, correctionlib weights, two kinematic shifts with event-keyed resolution, pinned BDT model folds |
| Controlled histogram comparison | This project's C++, Python/Numba, bare RDF and Coffea | Twenty slices for the same compact benchmark graph and analytic weight calculation. Nominal and scale-up region assignment, eight weight variations and the same bins and flows |
| IRIS-HEP Coffea | [AGC v2.0.0 source](https://github.com/iris-hep/analysis-grand-challenge/tree/c37bf595519089fb1f20272721c705a20cd34d24/analyses/cms-open-data-ttbar) | The hash-checked upstream `TtbarAnalysis` class with metadata supplied by a virtual-array driver. Original object selection, correctionlib weights, arithmetic and upstream resolution draws. The optional upstream BDT route calls XGBoost |
| ROOT AGC | [ROOT main at ee79464](https://github.com/root-project/analysis-grand-challenge/tree/ee7946440d27a730d67a366ee495ca5c0735a57e/analyses/cms-open-data-ttbar) | The upstream script and helpers run with its selections and RDataFrame variations. Its jet ID check is equality to 6. Weight alternatives are analytic float factors, and resolution uses a jet-pT-derived Gaussian quantile. The optional BDT runs ROOT's model implementation |
| Dask-Awkward | [IRIS-HEP calver demo at 803e59b](https://github.com/iris-hep/calver-coffea-agc-demo/tree/803e59b29785097f943e4320b52973c9142c64ba) | Original lazy selections, correctionlib weights, packed selections, and Hist/Dask histogram fills, with partition-based resolution. The measured contract covers the two reconstruction regions. The demo's TLS facility setup, plotting and notebook walkthrough are outside the worker |

The ROOT tagged v1.0.0 implements task 1 and targets IRIS-HEP v1.2.0. Its
main branch is the task-2 implementation evaluated here. The demo's first
plot uses a simplified trijet selection. This campaign uses its later
two-region functions. The virtual-array adapter loads the v2.0.0 processor
class by its syntax tree to bypass the published notebook's facility and
plotting initialization. No processor method is replaced. Its output is
materialized into flow-inclusive per-template JSON. The Dask driver loads
four lazy functions and the random kernel verbatim and supplies manifest
entry ranges as uproot steps. It uses Dask's threaded local scheduler and
records typetracer necessary-column discovery as part of setup. No
calibration is evaluated through an eager substitute.

The ROOT smoke executed the published CLI directly, with the same input
identity expressed using CERN XRootD in its input JSON. The optional
[ROOT receipt driver](../benchmarks/published_root.py) runs that CLI with
one additional `Count` per graph and checks the original graph's loop
count. ROOT plotting and ROOT histogram output remain inside its timing
boundary. The comparison figure in the previous local qualification uses
the matched bare RDF lane.

The public `agc-coffea-virtual` branch at
`bc404b2946f1fa444ac6697c59e86a67e419daa8` is an experimental virtual-array
branch of the AGC and a related source candidate. The 2026 proceedings report
a nine-sample comparison of legacy Coffea and modern lazy backends over
local storage and HTTPS. The proceedings and accompanying slides did not
identify a source revision for their exact runs. The measured XRootD runs
here use independently pinned implementations and their own environment.
[2026 proceedings](https://arxiv.org/html/2609.19753v1#S2).

## Reproduce the remote checks

To reproduce the historical measurements, build the SDK and analysis from their recorded Git revisions. Use the version reported by that SDK for `AGC_CORE_VERSION` and put its Python modules and libraries on the runtime paths.
Install the [modern worker environment](../requirements-modern-py312.lock).
For the optional published ROOT CLI use the [scheduler dependencies](../requirements-dask-driver-py312.lock).
For the calver Dask route install the tested
[overlay](../requirements-published-dask-py312.lock) into a separate target
and put that target first on the Dask worker's `PYTHONPATH`. The overlay
pins Dask 2025.3.1, as required by Dask-Awkward 2026.2.1. Its execution uses
Dask threads, independent of the Distributed version used by the local
retry campaign. Local XGBoost inference in the published virtual lane also
uses the [published ML dependency lock](../requirements-published-ml-py312.lock).
The upstream `XGBClassifier` loader in XGBoost 3.0.5 fails with
scikit-learn 1.8.0. The pinned 1.7.2 stack runs the unmodified loader.

The full remote plan is derived from the hash-checked v2.0.0 file manifest.
It validates each sample's published event sum, records the original source
URL and prefers the equivalent CERN Open Data endpoint. The remote
preflight records the `Events` entry count, ROOT UUID, file size, selected
endpoint and bounded retry attempts without reading the whole file. All
analysis workers read ROOT branches directly through XRootD.

```bash
"$AGC_PY" benchmarks/remote_inventory.py build --reference "$AGC_REFERENCE" \
  --output "$AGC_WORK/cms-v2-inventory.json"
"$AGC_PY" benchmarks/remote_inventory.py preflight --inventory "$AGC_WORK/cms-v2-inventory.json" \
  --output "$AGC_WORK/cms-metadata.jsonl"
"$AGC_PY" benchmarks/remote_campaign.py --inventory "$AGC_WORK/cms-v2-inventory.json" \
  --metadata "$AGC_WORK/cms-metadata.jsonl" --reference "$AGC_REFERENCE" \
  --models "$AGC_WORK/models" --executable "$AGC_WORK/agc-build/rdf-agc-integrated" \
  --sdk "$AGC_SDK" --core-build-directory "$AGC_WORK/core-build" \
  --core-revision 423daba36b6ac02c39800c140e787e36ffc2845a --cpus "$AGC_CPU" \
  --files-per-shard 8 --backends core --output "$AGC_WORK/full-core"
"$AGC_PY" benchmarks/merge_remote_campaign.py --campaign "$AGC_WORK/full-core" \
  --inventory "$AGC_WORK/cms-v2-inventory.json" --output "$AGC_WORK/full-merged"
"$AGC_PY" benchmarks/collect_full_outputs.py --suite "$AGC_WORK/full-merged/suite.json" \
  --output "$AGC_WORK/full-exports"
```

The campaign saves each successful shard before proceeding. Reuse its
output directory and the same settings to resume. Add `--stratified` for the
first file from each of the nine groups and `--backends core python-batch
coffea` for the matched three-worker validation. The full campaign uses
the official sample denominator in every partition. The stratified check
uses its own selected-file denominator. The merge gate requires exact full
range coverage before exporting any full templates. Use the existing fit
recipe and select `--reference-tier all` in `validate_fit.py` for a full
input run. Its strict external result preserves discrepancies.

Run the published Coffea reconstruction lane on the small sample with:

```bash
"$AGC_PY" benchmarks/published_coffea.py --mode virtual \
  --input-list datasets/cms-small.json --reference "$AGC_REFERENCE" \
  --cross-section 729.84 --normalization-entries 36651 \
  --output "$AGC_WORK/published-virtual.json"
```

For Dask, change the mode to `dask`, pass the pinned `--calver` checkout and
select `--workers` within the requested CPU affinity. Supply a manifest
with `id`, process, variation and entry counts to `published_root.py` and
pass the pinned ROOT checkout. The ROOT driver's optional `--inference`
switch enables the published BDT path. Use
`validate_published_histograms.py --tier 1` or `--tier all` for the
appropriate official template inventory. The published JSON provides
contents and edges. Matched implementations and the small upstream
checkpoint additionally compare sumw2.

To run full published reconstruction after preflight, select a pinned
checkout and the same manifest:

```bash
"$AGC_PY" benchmarks/published_root.py --checkout "$ROOT_AGC_SOURCE" \
  --inventory "$AGC_WORK/cms-v2-inventory.json" --metadata "$AGC_WORK/cms-metadata.jsonl" \
  --threads 4 --output "$AGC_WORK/root-full"
XRD_REQUESTTIMEOUT=90 "$AGC_PY" benchmarks/published_root_campaign.py \
  --checkout "$ROOT_AGC_SOURCE" --inventory "$AGC_WORK/cms-v2-inventory.json" \
  --metadata "$AGC_WORK/cms-metadata.jsonl" --cpus "$CPU0" "$CPU1" "$CPU2" "$CPU3" \
  --files-per-shard 8 --output "$AGC_WORK/root-recovery"
"$AGC_PY" benchmarks/published_coffea_campaign.py --mode virtual \
  --inventory "$AGC_WORK/cms-v2-inventory.json" --metadata "$AGC_WORK/cms-metadata.jsonl" \
  --reference "$AGC_REFERENCE" --cpus "$CPU0" "$CPU1" "$CPU2" "$CPU3" \
  --files-per-shard 4 --output "$AGC_WORK/virtual-full"
```

Use `--mode dask --calver "$CALVER_SOURCE" --threads-per-worker 2
--files-per-shard 8` with the Dask environment for two graph workers on the
four allocated CPUs. Once a Coffea campaign has emitted its full
`templates` directory, `export_published_templates.py` makes a shared
fit input from its weighted bins and variances.

## Measurement boundaries

One scheduler process per independent native shard uses one logical CPU.
The full Core run allocates eight separate cores. CPU affinity, backend
order, input totals, setup and execution phases, whole-process wall,
aggregate CPU time and peak memory are recorded with the raw runs. ROOT
file bytes and calls and uproot requested bytes and chunks measure their
respective file APIs. These counters are not packet traces. Root metadata
preflight and cross-worker comparison are outside worker timings.
Materialization and result writes remain included in whole-process wall.
The ROOT published CLI also renders its standard plots. Remote storage
cache residency, concurrent endpoint activity, client network latency and
other use of SMT siblings are uncontrolled. The native Release builds use
`-O3 -DNDEBUG`. The host exposed an Intel `schedutil` governor and a
configured frequency range of 0.8–3.5 GHz at inspection. The campaign did
not fix CPU frequency. Source storage size is separate from bytes requested.
[Runtime and host pins](../evidence/remote/pins-and-host.json).

The original concurrent published-campaign launcher sampled a shared parent
child-CPU counter. Its per-worker CPU deltas can include another worker.
Those fields are tagged as unattributed in the retained receipts and
excluded from CPU totals. The monitor now attributes CPU time to the
specific child with `wait4`, covered by a concurrent-worker regression
check. The full published campaigns retain their measured wall times, RSS,
output and file coverage. The serial controlled trials and separate
parent processes used by the native campaign had attributable CPU counters.


Render the separate matched and published timing plots and the
fit-profile figure from their machine-readable records:

```bash
"$AGC_PY" benchmarks/plot_remote_results.py --evidence evidence/remote \
  --output "$AGC_WORK/remote-figures"
```


## Evidence and completion

The archived [inventory](../evidence/remote/cms-v2-inventory.json) has
787 files in nine groups and 940,160,174 expected entries. All file headers
were opened at the CERN endpoint. The observed source sizes total
1,778,478,565,362 bytes. [Remote metadata, endpoints and UUIDs](../evidence/remote/remote-metadata.json). The small final
Core CMS histogram and integrated BDT checkpoints passed over XRootD. The
twelve-file ATLAS signed-weight workflow was rerun against the same SDK
using its pinned local copies. Earlier v1.1.0 and development candidate
measurements remain separate.


### Matched XRootD runs

| Worker on the same six files | Whole median, s | Execute median, s | Peak RSS median, MiB |
| --- | ---: | ---: | ---: |
| Core strict C++ | 86.42 | 81.53 | 734 |
| Bare RDataFrame | 93.79 | 88.31 | 632 |
| Core strict Python/Numba | 122.20 | 90.40 | 1,030 |
| Coffea virtual arrays | 176.23 | 165.05 | 712 |

All eight trials covered the same 6,426,452 entries and passed the 20-slice
bin and variance check. Coffea requested 889,030,899 bytes, about 138 bytes
per event in that lane. The short trial series and shared I/O conditions
limit conclusions about the relative C++ and bare RDF ordering. The local
six-file comparison used local file bytes and remains a separate result.
[Remote trial records](../evidence/remote/remote-six.json).

The nine-file remote checkpoint regenerated 1,342 slices each for strict
C++, strict Python/Numba and matched Coffea. It checks generator-weight
sums, normalization, bins, flows and sumw2. The common-model fit reproduced
the prior candidate result. The C++ fit returned
`ttbar_norm = 0.97573695 ± 0.10535353`. The strict external template check
retains the documented float32 boundary crossing and the ten distinct
resolution realizations. The sustained Python test used the checked
integrated graph over two disjoint source ranges. Job one compiled ten
kernels, job two reused them, and the combined histograms matched the
single-process Coffea oracle.
[Final strict checkpoints](../evidence/remote/final-checkpoints.json) ·
[Fit validation](../evidence/remote/stratified-fit.json) ·
[Session diagnostics](../evidence/remote/integrated-session.json).

### Integrated inference and Python reuse

The 1,334,428-entry nominal ttbar input was run with mixed shifts and BDT
scoring in two reversed trial blocks. The whole-process medians were
37.20 s for strict native C++, 57.42 s for strict Python/Numba, and
110.21 s for the matched Coffea worker. All six worker outputs passed the
242-slice check. The native workers' medians for execution throughput
were 40.27 and 38.91 thousand input events per second for C++ and Python.
In the recorded trials the ROOT workers each read about 229 MB across
82 ROOT file calls. Coffea requested about 236 MB across its three
chunks. ROOT calls and uproot requests have different instrumentation
boundaries, and similar bytes alone leave latency and request effects
unresolved. The internal execution timers also include different opening
and startup work.
[Matched integrated trials](../evidence/remote/remote-integrated-timing.json).

A separate interleaved pair of fresh-process trials added a direct
RDataFrame integrated control on the same 1,334,428 events. It uses the
common C++ feature and reconstruction kernels, the same correctionlib
payload, keyed resolution, and the same FastForest probability transform
and model folds. Its graph runs through standard ROOT calls and has no
Core Analyzer, systematic manager or ROOT interposition symbols.

| Integrated FastForest frontend | Whole median, s | Execute median, s | Aggregate CPU median, s | Peak RSS median, MiB |
| --- | ---: | ---: | ---: | ---: |
| Core strict C++ | 30.50 | 26.10 | 23.73 | 624 |
| Direct RDataFrame | 40.52 | 35.72 | 22.41 | 576 |

Both executed one event loop and passed all 242 histogram slices,
including flows and sumw2. The nine-sample direct RDF checkpoint also
matched all 1,342 slices, generator bookkeeping and selection totals.
[Stratified direct RDF parity](../evidence/remote/stratified-bare-validation.json).
Booking took 0.13–0.14 s with Core and about
0.07 s in direct RDF. Core's ROOT file API recorded 228.66 MB in 82 calls.
Direct RDF recorded 230.66 MB in 58 calls. Core used more CPU time and
memory while finishing earlier in these trials. The small number of
trials and uncontrolled network and storage conditions limit any
attribution of the wall-time gap. [Integrated direct RDF source](../integrated/bare_analysis.cc) ·
[Paired timing and physics records](../evidence/remote/bare-integrated-ab.json) ·
[Trial plot](../evidence/remote/bare-integrated-ab.png).

Build the optional direct RDF target in the standalone SDK project and
run paired trials from an existing frozen strict Core integrated case:

```bash
cmake --build "$AGC_WORK/agc-build" --target rdf-agc-integrated-bare
"$AGC_PY" benchmarks/integrated_bare_compare.py --case "$AGC_WORK/integrated-case" \
  --bare "$AGC_WORK/agc-build/rdf-agc-integrated-bare" --cpu "$CPU0" \
  --repeats 2 --output "$AGC_WORK/bare-integrated-ab"
```

The remote shard driver accepts `--backends bare --bare-executable
"$AGC_WORK/agc-build/rdf-agc-integrated-bare"` to use the same control
with the pinned inventory and sample normalization. The SDK provides
the pinned dependency objects for this control. Its graph links only
the external correctionlib and FastForest code selected from the
static archive. The published ROOT implementation remains a different lane.

A second check held the native graph and 32 MiB ROOT cache fixed and
toggled asynchronous basket prefetch. Two reverse-order trials per setting
passed all 242 histogram slices. The synchronous and asynchronous wall
medians were 42.18 s and 30.00 s, respectively. Both modes recorded 82
ROOT file calls and 228.66 MB read. Median CPU time was 23.92 s and
23.12 s, while asynchronous prefetch used about 41 MiB more peak RSS.
On this file and shared host, this controlled change affects elapsed time
with very little change in bytes or aggregate CPU use. The bare RDF trial
uses its own stock reader settings.
[Native basket-prefetch comparison](../evidence/remote/integrated-cache-ab.json).

```bash
"$AGC_PY" benchmarks/integrated_bare_compare.py --case "$AGC_WORK/integrated-case" \
  --cache-prefetch --cpu "$CPU0" --repeats 2 --output "$AGC_WORK/integrated-cache-ab"
```


The published ROOT and v2.0.0 Coffea processors took 99.91 s and 146.10 s,
respectively, in one independent run of that input with integrated BDT.
These preserve the published variation and scoring logic, including the
distinct inference engines and handling of the resolution variation.
Their output boundaries also differ. The ROOT run renders plots and
writes ROOT, while the published Coffea driver writes normalized per-bin
JSON. These data can identify where further controlled experiments are
needed. They do not isolate the scoring engine's contribution.
[Published integrated trials](../evidence/remote/published-large-integrated.json).

For two disjoint groups of three remote files, a strict Python
`AnalysisSession` retained four registered kernels for the second job.
The two fresh-process controls compiled four each. The two merged
outputs matched the six-file reference. The observed whole totals were
98.01 s for the session and 106.64 s across the fresh workers. This is
one pair with roughly 1,063 MiB peak RSS in both modes. The separate
integrated strict-session probe reused ten kernels and validated a
disjoint entry-range split. The candidate also passed a strict
correctionlib batch-booking comparison on the small integrated graph.
[Independent-file reuse](../evidence/remote/six-file-session.json) ·
[Final strict graph checks](../evidence/remote/final-checkpoints.json).

A single strict Python session then replayed all nine independent sample
jobs against their fresh-process physics oracles. It alternated mixed
systematic graphs and nominal graphs for alternative samples, ending
with the W+jets-specific corrections. All 1,342 slices, input and selection
counts, and generator-weight sums agreed. The first job compiled ten
kernels in 16.31 s. The following eight jobs compiled none. The session
processed 10,455,719 entries in 190.76 s, with final process peak RSS of
1,137 MiB. RSS sampled after each job varied by roughly 65 MiB. This
qualifies process-local reuse across nine graph configurations. The
archived fresh-process outputs provide a physics oracle and were timed
under their own host conditions. [Nine-job strict session](../evidence/remote/stratified-persistent-python.json).

```bash
taskset -c "$CPU0" "$AGC_PY" benchmarks/integrated_session_campaign.py \
  --campaign "$AGC_WORK/stratified-matched" --output "$AGC_WORK/stratified-session"
```


### Published implementations

| Published lane | Small deterministic match | Nine-file deterministic match |
| --- | ---: | ---: |
| IRIS-HEP Coffea processor with virtual arrays | 20/20 | 114/114 |
| IRIS-HEP calver Dask-Awkward | 20/20 | 114/114 |
| ROOT AGC | 4/20 | 44/114 |

All comparisons use the documented strict bin tolerance. The published
ROOT reducer fills the 124 expected nine-file templates. The largest
deterministic residual is the single 1.94394-weight event in the scaledown
signal template. Among the remaining deterministic templates, the largest
absolute bin residual is about `2.20e-5`. The ROOT b-tag and W+jets weight
helpers return float factors. A numerical comparison of templates should
retain those residuals alongside the different jet-ID expression and
resolution prescription. The ROOT fit returned `ttbar_norm = 0.96672454 ± 0.10598624` with status 0 and
covariance quality 3. The parameters, uncertainties, covariance and minimum
negative log likelihood match the pinned ROOT one-file-per-sample fit artifact
exactly. Reusing the generated ROOT templates in the common pyhf model
gave `ttbar_norm = 0.96612176 ± 0.09924258`. This holds those input templates
fixed while using the common model configuration and fitter.
[Published ROOT fit comparison](../evidence/remote/published-root-fit.json) ·
[ROOT templates through the common fit](../evidence/remote/published-root-nine-common-fit.json).

The genuine Dask-Awkward scan repeated one regular 1,334,428-entry input
with one, two and four threads, using the same partition boundaries.
All six histogram banks are identical, including the partition-dependent
resolution. Median execution times were 66.46 s, 45.93 s and 32.35 s,
respectively. Median whole-process times were 87.00 s, 66.61 s and 54.97 s.
This tests a single local scheduler on remote input. On the same file, the published virtual
driver used 63 uproot requests and 193.47 MB with 500,000-entry chunks,
compared with 23 requests and 187.77 MB in the single-chunk setup. The
two whole-process timing ranges overlap. The single chunk reduced requests
and used 1.36 GiB peak RSS versus about 0.75 GiB for the smaller chunks.
The trials leave a throughput gain unresolved.
[Virtual chunk scan](../evidence/remote/published-chunk-scan.json).
The small integrated
published ROOT and XGBoost jobs each produced their BDT templates.
The upstream XGBoost and final candidate FastForest histograms agree on
all 220 deterministic integrated slices, including flows and sumw2. The
22 resolution slices use different draws. The candidate event audit
records 9,051 native feature calls and agrees on the matched BDT winning
assignments. The published ROOT and Coffea lanes keep their authored
scoring and systematics policies.
[Integrated published comparison](../evidence/remote/published-integrated-parity.json).
[Published timing and validation records](../evidence/remote/published-checkpoints.json) ·
[Dask allocation scan](../evidence/remote/dask-allocation.json).

The two published Coffea routes also ran interleaved on one logical CPU,
with the same 1,334,428 source entries and 500,000-entry steps. Both
passed all 20 deterministic slices against the first virtual-array
trial, including flows and sumw2. The resolution draws differ and the
report retains their per-bin residuals.

| Published reconstruction frontend | Whole median, s | Execute median, s | Aggregate CPU median, s | Peak RSS median, MiB |
| --- | ---: | ---: | ---: | ---: |
| v2.0.0 Coffea processor with virtual arrays | 32.68 | 31.02 | 15.04 | 757 |
| Calver Dask-Awkward with one graph thread | 46.25 | 38.96 | 29.40 | 1,212 |

The elapsed time includes imports, graph setup, the local scheduler
where used, and output writing. This pair includes neither distributed
worker startup nor multi-node execution. The virtual driver recorded
193.47 MB of requests. Equivalent transport byte counters were unavailable
from the Dask route. [Raw interleaved trials](../evidence/remote/published-reconstruction-ab.json) ·
[Trial plot](../evidence/remote/published-reconstruction-ab.png).


### Full-inventory Core result

Final Core strict C++ completed all 787 files and 940,160,174 events over
XRootD. The 102 accepted shards have disjoint source ranges. A W+jets
`genWeight` basket read expired on the first attempt and the shard passed on
retry at the same CERN endpoint. The interval from the first recorded
shard setup to the final coverage gate was 43 min 4 s on eight allocated
cores. Accepted workers summed to 14,809 wall-seconds and 8,530 CPU-seconds.
The largest sampled peak RSS for one worker was 775 MiB. ROOT's file API
recorded 112.85 GB read across 18,784 calls, about 120 bytes per input
event. The campaign processed about 364,000 input events per second
across eight allocated cores. The file API counters describe accepted
worker attempts. The source inventory measures 1.778 TB.
[Accepted source-range receipts](../evidence/remote/coverage.json) ·
[Full sample totals, normalization and region yields](../evidence/remote/full-core-summary.json).

The ROOT client trace independently matched the final visited entry of
all 787 source files to the manifest. Core used a 32 MiB ROOT TTreeCache
with asynchronous basket prefetch and 25 or 27 registered branches.
The file-specific counters report 112.85 GB and 11,542 reads. The larger
process-wide read-call count also includes other ROOT operations. Summing
the last cache snapshot from each worker gives 3,755 prefetched blocks
and 3,937 worker-seconds of reported prefetch wait. This is a sum across
workers and has a different boundary from campaign wall time or network
idle time. There was no asynchronous next-file open in this native
configuration. [Full native cache and source-boundary audit](../evidence/remote/full-core-cache.json).

The full receipt includes per-sample generator-weight and sign sums,
reconstruction yields and selected BDT event counts for nominal and
shifted masks. The nominal ttbar sample has 5,871,048 selected BDT events,
with 6,160,377 under the scale shift and 5,858,308 under the resolution
shift. These counts give the marginal acceptance change. The run did
not retain a complete event-by-event migration matrix or intermediate
reconstruction cutflow. The event-identity migration comparison remains
the [small CMS checkpoint](DEVELOPMENT_VALIDATION.md#event-level-results).

The merge regenerated 1,342 reconstruction and BDT histogram slices. The
two-channel model used 11 bins per channel, with the upstream pseudodata
construction and nuisance definitions. Minuit converged with
`ttbar_norm = 0.94516282 ± 0.07805660` and a best twice negative log
likelihood of 28.53359. The [full fit report](../evidence/remote/full-core-fit.json)
records the covariance, all fitted parameters, and strict per-bin
differences. The [workspace](../evidence/remote/full-core-workspace.json)
can be fit independently with the pinned stack.

![Full Core prefit control and signal region templates with AGC pseudodata](../evidence/remote/full-reconstruction.png)

The strict external template gate passed 97 of 114 deterministic
templates. All 17 discrepancies are in the trijet signal region, including
its pseudodata. The largest absolute deterministic bin residual is
0.12909, approximately one normalized event from the ttbar matrix-element
alternative. The ten resolution templates use separate draws. The full
scaledown replay found five crossing events across its 32 source files,
including the known 370 GeV crossing. Both precision conventions select
identical source jets for all five, and the native C++ replay agrees with
their common64 bins. At the full sample normalization these five moves
account for every significant bin residual between Core and the currently
executed published Coffea processor. The latter also differs from the
archived 2023 histogram in four bins. Both upstream repositories ship
that same archived full histogram file. The strict report retains the
published-reference residuals.
[Full scaledown replay](../evidence/remote/scaledown-mass-edges.json) ·
[Native replay and source jet identities](../evidence/remote/scaledown-candidate-native.json) ·
[Three-way scaledown comparison](../evidence/remote/scaledown-arithmetic-comparison.json).

Two additional nominal ttbar shards were selected for their published
virtual-array bin residuals. The replays covered 18,157,706 input
events across 16 files. The two crossing events retain their jet
triplets and cross 330 or 190 GeV under the two arithmetic conventions.
The individually replayed correction weights account for both
adjacent-bin transfers within `2e-12`. The complete nominal comparison
preserves the other bin residuals.
[Nominal trijet witnesses](../evidence/remote/nominal-trijet-mass-witnesses.json).


The archive's unrebinned templates date to
[upstream commit 141a7c5](https://github.com/iris-hep/analysis-grand-challenge/commit/141a7c53c811a255e369c4a3cec7888c58521b59).
Its requirements list Coffea 0.7.21, Awkward 1.10.3 and NumPy 1.23.5. The
standalone replay of those Coffea vector methods puts the 390 GeV witness
in the archived direction. It agrees with the modern float32 bin on
several other witnesses and does not fully reproduce the archival transfer.
In the full ttbar matrix-element sample, the current Coffea/Core difference
is one event crossing 170 GeV with the same candidate jets. In the shower
alternative sample, current Coffea and Core agree, while the archive
differs by an adjacent one-event transfer. In the 17 affected deterministic
templates the signed sum of the flagged bin residuals is below
`3e-9`.
[Legacy vector witnesses](../evidence/remote/legacy-scaledown-witness.json) ·
[Complete alternate-sample comparisons](../evidence/remote/alternate-sample-arithmetic.json).

In a conditional sensitivity check, the archived deterministic bin
contents replace the Core deterministic contents. Core MC variances and
the Core resolution realization are retained. With the same model the
central parameter moves by `-3.64e-5`. The default covariance changes more,
and a shared-start Minuit replay finds covariance condition numbers above
one million. The profile-likelihood intervals at `Δ(-2 log L) = 1` are
`[0.865954, 1.025978]` for the generated templates and
`[0.865905, 1.025953]` for the conditional model. This checks sensitivity
to deterministic templates with the remaining model input held fixed.
[Conditional fit](../evidence/remote/full-conditional-fit.json) ·
[Profile and optimizer sensitivity](../evidence/remote/full-fit-profile.json).

![Full-sample fit profile using generated and archived deterministic templates](../evidence/remote/full-fit-profile.png)

The published ROOT, virtual-array and Dask-Awkward runs are tracked
separately. The [latest captured coverage](../evidence/remote/coverage.json)
identifies each committed shard and distinguishes full and stratified
normalizations. The matched Coffea full lane uses the same eight CPU
slots after the Core run. The 20-template six-file comparison and the
242-template one-file FastForest comparison cover different analysis
graphs. Their timing results are reported separately.


### Full-inventory published virtual-array result

The published v2.0.0 Coffea processor completed all 787 files and
940,160,174 entries with its original reconstruction methods. Four
single-process workers committed 200 shards in 170 min 54 s, excluding
preflight and fitting. The uproot file API recorded 95.89 GB in 47,541
requests. The largest sampled worker peak was 988 MiB.
[Published virtual-array completion and resources](../evidence/remote/published-virtual-full-summary.json).

The archive comparison passed 98 of 114 deterministic templates. All 16
discrepancies are trijet signal-region bins, including pseudodata. The
direct comparison with the fresh Core templates passed 99 of 114
deterministic templates after including sumw2. The common-model fit
converged at `ttbar_norm = 0.94553813 ± 0.06926299` with its original
resolution draws. Giving the virtual-array deterministic templates the
Core resolution shapes changed the central value to 0.94512435.
Giving the Core deterministic templates the virtual-array resolution
shapes gave 0.94556796. These swaps quantify the effect of the chosen
resolution realizations for this model.
[Archived-reference check](../evidence/remote/published-virtual-full-validation.json) ·
[Fresh weighted-bin comparisons](../evidence/remote/full-core-vs-published-reconstruction.json) ·
[Full virtual-array fit and covariance](../evidence/remote/published-virtual-full-fit.json) ·
[Resolution-template swaps](../evidence/remote/published-virtual-common-fit-sensitivity.json).

### Full-inventory direct RDataFrame result

The direct RDataFrame integrated control completed all 787 files and
940,160,174 entries in 102 shards. All 23,760 paired slice checks agree
with Core, including flows and sumw2, as do selection counts and
generator-weight sums. The regenerated common-model workspace has no
mismatches at the preset tolerance and a maximum numeric residual of
`5.46e-12`. Its default Minuit result is
`ttbar_norm = 0.94516142 ± 0.08953117`. The default Hessian covariance
differs from Core's. A shared-start profile gives endpoints of 0.865954 and
1.025978, agreeing with Core within `9e-10`.
[Direct RDF and Core profile scan](../evidence/remote/full-bare-fit-profile.json).

Four single-threaded bare RDF workers completed source coverage in
84 min 6 s, excluding preflight, reducer and fitting. They consumed
7,248 cumulative CPU-seconds, with a maximum sampled worker peak of
585 MiB. The eight-worker Core run consumed 8,530 CPU-seconds and peaked
at 775 MiB per worker on the same physics. Bare RDF recorded 112.84 GB
across 11,200 ROOT file calls. The distinct CPU allocations and shared
host timing conditions limit the comparison of full-campaign wall time.
The paired one-file trials use equal allocations.
[Direct RDF completion](../evidence/remote/full-bare-summary.json) ·
[Flow, variance and common-fit comparisons](../evidence/remote/full-bare-fit-validation.json) ·
[Direct RDF workspace](../evidence/remote/full-bare-workspace.json).

### Full-inventory matched Coffea result

The XGBoost-based matched Coffea worker completed the same 787 files
and 940,160,174 events, with full group normalization and no retries.
It used the same eight CPU slots after the Core run. The time to complete
source coverage was 119 min 29 s, about 131,000 input events per second.
Accepted workers used 15,863 aggregate CPU-seconds and peaked at
1,241 MiB per worker. The uproot/Coffea metric reports 115.81 GB requested
over 1,934 chunks. The ROOT and uproot byte counters have different
file API boundaries. The measured cohorts overlapped other jobs on the
shared host and ran at different times. Throughput covers source
processing and per-worker output, with the final merge and fit separate.
[Matched Coffea completion and resources](../evidence/remote/full-matched-coffea-summary.json).

All 102 paired shards agree on reconstruction templates, event counts,
selection counts and generator-weight sums. The comparison checks 23,760
histogram slices across the shards, including flows and sumw2. Twenty-seven
shards have strict BDT-template differences. The fresh full reconstruction
templates give `ttbar_norm = 0.94515906 ± 0.07325909` through the common
model. The workspace matches Core at the validation tolerance, with a
maximum numeric residual of about `7.0e-9`. The default covariance
differs. With a shared starting point both Hessian covariance condition
numbers exceed one million, and the respective profile-likelihood
endpoints agree within `1.4e-9`. The profile comparison and the raw covariance
are retained. [Fit and workspace residuals](../evidence/remote/full-matched-coffea-fit.json) ·
[Matched Coffea workspace](../evidence/remote/full-matched-coffea-workspace.json) ·
[Shared-start profile comparison](../evidence/remote/full-matched-coffea-fit-profile.json).

The first merge identified differences in copied driver files created as
other diagnostics were developed. The revised gate verifies the pinned
executables, analysis worker code, Python frontend, calibration and
model assets, and the worker's read helpers. It keeps the driver digest
counts and copied non-worker file variants in the receipt. All actual
physics worker artifacts match across the 102 shards.

### Full-inventory published Dask-Awkward result

The calver Dask-Awkward route completed all 787 files and 940,160,174
entries in 102 shards. Two local graph workers normally used two threads
each. The campaign reached its final coverage gate in 4 h 3 min 38 s,
with a maximum sampled peak of 1,897 MiB per worker. One exhausted shard
was replayed with one thread and a longer XRootD request timeout. The
final receipt incorporates that verified range. The full Dask run used
local threaded schedulers with remote XRootD input.

All 114 deterministic templates match the published virtual-array output,
including flows and sumw2. They also agree in all 1,982 deterministic
same-range checks across the 102 paired source shards. Both published
Coffea routes pass 98 of 114 deterministic templates against the archive.
Dask-Awkward passes 99 of 114 against the fresh Core reconstruction
templates. The fit to the Dask templates and their original resolution
draws converged at `ttbar_norm = 0.94670949 ± 0.07921111` in the common
model. [Dask completion and resources](../evidence/remote/published-dask-full-summary.json) ·
[Archived-reference residuals](../evidence/remote/published-dask-full-validation.json) ·
[Full deterministic and stochastic comparisons](../evidence/remote/full-dask-vs-published-virtual-and-core.json) ·
[Dask common-model fit and covariance](../evidence/remote/published-dask-full-fit.json).

### Full-production timing at the measured allocations

Every row covers the same official source inventory. The comparison
groups below retain their separate output and inference contracts.
Coverage timing excludes metadata preflight and fitting. The published
ROOT recovery timing includes its histogram merge. The other rows stop
at their range coverage gate.

| Configuration | Logical CPUs | Coverage wall |
| --- | ---: | ---: |
| Core strict C++ with FastForest | 8 | 43 min 4 s |
| Direct RDataFrame with FastForest | 4 | 84 min 6 s |
| Matched Coffea with XGBoost | 8 | 119 min 29 s |
| Published ROOT reconstruction recovery | 4 | 62 min 24 s |
| Published Coffea virtual-array reconstruction | 4 | 170 min 54 s |
| Published Dask-Awkward reconstruction | 4 | 4 h 3 min 38 s |

The shared host, different execution times and CPU allocations limit
causal comparison of these campaign wall times. The matched one-CPU
trials above provide controlled smaller-workload comparisons. The
[full coverage file](../evidence/remote/coverage.json) retains retry
records and individual worker observations.

### Full-scale integration findings

Some matched integrated Coffea shards exhibit rare BDT winner differences
despite agreeing on reconstructed-event counts. The tW replay found one
changed winner among 18,416 selected events. The two ranked candidates
have identical feature tensors across backends. Core/FastForest scored both
`0.999312818` and selected its first maximum. XGBoost scored them
`0.999312758` and `0.999312878`, selecting the other. The two-row replay
reproduces both score vectors without reading the remote event. The
XGBoost raw margins separate the pair by about `2.86e-5`.
In the first eight scaleup files, one of 224,130 winning feature rows
differs. Its two common input tensors are also bit-identical between
workers. In this event XGBoost ties candidates 26 and 27, while Core
ranks candidate 27 higher by one float step. In both cases the
first-maximum rule responds to the different score representation.
This affects exact inference-template parity. Raw-margin ranking is a
candidate Core enhancement to evaluate under a shared ranking contract.
[Event and model evidence](../evidence/remote/tw-bdt-witnesses.json) ·
[Two-row score replay](../evidence/remote/tw-bdt-score-replay.json) ·
[Scaleup event comparison](../evidence/remote/scaleup-bdt-witness.json) ·
[Scaleup score replay](../evidence/remote/scaleup-bdt-score-replay.json) ·
[Paired source-range validation](../evidence/remote/paired-shard-validation.json).

The published ROOT command produced its nine-file histograms and fit.
The monolithic full input attempt ended after 54 min 1 s, when an XRootD
read expired on a W+jets file and the ROOT reader hit a segmentation
violation. It emitted no coverage receipt. The same file passed an
isolated replay on the CERN endpoint with a longer request timeout. The
resumable recovery executes the published functions over disjoint file
groups, holds the full-sample denominators fixed, and skips plot rendering
inside each shard. Its receipts and timing describe that recovery
configuration.
[Monolithic attempt and file replay](../evidence/remote/published-root-full-attempt.json).

The recovery completed all 787 files and 940,160,174 entries, with 102
committed shards and zero further retries. Four single-threaded readers
finished the reconstruction and merge in 62 min 24 s, excluding
preflight and fitting. The largest sampled worker peak was 899 MiB. ROOT
recorded 92.27 GB read in 14,976 calls. This configuration has a different
CPU allocation and analysis scope from the full Core run, which includes
BDT reconstruction and inference.

The recovered output contains all 124 expected templates. Against the
archived bin contents it passed 37 of 114 deterministic templates at
the strict tolerance. Its largest residual was 0.12909 in the signal-region
matrix-element template. The independent ROOT model fit converged with
status 0, covariance quality 3 and `ttbar_norm = 0.92028728 ± 0.08406230`.
Fitting the same ROOT templates with the common pyhf configuration gave
`0.91944209 ± 0.09326902`. The generated Core templates gave
`0.94516282 ± 0.07805660` in that common configuration. The full
archive contains upstream histograms and the published ROOT repository
supplies fit artifacts for smaller tiers.
[Full recovery resources](../evidence/remote/published-root-full-summary.json) ·
[Strict bin residuals](../evidence/remote/published-root-full-validation.json) ·
[Published ROOT fit and covariance](../evidence/remote/published-root-full-fit.json) ·
[ROOT templates through the common model](../evidence/remote/published-root-full-common-fit.json).

Swapping only the ten resolution templates in the common model changes
the central value from 0.94516 to 0.91943 with the Core deterministic
templates, and from 0.91944 to 0.94516 with the published ROOT deterministic
templates. The template swap includes flow bins and variances. The
fitted covariance remains more sensitive than the central value.
[Full-model resolution swap and covariance](../evidence/remote/published-root-common-fit-sensitivity.json).

The pinned ROOT helper derives its Gaussian quantile from the last three
digits of the stored jet pT in MeV. The converted NanoAOD values populate
a restricted set of those digits. On the 1,334,428-event remote nominal
ttbar input, eligible jets at 30–40 GeV use 64 digit values and have a mean
smear of −0.458% from the ROOT helper. The event-keyed smear averages
−0.008% in the same jets. At 80 GeV and above the ROOT helper uses 16
digit values and averages −1.489%, while the keyed smear is within
0.002% of zero. Among eligible jets at 20 GeV and above, the ROOT
smear leaves 14,974 fewer jets above the 30 GeV threshold than the
keyed smear. With a common event and object selection, the two smears
assign 4,100 events to different reconstruction regions. The ROOT smear
leaves 112 fewer events in the control region and 175 fewer in the
signal region. These paired differences demonstrate a different response
on the measured input, separate from ordinary variation between
independent random draws. The audit checks the published helper in a
separate PyROOT process and streams the NanoAOD with the Python XRootD
client. [Jet pT digit occupancy, paired migration and threshold counts](../evidence/remote/published-root-resolution-audit.json).

```bash
"$AGC_PY" benchmarks/audit_root_resolution.py --input-list "$AGC_WORK/integrated-case/inputs.json" \
  --root-checkout "$ROOT_AGC_SOURCE" --output "$AGC_WORK/jet-resolution-audit.json"
```



A Dask-Awkward shard also exhausted its first two XRootD attempts on two
different files. The campaign records those failures before advancing
other shards. A targeted one-thread retry with a 90-second XRootD
request timeout completed the source range at the same CERN endpoint.
The coordinator then reconciled the recovered shard and finalized the
merged templates using the complete receipt. The retry records its
graph width and request timeout.
