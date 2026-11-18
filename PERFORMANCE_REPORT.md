# AGC benchmark implementation and performance

The active reference is AGC **v2.0.0**, commit
`c37bf595519089fb1f20272721c705a20cd34d24`. Earlier task-1 results are
archived separately (local artifact `results/20261104-v1.4.0/README.md`).

Five complementary comparisons now exercise RDFAnalyzerCore:

1. **Event processing:** independent native C++ and Python/Numba graphs, a bare
   RDF control and a Coffea adapter. The matched task-2 histogram subset includes
   v2 object quality cuts, systematic acceptance migrations, 4j1b HT, tagged
   trijet reconstruction, one jet-pT shape shift and four b-tag weight pairs.
2. **ML inference:** the actual supplied jet-assignment BDTs, evaluated through
   the C++/Python core BDTManager and Coffea/XGBoost on exact upstream feature
   rows. Both event-parity folds, all 20 features and event-wise winners are
   checked. Feature preparation is outside the timed inference stage.
3. **ATLAS HZZ:** independent C++/Numba graphs, bare RDF and Coffea/BaseSchema,
   with a pinned upstream oracle. All twelve supplied files are used, including
   data, backgrounds, signals, signed MC weights and demonstration variations.
4. **Single-host scaling:** equal 1/2/4/8 physical-core budgets, comparing RDF
   IMT with Coffea Futures workers, two explicit chunk requests and full output
   checks. Results and resource measurements (local artifact `results/20261104-parallel-six-nfs/README.md`).
5. **Branch-payload scans:** the four exact upstream I/O branch recipes with
   matched per-branch reductions, implemented in all four frontends.
   [Contracts and commands](ADDITIONAL_BENCHMARKS.md).

All timed Coffea runners now default to **500k requested events per chunk**.
Default chunk scans use 500k/1M/2M, and new parallel scans use 500k/1M. Smaller
requests remain explicit diagnostic options. Historical measurements below
retain their recorded chunk sizes; the completed 100k/500k scaling scan uses
its 500k series for the primary comparison. Untimed ML feature preparation
retains separate 100k batches to bound combinatorial feature memory.

The new seven-implementation HT10 weights/shape comparison has passed all real
six-file finite and warm controls. Seventeen of78 sustained workers are
accepted at05:40UTC on2026-11-08. A second prelaunch host deferral stopped
the follow-up queue before the next worker. A reviewed bounded successor
launched05:56UTC from the accepted prefix, retaining all original gates and
source/runtime;61new workers remain.
A prelaunch host deferral was explicitly resumed through the existing accepted-
prefix contract; all saved outputs and original thresholds remain required.
Recovered live progress (local artifact `results/20261107-ht-systematics-preparation/recovery-v1/monitor-v2/LIVE_CAMPAIGN.md`)
is separate from the completed measurements below. Every worker uses 37 passes
and 237,778,724 logical events, with an independent 300-second processing gate.
One forward/reverse pair does not establish a final ranking. New optimization controls
are listed in the acceptance queue (RDFAnalyzerCore checkout, `docs/OPTIMIZATION_ACCEPTANCE_QUEUE.md`)
and will wait for the full timing campaign to release its resources.
The [comparison caveats](systematics_ht/COMPARISON_CAVEATS.md) distinguish equal
physics outputs from different graph work, chunk interpretation, package
generations and optional framework features. These differences require separate
controls before attributing an entire timing gap to framework overhead.

See the additional results and diagnosis (local artifact `results/20261104-additional-summary.md`)
for the primary 500k scaling table and new I/O results.

The original two measurements below use the same official 36,651-event ttbar
NanoAOD input; the new six-file campaign is reported separately. Canonical nominal
ML preparation selects 831 4j2b events, giving 47,004 permutation rows. Input,
model, source and executable hashes, environment pins, commands and raw results
are retained with the measurements. ROOT is 6.40.04, Coffea 2026.9.0,
XGBoost CPU 3.0.5. Fresh processes use one CPU (48), one native thread and one
Coffea iterative worker; order reverses between three repetitions. Native C++
compilation is outside timing. Python compilation is included in cold latency.

## Explicit histogram reuse with integrated ML/systematics (2026-11-07)

The complete comparison has **18/18 accepted sustained workers**: nine each for
weight-only and combined shape/weight modes, with integrated feature preparation,
BDT inference, winning assignment and reconstruction. Every worker processes
57,838,068 logical input events over nine passes and >=300 execute seconds.
Three rotated repetitions preserve one event loop, input/runtime identity and
all counts/signed contents/sumw2/flows (198 or242 histograms).

| Mode | Old control kHz | Ordinary kHz | Explicit batch kHz | Paired batch/ordinary time reduction |
|---|---:|---:|---:|---:|
| Weight variations |124.91|124.99|150.83|17.13%|
| Weight + shape variations |70.62|70.07|80.78|13.26%|

Rates are median execute throughput; reductions use median paired times, with
batch faster in all three pairs for both modes. Ordinary/control paired times
are1.29% and0.79% longer respectively, with mixed direction. These small CPU80
residuals remain under investigation; no default promotion follows. This is a
shared-host repeated-input study, not cold-cache or distributed scaling.
Complete accepted report (local artifact `results/20261107-histogram-batch-sustained-v1/SUMMARY.md`),
gated figure and source-hashed metrics (local artifact `results/20261107-histogram-batch-plot-v1/README.md`).

A separate 36,651-event instruction profile matches all three outputs and finds
**29.55% fewer collected event-loop instructions** for the batch. Repeated
histogram-slice filters/count actions account for the reduction; inference,
corrections, histogram fills and input/decompression instructions are unchanged.
Ordinary/control instruction totals differ by only 0.000627%. These instrumented
counts explain removed work, not native throughput or a remaining wall-time
cause. Attribution and scope (local artifact `results/20261107-histogram-instruction-profile-v2/ANALYSIS.md`).
The nine-worker sustained PMU follow-up is now accepted: control/ordinary/batch
execute medians **125.40 / 124.86 / 154.05 kHz**, with batch/ordinary paired median
0.810569 (18.94% shorter). Whole-execute main-thread instructions/input fall29.91%
and cycles/input19.46%; ordinary/control paired median1.000652 has mixed direction.
This does not reproduce a consistent ordinary slowdown on CPU81, while the
CPU80 residual remains unresolved. A source audit found changed generated filter
template contexts; a separate regular-body-preserving candidate passes46 native regressions and
six-file weight-mode plus36,651-event combined-mode numerical readiness. Its
frozen CPU80 PMU follow-up (local artifact `results/20261107-hardware-regular-preserved-cpu80-v1/SUMMARY.md`)
is also accepted: nine sustained workers, execute medians125.37/126.16/154.56 kHz
for old/ordinary/batch. Ordinary/old paired time median0.999040 has mixed direction;
batch/ordinary median0.816709 is faster in every pair. The original CPU80 residual
is not reproduced consistently by this source-preserving control; its historical
cause remains unresolved. No shared-default promotion is established.
Accepted PMU diagnosis and figure (local artifact `results/20261107-hardware-booking-sustained-v1/DIAGNOSIS.md`).
The separate combined authoring/correction candidate (local artifact `results/20261107-authoring-candidate-acceptance-v1/SUMMARY.md`)
also passes all twelve sustained workers. Control/ordinary/correction-only/both
execute medians are70.86/70.75/70.77/80.91 kHz; correction-only/ordinary paired
time median0.999324 has mixed direction, while both/ordinary median0.875910 is
faster in every pair. This workload does not show a correction-only speedup.
Its later module has separate acceptance. Default booking
and frozen campaign runtimes remain unchanged. A detected concurrent shared
archive rebuild at10:08 UTC overlapped the final ordinary worker; its timing
impact is unknown. See the host-activity note (local artifact `results/20261107-histogram-batch-sustained-v1/HOST_ACTIVITY_NOTE.md`).
This thread launched no shared build.

## Native packed collection layout control (2026-11-08)

The separate generated-input control passes **9/9 sustained workers**, with12
shared collection histograms,35,234,640 common events per worker, three rotated
repetitions and at least300 native execute/finalization seconds each. Complete
signed bins, sumw2, flows, exported entries and one event loop agree.

| Packed layout profile | Median native execute kHz | Worker range kHz |
|---|---:|---:|
| Original baseline |85.188|84.554–85.478|
| Current fixed |86.641|86.085–86.699|
| Opt-in per-slot |94.381|94.380–94.532|

