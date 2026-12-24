# Remote execution and computational cost on Core development

This study uses the frozen Core development candidate
`423daba36b6ac02c39800c140e787e36ffc2845a` and the
[upstream revisions and releases from the full remote campaign](REMOTE_CAMPAIGN.md).
Its controls use the same CMS selection, normalization, correctionlib payload,
float64 reconstruction arithmetic, event-keyed resolution, histogram bins,
flows and variances. Native Core and direct RDataFrame share compiled physics
kernels and FastForest. Matched Coffea uses XGBoost on the same float32 feature
contract. The published implementations retain their original physics and
arithmetic. Their timings belong to a separate comparison.

## Matched reconstruction and integrated inference

The principal input has 30,313,827 events in 27 complete files across all nine
sample groups. Both native workers ran on the same eight logical CPUs with
ROOT's default cache policy, one ROOT thread per process, three files per sample shard,
and the same artifact requirements. Each native configuration ran twice in
forward and reverse order on the shared host. The interval starts before the
first worker launch and ends after merge and flow-inclusive bin, variance,
event-count and generator-weight validation. Fit time is outside that
interval. Exact input UUIDs, ranges, normalization denominators, worker
attempts, CPU affinity and both trial timings are in the
[native receipt](../evidence/performance/stratified-native.json).

| Workload | Implementation | Median wall (s) | Child CPU (s) | Events/s | Events/allocated CPU-s | Events/actual CPU-s |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Reconstruction and systematics | Core C++ | 66.71 | 111.41 | 454,695 | 56,837 | 272,167 |
| Reconstruction and systematics | Direct RDF | 68.95 | 104.33 | 440,997 | 55,125 | 291,644 |
| Integrated features, scores and histograms | Core C++ | 126.11 | 294.27 | 240,471 | 30,059 | 103,048 |
| Integrated features, scores and histograms | Direct RDF | 121.98 | 263.16 | 248,515 | 31,064 | 115,191 |

