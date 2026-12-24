# Core development qualification

The independent project was built against Core v1.1.0
(`90177d4192855ae57dff8a548f2456e5914e5cd8`) and the local
development candidate
(`35a9ed598f9579b1f34ecb8a835b2737ff366978`). The candidate was still at
the previously reported revision when checked. Each release's C++ SDK
and Python bindings were selected from its own prefix. The common ABI
uses ROOT 6.40.04, GCC 11.5.0, Boost 1.88, Python 3.12.11 and CPU ONNX
Runtime 1.24.1. The analysis and references use the unchanged upstream
AGC release `c37bf595519089fb1f20272721c705a20cd34d24`.
[Exact pins](../evidence/development/pins.json), including the ROOT comparison
reference at `ee7946440d27a730d67a366ee495ca5c0735a57e`.

## Cross-release evidence

| Workflow | Public v1.1.0 | Candidate legacy | Candidate strict and checked paths |
| --- | --- | --- | --- |
| Small CMS histogram checkpoint | Released four-worker upstream pass | Fresh C++ and Python | `Define`, `DefineNominal`, automatic jet shifts, union filters, and Python varied TH1 actions. Native terminal manual bookings still use resolved raw RDF columns |
| Six-file CMS | Fresh interleaved C++ control, plus previous public comparison | Fresh C++ | Fresh C++ and Python/Numba with the same small-CMS graph semantics |
| Integrated BDT and reconstruction | Released 242-slice and row audit | Fresh C++ and Python/Numba | Checked collection preparation, shifted BDT inputs and scores, cumulative ML selection, Python batch booking and native TH1 helper. The reconstruction bank is booked at its own earlier graph stage |
| Nine-sample fit | Historical template exports fitted in the public setup | Small integrated checkpoint | Fresh regenerated templates and fits under the checked integrated graph. See the nine-sample report below |
| Twelve-file ATLAS | Released direct-TTree pass | Fresh native/Python oracle agreement | Checked selections and explicit mass/weight bindings. Native MC uses the TH1 helper and Python uses varied TH1 booking |
| Local partition/retry/merge | Released loopback Dask check | The previous nominal execution route remains available | Fresh two-worker Dask retry and reduction using typed source ranges. This exercises the nominal graph with strict definitions enabled |

The [failure diagnostics and minimal reproducer](STRICT_AUTHORING.md) show which
checks reject duplicate producers, missing shifted inputs, stale mappings
and late axis changes. No such failure appeared in the original AGC
production graphs in these runs. Raw RDF terminal actions have caller-owned
bindings. The native integrated and ATLAS graphs migrate their supported
varied TH1 actions to checked booking.

### Event-level results

For CMS the 36,651 source identities are unique as `(run, luminosityBlock,
event)`. All six worker configurations agree on each event's nominal and
scale-up region, its physical observable when accepted, and the eight
nominal b-tag-weight alternatives. The largest difference in the observable
is about `9.8e-12` GeV. There are 15 migrations from outside to 4j1b, 29
from outside to 4j2b, and seven from 4j1b to 4j2b. The identity and region
fingerprints match independently of row ordering.
[Event comparison](../evidence/development/cms-events.json) ·
[Upstream bin/variance comparison](../evidence/development/cms-upstream.json).

The integrated BDT audit validates the input entry identity, feature rows,
scores and winning assignments for nominal, scale-up and keyed resolution.
There are 47,004, 50,004 and 46,308 permutation rows, respectively. The native
feature-function counter measures 3,017 calls for both nominal and eight
weight shifts and 9,051 calls for the two extra kinematic states, with or
without weights. The scores cover the corresponding rows with one active
parity fold. Individual calls inside the BDT library and source-index tuples for the
ordinary trijets remain outside the captured row contract.
[Integrated checkpoints](../evidence/development/integrated-validation.json).

The focused ATLAS input contains 898 entries. All four workers agree on
the 242 selected source entries, including 14 with negative generator
weights. Nominal and shifted scale-factor weights agree entry by entry.
The mass difference is at most about `1.1e-12` GeV in the common-precision
convention. The full twelve-file comparison still checks all 60 histogram
slices, including shifted mass, flows and sumw2.
[ATLAS checks](../evidence/development/atlas-validation.json).
The [direct cross-release comparisons](../evidence/development/cross-release.json)
compare same-input outputs to the v1.1.0 baseline for the small CMS,
integrated and ATLAS checkpoints.