Per-slot/baseline paired execute-time median0.902613 means **9.74% shorter**, in
all three pairs; per-slot/fixed is0.916522. These are direct native
NDHistogramManager results, separate from the Python TH1 selection/count reuse
above. `histogramShareCollectionTransport` is false throughout this control.
The small fixed/baseline difference remains unattributed.
Validated PDF/PNG, paired ratios and source-hashed metrics (RDFAnalyzerCore checkout, `benchmarks/ux_packed_slot_layout_20261107/plots-v1/README.md`).

This shared-host synthetic workload shifts pT while retaining equal collection
lengths across systematic slots. It establishes no ragged-slot speedup,
full-AGC/recoil/remote-I/O improvement or default-promotion case. Historical
readiness did not record executable digests; later launch-time identities do
not supply that missing proof retrospectively. The
source applicability audit (RDFAnalyzerCore checkout, `benchmarks/ux_packed_slot_layout_20261107/APPLICABILITY.md`)
keeps scalar recoil observables and unsupported response/region-membership
expansion distinct from collection booking.

The finite post-campaign continuation (RDFAnalyzerCore checkout, `benchmarks/ux_packed_slot_layout_20261107/extra-coverage/followup-quiet-v1/queue.json`)
is also complete and accepted: eight extra numeric/alignment cases, fresh
executable-bound24-case/72-worker readiness and a hardened plan-only result.
It launched no second sustained campaign and rewrote no original timing report.
Remaining gates are representative native analyses, real varied multiplicity,
backend/storage/region controls and attribution before any default change.

## Sustained minimal-HT framework comparison (2026-11-06)

The production-duration repeated-file campaign is complete: **33/33 accepted workers**,
three repetitions per backend, each processing 257,058,080 logical events across
40 ordered file passes and at least 300 seconds of execute time. Every row passes
physics/duration checks; frozen runtimes and input identities remain unchanged.

| Backend | Whole-worker input kHz | Execute input kHz | Peak tree RSS MiB |
|---|---:|---:|---:|
| RDFAnalyzerCore C++ |720.54|725.97|579.4|
| Python steering compiled core |719.53|724.96|623.1|
| RDFAnalyzerCore Python/Numba |564.65|571.78|962.5|
| Bare compiled ROOT |754.47|757.55|566.2|
| Bamboo compiled |724.36|725.56|586.0|
| Bamboo dataframe |573.92|579.35|827.6|
| Modern Coffea, requested 1M |449.84|451.34|876.0|
| Legacy Coffea, requested 1M |416.27|417.31|937.2|
| PocketCoffea, requested 1M |402.65|404.05|1482.1|
| ColumnFlow TAF replay, requested 1M |325.13|326.22|1091.1|
| ColumnFlow persisted workflow, requested 1M |165.97|166.52|2650.9|

Core and compiled Bamboo have essentially equal execute throughput; hybrid steering
preserves the compiled path. Python/Numba is 25.5% ahead of modern Coffea here, while
its execute time remains about 27% above compiled core. Late-pass file intervals
retain the Python/core gap with almost identical ROOT-level read volumes; the gap
is recurring rather than chiefly startup. Core retains about 4.35% more execute
time than bare ROOT. Earlier short controls identify candidate costs, not a full
attribution of these sustained differences.

These are shared-host, local/NFS repeated-data measurements with concurrent pinned
workers, varying concurrency and a verified 12-row continuation import. The six
physical files contain only 6.43 million independent events. Persisted ColumnFlow
includes substantial calibration/selection/reduction and materialization work;
its rate is not a direct kernel comparison. There are no ML or systematic variations
in this minimal-HT workload. Whole-worker spreads and memory outliers are retained.
See the full analysis (local artifact `results/20261106-sustained-validation/ANALYSIS.md`),
plots (local artifact `results/20261106-sustained-validation/analysis-v1/throughput_memory.pdf`),
and all 33 per-worker metrics (local artifact `results/20261106-sustained-validation/analysis-v1/runs.csv`).

The separate six-worker sustained clock A/B also passes: paired median execute-time
reduction 2.92%, with mixed concurrency conditions. The new async/cache controls
continue separately; no tuning default is promoted from partial results.

## Accepted sustained integrated ML and authoring layouts (2026-11-07)

The complete sustained integrated ML/reconstruction campaign (local artifact `results/20261106-systematics-background-v1/ANALYSIS.md`)
passes all **36 sustained workers**, plus twelve calibrations. Each sustained
worker processes 70,690,972 input events for at least 300 execute seconds.

| Mode | Core execute kHz | Python/Numba execute kHz | Coffea/XGBoost execute kHz |
|---|---:|---:|---:|
| nominal | 186.82 | 168.43 | 99.02 |
| eight weight variations | 161.23 | 126.44 | 101.61 |
| two pT shape variations | 91.17 | 83.69 | 43.54 |
| weights and shapes | 84.06 | 71.14 | 42.52 |

These are different physics workloads from minimal HT. Repeated local/NFS input,
shared caches and sequential mode order limit cross-mode conclusions. Coffea's
slightly faster weight-mode number is not an intrinsic benefit of extra work.
The Python/native weight-mode gap prompted an explicit shared-histogram-selection
batch experiment; its sustained acceptance is reported above, with no default changes.

The accepted Numba authoring-layout experiment (local artifact `results/20261106-numba-layouts-sustained-v1/SUMMARY.md`)
passes nine workers at 212,072,916 events each. Original vector/fused scalar/split
execute medians are 553.61/571.16/558.51 kHz. Paired scalar/vector time median
is 0.955984 and split/vector 0.973265, with mixed direction across repetitions.
Both remain opt-in. NRT allocation instrumentation confirms the removed return
allocation and native callbacks, but does not explain the whole Python/native gap.

The bool-column filter comparison (local artifact `results/20261106-bool-filter-sustained-v1/SUMMARY.md`)
also passes all nine sustained workers at 231,352,272 events each. Old expression /
candidate expression / candidate bool-column execute medians are
575.27/578.99/605.35 kHz. Matched bool-column/candidate-expression time ratios are
0.955288, 0.967762 and 0.955687; all observed faster. Ordinary-path differences
vary in direction. This remains opt-in, with the candidate module isolated from
the shared build and no automatic expression rewriting.

## Completed sustained local I/O controls (2026-11-06)

All nine same-binary core workers pass the numerical/one-loop/duration/immutable
runtime/input gates. Median execute rates: baseline **729.78 kHz**, explicit
32 MiB synchronous cache **727.89 kHz**, and same-size async prefetch **729.22 kHz**.
Paired async/baseline execute-time ratio is 1.000764; async/sync is 1.002110.
No local speedup is established. Async increases median peak tree RSS by
89.99 MiB against sync and reads 0.4275% more ROOT bytes / 0.7741% more calls.
All profiles are near one CPU of aggregate process-tree utilization. Local
next-file async opens are skipped, so this is not a WAN overlap result and no
I/O default is changed. See the
complete scope and diagnosis (local artifact `results/20261106-core-io-sustained-v1/ANALYSIS.md`).

## Historical short-job minimal-HT comparison (2026-11-06)

The single-pass figures below characterize short-job latency and preserve their
original source/runtime/host conditions. Use the sustained section above for the
new production-duration repeated-data evidence; the absolute rate changes between
campaigns are not an isolated optimization measurement.

The resumed eleven-backend campaign and 500k/1M/2M array chunk scan are complete:
63 repeated six-file runs pass all counts, histogram bins/flows/variances and
bookkeeping checks, with frozen runtimes verified unchanged. Every native
processing path reports one event loop. Input is 6,426,452 original events with
61,260 selected. This is the **nominal minimal 4j1b HT** subset, separately scoped
from full reconstruction, systematics and integrated inference below.

| Backend | Whole-worker input kHz | Execute input kHz | Tree RSS MiB |
|---|---:|---:|---:|
| RDFAnalyzerCore compiled C++ |564.77|682.85|578.3|
| Python steering same compiled C++ |585.82|682.04|622.0|
| RDFAnalyzerCore Python/Numba |359.59|515.54|962.2|
| Bare compiled RDataFrame |701.08|732.40|564.5|
| Bamboo dataframe |399.54|533.02|835.6|
| Bamboo compiled |656.73|694.52|585.1|
| Modern Coffea, best scanned request1M |386.96|412.54|851.6|
| Legacy Coffea, best scanned request2M |366.23|388.64|859.5|
| PocketCoffea, best scanned request1M |336.00|371.38|1497.2|
| ColumnFlow TAF replay, best request2M |298.84|334.56|1424.5|
| ColumnFlow persisted workflow, request2M |139.41|147.58|3068.1|

