# Next HT10 comparison gates

Implementation checkpoint: seven implementations now pass the common fixture
and two-pass replay. The finite coordinator also passes actual six-copy,
90-event integration across eleven rows, including the three array chunk sizes.
See the current execution record (local artifact `results/20261107-ht-systematics-preparation/CURRENT_STATUS.md`).
Real-sample staging and its finite correctness campaign have separate gates;
the sustained controller remains separate work. This document defines acceptance
and does not launch or overlap workers with an active queue.

The common fixture/native controls and
ColumnFlow synthetic-array checks now pass under
`results/20261107-ht-systematics-preparation/`; their finite event counts do not
establish production throughput. The six-backend file gate (local artifact `results/20261107-ht-systematics-preparation/private-v5/SIX_BACKEND_CORRECTNESS.json`)
is complete. Generated compiled Bamboo is an additional implementation with
separate source/runtime/output acceptance; it does not reopen the six-backend gate. Keep those immutable correctness records
separate from the real-file and sustained campaigns below.

## One declared workload across seven implementations

Use [contract.json](contract.json), canonical SHA256
`da35661aae084986bbdfb0efd4535269c8dc507e95e962000671d4e76fad765e`, for every
worker: original4j1b HT only, float32 pT×float32(1.03) with reselection, eight
analytic double-precision weights from the first four nominal selected jets,
and ten25-bin50–550GeV histograms with all27flow-inclusive sumw/sumw2 cells.

The seven implementations are compiled RDFAnalyzerCore, bare ROOT RDF,
independent Python/Numba RDFAnalyzerCore, modern Coffea Runner, pinned Bamboo
dataframe and generated compiled modes, and historical ColumnFlow TAF/ChunkedIO.
Do not substitute the old full CMS task, which performs
4j2b/trijet work, or the integrated ML/correctionlib/resolution workload.
ColumnFlow's persisted pipeline remains a separate unimplemented variation
contract; it cannot be included as an event-kernel timing row.

Nominal and shape histogram weights remain one. Do not introduce luminosity,
cross-section, generator-weight normalization, or a division by replay passes.
Preselection genWeight and sign(genWeight) sums remain separate bookkeeping.
Every weight slice reuses nominal selected objects/HT; each shape recomputes
selection/HT and preserves nominal-fail/shape-pass events. No Cartesian product
of weight and shape labels is allowed.

## Gate1: complete finite cross-framework correctness

The common15-event ROOT-fixture comparisons across all six backends are accepted;
read the exact retained record (local artifact `results/20261107-ht-systematics-preparation/private-v5/SIX_BACKEND_CORRECTNESS.json`).
Any changed backend/coverage path needs its own finite validation before reading
the real six-file sample. Require the same contract and raw manifest
hash, actual ordered input URLs, all three counts, all ten histogram inventories,
every flow/sumw2 cell and both bookkeeping sums. Check one RDF event loop where
applicable and one actual ordered ChunkedIO/Runner input pass for array readers;
do not describe these counters as interchangeable framework APIs.

The fixture must retain threshold equalities, input-order weights, shape-only
acceptance, new-second-tag shape rejection, empty collections, overflow and a
negative analytic down-weight. No output may be accepted from only process exit,
metadata claims, successful compilation or a subset of bins. Use the established
rtol1e-10/atol1e-8 numerical comparison with exact count/inventory/identity checks.
Keep complete logs, actual loaded dependencies and failed versions.

## Gate2: real six-file oracle and chunk coverage

The existing local physical-input manifest is
the six-file manifest (local artifact `results/20261105-integrated-systematics-six-nfs/inputs.json`).
Its declared six files under the local `TT_TuneCUETP8M1_13TeV-powheg-pythia8` directory
contain6,426,452 events and15,876,140,320 bytes. These are recorded identities,
not a fresh verification of the current files. Recheck sizes/entry counts/hashes
in an untimed staging step before a new campaign. Treat filesystem paths as
potential NFS/network storage; they are not proof of local-disk residency.