In the nominal partition test, both source ranges commit once after an
injected failure per backend and reproduce the unpartitioned histograms.
The Coffea worker uses virtual arrays within each Dask job.
[Local reduction evidence](../evidence/development/partition-validation.json).

## Performance

The [fresh six-file trials](../evidence/development/six/timing.md) compare the
same source, compiler flags and file bytes. All 18 pass the 20-slice
histogram comparison after a single event loop per RDF worker.
C++ booking was around 6–7 ms at the median for candidate strict and
legacy modes. The legacy wall times spanned 17.68–24.39 s and the strict
times 18.32–20.05 s. This shows no resolved booking penalty for strict
checking on this graph. The event-loop timing and whole-process numbers
vary on the shared node. CPU affinity and sampled CPU/SMT observations
are retained. Page-cache residency and CPU frequency were uncontrolled.

The [integrated performance runs](../evidence/development/integrated-performance.json)
start from one ordinary 1,334,428-event nominal ttbar file. They use
common64 arithmetic, shared BDT input rows, and Coffea's declared-input
record pruning. Each row reports
median whole-process seconds from two fresh trials per backend.

| Active variations | Templates | C++ strict helper, s | Python/Numba strict batch, s | Coffea virtual, s |
| --- | ---: | ---: | ---: | ---: |
| Nominal only | 22 | 12.05 | 38.73 | 53.74 |
| Weight only | 198 | 18.66 | 73.98 | 114.80 |
| Kinematic only | 66 | 27.73 | 84.71 | 124.76 |
| Mixed | 242 | 30.12 | 57.87 | 87.51 |

All 24 trials agree on bins and variances within their configuration. Native
C++ exposed 50, 79, 116 and 145 physical definitions on the shared analysis
node, respectively, and one event loop in each case. The modes were run in
separate blocks on the shared host. Startup variability was particularly
high for the weight-only and kinematic-only comparisons. For example,
Coffea's weight-only whole-process times span 73.32–156.28 s, while its
execution times span 44.64–46.22 s. Use the per-trial phase data when
interpreting these differences. The six-file plain-histogram comparison
uses a different workload.

A [native booking A/B](../evidence/development/booking-ab.json) runs the
same mixed graph and file in two reversed trial blocks. The three modes
produced 242 identical templates and one loop. Median setup booking
times were about 0.276 s for legacy manual, 0.231 s for strict manual and
0.243 s for strict helper. Whole-process medians were 25.35, 28.05 and
28.63 s respectively. The timing range and two-trial sample leave the
helper's performance effect unresolved. The helper's main demonstrated
benefit here is checked binding across each whole TH1 axis. Its manual
control keeps explicit per-label branches.

### Python initialization and reuse

The [disjoint-file session experiment](../evidence/development/startup.json)
splits the six-file input into two independent jobs. Fresh processes each
compile four kernels. In a persistent `AnalysisSession`, the second job
has zero new compilations and four signature hits, and the merged output
matches the verified full-input histogram result. The two session totals
were 44.57 and 48.63 s, compared with 69.36 and 73.21 s across two fresh
workers. Fresh compile time was roughly 10.6–21.3 s per job. Session
memory was still around 958–962 MiB. These figures measure process startup,
graph construction, compilation and I/O in their observed boundaries.
Independent processes continue to compile their own callback
registrations. There is no cross-process Numba artifact claim.

### ND histogram stress and other framework results

The [250,000-entry diagnostic](../evidence/development/stress.json) reproduces
the baseline and no-weight cases with Boost sparse, Boost dense and
Coffea/Hist. The weighted case agrees on all 594 occupied cells with
flows and variances. Coffea's median execution was about 0.17 s and Boost
sparse's about 0.26 s. Fresh Coffea setup was unusually slow in this
environment and dominated its whole-process time. Core also writes its
regular ROOT metadata and histogram output. The profiled sparse
materialization was about 0.22 ms in these runs, much smaller than the
combined event-loop timing. Array construction, transport and fill
remain combined in that clock. The older Callgrind run attributes
instruction share to per-entry filling and transport, with its own
conditions. [Historical storage study](../stress/README.md).