Values are medians of three fresh-process repetitions on one logical CPU 97
with thread limits. SMT sibling activity was low but not reserved. Input hashes
pre-read NFS data; these are not cold-storage or dedicated-node measurements.
Modern Coffea improves 331.94 to 386.96 kHz from 500k to its best scanned request;
Pocket improves 278.18 to 336.00 kHz. Actual partitions, not only requests, are
recorded: file boundaries/Runner rounding can make 1M and 2M identical. Larger
chunks also change memory requirements. Hybrid/core spread overlaps; this does
not demonstrate that an extra controller speeds up the same executable.

Worker timing includes imports/setup/JIT/export; execute boundaries differ.
RDFAnalyzerCore includes counters and metadata. Compiled Bamboo build is
separate. Persisted ColumnFlow includes multistage ROOT/Parquet materialization
and local workflow orchestration, so its end-to-end row is not a kernel ranking.
In this historical short-job campaign, Python/Numba was slower in whole-worker latency
than tuned modern Coffea and Bamboo dataframe; compiled core was slower than bare
RDF/compiled Bamboo. The sustained campaign above has a different ordering.
Separate phase controls quantify live Git startup (0.844 s paired median), cache
instrumentation/custom-chain dispatch (0.428 s), nominal systematic masks
(0.298 s) and counters (0.058 s). These are separate controls, not additive
corrections to the table. Remaining post-loop lifecycle is about 5 ms. Feature
removal is diagnostic; counters and variation-aware selections stay enabled.

The pure-Numba scalar HT candidate reduces cold first-result latency by 1.36–2.10 s, mainly
compilation, with no established warm-loop gain. A same-Python-graph native
lepton substitution saves 0.585 s warm execute time, locating a material part in
kernel code plus adapter/ABI costs; it does not prove the bridge alone causes
the gap. A zero-entry global JIT flush costs about 0.053 s and leaves warm
execution essentially unchanged. Remaining Python/C++ attribution is partial.
The internal clock guard now passes deterministic regression, four focused
CTests,23 fresh-installed authoring tests and five exact-output six-file pairs.
It eliminates57 discarded clock reads per19 ordinary entries. Separate A/B
execute medians improve688.44->714.94kHz; median paired execute time is3.14%
lower, with one slower wall-time pair and a large first-baseline outlier retained.
Worker CPU is lower in every pair. This is local reduced-work evidence, not a
universal speedup or a replacement for the immutable main comparison table.
Full findings, including negative and unresolved controls:
diagnosis (local artifact `results/20261106-resumed-validation/DIAGNOSIS.md`).

Full spreads,500k baselines, chunk partitions, commands, resource observations
and raw records: measurement tables (local artifact `results/20261106-resumed-validation/MEASUREMENTS.md`).
Deferred full-native/install/type-check acceptance also passes; see the
UX acceptance record (RDFAnalyzerCore checkout, `benchmarks/ux_native_acceptance_20261106/README.md`).
No full-AGC Bamboo/ColumnFlow, distributed scaling or HL-LHC conclusion follows
from this matched subset. Broader ports remain planned.

## Current development results (2026-11-05)

The running execution log (RDFAnalyzerCore checkout, `docs/AGC_DEVELOPMENT_LOG.md`) is the continuation
reference. New [integrated ML](integrated/README.md) workers begin with original
NanoAOD and include feature construction, core collection inference, candidate
selection and20 histograms. Independent C++/Numba kernels match the pinned
upstream function under an explicit common64 contract on all7587132 candidate
rows. Every winner matches; maximum score delta5.96e-8. Original32 is a separate
contract with one changed winner from tree-split-sensitive feature rounding.

A paired Coffea-only arithmetic control now measures that choice explicitly:
common64 gives 112.49 input kHz and 992 MiB peak tree RSS; upstream original32
gives 119.31 kHz and 818 MiB. This is 6.1% higher throughput for original32,
with three alternating pairs, identical frozen models/runtime and 500k chunks.
Each mode validates its own oracle; the changed winner remains a physics
limitation. Different CPUs/windows prevent using these absolute rates to adjust
the older RDF comparison below.
Precision control (local artifact `results/20261105-coffea-precision-paired-six/README.md`).

Three-repeat six-file histogram-only campaigns (6426452 input events, one CPU):

| Contract | Native core inputkHz | Python/Numba inputkHz | Modern Coffea inputkHz |
|---|---:|---:|---:|
| Integrated nominal ML,20 histograms | 179.83 | 140.58 | 106.69 |
| Integrated normalized ML, two pT shapes+eight weights,220 histograms | 80.77 | 63.93 | 44.80 |

These are separate campaigns, with setup/JIT included and NFS checksum preflight
outside timing. Shared-host load/cache residency are uncontrolled. Raw:
nominal (local artifact `results/20261105-integrated-six-nfs/results.json`),
systematics (local artifact `results/20261105-integrated-systematics-six-nfs/results.json`).
The systematic row audit validates all three states and acceptance migrations;
weight-only changes reuse features and inference, confirmed by native call counts.
[Systematic definitions and limits](SYSTEMATICS.md).

A real released Pocket0.9.13 Configurator/BaseProcessor/HistManager implementation
is validated, alongside a plain legacy Coffea0.7.29/Awkward1 control and modern
Coffea2026.9.0/Awkward2. All use the same XGBoost CPU3.0.5 models and matched
MC bookkeeping. In the500k nominal matrix case, medians are native175.35,
Python135.44, modern105.45, legacy43.26 and Pocket42.93 inputkHz. These initial
legacy/Pocket rates include reading many unused Jet fields; the same stack gap
already exists without Pocket. Explicit pruning lowers legacy/Pocket reads from
3.273GB to1.124GB, with all rows/scores/winners/histograms unchanged. Repeated
pruned histogram timings are collected separately; snapshot-audit rates are
not used as throughput claims.
Original matrix (local artifact `results/20261105-pocket-six-matrix-v2/suite.json`),
pruned row audit (local artifact `results/20261105-pruned-pocket-six-row-audit/results.json`).

The500k/1M/2M matrix preserves identical runtime hashes, but its2M timings are
host-state-confounded: RDF controls also slowed, despite having no chunk option.
1M/2M produce the same six partitions. Do not interpret the slowdown as a2M
chunk penalty or select a default from those rates.500k remains the requested
minimum default; actual chunks can be larger due to Runner balancing.

A separate paired frozen CPU95 optimization test yields native119.68→122.81
inputkHz with repeated geometry caching, or123.29 with a shared fold-input matrix.
Python gives93.54→92.91→94.91: caching improves its loop but increases cold
compilation. Native caching is retained, matrix sharing stays opt-in. This is
a modest workload-specific gain, not an evaluator replacement.
Paired optimization (local artifact `results/20261105-feature-cache-paired-nominal-six-cpu95/results.json`).

Bounded AnalysisSession reuse over three disjoint groups of the six files gives
271.03 versus180.79 inputkHz for one fresh Python process per group,3 alternating
pairs. Numba compilations are[4,0,0] versus[4,4,4]. This amortizes independent-job
startup; it is not a speedup over one combined graph or proof that models/resources
are shared across jobs. Session A/B (local artifact `results/20261105-session-fresh-paired-six/results.json`).
New local range/retry experiments are in `benchmarks/partition_compare.py`;
distributed service/network scheduling and canonical ROOT merging remain distinct.

The Python frontend now includes contextual Numba errors, graph inspection,
compile/job budgets, detached session results, optional persistent TH1D output
and stale-native ABI rejection. Typed CMS corrections reuse native managers.
The frontend now exposes native weights/regions, GIL release and bounded
state-aware signature reuse. Current API4 also adds typed entry ranges and
rejects an older module before a64-bit request could be truncated. The installed
prefix passes doctor and 17 authoring tests. New benchmark
runtimes freeze project dynamic libraries and observe their loaded paths;
external ROOT/XRootD/compiler ABIs remain environment-owned. See
Python installation (RDFAnalyzerCore checkout, `docs/PYTHON_INSTALLATION.md`),
authoring (RDFAnalyzerCore checkout, `docs/PYTHON_AUTHORING.md`) and
CMS authoring (RDFAnalyzerCore checkout, `extensions/cms/docs/PYTHON_AUTHORING.md`).