Run each real-file backend once without replay. Establish a frozen native/bare
oracle with all six files and compare all implementations against it. Core and
bare share a compiled helper, so their mutual agreement alone is insufficient:
the independent Numba, Coffea, Bamboo and ColumnFlow implementations must also
agree. Do not assume previous nominal-only outputs validate the new ten slices.

Use1M requested chunks as the principal Coffea/ColumnFlow point and scan500k,
1M and2M on both array readers. ROOT-native/Numba/Bamboo RDF backends have no
Python chunk parameter; record it as not applicable. Record actual delivered
chunks, not just requested sizes, and prove contiguous gap-free, overlap-free
coverage of every ordered file occurrence. Fail on silently skipped, duplicated,
truncated or deduplicated inputs. Include a zero-selected file/input case and
reordered-file/chunk tests before scaling. Positive generator sums or matching
selected counts alone cannot establish coverage.

Save one complete real-file oracle and its source/binary/runtime/data identities.
Every chunk point must reproduce that oracle. Export the individual results and
comparisons; do not replace failures with a median of the workers that finish.

## Gate3: correct common long-job replay

Reuse [replay_inputs.py](../benchmarks/replay_inputs.py) to create distinct,
campaign-owned symlink names for each `(pass,file)` occurrence. Preserve those
names in every backend's input list and in exported chunk provenance. Repeatedly
passing the same filename can be deduplicated by Coffea/framework metadata maps;
do not resolve aliases back to identical target names before constructing the
Runner/fileset or RDF chain. Validate each alias's target and source identity.
Use the existing100,000-occurrence bound and choose a fresh alias directory.

Each worker constructs one graph/Runner/TAF kernel over the entire repeated input
manifest. Do not launch a new interpreter/analysis graph per pass to manufacture
a long wall time. Native/Numba/Bamboo should still demonstrate one RDF event loop;
ColumnFlow should demonstrate one sequential manifest pass with per-occurrence
coverage. Models/trijet/ML work remain absent.

For P passes, expected counts, histogram sumw, **sumw2**, and generator/sign sums
scale linearly by P. Sumw2 does not scale by P²: replay adds fills, not a larger
event weight. Logical input events are `6,426,452 * P`, counted once per input
event per replay rather than once per systematic slice. Verify this scaled full
oracle for every worker, including negative weights and flow bins.

Replay revisits identical physical files and events. It measures sustained
processing with evolving page/server caches, not unique-data ingestion, a larger
statistical sample, luminosity growth or realistic HL-LHC storage pressure.
Cold/remote/unique-file and distributed scaling require separate campaigns.

## Gate4: calibrate duration using execution, not startup

Collect validated, immutable single-pass execution calibrations for every selected
backend and each500k/1M/2M array point on the intended core/runtime. Record setup,
execute, process wall time and memory separately. Imports, C++/ROOT compilation,
Numba JIT, graph setup, input hashing, validation and export must have explicit
phase scopes. Never subtract an unmeasured compile/setup estimate from execution.

Choose one common P using the **fastest measured processing rate** across the
comparison matrix, targeting at least300 execute seconds per worker with explicit
headroom, initially15%. A planning formula is
`P = max(2, ceil(300 * max_rate_events_per_s * 1.15 / 6426452))`.
[calibrated_passes](../benchmarks/replay_inputs.py) and
[sustained_compare.py](../benchmarks/sustained_compare.py) provide existing guards
and planning examples, but their older backend/workload registry is not yet a
ready HT10 six-backend runner.

Check a warm replay pilot because cache residency can make a long worker faster
than a cold single pass. Any measured worker below300 execute seconds fails the
sustained-duration gate even if setup makes wall time exceed five minutes.
Increase the common P and rerun a fresh, matched block for all backends affected
by that comparison. The existing planner accepts single-pass calibrations only;
if adding a multi-pass pilot, implement an explicit logical-event-rate record
rather than pretending it was a single pass. Freeze the chosen manifest/P before
the reported comparison and retain calibration workers separately.

## Gate5: frozen execution, balanced ordering and host controls