Older integrated systematic and pure scoring experiments remain
[historical](BENCHMARKS.md), including the XGBoost pure-execution advantage
on canonical feature rows. Published Dask-Awkward comparisons use their
own workload and scheduler boundary. A fair AGC match would require a
typetracer-compatible selection and lazy histogram reduction in place of
this adapter's concrete-array materialization. The included Dask retry
test times neither Dask-Awkward physics nor multi-node scaling.
[Coffea v2026.9.0 NanoEvents backends](https://coffea-hep.readthedocs.io/en/v2026.9.0/api/coffea.nanoevents.NanoEventsFactory.html) ·
[Published AGC backend comparison](https://arxiv.org/abs/2609.19753).

## Nine-sample reference and fit

The first file in each of the nine pinned process and variation groups was
processed again under the candidate strict graph. The 10,455,719 events
occupy 22.88 GB. Native C++ with the TH1 helper, Python/Numba, and Coffea
agree on all 1,342 output slices per implementation, including both flows and
sumw2. The comparison uses absolute `1e-8` and relative `1e-10` tolerances
for common64 arithmetic and differently ordered floating-point reductions.
Sample-specific weights use the AGC convention of luminosity times cross
section divided by the input count for that sample. The [sample report
with input checksums and region yields](../evidence/development/nine-samples.json)
retains the process labels, normalization denominators and variation-level
yields. These sample runs qualify the physics and use concurrent jobs.

The published upstream templates use their own arithmetic and resolution
draws. Compare the deterministic slices with the upstream contents and
treat the ten resolution templates as distinct realizations. All three
local workers use the same event-keyed resolution, so those local templates
also pass the matched-bin and variance comparison. There is no upstream
variance contract in the published JSON template snapshot. The
[fresh mass-edge replay](../evidence/development/mass-edge.json) isolates entry
253133 in the scaledown ttbar file. The mass is `370.0` GeV in upstream
float32 and `369.99998990325406` GeV in common64. This moves one event
with weight 1.943941185 between adjacent 4j2b bins. The strict external
report keeps both signed residuals, at flow-inclusive indices 16 and 17.
The full 124-template inventory matches. Exactly 113 of 114 deterministic
templates pass, including pseudodata in both regions.

The fit builds pseudodata from half of each alternate ttbar generator plus
nominal W+jets. It builds both channels with the pinned cabinetry
configuration and applies the pinned rebinning router. The two model
channels each have 11 bins and share the applicable nuisance parameter
names across samples and channels. All three workspace JSON structures
agree at the model input tolerance, including observations and modifier
assignments. C++ and Python are identical. The largest Coffea workspace
entry difference is `1.47e-9`.

| Template producer | Fitted `ttbar_norm` | Uncertainty | Best twice negative log likelihood |
| --- | ---: | ---: | ---: |
| C++ strict helper | 0.97573695 | 0.10535353 | 141.33597698 |
| Python/Numba strict | 0.97573695 | 0.10535353 | 141.33597698 |
| Coffea virtual | 0.97573771 | 0.10518268 | 141.33597712 |

All fits use pyhf 0.7.6 with NumPy and Minuit. Compared with C++, the
largest absolute Coffea parameter and uncertainty differences are
`1.46e-5` and `1.53e-3`. The maximum difference in the 34-by-34 covariance
is `2.86e-3` on the variance of b-tag nuisance parameter 3, 0.87311 for
C++ and 0.87025 for Coffea. The C++ and Python covariances are identical.
These differences are reported as observed fit residuals. The qualification
compares workspaces built from the pinned common model. An external fitted
workspace or parameter covariance was unavailable. The
[historical v1.1.0 fit](VALIDATION.md) used development-snapshot exports.
[Fresh fit and strict upstream comparison](../evidence/development/nine-fit.json) ·
[Candidate workspace](../evidence/development/nine-workspace.json).

## Publication threshold

The physics and integration threshold is met for the tested candidate and
scope, with the upstream arithmetic and random-draw differences recorded
above. The public quickstart currently uses the fetchable v1.1.0 tag. To
make development baseline the public default, its exact Core pin needs to become
fetchable. Rerun the small, integrated and ATLAS strict checkpoints if the
released revision differs. Hosted CI has been prepared and the local
contract suites passed. Full-inventory processing, matched Dask-Awkward
timing, multi-node scaling and larger artificial variations are follow-up
research.