The minimal nominal [HT authoring benchmark](simple/README.md) now validates
all five frontends against the independent original4j1b slice. Three-repeat
whole-worker rates: native415.11, Python267.61, modern262.93, legacy240.36,
Pocket219.16 inputkHz. Memory:577/961/529/744/1251MiB sampled tree RSS.
This short graph highlights Python cold compilation and Pocket's lifecycle
costs without conflating them with ML feature construction or unwanted Jet reads.

The local range/retry matrix (local artifact `results/20261105-partition-retry-six/results.json`)
is complete:27 validated workers,500k exact ranges, one deliberate post-compute
failure per run. At1/2/4 workers native gives75.72/135.93/235.47 inputkHz,
Python71.21/115.58/172.78, Coffea72.44/126.90/205.37. Native starts each range
in a fresh executable; Python and Coffea keep a process per worker. Python
has higher process/Numba cost as worker count grows; this explains why it loses
to Coffea here despite competitive steady execution elsewhere. Audit per-job
setup/compilation and parent CPU/RSS; don't infer a general per-event Python
slowdown from whole-worker scaling. This is local JSON reduction and injected
retry validation, not a distributed-service or canonical ROOT merge result.

The separate actual Dask matrix (local artifact `results/20261105-dask-partition-six/results.json`)
also completes27 groups with identical coverage/output/retry checks. At1/2/4
workers native gives69.71/136.07/249.98 inputkHz, Python65.15/116.31/176.31,
and Coffea58.42/112.58/192.81. At4 workers sampled tree RSS is2714/4417/3157MiB.
This is a loopback LocalCluster, with explicit CPU affinity and2GiB nanny limits,
plus a sampled child-tree guard for native executables. A separate controlled
allocation proves nanny kill/restart/recovery. It establishes scheduling and
retry behavior on one host; no multi-node/network scalability is established.
Python's per-process Numba startup remains material. A bounded context-replacement
test passes; in-place Client.restart still has an unresolved compatibility issue.

Canonical ROOT merge validation (local artifact `results/20261105-canonical-merge-six/results.json`)
now covers all16 persistent Python range outputs from the six files. The actual
framework metadata_io merger validates20 physical TH1Ds with flows/sumw2, both
direct and hierarchical merging, duplicate parent/leaf and failed+committed retry
rejection, relocated ROOT/sidecar/completion bundles and missing-completion
rejection. This is a separate persistent-output contract; those extra writes are
not silently charged to the older JSON-only comparison.

The synthetic [storage stress](stress/README.md) validates108 workers spanning
occupancy, region cardinality and shape/weight fan-out. It exposes a remaining
RDF weakness on cheap work: baseline Boost sparse277.89 versus Coffea783.66
inputkHz. Native setup~2.4s versus0.77, execution~1.04 versus0.27. Callgrind
identifies histogram filling plus RDF definitions/readers/vector transport;
instruction shares are not wall-time fractions. Compiling the common nine-float
systematic pack improves a paired sparse control278.01→315.38 inputkHz;
zero-variation control507.83→507.31 is unchanged. All cells/flows/variances
match. This useful partial optimization does not close the storage gap or
justify claiming HL-LHC readiness from synthetic data.

The full nine-sample CERN campaign (local artifact `results/20261105-full-nine-cern/results.json`)
completes81 fresh workers,10,455,719 input events and1342 histogram slices.
It includes both reconstruction observables alongside integrated ML, the exact
per-process normalization, four ttbar generator alternatives and W+jets-specific
scale weights. All counts, histograms, flows and sumw2 agree. Aggregate median
input rates are native47.23, Python33.97 and Coffea26.80kHz, dividing total input
events by summed per-dataset worker time for each repetition. This is the
selected starter mix, with common64/keyed-resolution conventions, rather than
full notebook/training/fitting or production-calibration validation.

The exceptions are explicit: W+jets gives74.36/42.14/80.00kHz and single-top tW
Python26.71 versus Coffea28.53. W+jets has only48 nominal ML events/2256 rows;
the CPU/phase records identify cold graph/input initialization and8–10s Numba
compilation as material costs. Native reads89.00MB versus Coffea91.77MB;
these metrics show no excess native read volume. WAN timings vary.
Collected outputs and all eight slower RDF repetitions (local artifact `results/20261105-full-nine-cern-collected-v2/README.md`)
retain phase/CPU evidence. Each backend's ROOT export contains1342 TH1Ds,
read-checked with exact flows/variances; process/variation identities stay distinct.

Controlled multiplicity diagnostics (local artifact `results/20261105-multiplicity-tail/results.json`)
run512 synthetic events at4/6/12/24/32 selected jets, three repetitions per
backend. All22 histograms agree; leading six jets/leptons are identical and ML
outputs remain unchanged from six jets onward. Uncapped trijet reconstruction
accounts for additional complexity. Sampled RSS at6→32 jets is native522→523,
Python968→965 and Coffea266→368MiB. These small files are diagnostic, with500k
requested/512 actual Coffea chunks, not production rates or pileup simulation.

Python's execution timer on the small graph includes deferred ROOT JIT. An
instrumented replay (local artifact `results/20261105-multiplicity-phase-jets6/results.json`)
measures1.0006s JIT within1.1503s run; this is distinct from eager Numba compilation.
The full286-slice disjoint-range session audit matches the one-pass oracle with
kernel compilations[10,0,0] and one loop per partition. It validates reuse without
claiming a real-W+jets fresh/persistent speedup.

A paired provenance test (local artifact `results/20261105-provenance-paired-small/results.json`)
uses the same frozen short graph with live versus explicit staging-time Git
context. Native1.323→0.867s and Python10.159→9.170s whole-worker medians preserve
every output and validate the actual recorded Git mode. Integrated benchmark
runs now use explicit once-per-staging context, recording that collection cost
outside worker rates; `--live-provenance` restores discovery per worker. Framework
Analysis defaults are unchanged. Older campaigns retain their original mode.

Disjoint-range workers now have an opt-in ROOT6.40 source-seeking path with
64-bit bounds and preserved original entry identities. In a three-pair frozen
four-worker A/B, source seeking gives native316.16→349.35 and Python234.80→244.75
inputkHz; all outputs agree. One Python pair regresses, so this remains an
explicit tuning option. Avoiding rejected-prefix traversal explains the saved
work; it is not a general remote-reader speed claim.
Paired range test (local artifact `results/20261105-source-range-paired-six/results.json`).

The sections below retain the earlier processing, flat-row inference and ATLAS
measurements with their original contracts. They must not be mixed with the new
integrated input-event rates or treated as current feature limitations.

## Six-file campaign and rates in kHz

The six nominal ttbar files contain **6,426,452 events in 15.876 GB**.
The supplied input path is on NFS, not a local disk.
Preflight fully reads those paths for SHA-256/Adler32, but cache residency is
uncontrolled. CERN input uses the same ordered files over XRootD; every size,
entry count and server Adler32 matches its NFS copy. Counts, all 20 histograms,
flows and sumw2 agree across the four backends and input locations.

The primary rate is **all input events / whole-process wall seconds / 1000**,
in kHz. It includes startup, graph construction/JIT and execution; validation
and hashing are outside timing. Execution kHz excludes setup but includes
execution JIT and input waits. Selected-event rates would change with cuts and
are not used here.

| Backend | NFS whole-process kHz, median of 3 | NFS execution kHz, median of 3 | CERN whole-process kHz, 1 pass | CERN execution kHz, 1 pass |
|---|---:|---:|---:|---:|
| Bare C++ RDF | 524.40 | 540.71 | 54.54 | 57.18 |
| C++ RDFAnalyzerCore | 482.79 | 508.80 | 65.57 | 68.28 |
| Python/Numba RDFAnalyzerCore | 285.86 | 378.53 | 61.11 | 70.34 |
| Coffea, requested chunk 100k | 171.25 | 174.86 | 16.48 | 16.55 |

NFS repetitions and phase timers (local artifact `results/20261104-ttbar-six-local-repeated/six-local/results-khz.json`),
CERN exploratory pass (local artifact `results/20261104-ttbar-six-cern/six-cern/results-khz.json`).
These are the existing deterministic histogram subset, with ML disabled and
unit normalization. NFS affinity is CPU 48 and CERN affinity CPU 49, one CPU per
worker. The host is shared. CERN is a single pass, so its figures are exploratory.
The NFS three-repeat run freezes the executable and native Python module.
The early CERN pass started before the module was rebuilt; the recorded initial
module snapshot predates the Python worker. A separate artifact note records
this limitation. Subsequent suites freeze their native artifacts before workers
start. Do not use these figures as final full-analysis or cold-storage claims.