Snapshot exact analysis source/contract/config/helper files, generated Bamboo
code, native executables, private binding/frontend, selected shared libraries,
reference archives/commits and package locks. Record compiler/flags, ROOT/Python,
Numba/Coffea/Awkward/Uproot/Bamboo/ColumnFlow/LAW versions and actual loaded paths.
Source-only hashes do not prove which native binary/library was executed.
Guard frozen assets before/after every worker; never rebuild/relink shared
artifacts while a campaign uses them. Keep source-free install and public C++ API
review as separate framework gates, not implied by analysis-source acceptance.

Use one fixed physical core/NUMA policy for a primary serial campaign, with its
SMT sibling idle. Discover topology from the host; do not assume historical core
numbers still describe the current machine. Cap interpreter/BLAS/Numba/reader
thread pools and record actual configurations. Do not run competing benchmark
workers, native builds, installations or byte hashing concurrently. Check CPU,
sibling, memory, I/O/network activity and active production before each block.
A quiet affinity mask does not establish quiet shared caches, NFS or network.
Pause at block boundaries when production load rises, retaining failed/paused
records and the measured reason.

For the principal seven-implementation1M comparison, use at least three paired rounds:
rotate the forward backend order between rounds and run its reverse companion.
This gives every pair both temporal orders and balances each variant's average
position. It is not complete first-order carryover balancing; say so explicitly.
Apply the same paired/rotated construction to the six Coffea/ColumnFlow chunk
variants, with stable native controls bracketing blocks when practical. Keep
calibration, chunk scans and primary comparisons identifiable in reports.
Use a fully position/carryover-balanced design if stronger ordering claims are
required; do not call three arbitrary rotations fully balanced.

Estimate campaign cost before launch. Seven implementations ×six workers ×300seconds
is already a3.5-hour lower bound; six array variants ×six workers add three
hours. The combined78worker processing-only floor is6.5hours; setup, calibration,
warm pilots, host gates and slower
backends increase it. Split long execution into immutable, comparable blocks
rather than silently reducing duration/repeats or adding overlapping workers.
NUMA-separated parallelism can be a later explicitly labelled interference study,
after a serial baseline establishes agreement and workload duration.

## Acceptance and reporting

Every reported worker must pass full output/identity/coverage/runtime and
>=300-execute-second gates. Report execute kHz, whole-process kHz, setup/execute
seconds, peak process-tree RSS, requested/actual chunks, input passes and cache/
host provenance. Show per-worker values and paired ratios/dispersion before
medians. A chunk/control slowdown common to all backends is a host-state signal,
not automatic evidence that one framework regressed. Investigate every RDF
slowdown with the matching logs/I/O/graph/runtime before proposing an optimization.

The result compares these concrete versions, physics implementations, graph
layouts and readers. ColumnFlow's historical Coffea/Awkward dependency stack,
Bamboo's generated C++/ROOT setup, direct native compilation and Python/Numba
construction remain real implementation differences. Do not attribute the whole
ratio to framework dispatch or infer ML, complex-systematic, distributed or
HL-LHC superiority from this small HT-only task.

The immutable six-backend gate and additional compiled Bamboo gate are accepted.
Exact Coffea ranges, all-seven two-pass replay and six-copy coordinator integration
also pass. Remaining gates are the real six-file oracle and chunk scan, actual
duration calibration/warm pilot, controlled sustained execution and comparison.
Source preparation for the sustained adapter is explicitly qualified in its own
runbook. This document launches no jobs.


### Follow-up for the real-six coarse processing windows

The short finite core processing window is11.375s, versus10.531s bare RDF and
10.570s Coffea1M. This is an open diagnostic, not a sustained ranking: native
windows can include deferred JIT/finalization, while Runner includes its own
open/schema/reduction work. The next warm pilot must retain independent native
ROOT loop/JIT clocks and separate setup/export/wall/RSS so this difference is
investigated rather than silently discarded. If a loop difference persists,
compare actual graph/action/filter counts, framework counter/output work and
input/cache settings before changing physics kernels. Any optimization needs
full output/coverage agreement and a matched>=300second control; no short-window
default change or attribution to the BDT evaluator is justified by this HT-only
workload. All existing commands/source versions remain explicit controls.