Rates are calculated per trial before taking the median. The Core/direct
RDF integrated CPU ratio was 1.118 on this subset. End-to-end wall was only
3.4% higher. Across backends, asking for reconstruction alone reduced both
CPU and elapsed time substantially. That effect can explain much of the
throughput advantage of the reconstruction-only published ROOT run relative
to the earlier integrated RDF run. The authentic ROOT result also changes
jet ID selection, numerical precision, correction evaluation and the
resolution prescription. The published Coffea result uses its authentic
notebook processor and resolution draws. The
[published physics checks](REMOTE_CAMPAIGN.md#analysis-contracts) quantify
the consequences of those contract differences.

The [same-source local stage scan](../evidence/performance/local-stage.json)
used the first nominal ttbar file with 1,334,428 events. The input was a
checksum-verified POSIX copy on shared storage used for repeated reads.
The feature and score stages retain the same reconstruction histograms
while requesting, in turn, feature row counts and evaluation of all
required BDT scores. The full stage also gathers the winning rows and
fills 20 BDT observables for each systematic state. Weight-only variations
reuse the nominal features and scores. Each kinematic state gets its own
selection, feature matrix and scores. The instrumented counts are in the
per-worker records. For the first three nominal ttbar files Core and bare
RDF each evaluated 4,693,116 nominal BDT rows, 5,041,824 scale-shift rows,
and 4,681,320 resolution-shift rows. Core's recorded graph node increased
from 58 defined columns and 22 histogram actions in reconstruction to 145
columns and 242 actions with inference. In the first Core trial the
initialization and booking intervals were 2.88 and 0.16 s. ROOT then
spent 119.56 s inside the single RunGraphs call, including any compilation
inside that call and remote reads. The equivalent bare graph took 3.73 s
to initialize, 0.06 s to book and 117.51 s within the loop boundary.
The measured retrieval of already-filled histogram handles was under 1 ms
in both. Final JSON serialization and the coordinator's merge and
validation are included in elapsed time. The CPU medians below include imports or library
initialization, graph booking, the event pass and saving the requested JSON.

| Stage | Core CPU (s) | Direct RDF CPU (s) |
| --- | ---: | ---: |
| Nominal reconstruction | 4.36 | 4.34 |
| Weight-only reconstruction | 4.45 | 4.28 |
| Kinematic-only reconstruction | 4.99 | 4.37 |
| Complete reconstruction | 4.62 | 5.05 |
| Features without scoring | 7.25 | 6.54 |
| Score all required rows | 20.35 | 20.14 |
| Score, rank and fill the complete output | 23.26 | 22.48 |

The stage differences are workload contrasts over complete runs. Each stage
can induce a different set of RDF actions and compilation work.
The first scan exposed an allocator mismatch. Core links mimalloc and the
original bare worker resolves the platform allocator. A second control linked
the bare worker to the same SDK's mimalloc object and recorded three trials
per configuration. Median CPU was 6.43 s versus 5.47 s for reconstruction,
8.67 s versus 7.80 s with features and 30.57 s versus 24.41 s with complete
inference. The 25.2% integrated gap in this local block differs from the
earlier 17.7% full-inventory ratio and the 11.8% remote subset ratio.
Independent host conditions, allocator choice and sample composition all
matter. See the [allocator trials](../evidence/performance/local-allocator.json).

In the matched allocator Callgrind probe, the two workers process the
same staged 36,651 events and the same 242 output histograms. Collection
is restricted to `RLoopManager::Run`. Core issued 4.31 billion simulated
instructions compared with 3.96 billion for direct RDF, an 8.9%
difference. The simulated L1 data miss count was also higher in Core.
These are Callgrind counters with its cache model. Exclusive instrumented work
includes substantial `RFilter` dispatch for repeated histogram masks and
Core's row-union filters. The same-file manual booking control preserved
all outputs. It used 28.73 median child CPU-seconds versus 30.78 s for
`BookHistogramVariations`, a 6.7% reduction on this graph. The installed
helper creates filter nodes for each booking label and histogram, even
when many requests share the same resolved selection. The manual control
shares nodes across outputs. Strict variation resolution remains enabled
in both. This is a measured cost of this booking pattern. ROOT storage,
inference, range and variance semantics stay paired. [Callgrind counters
and hot symbols](../evidence/performance/local-callgrind.json) ·
[Histogram booking trials](../evidence/performance/histogram-booking-local.json).

The corrected direct-correction control passes the same strict checks.
It used 5.87 child CPU-seconds versus 5.52 s through the default manager
for reconstruction and 28.76 s versus 29.08 s with integrated BDT.
The effects are small and reverse between stages. There is no measured
case here for replacing the correction manager to reduce overall CPU.
[Correction trials](../evidence/performance/correction-local.json).

![Local workload stages and controlled XRootD RTT](../evidence/performance/workload-and-latency.png)

## XRootD cache, transport and file preparation

The Core build with the optional adaptor enabled can select either
`root` or `xrd-adaptor` at runtime. The same native binary executes both.
The adaptor returns `RDFXrdFile` and delegates its physical requests to
XrdCl. The standard ROOT branch returns `TNetXNGFile`. The adaptor's native
features include location discovery, source scoring, a bounded pipeline of
full reads, bounded windows of buffered payload, a shared transport pool,
hedges and source replacement under supported failure conditions. The
pinned source initializes the read pipeline to two windows. Default
request windows are capped at 8 MiB and the handoff cache is separate
from the 32 MiB ROOT basket cache. Its
next-file preparation and initial-byte handoff run separately from ROOT's
basket prefetch. The separate standard ROOT async-open option overlaps
opening the next file without using adaptor transport. Synchronous ROOT
metadata calls, TTree cache loading and decompression still have their
own costs.

The CERN comparison reads the same 3,969,096 events from three official
files in one Core worker. Every row uses a 32 MiB TTreeCache, explicit
branches, the complete reconstruction systematic inventory and two trials.
All selections, flows, variances and input and generator counts matched.
[Trial receipts and actual adaptor diagnostics](../evidence/performance/adaptor-remote.json).

| Transport and prefetch | Median wall (s) | Median child CPU (s) |
| --- | ---: | ---: |
| ROOT synchronous | 54.24 | 17.31 |
| ROOT basket prefetch | 46.36 | 15.45 |
| ROOT basket prefetch and native next open | 37.96 | 14.17 |
| Adaptor synchronous | 69.40 | 17.50 |
| Adaptor with ROOT basket prefetch | 53.05 | 17.14 |
| Adaptor with basket prefetch and its own lookahead | 46.96 | 17.83 |

The best standard ROOT row spent much more elapsed time than CPU time.
The adaptor's own lookahead improved its median over adaptor plus basket
prefetch. Both adaptor-plus-prefetch trials were slower than both ROOT
prefetch-plus-open trials. In one adaptor lookahead trial the adaptor
reported three logical file opens, 93 successful full requests and
564,740,260 completed full-request bytes. It recorded two peak outstanding
full requests, approximately 61 MB of handoff hits, and zero hedge or
replacement wins. These are XrdCl/adaptor counters. ROOT's reported TFile
bytes and logical read calls measure a different layer. Neither is a
wire-byte measurement with protocol overhead. Counters from cumulative
TTreeCache snapshots must be differenced over a lifetime.

A separate isolated XRootD server served two verified local copies of
AGC inputs. A private Linux network namespace applied netem to loopback
and measured RTT with five pings. The host interface and CERN access were
unaffected. All tested configurations passed the same output checks.
Two trials per row give a latency diagnostic with a single connection
environment and an uncontrolled server page cache.

| Measured RTT (ms) | ROOT basket prefetch (s) | Adaptor + ROOT basket prefetch (s) | Adaptor + basket prefetch + lookahead (s) |
| ---: | ---: | ---: | ---: |
| 0.023 | 5.85 | 6.19 | 5.63 |
| 26.040 | 7.26 | 6.96 | 6.89 |
| 80.046 | 10.07 | 10.00 | 9.34 |

The fixture row at 80 ms motivates further validation of lookahead under
higher latency. WAN throughput remains to be established across network paths and endpoints. Its ROOT
control has basket prefetch enabled and no native next-file open. The CERN
trials do include that stronger ROOT control. The three official files
used the actual CERN URLs recorded by preflight. Internal storage paths
selected by the endpoint are distinct from independently validated replicas
of the official inputs. No multi-site failover benefit follows from these
measurements. Five TCP handshakes to the public CERN redirector from
this host had a median of 87.9 ms. The application-level read request and
file-open costs also depend on service behavior, request sizes and the
redirected source.
[CERN handshake sample](../evidence/performance/cern-tcp-sample.json) · [0 ms](../evidence/performance/netem-0.json),
[26 ms](../evidence/performance/netem-13.json),
[80 ms](../evidence/performance/netem-40.json).

A second loopback fixture cloned 12 consecutive 4,000-event ranges from
a verified native source. All modes processed the same 48,000 entries.
At 80 ms RTT, median elapsed time was 13.37 s for ROOT basket prefetch,
10.87 s with native next-file opening, 9.74 s for adaptor plus basket
prefetch, and 8.93 s with adaptor lookahead added. At 0.02 ms RTT all
medians were 2.22–2.63 s and adding adaptor lookahead increased CPU.
This is the clearest measured benefit of the adaptor in this study.
It applies to repeated small-file openings under controlled latency.
[Many small files at low RTT](../evidence/performance/netem-many-0.json) ·
[Many small files at 80 ms RTT](../evidence/performance/netem-many-40.json).

A late-server-start test preserved a failed initial attempt and its
0.97 child CPU-seconds before accepting a successful retry. It reproduced
the two-file reference, with once-only source coverage. It exercises
campaign recovery after an unavailable endpoint. Tests of mid-read
disconnection and cross-site failover remain separate.
[Recovery and CPU record](../evidence/performance/xrd-recovery-corrected.json).

With complete inference on the three CERN files, median wall was
101.23 s for ROOT basket prefetch, 108.18 s with native next-file opening
and 97.88 s with adaptor plus basket prefetch and lookahead. The two
trial ranges overlap between the fastest adaptor and ROOT settings.
In the separate reconstruction cache scan, medians for 8, 32, 64 and
128 MiB were 51.38, 39.23, 46.14 and 46.80 s, with 18.18–18.37 s CPU.
This supports 32 MiB as a starting point for these sources and the
reconstruction graph. It does not establish a uniform advantage from
changing the Core default. [Integrated transport
trials](../evidence/performance/adaptor-integrated.json) ·
[Cache-size scan](../evidence/performance/cache-size.json).

## Independent processes and ROOT threads

The eight-file nominal ttbar comparison used 8,926,083 events and the same
eight logical CPU affinities throughout. Each configuration executed once.
Core disables its native optimized cache path under implicit
multithreading at this pin. The standard ROOT defaults apply to both
workers in this comparison. With 8×1, 4×2, 2×4 and 1×8 work units, all
reported bin, variance, count and weight checks pass. These are whole-job
tests with independent per-thread ROOT processing. They include graph
startup, file accesses and merged outputs.

| Processes × ROOT threads | Core reconstruction (s) | Direct RDF reconstruction (s) | Core integrated (s) | Direct RDF integrated (s) |
| --- | ---: | ---: | ---: | ---: |
| 8×1 | 23.94 | 30.43 | 48.44 | 48.90 |
| 4×2 | 24.76 | 25.65 | 55.70 | 53.62 |
| 2×4 | 26.22 | 24.60 | 57.48 | 55.49 |
| 1×8 | 28.39 | 25.83 | 54.73 | 49.62 |

One thread per worker was competitive for integrated processing at this
scale. The bare reconstruction run was fastest at 2×4 in this single
scan. The staged full-size and tail files expose 73 and 2 ROOT clusters
respectively. Cluster and file distribution both matter for scheduling.
In the 26 ms loopback case, standard ROOT and the adaptor both passed the
full integrated one-process/two-thread checks. The adaptor route and the
standard route retained their own transports. Core's custom cache
optimization and both file-lookahead options are disabled under IMT in
this release. The one-CPU integrated references took 272.77 s for Core and 287.19 s
for direct RDF. The respective eight-process configurations were 5.63×
and 5.87× faster on these eight files. The I/O auxiliaries share their
process affinity. `wait4` charges their CPU time to the process.
All observed core-graph timings for implicit multithreading are
conditional on the current default cache path, the input's file and
cluster distribution and the shared host. [Timing and coverage](../evidence/performance/imt.json) ·
[Adaptor under IMT](../evidence/performance/xrd-imt.json) ·
[One-CPU references](../evidence/performance/single-thread.json).

The [native slot timeline](../evidence/performance/native-utilization.png)
shows time from worker launch to reaping on the principal 27-file subset.
The machine-readable report records each attempt and assigns overlapping
time once per logical CPU. It also distinguishes failed attempt CPU from
accepted worker CPU and labels the remainder as elapsed time without an
assigned worker. An assigned worker may be waiting for I/O or shared
hardware. The difference between allocated and accepted-worker wall time in
the full campaign does not directly measure scheduler idle time. Linux
`wait4` accounts for a particular child, its threads and descendants reaped
by that child. Unreaped or detached descendants are outside this counter.
The tests exercise concurrent workers, nested threads and failure. RSS
reported in the native trials is the largest sampled worker process tree,
with shared pages counted per process. It measures peak worker pressure and
does not give the concurrent application-wide peak.

On the 17.6-million-event nominal ttbar reconstruction scan, 1, 2, 4,
8 and 16 files per shard gave 38.79, 46.31, 58.00, 126.15 and 187.06 s
under an eight-CPU allocation. The larger cases expose too few independent
jobs to occupy that allocation. CPU fell from 98.01 s with one file per
job to 78.34 s with all 16 files in a single job. Lower CPU consumption
therefore does not imply lower campaign wall time. The equivalent
four-file event-count balancing pass took 61.85 s versus 58.00 s for
file order in this small, nearly uniform sample. A 32-file target would
consume the same one shard on these inputs. [Shards and stream
scan](../evidence/performance/shards-streams.json).

Deliberate I/O concurrency under eight allocated logical CPUs reduced
the reconstruction median from 42.90 s with eight worker processes to
32.24 s with 12 and 23.31 s with 16 in the traced two-trial scan. Median
child CPU stayed near 93–97 s. Sampled concurrent worker-tree RSS rose
from 4.84 GiB to 7.25 and 8.90 GiB. Median voluntary context switches
were 74,810, 70,245 and 67,876. Median involuntary switches rose from
37,927 to 47,805 and 51,568. The sampling combines time-aligned RSS
observations and charges shared pages to each worker. Concurrent
streams can hide read latency for this reconstruction workload at
a memory and endpoint-concurrency cost.
[Per-worker resource and throughput
records](../evidence/performance/streams-resource-scan.json). With integrated
inference on the same source ranges, the eight- and sixteen-stream medians
were 72.75 s and 67.48 s. They consumed 383.43 and
394.56 child CPU-seconds. The improvement was smaller than for
reconstruction, and the CPU-time accounting shows much greater utilization
of the allocation. [Integrated concurrency control](../evidence/performance/streams-integrated.json).

On accepted workers from the earlier full campaign, a feature-row proxy
correlated 0.82 with observed shard wall time. Input event count alone
correlated 0.34. Nominal ttbar consumed a median 17.1 child CPU-seconds
per million events versus 5.1 s for W+jets. An offline eight-slot replay
that considers earlier measurements by sample did little better than
sample/file order, 1,863 s versus 1,880 s, although it beat descending
event count at 1,953 s. The replay holds the historical durations fixed.
It cannot model network interactions, scheduling, failures or the launch
and merge tail. [Offline queue replay and accepted worker
inputs](../evidence/performance/offline-shard-balance.json).

## Python worker lifetimes

The 27-file strict Python/Numba campaign compares the same 27 graph jobs,
the same eight logical CPUs and the same FastForest models across modes.
Both modes matched the strict native physics oracle on the same source
ranges. The worker observations are in
[the session receipt](../evidence/performance/python-principal.json).

| Worker lifetime | Elapsed (s) | Child CPU (s) | Launched workers | New kernel signatures | Signature hits | Largest sampled worker RSS (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| One fresh process per job | 250.59 | 1,018.95 | 27 | 234 | 0 | 1,046 |
| Persistent AnalysisSession | 158.15 | 589.11 | 8 | 80 | 154 | 1,987 |

Total compilation intervals across workers fell from 727 to 261 seconds.
Those intervals overlap across workers and cannot be subtracted directly
from wall time. The largest resident size immediately after an individual
job was 1,004 MiB fresh and 1,000 MiB sustained. Persistent workers reached a
higher sampled peak during a job. Recreating the strict graph each job and
checking varied regions and normalization across samples demonstrates reuse
of typed kernels with independent analysis state. It does not establish
unbounded worker lifetimes, cross-process function-pointer reuse, or Numba
disk caching of registrations. With templates from this sparse subset,
the standard Minuit fit reached an excessive estimated distance to the
minimum. SciPy and a tighter, full-fit-seeded Minuit trial also failed to
produce a qualified fit. The subset timing and physics checks therefore
have no fitted-parameter result.

## Full-inventory Python production

Eight persistent strict Python/Numba workers completed all 787 official
files and 940,160,174 events in 102 whole-file jobs. The completion gate
checked nine normalization groups, exactly one accepted source range per
file and 1,342 merged histogram slices, including all flow bins and sumw2.
All 102 individual jobs and the merged outputs match the earlier native
Core run under the existing numerical tolerances. The archived native
products carry selection counts and weighted variances. The newer
per-histogram fill counter is outside that historical reference.

Elapsed time from the first attempt to validated coverage was **38 min
43 s** including recovery. That corresponds to 404,759 events per second
and 50,595 events per allocated logical CPU-second. The original
controller exited with SIGTERM. The resumed run waited for surviving
workers, reused 19 committed batch receipts and recovered 31 complete jobs
from interrupted batches. Some provisional attempts overlapped during
initial recovery. The coverage check counts each accepted source range
once. The final resumed part took 79.48 seconds from launch through merge
and validation. Receipt validation and coverage still use the complete
inventory.

Accepted child processes account for 9,463.85 CPU-seconds measured by
`wait4`. Completed jobs recovered from interrupted batches contribute
at least another 2,330.29 CPU-seconds from in-process clocks. Full actual
CPU consumption is therefore at least 11,794.15 seconds. The corresponding
throughput per actual CPU-second is at most 79,714 events. Unreaped worker
lifetimes, discarded work from the overlap, and unavailable startup
accounting prevent a complete full-run CPU total. The whole elapsed
interval is measured. The interrupted campaign is a full-scale validation
and production observation. The repeated 27-file test remains the
controlled fresh-versus-sustained performance comparison.

The accepted jobs reported 112.85 GB through ROOT TFile byte counters in
13,244 logical read calls, about 120 bytes per input event. This describes
accepted work and excludes extra traffic from interrupted attempts and
XRootD protocol overhead. There were 297 newly compiled kernel signatures,
684 signature-cache hits, and 566 seconds summed across job compilation
intervals. Maximum sampled worker-tree RSS was 1,178 MiB. Workers reported
970–1,153 MiB immediately after jobs. These observations apply to the
four-job lifetime limit and 32 MiB standard ROOT basket cache with
asynchronous prefetch.
[File receipts, runtime pin and raw accounting](../evidence/performance/python-full.json).

The shared reconstruction likelihood was rebuilt from the freshly
generated Python products and converged. The workspace matches the
archived native model at the comparison tolerances, including binning,
nuisance structure and correlations. The largest numerical entry
difference in the workspace was `7.28e-12`.
The fit gave `ttbar_norm = 0.9451579 ± 0.0741923`, versus
`0.9451628 ± 0.0780566` for native C++ under the default Hessian
calculation. The best twice-negative-log-likelihood differed by about
`3.0e-7`, while the maximum covariance entry difference was 0.596.
With a shared starting point and tighter fit settings, the profile
intervals from the two workspaces were both `[0.865954, 1.025978]`.
Their endpoints agree within the profile solver's `5e-6` tolerance.
The covariance and Hessian errors remain sensitive to the poorly
conditioned nuisance directions. This compares one common model.
The strict published archive comparison passes 97 of
114 deterministic templates from Python and 97 of
114 from native C++. The original arithmetic differences remain in the evidence. [Template, workspace, fit and covariance
checks](../evidence/performance/python-full-fit-validation.json) ·
[New profile-likelihood comparison](../evidence/performance/python-full-fit-profile.json).

## Inference ranking and fit follow-up

The complete native and matched Coffea BDT products disagree in a subset of
templates. Across the 61 sample/systematic combinations and their feature
histograms, the sum of absolute bin residuals is 25.81 weighted entries and
the signed residual summed over those histograms is about
`1.1e-7`. These figures sum over observables and variations, so they are
not counts of affected events. The maximum absolute single-bin residual is
0.16170 weighted entries in nominal tW with `btag_var_0_up`. Selected counts
agree for the compared states. The two retained full-shard audit
populations observed one changed nominal candidate rank among 18,416 selected
events and one changed winning feature row among 224,130. Those rates apply
to the audited populations. Aggregate bins cannot identify the full set of
changed candidates across the 27 affected shards. The fitted reconstruction
regions do not select on the BDT result.
[Merged residuals including flows and sumw2](../evidence/performance/full-bdt-residuals.json).

A [standalone probe](../benchmarks/fastforest_margin_probe.cc) used the
frozen SDK to evaluate the saved float32 features for both witnessed pairs.
FastForest and XGBoost raw margins produce the same ordering for those pairs.
One backend rounded a pair of probabilities to a tie in each witness.
Rank by raw margin, use the original permutation order for exact margin
ties, and store the probability independently. The two witness repairs do
not prove margin parity for every event and variation.
[Exact witness values](../evidence/performance/bdt-margin-witnesses.json).

The archived two-region likelihood is highly anisotropic. Along the
smallest generated covariance direction, dominated by a bin-statistical
nuisance, the measured curvature is approximately `2.19e6`. The largest
covariance direction is dominated by the b-tag NP 2/NP 1 combination. It
has measured curvature about 2.78 at a radius of 0.01. The stored local
Hessian predicts about 0.42 along that direction. The same test of the
conditional fit shows a leading b-tag NP 4 direction with measured
curvature 2.09 and Hessian estimate 1.64. SciPy minimization from the
archived solution independently reproduced each objective and moved the
fitted parameters by less than `1.4e-7` using the same PyHF likelihood.
The stable profile-likelihood intervals are therefore more informative for
this comparison than the sensitive Hessian errors. Independent likelihood
implementations such as Combine and Rabbit remain untested.
[Fit direction probes](../evidence/performance/fit-directions.json) ·
[Profile scans](../evidence/remote/full-fit-profile.json).

The [upstream ROOT draft](UPSTREAM_ROOT_RESOLUTION_DRAFT.md) contains a
no-data reproducer for the pT-derived resolution response and links the
paired migration audit. The draft is kept locally.

## Published reconstruction and matched Coffea

Matched Coffea uses the same native comparison inventory, eight CPU
affinities and three files per source shard. It took 208.89 s and 251.03
child CPU-seconds for reconstruction, and 305.56 s and 656.75 child
CPU-seconds with integrated XGBoost. Both reconstruction trials matched
the native oracle. Both integrated trials matched its reconstruction and
counts, and retained BDT discrepancies in tW and ttbar scale-up.
The archived timings retain those validation failures for the integrated
histogram inventory. On the three nominal ttbar files the first
integrated matched Coffea trial reported 701 MB of logical uproot reads.
The native controls reported about 680–682 MB at the ROOT TFile layer.
The matched routes all counted the same BDT rows. These similar byte
volumes alone do not account for the measured differences in CPU or
wall time. The ROOT and uproot counters refer to their own read APIs.
[Matched Coffea measurements](../evidence/performance/stratified-coffea.json).

The authentic reconstruction routes use the same 30.3 million source
entries as the matched comparison and run on eight logical CPUs.
ROOT retains its published graph and the CLI's ROOT output and plots.
The published virtual-array processor and calver Dask graph retain
their original selections and reductions. Their drivers validate
source coverage and materialize the reconstruction templates.
This is a comparison of published end-to-end analysis routes with known
physics and startup differences. Each published timing below is one trial
on the shared host.

| Published reconstruction | Elapsed (s) | Child and coordinator CPU (s) | Deterministic common-arithmetic templates |
| --- | ---: | ---: | ---: |
| ROOT AGC | 177.66 | 294.05 | 61 / 112 |
| IRIS-HEP Coffea virtual | 278.02 | 367.96 | 111 / 112 |
| Calver Dask-Awkward | 340.63 | 872.12 | 111 / 112 |

The matrix compares the two reconstruction regions and retains the published
pseudodata as extra products. The one Coffea discrepancy is a two-bin
migration in the ttbar scale-down mass template. Its largest bin residual
is 0.06269 weighted events and its integral residual is smaller than
`5e-10`. This is consistent with the archived
[scale-down bin-edge analysis](../evidence/remote/scaledown-mass-edges.json).
ROOT has additional nominal and systematic numerical differences, as
documented in the corresponding per-bin results. Resolution templates use
separate random conventions and are outside the deterministic counts in
this table.

The published ROOT and Coffea reconstruction-only routes have different
startup, graph, branch and reduction costs from the matched reconstruction
routes. The native local stage experiment isolates the increased cost of
BDT work. The published-route comparison shows that omitting the BDT
does not make either published driver faster than its matched
reconstruction-only control on this subset. Dask and published virtual
agree on all 114 shared deterministic templates, including pseudodata.
[Published timings, ranges and bin comparisons](../evidence/performance/authentic-reconstruction.json). Causal attribution of each
remaining difference to its own algorithm would require more controlled
changes to the published graphs.

The authentic Dask-Awkward worker preserves its lazy selections,
typetracer necessary-column discovery, and reductions. Its current driver
constructs one collection per source file and calls the local threaded
scheduler. An out-of-band one-file diagnostic observed 782 completed
tasks across four scheduler calls and four uproot source objects. It
requested about 192.3 MB in 15 logical requests, versus 193.5 MB in 63
logical requests and one source object through the virtual route. This
counts uproot's request API. The comparison does not measure the size
or count of physical XRootD messages. The task and graph counts include
discovery and reduction. With 8,926,083 nominal ttbar events and four allocated logical CPUs,
two trials per topology gave 148.31 s with four one-thread graphs,
209.22 s with two two-thread graphs, and 317.59 s with one four-thread
graph. The corresponding virtual-array baseline was 111.46 s.
All six Dask configurations matched the 20 deterministic virtual
templates. The single four-thread graph used slightly less CPU than four
independent graphs, 300.61 versus 346.70 s, and had higher peak worker
RSS. File grouping changes along with graph topology. The evidence
supports the smaller independent working graphs for this implementation
and host. It does not establish intrinsic Dask-Awkward scaling or a
distributed limit. Persistent distributed graph workers require a
distinct timing and memory study. [Dask configuration
scan](../evidence/performance/dask-configuration.json).

## Reproduce

Start with the pinned [Core SDK and worker environment](REPRODUCING.md)
and the [remote input inventory and preflight](REMOTE_CAMPAIGN.md#reproduce-the-remote-checks).
Keep `RDF_AGC_REPO_ROOT`, `RDF_AGC_CORE_PYTHON_DIR`, the candidate
library path and the Python environment on the same Core install. The
build uses ROOT 6.40.04, GCC 11.5.0, the compiler's C++17 default,
Release optimization `-O3 -DNDEBUG`, and the existing pinned
Coffea, Uproot, Numba, correctionlib and XGBoost environments. See the
[release dependency record](../evidence/remote/pins-and-host.json) and
[execution environment](../evidence/performance/environment.json).
Record the available CPU affinity and use one logical CPU per physical
core for the primary allocation where possible. The measurements use a
shared host, frequency and SMT neighbors could change during runs.
Fresh workers may reuse remote infrastructure caches.

Build the standalone SDK downstream project. For the allocator control
configure the separate bare-RDF build with `-DAGC_BARE_MATCH_ALLOCATOR=ON`.
This flag links the installed SDK's mimalloc object. Leave it off when
reproducing the original remote controls. For the XrdAdaptor lanes use a
separate checkout-linked build at the same Core commit. The SDK bundle
configuration in this candidate rejects builds with the adaptor enabled.
With the AGC checkout linked as `analyses/AGCControl` inside the pinned
Core tree, configure that build using
`-DRDF_ENABLE_XRD_ADAPTOR=ON -DRDF_BUILD_ANALYZER_SDK=OFF
-DRDF_BUILD_EXTENSIONS=OFF -DRDF_ANALYSES=AGCControl`.
Select the manifest and native analysis binary from the same build. Use
the documented Core-only configuration, XrdCl development headers and the
same ROOT/histogram asset environment for both builds.

The bare worker runtime argument is a directory with the checked selection
and histogram tables under `analysis/config`, the pinned
`corrections.json` at its root, and the trained fold models under `models`.
The integrated worker can use the same fold model directory.
Use `AGC_CPUS` as a Bash array of eight available logical CPUs. Paths
and preflight metadata can point to any independently verified copy.

```bash
"$AGC_PY" benchmarks/performance_campaign.py \
  --plan benchmarks/performance/stratified-native.json \
  --inventory "$AGC_INVENTORY" --metadata "$AGC_METADATA" \
  --reference "$AGC_REFERENCE" --runtime "$AGC_RUNTIME" \
  --model-dir "$AGC_MODELS" --core "$AGC_NATIVE" --bare "$AGC_BARE" \
  --cpus "${AGC_CPUS[@]}" --output "$AGC_WORK/native"

"$AGC_PY" benchmarks/summarize_performance_campaign.py \
  "$AGC_WORK/native" "$AGC_WORK/native-measurements.json" \
  --timeline "$AGC_WORK/native-utilization.png"
```

Use `stratified-coffea.json` for the matched Coffea worker and pass both
the native reconstruction and integrated trial JSONs with `--oracle`.
The local, cache-size, adaptor and IMT scan plans are under
[benchmarks/performance](../benchmarks/performance).
The adaptor plans use `--core-xrd` to select the checkout-linked executable.
For the local run use `--local` with the named, checksum-verified input
copy. The official default plan never stages inputs. To reproduce
Callgrind, run each benchmark command under `valgrind --tool=callgrind
--collect-atstart=no --toggle-collect='*RLoopManager::Run(bool)*'
--cache-sim=yes` and preserve the same stage settings for both programs.

The [published wrapper](../benchmarks/run_published_performance.sh) takes
the backend, filtered inventory, metadata, output, upstream checkout path,
worker thread count, files per shard and logical CPUs. For Dask use
`AGC_CALVER_SOURCE` and the pinned Dask overlay in the Python environment.
The [diagnostic wrapper](../benchmarks/profile_published_dask.py) is a
separate run using the same driver CLI. It adds local scheduler callbacks
and observes the same uproot source class without changing the physics graph.

The [loopback fixture preparer](../benchmarks/prepare_netem_agc.py)
takes an archived latency receipt and a directory with the two
checksum-verified files. It verifies the ROOT UUID, length and size
before creating a read-only XRootD fixture. Pass that fixture to
[run_netem_agc.sh](../benchmarks/run_netem_agc.sh) with the one-way delay
in milliseconds and the usual campaign command with the fixture
inventory, metadata and plan. The private user and network namespace
mechanism requires enabled unprivileged user namespaces, `ip`, `tc`,
`ping` and XRootD server/client tools. The public XRootD source is never
used for network emulation. Save the fixture's RTT report alongside the
trial data.

```bash
"$AGC_PY" benchmarks/performance_python.py \
  --inventory "$AGC_INVENTORY" --metadata "$AGC_METADATA" \
  --reference "$AGC_REFERENCE" --model-dir "$AGC_MODELS" \
  --oracle "$AGC_WORK/native/r0-core-integrated/result.json" \
  --cpus "${AGC_CPUS[@]}" --output "$AGC_WORK/python"
```

For the full persistent configuration use `--mode persistent
--files-per-sample 1000 --files-per-job 8 --max-jobs 4 --cache 1
--prefetch 1` and point `--oracle` at the previous complete native
`suite.json` with `--native-receipt` set to that campaign's
`receipt.json`. Repeat with identical arguments to reuse completed batch receipts. The
full Python comparison keeps its per-source outputs and final common-fit
gate separate from fresh-process and sustained subset timings. Export the
validated summary with
[export_performance_fit.py](../benchmarks/export_performance_fit.py) and run
the pinned [fit entry point](../benchmarks/fit_ttbar.py). A repeated
controller waits for prior worker processes to finish before it recovers
their completed journals and starts any replacement work.

The analysis test suite passed 122 tests with one optional test skipped
(123 discovered). The previous campaign discovered 121 tests. The added
regressions cover concurrent `wait4` accounting for nested work and a
failed worker, and once-only recovery of completed Python source jobs.
The skip is the legacy pocket-bookkeeping module, which expects its
separate pinned Python 3.11 stack.

## Core recommendations and release scope

1. **Share resolved histogram selection nodes.** The booking control saved
   2.05 CPU-seconds on the 1.33-million-event integrated graph without
   changing histograms. Callgrind locates repeated mask dispatch in
   `core/interface/HistogramVariations.h` and
   `core/interface/detail/SelectionFilters.h`. A scoped optimization can
   reuse a selection node when the graph identity, cumulative mask and
   resolved region binding all match. Label-keyed booking results could
   make this easier to validate. Require strict late-registration checks,
   varied region and weight parity, one event loop, and lower instruction
   and CPU totals in the current same-allocator fixture.
2. **Expose structured per-file telemetry.** Worker and file counters
   currently mix ROOT cache-lifetime snapshots, logical reads and adaptor
   transport counters. Emit explicit units, source range, request bytes,
   open and wait times, connection and cache transitions, accepted and
   failed attempt lifetimes, and effective thread/cache settings. Preserve
   the distinction between source retries and shard retries. The
   three-file CERN and isolated latency controls give regression cases for
   attribution and recovery. Telemetry data should keep public file
   identities and permit redaction of storage hostnames.
3. **Qualify asynchronous open separately from adaptor transport.**
   Standard ROOT prefetch and native next-open led the CERN reconstruction
   scan. The adaptor led the small-file 80 ms fixture and was close in the
   CERN integrated scan. The expected benefit therefore depends on
   latency, input shape and amount of computation. Make fallback settings
   visible under IMT. Use both CERN and controlled RTT to qualify a default
   change. Preserve source identities, bounded queues, memory limits and
   retry semantics.
4. **Rank by raw BDT margins when supported.** The two published witness
   replays agree in their ordering under that contract. The model API can
   retain probabilities for plots and thresholds and expose the margin
   for ranking. Existing probability-based ranking is observable.
   Qualify a new opt-in contract with first-permutation tie handling,
   varied winning candidates and flow-inclusive histograms before changing
   existing defaults.
5. **Bound Python session lifetimes and document signature reuse.**
   Reusing signatures cut the focused campaign from 250.59 s to 158.15 s.
   Peak per-worker RSS was higher. Expose compile hits, per-job RSS and
   clean lifecycle receipts as first-class telemetry. Regression coverage
   should move between samples, source identities, and strict systematic
   graphs in the same process. Keep a fresh process as the recovery
   boundary for workers that exceed memory or lifetime limits.
6. **Profile corrections and transport before further redesign.**
   Keep the shared native kernels, compiler, allocator, corrections,
   systematic states and histograms paired when investigating the
   remaining CPU cost. The Callgrind misses are simulated, and hardware
   cache, network and allocation profiles would need separate controlled
   runs. Variation-dependent vector transport and correction packing
   remain targeted diagnostic candidates. The finite development baseline scope leaves
   these API and runtime choices frozen.

The new full-inventory confirmation was reserved for sustained
Python/Numba. Standard ROOT, adaptor, concurrency and reconstruction-only
settings were screened on matched subsets. The modest and variable
integrated adaptor result on CERN, and the strong but fixture-specific
many-small-file result, give no basis for a full production transport
default change. The previous native and published remote runs retain
their original revisions, workload contracts, CPU allocations and
validation status. Uninterrupted paired full-inventory timings, site
failover, distributed Dask scaling, complete per-event XGBoost ranking
comparisons, and hardware allocation and cache profiles are future
research. No Core runtime changes are required by this follow-up.