The **Coffea chunk scan** requests 25k, 50k, 100k, 250k and 500k with three
fresh processes per size, separately for NFS and CERN. All points must reproduce
the same reference output. Actual chunk entry counts are recorded because the
Runner may balance chunks differently from the requested size. The baseline
100k request produced 64 chunks. Compare against the best measured setting at
each location; the 100k table above is not a tuned Coffea comparison.

Live NFS scan results (local artifact `results/20261104-ttbar-chunk-scan-local/results.json`) and
CERN scan results (local artifact `results/20261104-ttbar-chunk-scan-cern/results.json`) record
kHz, execution kHz, CPU, wall time, RSS, commands and correctness checks after
each point. Their `complete` flag distinguishes partial and final scans. Scans
wait for the corresponding four-backend suite before using its CPU/location.

The phase evidence identifies several costs:

- On NFS, native core processing takes about 12.6 s versus bare RDF's 11.9 s.
  Core also retains cumulative systematic masks, counters and provenance.
  This is measured framework/graph overhead; attribution among those components
  is not yet isolated by individual ablations, so no default change is justified.
- Python's NFS setup includes about 4.3 s compiling four Numba kernels, with
  another 0.66–0.67 s of deferred ROOT JIT in execution. Its execution phase is
  about 17 s. Native executables use the audited ROOT registry optimization while Python
  uses stock ROOT; this is not a pure language comparison. The remaining gap
  to C++ is not all compilation: the Python graph
  and per-event vector bridges differ and need a CPU profile before attributing
  the residual or changing them. Existing persistent-process tests show that
  Numba compilation can be reused.
- CERN is substantially I/O-bound: native core's traced event loop takes about
  94.1 s wall versus 27.9 s CPU. Coffea's whole process takes 389.9 s wall versus
  75.1 s CPU, reading roughly 1.047 GB for this branch subset. Its repeated chunk
  opens/metadata and remote lazy reads motivate the chunk scan. The scan, rather
  than a presumption that 100k is optimal, determines its representative rate.

The NFS scan is complete: **three fresh processes per requested size**, with
all 21 outputs agreeing with the same reference. The large-chunk extension
checks the boundary of the first scan.

| Requested Coffea chunk | Actual chunks | Whole-process kHz | Execute kHz | Peak RSS MiB |
|---:|---:|---:|---:|---:|
| 25000 | 256 | 60.76 | 61.38 | 263.9 |
| 50000 | 130 | 105.46 | 106.97 | 273.1 |
| 100000 | 64 | 171.72 | 175.63 | 294.6 |
| 250000 | 26 | 263.49 | 272.56 | 358.4 |
| 500000 | 14 | 315.34 | 329.93 | 476.9 |
| 1000000 | 6 | 361.61 | 378.48 | 691.5 |
| 2000000 | 6 | 360.66 | 377.22 | 691.3 |

The 1M and 2M requests produce the **same six whole-file chunks**, ranging from
36,651 to 1,337,402 entries. Their small timing difference is run variability,
not evidence that a 1M partition is intrinsically better. Further increases
would not change this partition. The best measured request is 1M, giving:

| Backend | Whole-process kHz | Execute kHz | Peak RSS MiB |
|---|---:|---:|---:|
| C++ RDFAnalyzerCore | 482.79 | 508.80 | 577.8 |
| Python/Numba RDFAnalyzerCore, fresh process | 285.86 | 378.53 | 976.3 |
| Coffea, 1M request / whole-file chunks | 361.61 | 378.48 | 691.5 |

Tuning improves Coffea about **2.1 times** versus the 100k baseline. Native core
is about **1.34 times** faster than tuned Coffea here; fresh Python takes about
**26.5% longer**. The Python/tuned-Coffea execution rates are almost identical.
Python spends about 4.3 s compiling Numba kernels during setup, explaining most
of its roughly 4.7 s whole-process deficit. Cold compilation stays in the
reported total. Higher Coffea throughput also changes the memory comparison:
whole-file Coffea uses more RSS than native core on this dataset. These are
workload-specific measurements, not a universal chunk recommendation.

25k–500k scan (local artifact `results/20261104-ttbar-chunk-scan-local/README.md`),
1M/2M extension (local artifact `results/20261104-ttbar-large-chunks-local/README.md`).
CERN scans and their large-chunk extension are now complete. Their measured
tuned rates are reported below and must not be inferred from NFS results. The
live complete summary (local artifact `results/20261104-ttbar-complete-summary.md`) updates as
points finish.

A separate three-graph Python reuse check (local artifact `results/20261104-ttbar-six-python-reuse/result.json`)
identifies the startup contribution: the later graphs reuse all four Numba
kernels, compile none, spend about 0.33 s in setup and 15.99/16.50 s executing,
giving 393.8/382.0 kHz for setup plus execution. Every graph reproduces the same
histograms/counts. These are graph rates in one persistent process on CPU 52,
not whole fresh-worker rates and not a persistent-Coffea comparison. The evidence
supports persistent worker/kernel reuse as a Python usability/performance
priority; it does not justify deleting cold compilation from reported totals.

The chunk measurements also identify where Coffea improves: the 100k baseline
reads 1.047 GB, while the whole-file partition reads 0.889 GB, essentially the
same payload reported by native ROOT. Its execution wall time outside the
Runner's measured `Processor.process` interval falls from about 18.4 s to 2.7 s;
the measured processor interval falls from about 18.3 s to 14.3 s. The large
reduction outside the processor and the lower read volume are consistent with
avoiding repeated chunk setup, metadata work and overlapping basket reads.
Those subcomponents are not independently profiled here. This evidence rules
out treating the original 100k result as Coffea's intrinsic event-kernel limit.

The [campaign plan](BENCHMARK_PLAN.md) supplies exact commands, the ATLAS HZZ
port specification, integrated-ML prerequisites and further AGC comparisons.
All twelve ATLAS files now also pass complete checksum and physics-output checks;
the direct-processing port is implemented as described below.

### Completed CERN Coffea scans

All **21 workers** pass the same histogram/count checks. Medians of three fresh
workers per requested size, all 6,426,452 input events counted:

| Requested chunk | Actual chunks | Whole-worker kHz |
|---:|---:|---:|
| 25k | 256 | 5.43 |
| 50k | 130 | 10.56 |
| 100k | 64 | 16.96 |
| 250k | 26 | 25.22 |
| 500k | 14 | 31.86 |
| 1M | 6 | 39.28 |
| 2M | 6 | 38.41 |

The 1M/2M requests produce the same six whole-file partitions; their small
difference is variability. Tuning improves the baseline-request Coffea rate
substantially. Native core's 65.57 kHz and Python's 61.11 kHz remain single-pass
CERN observations, versus the tuned Coffea median of 39.28 kHz. The observed
rate ratios are about 1.67 and 1.56, respectively; repeated matched-budget RDF
runs are still needed for uncertainty-controlled comparisons. Raw rates, ranges,
input checks and copied final JSON are in the
completed CERN collection (local artifact `results/20261104-cern-collected/README.md`).

The CERN collection (local artifact `results/20261104-cern-collected/README.md`) rechecks and
copies scan outputs as they arrive, including ranges, actual chunk counts and
source hashes. It labels the collection final only when both the initial scan
and 1M/2M extension finish. Native CERN reference rates remain single-pass
measurements. Do not treat a completed individual chunk setting as completion
of the full tuning scan.

Subsequent [graph and ML-overhead experiments](GRAPH_EXPERIMENTS.md) preserve
the bundled default, test split/hoisted reconstruction, and compare routing,
output and packed-feature input without changing public C++ signatures.

## ATLAS HZZ: complete twelve-file direct-processing comparison

The user's files in the local ATLAS input directory match independent
reference downloads by SHA-256: **302.33 MB, 943,430 input events**. Of these,
889,079 pass selection, including 56,263 negative-weight MC events. The contract
preserves sample normalization, 34 mass bins, nominal and four MC variations,
60 combined/per-sample histogram slices, flows and sumw2. Three fresh workers
per frontend, one CPU (52), NFS input and local `/tmp` worker outputs give:

| Backend | Whole-process kHz | Execute kHz | Peak RSS MiB |
|---|---:|---:|---:|
| Bare C++ RDF | 328.13 | 586.29 | 705.6 |
| C++ RDFAnalyzerCore | 366.56 | 543.37 | 689.7 |
| Python/Numba RDFAnalyzerCore | 107.92 | 214.94 | 1307.3 |
| Coffea, 500k request / one chunk per file | 234.21 | 292.90 | 665.6 |

Rates count every input event. Artifact freezing, oracle validation and the
campaign's once-only Git snapshot collection are outside worker timing;
separately measured stage-out takes 0.007–0.046 s. All twelve outputs match the
oracle at `rtol=1e-10`, `atol=1e-8`. Native core/bare use the audited ROOT
registry optimization; Python uses stock ROOT, so this is not a language-only
comparison. The bare/core execution ordering is consistent with framework
overhead; their whole-process ordering also reflects different input setup,
cache and counting lifecycles.

An independent Coffea chunk sweep (three repetitions each) gives 124.32 kHz
at 50k (27 chunks), 161.78 at 100k (19), 203.79 at 250k (13), and 234.21 at
500k (12). Larger requests would retain one chunk per file. Thus the comparison
uses the best measured ATLAS setting. See [full results and commands](atlas/README.md).

**Precision is explicit:** original float32 Vector coordinate conversions and
Cartesian addition can put masses into different bins. Every frontend and the
unmodified upstream processor therefore receives a common float64 kinematic
view, retaining original float32 weight arithmetic. The original-precision
audit records bin-content changes in 24 slices, with identical selected counts.
This is strict agreement under matched precision, not bitwise reproduction of
the original float32 notebook. The four-lepton selection follows the FuncADL
query; the pinned UprootRaw query's visible omission is documented. ServiceX
extraction and statistical fitting are not timed or claimed as implemented.

### Slowdown investigated: repeated provenance discovery

Initial native core was slower than Coffea. Scratch output alone did not remove
the delay. Twelve Analyzer instances repeated `git status --porcelain` over the
NFS checkout, typically costing 0.3–0.5 s each. Configured, caller-owned
`metadataAnalysisGitHash`/`metadataAnalysisGitDirty` snapshots now skip those
subprocesses, preserving an explicit provenance source and live-Git fallback.
Partial or malformed snapshots fail; no implicit stale process cache is used.

An alternating same-executable A/B gives median **167.29 → 377.54 kHz** worker
throughput. Including fresh snapshot collection once per worker gives
**167.16 → 334.97 kHz**. The snapshot first-run outlier is 180.96 worker kHz;
the other runs are 377.54/379.85. All outputs agree. The benefit applies to
multi-Analyzer workers on this checkout; single-graph jobs do not incur twelve
queries. See A/B evidence (local artifact `results/20261104-atlas-provenance-ab/results.json`)
and configuration contract (RDFAnalyzerCore checkout, `docs/METADATA.md#explicit-analysis-git-snapshots`).

Python remains slower. Four Numba kernels compile once per fresh worker in
about 2.95 s, then are reused across samples. Phase hooks measure **2.102 s of
deferred ROOT JIT inside 4.368 s of execution** over twelve sample graphs.
Cold compilation stays in the rate. Persistent workers and avoiding repeated
native wrapper/graph compilation are concrete next priorities; residual
non-JIT overhead has not been fully attributed. No custom C++ analysis kernel
is called from Python.

## Real six-file ML preparation and inference

New chunked canonical preparation processes all **6,426,452 independent input
events**, selecting **136,365 events / 7,587,132 permutation rows**. Exact pinned
upstream functions operate on NanoAOD-behavior arrays; permutation lookup reuse,
chunked TTree writes and streamed NPZ assembly bound preparation memory.
At 100k input events per chunk, preparation takes **75.35 s**, peaks at
**595.9 MiB**, and produces about 156 MiB of features and 146 MiB of references.
These preparation figures belong to the upstream/Coffea path, not RDF feature
construction. Small-file streamed features, scores, counts and identities match
the eager reference exactly; the six-file suffix independently matches the same
canonical rows. See validation (local artifact `results/20261104-ml-stream-validation.json`).

Three fresh workers per backend on CPU 53, including model setup, input and
ZLIB-level-1 score output, give the following pre-sharing baseline:

| Backend | Permutation rows kHz | Selected canonical events kHz | Peak RSS MiB |
|---|---:|---:|---:|
| C++ RDFAnalyzerCore | 258.98 | 4.655 | 735.4 |
| Python RDFAnalyzerCore / core BDT plugin | 248.31 | 4.463 | 735.4 |
| Coffea/XGBoost, requested 500k rows | 323.08 | 5.807 | 829.1 |

These rate units differ from the all-input-event histogram rate: a selected
event generates many permutation rows. Feature construction is outside timing.
All nine outputs agree with canonical scores (maximum absolute difference
`5.96e-8`) and every winning index agrees. The frozen native artifacts preserve
this baseline. See raw runs (local artifact `results/20261104-ml-real-six/results.json`) and
[reproduction/scope](ML_BENCHMARK.md).

The larger independent sample exposes a real inference throughput deficit that
the small/repeated-row tests did not establish. The investigation identifies
duplicate ordered input packs for the two fold models, per-row RDF column
dispatch versus bulk XGBoost evaluation, and TTree snapshot costs. A controlled
packing A/B and an event-loop instruction profile investigate these separately;
their conclusions are recorded in the ML benchmark. Output compression is
matched, but basket layouts remain backend defaults. Do not attribute the
whole residual to FastForest arithmetic or claim integrated ML throughput.
Shared packing improved alternating median whole-worker throughput by only
0.5%, so that candidate was removed. The retained change fixes explicitly
named variations in `DefineVector`; BDT scores now follow those varied inputs.
The event-callback Callgrind profile places 26.14% of self instruction references
in FastForest evaluation, with substantial reader, column-dispatch, compression
and snapshot work. Instruction fractions are not wall-time fractions. Final
rebuilt C++/Python graphs again validate all 7,587,132 scores and winners;
post-fix evidence (local artifact `results/20261104-ml-final-validation/results.json`).

A three-repeat inference chunk scan gives Coffea **284.24 / 323.08 / 323.79
krows/s** for requested 100k / 500k / 2M rows, respectively (76 / 15 / 4 actual
chunks). All scores and winners agree. Reported peak RSS rises from 796.2 to
949.8 MiB across those settings. The two larger rates are close; a global
optimum is not established. The best measured setting leaves the RDF inference
deficit visible. Scan summary (local artifact `results/20261104-ml-chunk-summary.json`).

A subsequent preloaded-matrix evaluator comparison isolates FastForest plus
its logistic transform from RDF, against XGBoost CPU on the same rows/models.
Three alternating fresh workers per evaluator, each with one full warmup and
three timed passes, give **425.08 versus 428.54 krows/s**. All scores agree with
the canonical reference. The approximately 0.8% difference does not explain
the original roughly 25% whole-worker time deficit. The evidence points toward
costs around model evaluation rather than a substantial FastForest disadvantage
for these forests. These are warm evaluation-only rates with pre-split folds;
they cannot be directly subtracted from graph timings as an exact attribution.
See [setup and raw evidence](ML_BENCHMARK.md#direct-evaluator-comparison-fastforest-versus-xgboost).

## Reconstruction granularity and ML-overhead experiments

The [full experiment report](GRAPH_EXPERIMENTS.md) retains configs, frozen
artifacts and raw numerical comparisons. On six NFS files, three fresh native
workers per layout after an untimed input pass give bundled **486.75 kHz**,
the same subkernels fused **486.69**, split **477.48**, and hoisted geometry
**474.18**. The gated-geometry check also regresses. An eight-pT-variation probe
on one real file likewise gives no gain from splitting or hoisting. More
columns and intermediate containers can outweigh the invariant work saved for
this selection/multiplicity. The fused control distinguishes graph granularity
from changes in the underlying selection/container algorithms. The bundled
default is retained.

Nine frozen-module Python workers give bundled **276.01**, split **269.68** and
hoisted geometry **262.98 kHz**. All outputs agree. Persistent-process tests
also regress after splitting, with zero Numba compilation on later graphs;
the additional calls/intermediates are not just a cold JIT issue.

For ML, a retained opt-in **`bdtCombineModels=true`** path groups eligible
two-model/shared-feature evaluations without changing public signatures or
individual gates. The default stays false. Three final pairs on identical
scalar feature files give native **261.61 → 273.44 krows/s** (about 4.5%) and
Python **248.81 → 254.65** (about 2.3%), with all scores and winners checked.
Input/gate variation mappings and both/one/no active gates have regression
coverage. Varied gates, larger groups and caller-supplied packs fall back.

A separate physical-layout experiment retains the same feature values in one
float32[20] branch and uses existing input aliases. It reaches native **314.37**
and Python **297.66 krows/s** through the plugin. ROOT reads more compressed
bytes but fewer calls/columns. This changes file layout and compression/basket
behavior, so it is not a same-file framework speedup or a matched packed-input
Coffea comparison. Consolidated native routing and checksum-vs-snapshot controls
are documented separately, with their altered authoring/output contracts.

## Original small-file measurements

### Event processing: one real file

| Backend | Whole-process kHz | Median wall s | Process CPU s | Peak RSS MiB |
|---|---:|---:|---:|---:|
| bare | 28.84 | 1.271 | 1.112 | 529.4 |
| core | 24.92 | 1.471 | 1.109 | 530.2 |
| python | 3.08 | 11.898 | 10.643 | 939.5 |
| coffea | 14.24 | 2.574 | 2.101 | 237.8 |

Raw runs and output comparisons (local artifact `results/20261104-v2.0.0/event-processing/results.json`).
Native core and bare-RDF CPU are close. Python's median Numba compilation cost
was 8.227 s; the four kernels are compiled before lazy execution. A separate
persistent-process test reused all four signatures without compilation. Its two
warm graphs took approximately 0.330 s setup and 0.357 s execution each, with
identical output. These warm figures are not fresh-worker latency.

### ML inference: 47,004 canonical feature rows

| Backend | Median wall s | Process CPU s | Peak RSS MiB |
|---|---:|---:|---:|
| core | 1.871 | 1.461 | 528.6 |
| python | 3.525 | 2.460 | 599.0 |
| coffea | 2.472 | 2.003 | 251.5 |

Raw runs and per-score validation (local artifact `results/20261104-v2.0.0/inference/results.json`).
FastForest's maximum probability difference from XGBoost is
`5.960464477539063e-8`; all 831 winning permutation indices agree. Python uses
core BDTManager here; no Numba analysis kernel is required for supplied core
inference functionality. Its cold ROOT graph compilation remains visible.

### ML inference: 940,080 repeated feature rows

| Backend | Median wall s | Process CPU s | Peak RSS MiB |
|---|---:|---:|---:|
| core | 8.489 | 8.063 | 645.4 |
| python | 10.695 | 9.597 | 719.2 |
| coffea | 10.244 | 9.726 | 330.5 |

Raw repeated-load runs (local artifact `results/20261104-v2.0.0/inference-20x/results.json`).
These repeat canonical events 20 times; they are not 20 times more independent
physics data. All per-score and winner checks pass. The Python wall gap versus
Coffea is about 4.4%, while its process CPU is slightly lower.

A separate diagnostic trace measures Python's deferred ROOT JIT at 1.253 s
inside an 8.864 s RDF run. Subtracting that measured phase leaves about 7.611 s,
close to the native run's 7.550 s. This explains the remaining Python execution
latency in that trace; it does not make the cold total disappear or establish
large-scale distributed performance. Native and Python retain a larger RSS
footprint than the Coffea adapter.

## Correctness and scope

Systematic-manager use is explicit: CMS pT-shift reconstruction and acceptance
use dependency propagation and per-variation masks. CMS analytic weight slices
are calculated/booked manually on nominal objects. ATLAS registers final mass
and weight mappings; it does not propagate lepton energy shifts through
reconstruction. Standalone timed ML disables systematics. See the
[wiring audit](SYSTEMATICS.md) before interpreting these tests as a generic
systematic-scaling benchmark.

Event processing agrees for all 20 histogram slices, flows and sumw2, with
nominal 4j1b/4j2b counts 322/831 and shifted counts 330/867. Each RDF graph runs
once. The native/Numba selection tests cover strict thresholds, quality cuts,
nonfinite jet pT and jet-ID bit behavior. The upstream processor's
`isTightLeptonVeto` tests bit 2; prose describing `jetId==6` is less general.

Inference uses pinned upstream feature functions and permutation order,
including the upstream unwrapped phi differences. The exporter converts the
XGBoost probability prior to the raw base margin FastForest expects. Each score
is compared to XGBoost. Numerical ties are reported separately from materially
changed winners; the actual measured sample has no changed winner indices.

This is not full upstream notebook execution. Event processing uses unit
normalization and analytic b-tag formulas rather than comparing correctionlib
call overhead. Stochastic resolution shifts, alternative samples, W+jets-specific
variations, all integrated ML histogram slices, fitting, Triton, ServiceX,
PocketCoffea and distributed scaling remain outside these measurements. The
CMS extension is not required by the simplified AGC corrections and is not
benchmarked by this workload.

## Performance investigation

The first task-1 native implementation was slower than Coffea on the small
file. ROOT phase timers identified roughly two seconds of unnecessary inferred
histogram action/small mask-union JIT. Explicit scalar histogram types and
compiled small boolean unions remove that work. Native trijet reconstruction
also repeated four-vector trigonometry for every candidate. Caching one
Cartesian vector per selected jet reduced execution from 0.535 to 0.454 s in
three alternating task-1 repetitions, with equal histograms/counts. These are
archived task-1 optimization results, not v2 timing comparisons.

The v2 inference investigation found duplicate forest parsing during plugin
setup. Named resources now load once per manager; the alternating test reduced
median startup from 2.283 to 2.094 s and process CPU from 2.455 to 2.261 s while
preserving every score and winner.

The generic 20-float feature packer also compiled an interpreter factory. Common
homogeneous float widths now use compiled callables. In a small alternating
A/B, the first compiled version reduced total wall time by 17.7%, process CPU
by 21.3%, and peak RSS by 59 MiB. The final version matches the generic callable's
reference arguments; a diagnostic comparison found similar timing for value
and reference versions. The execution-stage boundary initially looked worse,
so the larger repeated workload was checked before retaining the default.

In the matched 20x A/B, the final compiled packer reduced median total wall time
from 10.191 to 8.592 s and execution from 7.693 to 7.561 s. Scores and winners
agree. The larger test does not show a sustained throughput regression. Removing
earlier JIT changes when later initialization is charged; compare total costs
and explicit traces rather than assuming phase boundaries are invariant.
Other widths/types/layouts preserve the generic cached path. The source and
frozen-executable comparisons are in the v2 evidence directory (local artifact `results/20261104-v2.0.0/README.md`).

Cold Python event processing pays Numba compilation of four kernels plus ROOT
expression/action compilation. In-process signature reuse avoids repeated Numba
compilation; it does not remove compilation from a fresh batch worker. Python
ML inference already uses a core plugin, so its extra cold cost is principally
ROOT import/graph compilation, rather than Python interpreter callbacks per
permutation. Per-row RDF dispatch and repeated model-input packing differ from
XGBoost's bulk evaluation.

The bare control omits normal Analyzer input/provenance/counter services.
Core's extra setup is observable, while its event-processing time is close to
the bare control. Provenance includes Git queries: a separate local
`git status --porcelain` measurement took 0.22 s. This is one measured setup
component, not a complete attribution of the difference. Metadata remains
part of normal Analyzer runs.

## Usability implications

The Python graph now owns its config and compiled function lifetimes, provides
typed settings, supports dependency-aware variation propagation and exposes
lazy counts/standard histograms. Custom event algorithms are Python/NumPy
compiled by Numba; users do not write C++ wrappers or pass raw function addresses.
Inference provided by the framework is called through existing plugin bindings.
This makes the C++/Python comparison meaningful at the authoring level.

For short analyses, cold Python latency and installing a matching ROOT/Numba
stack remain weaknesses. For complex analyses, explicit-label propagation,
migration-safe masks and graph reuse are useful foundations, but CMS-specific
support and packaging need broader production validation. Typed corrections,
inspection, local installation and integrated ML/systematic coverage were added
in the2026-11-05 stage above, including released PocketCoffea measurements.
Coffea's array-oriented workflow and ecosystem remain a relevant usability reference.

The trijet algorithms still have cubic candidate growth. The native/Numba
implementations cache per-jet vectors; the Coffea adapter materializes candidate
arrays per chunk. High object multiplicity should be tested explicitly before
extrapolating either implementation to high pileup. ML caps permutations at the
six selected jets specified upstream, which bounds that workload.

## Interpretation and remaining work

These measurements cover a small startup-sensitive file, a 15.88-GB six-file
NFS/CERN campaign, a small ATLAS collection and canonical ML row workloads on a
shared host. Preflight pre-reads NFS input, but cache residency is uncontrolled;
CERN server caches are also uncontrolled. Variability is visible in raw repetitions. Wall time includes process
startup/shutdown; CPU metrics are process CPU, excluding CPU used by separate
Git subprocesses. RSS is a process high-water mark, not an allocation profile.
ROOT's runtime footprint is already visible in the bare baseline; adding Numba
and LLVM raises Python memory further. Detailed allocation attribution remains
future work.

A repeated canonical feature matrix provides a controlled inference-load check,
not additional independent physics events or a claim about HL-LHC data input.
HL-LHC readiness needs event/file/object-multiplicity and systematic-count
sweeps, matched thread/process budgets, remote I/O, memory/worker limits,
scheduling and reduction measurements. See the
implementation roadmap (RDFAnalyzerCore checkout, `docs/PERFORMANCE_AND_USABILITY_ROADMAP.md`) and
[ML reproduction instructions](ML_BENCHMARK.md).

## Validation

The latest installed authoring API4 passes `doctor --numba --cms` and all 17
Python authoring tests using the installed frontend and native module, including
cross-file ranges and source entry identities above 2³². The
current AGC contract suite passes 41 tests. Nine rebuilt CTests cover output
sinks, provenance, systematic propagation/bundles, bindings/authoring and CMS
infrastructure/native authoring; all pass. Separate CMS object/example and
64-bit DataManager range checks also pass. Logs, artifact hashes and the exact
scope are preserved in final local validation (local artifact `results/20261105-final-validation/README.md`).
These are local checks; no hosted CI run or multi-node deployment is claimed.

The subsequent graph/granularity work passes five rebuilt focused CTests,
19 AGC Python contracts and five optional Numba authoring tests. Measured
native/Python snapshots retain matching histograms or all scores/winners;
checksum-only ablations have their separately documented moment/count contract.
Varied-gate grouping fallback and caller-provided packed inputs are checked.
Experiment validation (local artifact `results/20261104-graph-experiment-validation/`).

The ATLAS/streaming/variation work rebuilt affected native targets and passed
nine focused CTest targets: provenance, DataManager, BDTManager, systematic
propagation/bundles, Python bindings/authoring and both AGC contracts. BDTManager
was rebuilt/rechecked after removing the unproven shared-pack candidate. All
17 AGC Python contract tests and all five optional Numba-enabled authoring tests
pass. The direct Numba test initially lost ROOT from an overwritten `PYTHONPATH`;
preserving the wrapper's ROOT path resolves that environment error. All twelve
ATLAS benchmark workers and nine smaller-chunk Coffea workers pass the oracle.
The final real-ML C++/Python rebuild preserves every score and winner. Logs are
in current validation (local artifact `results/20261104-atlas-ml-validation/`).

For the earlier v2 stage, all 12 selected CTest targets passed after rebuilding the affected native tests
and Python module: dataframe packing, BDT loading/reuse, plugin lifecycle,
systematic propagation/bundles, corrections, histogram manager/config, Python
bindings/authoring and AGC workload/comparison contracts. The direct optional
Numba-enabled authoring suite passed all five tests using the isolated benchmark
interpreter. The regular repository environment does not install optional Numba.
The AGC contract suite includes six Python checks for histogram/score corruption,
missing rows, numerical winner ties and v2 cut boundaries; its native workload
suite also compares cached trijet reconstruction to the original P4 algorithm.

Build and test logs (local artifact `results/20261104-v2.0.0/validation/`). Syntax, whitespace and
repository skill metadata/link checks also passed. A representative bounded vjet
replay retained equal output across 228 objects before the later BDT/packer
changes; no deployed production-worker validation is claimed. Public C++
signatures were not changed, and existing analysis/production artifacts were
preserved.

## HT-only weights/shapes: cross-framework correctness gate

The new [HT10 comparison](systematics_ht/README.md) now passes the same actual
fifteen-event ROOT-file oracle across compiled RDFAnalyzerCore, bare RDF,
independent Python/Numba RDFAnalyzerCore, modern Coffea Runner, Bamboo dataframe
and historical ColumnFlow TAF/ChunkedIO. The
full six-backend acceptance (local artifact `results/20261107-ht-systematics-preparation/private-v5/SIX_BACKEND_CORRECTNESS.json`)
checks exact15input/5nominal/6shifted counts, all ten27-cell histograms with
flows/Sumw2, generator/sign bookkeeping, and common input/contract identities.
RDF workers execute one loop; array workers prove one appropriate input pass.
Coffea/ColumnFlow request500k chunks for this tiny fixture. These are numerical
readiness tests; their short timings are not performance comparisons.

The states are nominal, float32 jet-pT×1.03 with full reselection, and eight
analytic first-four nominal selected-jet weight alternatives. Both acceptance
migration directions, strict boundaries, empty collections, unsorted jets and
negative-weight overflow are represented. Core/Python use the actual native
SystematicManager; Bamboo uses automatic nuisance branches; ColumnFlow reuses
pinned TAF selectors/producers in an explicit event kernel. This does not test
ColumnFlow's persisted shift/task lifecycle. Histogram normalization is one;
generator/sign sums are separate all-input bookkeeping. These analytic weights
are not calibrated CMS b-tag corrections, and the pT scale is not a calibrated
JEC/JER uncertainty. Existing integrated ML/correctionlib/resolution benchmarks
remain separate; this smaller slice omits trijet/4j2b/ML/fits.

Failed initial compile/fixture/schema/backend attempts remain in the private
execution evidence. Fixes include standard NanoAOD vector/candidate fixture
fields and an explicit unit nominal Bamboo weight before shape cuts. Common
file identities were re-established after fixture changes; earlier outputs were
not silently mixed. The
[next gates](systematics_ht/COMPARISON_PLAN.md) distinguish finite equivalence
from >=300 seconds of actual processing per reported worker. The accepted local
real-six follow-up below closes the finite data/range checks; sustained phase
calibration and common replay remain separate.

The additional generated compiled-Bamboo mode also passes the full fifteen-event
oracle: compiled acceptance (local artifact `results/20261107-ht-systematics-preparation/compiled-bamboo-v1/NATIVE_ACCEPTANCE.json`).
All seven implementations subsequently pass a common two-pass alias replay:
complete replay acceptance (local artifact `results/20261107-ht-systematics-preparation/all-backend-replay-v1/ALL7_REPLAY_ACCEPTANCE.json`).
Counts become30/10/12, with contents, sumw2 and bookkeeping scaling linearly.
Coffea and ColumnFlow record exact complete ranges for both aliases. This closes
finite replay correctness; it does not replace real-file or >=300-second gates.


### HT10 real local six-file finite validation, 2026-11-08 CET

The six physical ttbar files are staged byte-identically from NFS to local XFS:
15,876,140,320 bytes, with source/copy/readback SHA and physical identity checks.
All eleven rows now pass the same real-data comparison across seven
implementations, including500k/1M/2M Coffea and historical ColumnFlow chunk points.
Each processes6,426,452 events, selects61,260 nominal and63,830 shifted events,
and matches every histogram flow/content/variance cell and generator/sign sum.
Native workers report one ROOT loop; array workers prove complete ordered file
and entry-range coverage. All15 owned process groups are absent after cleanup.
Independent audit (local artifact `results/20261107-ht-systematics-preparation/local-real-queue-v1/independent-audit-v1/ACCEPTANCE.json`).

The complete finite campaign takes331.347seconds including gating, byte checks,
startup and eleven workers; its individual processing windows are short. They
are explicitly **not** five-minute sustained results. The
provisional setup/window/kHz table (local artifact `results/20261107-ht-systematics-preparation/local-real-queue-v1/coarse-calibration-v1/README.md`)
is calibration input only: native windows can include deferred JIT/finalization,
whereas array windows include opening/schema/reduction. Independent public ROOT
phase clocks, a matched multipass warm pilot and a common replay factor must
qualify future sustained comparisons. Repeated physical files measure revisits
with uncontrolled caches, not unique-data ingestion or HL-LHC distributed scale.
The analytic HT10 systematic/physics coverage described above is unchanged.
