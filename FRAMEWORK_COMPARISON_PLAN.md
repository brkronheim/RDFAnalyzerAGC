# Bamboo and ColumnFlow comparison plan

Updated: 2026-11-07. Scope: extend the existing RDFAnalyzerCore, bare RDF,
Coffea and PocketCoffea comparisons with actual Bamboo and ColumnFlow analyses.
This document is a continuation checkpoint. B0/C0 have pinned isolated runtime
probes. Both Bamboo dataframe and generated compiled execution, plus ColumnFlow
TAF replay and the genuine persisted local task chain, pass minimal-HT
correctness gates. The final eleven-backend smoke, short repeated campaign/chunk
scan and33-worker sustained comparison are complete. Each sustained worker
passes the five-minute and full-output gates. See the
accepted analysis and limits (local artifact `results/20261106-sustained-validation/ANALYSIS.md`).
Current Condor/network pressure defers WAN and broader dataset campaigns; the
UX checkpoint (RDFAnalyzerCore checkout, `docs/USER_EXPERIENCE_STATUS.md`) records active CPU-only work
and finite validation queues. Do not restart completed campaigns from old hold
instructions. New HT-only shape/weight candidates are source preparation, with
backend/physics readiness still distinct from accepted nominal performance.

ColumnFlow will start from the user-supplied existing
[AGC implementation](https://github.com/columnflow/agc_cms_ttbar), not a blank
template. The [pinned source/gap audit](COLUMNFLOW_REFERENCE_AUDIT.md) records
its older AGC/ColumnFlow submodules, implemented reconstruction and unfinished
ML producer. Preserve the original reference and adapt explicit physics/runtime
differences to our v2 contract before claiming matched results.

## Current checkpoint and next executable task

| Item | Status | Evidence or next action |
|---|---|---|
| Architecture and comparison boundaries | Reviewed | Official links below; distinguish Bamboo execution backends and ColumnFlow task stages |
| Common physics, timing and resource contract | Implemented and integrated for minimal HT | [Shared harness](benchmarks/FRAMEWORK_COMPARE.md), execution checkpoint and sustained analysis |
| B0: pinned Bamboo environment and feature probe | Validated locally | [Bamboo1.1.0 runtime/native factory probe](bamboo/README.md); lazy aliases ordinary dataframe in this release |
| ColumnFlow existing AGC reference audit | Source review complete | [Pinned project/gitlinks and v2 gaps](COLUMNFLOW_REFERENCE_AUDIT.md); not runtime validation |
| C0: pinned ColumnFlow environment and feature probe | Validated locally | [Exact old-stack closure, config/task/CLI and source restore](columnflow/README.md); no task execution/discovery implied |
| B1/C1: minimal HT analysis and output adapters | Correctness and sustained timing accepted | Bamboo dataframe/compiled and ColumnFlow TAF/persisted rows retain separate lifecycle scopes |
| Shared eleven-backend integration and competitive timing | Complete | Eleven-way smoke,33 short rows+30 scan rows and33 subsequent sustained workers; contexts remain separate |
| B2/C2 bounded HT systematic slice | Source candidates prepared; native/array readiness pending | [Shared HT10 controls](systematics_ht/README.md), [Bamboo automatic nuisances](bamboo/systematics/README.md), [ColumnFlow TAF extension](columnflow/systematics/README.md) |
| B2–B5/C2–C5 broader studies | Partial/pending | Full trijet/ML and persisted shifts, invalidation/retry, ATLAS/remote/scaling and distributed acceptance remain open |

The next broader comparison gate is actual backend/native/oracle validation of
the shared HT-only ten-state subset, after the current queues and suitable host
gates. It adds one object-pT shift with reselection and eight analytic weights;
it does not claim the full trijet, correctionlib/resolution or ML contract. Only
then freeze a new matched-input sustained harness. Existing reproduction commands
and boundaries are in [the harness guide](benchmarks/FRAMEWORK_COMPARE.md).
Keep TAF replay and persisted workflow in separate rows; the latter performs
additional ROOT/Parquet I/O and needs its own shift implementation.

All four new minimal execution modes match **6,426,452 input / 61,260 selected
events**, all 27 flow-inclusive HT values/variances and bookkeeping. Bamboo's
dataframe/compiled smoke, threshold and six-file gates, plus relocated compiled
reuse, are recorded in its ready archive (local artifact `results/20261106-bamboo-ready-v3/README.md`).
ColumnFlow's actual local calibration, selection, reduction, merge, production
and histogram task chain passes smoke/six/boundary gates in
its ready archive (local artifact `results/20261106-columnflow-ready-v1/README.md`), alongside the
TAF replay. Its six-file chain writes 19,937,393 persisted Parquet bytes. No new
kHz ranking is published from these busy-host correctness checks. Array chunk
requests remain at least500k; the completed short scan covers500k/1M/2M.

The new [framework comparison entry point](benchmarks/framework_compare.py)
contains explicit modes for all eleven paths. Its completed
seven-backend pre-hold smoke (local artifact `results/20261106-framework-harness-ready-v1/README.md`)
is readiness evidence only; it predates the final source-closure refinements and
does not include Bamboo or ColumnFlow in that shared invocation. The historical
[suite runner](benchmarks/run_suite.py) remains separate and has no new cases.

## What is being compared

Bamboo constructs high-level object/selection expressions over ROOT RDataFrame.
Its documented default and lazy paths use JIT nodes; an experimental compiled
path generates a standalone C++ executable. These are separate benchmark rows,
including their build costs, rather than interchangeable invocations. Its
dependency mechanism can register linked helper libraries for generated code.
Actual options must be verified against the selected commit: the latest pages
currently display differing version headers. [Bamboo introduction](https://bamboo-hep.readthedocs.io/en/latest/),
[backend and compiled-dependency documentation](https://bamboo-hep.readthedocs.io/en/latest/advanced.html).

ColumnFlow combines LAW orchestration and order metadata with Awkward columns
and Coffea-generated behavior. Calibrators, selectors, reducers, producers and
histogram producers form a task graph with persisted intermediate products;
task array functions declare their input and produced columns. It is therefore
not represented by merely renaming a Coffea ProcessorABC. Its latest docs note
a v0.3 API transition; the environment and analysis template must be pinned
together. [ColumnFlow structure](https://columnflow.readthedocs.io/en/latest/user_guide/structure.html),
[task array functions](https://columnflow.readthedocs.io/en/latest/user_guide/task_array_functions.html),
[release/API transition notice](https://columnflow.readthedocs.io/en/latest/).

Keep three comparison scopes separate:

| Scope | Work timed | Interpretation |
|---|---|---|
| Matched analysis execution | Identical original inputs, selection, observables, systematics, histograms and final serialization | Principal performance comparison; a ColumnFlow TAF replay is explicitly a replay, not the complete production workflow |
| Evaluator diagnostic | Identical already prepared feature rows and model artifacts | Isolates inference/packing/batching; feature preparation and selection excluded and reported separately |
| Complete workflow | Discovery/preflight, build, calibration, selection, reduction, inference, histogramming, merging and restart/reuse | Compares each framework's real orchestration, intermediate I/O and reuse; retain different task layouts and measure them explicitly |

A staged ColumnFlow run and a single-pass RDF histogram run may have equal
final physics outputs while doing different storage work. Report both full
workflow costs and the matched processing diagnostic. For a reuse scenario,
give every framework the same already prepared input product and state exactly
which upstream tasks are excluded. A completed-task cache hit is latency of
reusing an artifact, not an input-event processing rate.

## Shared workload matrix

The physics reference remains [AGC v2.0.0](https://github.com/iris-hep/analysis-grand-challenge/tree/c37bf595519089fb1f20272721c705a20cd34d24),
commit `c37bf595519089fb1f20272721c705a20cd34d24`. The contracts below reuse local
validated implementations, not published throughput from differently configured
analyses. Every new adapter needs its own output validation.

| Priority | Workload | Input and equality contract | Scope |
|---|---|---|---|
| 1 | Minimal 4j1b HT | [Minimal analysis](simple/README.md): identical object/lepton cuts, unit weights, preselection bookkeeping, one HT histogram and flows/variance | Small-job latency and sustained simple-analysis throughput |
| 2 | CMS histogram task | [Reference subset](README.md), [systematics](SYSTEMATICS.md): selected jets, regions, highest-pT tagged trijet and all 20 slices | Complex reconstruction and varied acceptance |
| 3 | Original-event integrated ML | [Integrated contract](integrated/README.md): original NanoAOD, independent feature construction, two event-parity model folds, candidate ordering/cap, scores/winners and histograms | End-to-end feature and inference processing |
| 4 | Integrated ML plus nuisances | Same normalized ttbar, deterministic resolution/pT prescriptions and eight correctionlib weight slices as the current 220-histogram contract | Dependency reuse and shifted selection/features/inference |
| 5 | Flat/preloaded ML | [Standalone benchmark](ML_BENCHMARK.md) and [kernel driver](benchmarks/ml_kernel_compare.py), same actual model/feature hashes | Evaluator diagnostic, separately labeled from original-event ML |
| 6 | ATLAS HZZ | [ATLAS contract](atlas/README.md), twelve `mini` trees, sample normalization, common64 arithmetic and 60 histogram slices | Non-CMS schema, short analysis and mass/weight variations |
| 7 | Multiplicity and histogram stress | [Multiplicity driver](benchmarks/multiplicity_compare.py), [storage driver](benchmarks/histogram_stress.py) | Synthetic tails, regions/nuisance count and memory; not extra independent collision events |
| 8 | Partition/retry/reuse | [Partition driver](benchmarks/partition_compare.py), [session driver](benchmarks/session_compare.py) | Local orchestration first; distributed scheduling separately gated |

Retain RDFAnalyzerCore C++, Python/Numba and Python-orchestrated compiled C++
where supported, with the bare-RDF control. Python/Numba physics stays independent
of custom C++ physics helpers; a shared-library kernel control is an additional,
explicitly labeled experiment. For Bamboo provide both idiomatic expressions
and, if needed for attribution, a shared compiled-kernel control. For ColumnFlow
use real selectors/producers/histogram machinery; a direct Awkward kernel alone
cannot establish ColumnFlow overhead.

Preserve selection/definition interleaving and guards. Include empty collections,
threshold/tie cases and definitions deliberately placed after acceptance filters.
Do not move an unsafe indexed access ahead of its guard or a varied selection
behind a nominal prefilter. If a backend rewrites its graph, validate observable
behavior and audit expensive kernel calls rather than requiring identical
internal graphs across different architectures.

## Inputs and access

Use [the existing campaign](BENCHMARK_PLAN.md) and [verified inventory](DATASETS.md):

- CMS smoke, one-file and six-file tiers from
  the local `TT_TuneCUETP8M1_13TeV-powheg-pythia8` directory.
  The six-file contract has 6,426,452 events and 15,876,140,320 bytes.
- The same ordered CMS files via
  `root://eospublic.cern.ch//eos/opendata/cms/upload/agc/1.0.0/`.
  Derive the concrete URLs from the pinned manifest, not a fresh dataset query.
- ATLAS files already supplied in the local ATLAS input directory, matching
  the [ATLAS inventory](datasets/atlas-v2-files.json). Use its established UNL
  sources for a later remote leg; a CERN mirror is not established for ATLAS.
- Full mixture/alternative-sample tiers only after their normalization and labels
  are implemented; the nominal six-file sample cannot stand in for those tests.

Reuse exact hashes, entry counts, order and selected ranges. Local `/data` is
NFS, not SSD. Preflight hashing is outside worker timing but pre-reads data;
cache residency is uncontrolled. Serialize remote comparisons, record endpoint,
actual bytes/requests/retries where available and site bandwidth/load. Never
flush host caches or modify the supplied files. No additional user data copies
are needed to begin the new minimal CMS or ATLAS comparisons.

## Bamboo tasks

| ID | Deliverable | Acceptance |
|---|---|---|
| B0 | Isolated environment lock and source/CLI/backend probe | Commit, Python/ROOT/compiler/library versions, dependency lock, CPU features, actual help output, imports and supported backend modes archived; no production environment changes |
| B1 | Idiomatic minimal HT analysis plus normalized result exporter | Smoke and six-file counts/bookkeeping/bins/flows/sumw2 match; default/lazy/compiled modes checked individually when available; build failures remain explicit |
| B2 | CMS trijet and automatic weight/shape variations | All 20 slices and shifted counts match; inspect graph/call reuse; no final-observable scaling substituted for object reselection |
| B3 | Integrated and flat ML adapters | Model conversion or external evaluator selection audited; features, fold mapping, scores and winners validated before timings; report conversion/build/batching separately |
| B4 | ATLAS HZZ and CPU/I/O scans | Flat `mini` schema mapping verified, all60 slices match; NFS/CERN CMS and ATLAS source legs stay distinct |
| B5 | Real workflow and compiled-executable reuse | First-build, already-built run, repeated processes, merge and injected local retry contracts recorded; distributed availability stated per pinned backend |

Bamboo documents correctionlib weights, jet/MET uncertainty machinery and an
MVA-expression interface with C++ evaluators. These are integration candidates,
not evidence that its installed version can consume the current AGC XGBoost
model format unchanged. Prove any conversion's feature order, NaN behavior and
prediction agreement; otherwise mark that evaluator comparison unsupported and
retain a separately labeled shared-kernel diagnostic. Production JEC/JER would
need the same payloads, random seeds and MET prescription as the other adapters,
not simply a similarly named variation. [Bamboo recipes](https://bamboo-hep.readthedocs.io/en/latest/recipes.html).

## ColumnFlow tasks

| ID | Deliverable | Acceptance |
|---|---|---|
| C0 | Freeze existing AGC implementation/gitlinks, resolve sandbox lock and local task probe | Follow [reference audit](COLUMNFLOW_REFERENCE_AUDIT.md); old compatible stack and any modern migration separate; dependencies/CLI/array API/chunk controls/paths archived; no remote submission |
| C1 | Adapt existing minimal HT configuration/selectors/producers and add common exporter | Preserve original source plus explicit v2/minimal contract diff; smoke/six-file final payload matches; separately time original-input-to-histogram task chain and same-input TAF replay |
| C2 | Trijet, categories and dependency-aware shifts | All 20 slices first, then integrated 220 contract; verify both masks and varied columns across persisted boundaries and count recomputation |
| C3 | AGC inference through model/producer integration | Reuse fixed trained models without training; explicit event-parity fold mapping, variable candidate rows and winners; evaluate source-to-output and prepared-row diagnostics separately |
| C4 | ATLAS adapter, chunk/resource and remote-input scans | Non-NanoAOD assumptions identified; same event/sample IDs and normalization; chunk override verified at each reading stage |
| C5 | Staged reuse, local restart and later distributed comparison | Cold chain, valid intermediate reuse, changed selection/model/payload invalidation, one-partition failure and exactly-once final reduction audited; staging I/O and storage measured |

ColumnFlow distinguishes weight changes from acceptance-changing shifts through
configured aliases and module shift awareness; its systematics docs also cover
alternative datasets. Test that weight-only changes reuse object selection,
whereas shifted momenta affect selection and every dependent feature. Record
the realized task graph; declared support alone is not runtime evidence.
[ColumnFlow systematic uncertainties](https://columnflow.readthedocs.io/en/latest/user_guide/shifts.html).

Its documented ML interface includes model-loading/evaluation hooks and fold
handling. Preserve AGC's exact parity-to-model choice rather than substituting
a default split. The comparison evaluates existing models; training is a
separate workload and cost. [ColumnFlow ML guide](https://columnflow.readthedocs.io/en/latest/user_guide/ml.html).

## Timing, resources and reproducibility

1. **Freeze environments independently.** Never install either framework into
   the production `.venv` or mutate existing Coffea/Pocket environments. Choose
   compatible Python/ROOT versions per framework; prefer a common ROOT for the
   RDF comparison where supported, and explicitly report incompatibilities.
   Pin release plus source commit and any analysis-template/CMS calculator
   dependencies. Archive lockfiles, interpreter paths, ABI information, build
   options and loaded library paths. Capture generated/helper source and binary
   SHA-256, model/payload hashes and environment variables affecting execution.
2. **Validate before timing.** Export common counts, sumw, sumw2, bins, flows and
   nuisance labels. Preserve precision contracts and existing tolerances; no
   post-hoc tolerance relaxation to admit an adapter. Audit integrated ML feature
   rows/scores/winners separately; snapshots are a different output contract.
   Invalid/incomplete runs remain visible and cannot enter rate summaries.
3. **Use comparable CPU budgets.** Start one physical core, then equal 1/2/4/8
   budgets, fixed affinity, recorded SMT sibling activity and bounded wall/RSS.
   Count executor, ROOT, decompression, BLAS and inference-library threads;
   disable accidental nested oversubscription. Compiler jobs use a separate,
   declared CPU/memory budget. No concurrent timed contenders on the same cores.
4. **Scan chunking.** Coffea/Pocket/ColumnFlow timed array paths request at least
   **500,000 events/chunk** by default, then 500k/1M/2M. Record actual partitions,
   per-stage entry counts, memory and read concurrency. ColumnFlow's structure
   page retains a dated 100k example; verify and override the pinned runtime's
   effective setting. Smaller chunks are explicit memory/startup diagnostics,
   not the default competitive result. ROOT cluster/file partitioning is
   reported separately rather than described as an equivalent chunk setting.
5. **Report rates in kHz.** Primary rate is all original input events divided
   by whole-worker wall seconds divided by 1000. Report execute-only input kHz
   separately, including execution JIT and I/O. Feature-row inference uses
   candidate-row kHz and, where meaningful, parent-event kHz with both denominators
   stated. Do not count the same events once per nuisance or once per stage.
   Full cold-workflow rate uses elapsed source-to-final-output time; exclude
   validation/hashing consistently and list any unmeasured preparation.
6. **Expose setup and storage.** Keep import, graph construction, Numba/JIT,
   ahead-of-time build/link, model loading, event processing, histogram reduction
   and serialization times where measurable. Show first-use and already-built
   latencies without hiding compilation. Record aggregate CPU, sampled process
   tree RSS, build peak memory, intermediate/final bytes and task counts. The
   existing RSS helper counts shared pages per process and may miss short peaks;
   preserve that definition and distinguish stronger memory-limit enforcement.
7. **Repeat fairly.** At least three fresh workers, counterbalanced backend
   order, medians and ranges; persistent sessions/executable reuse get separate
   rows. Never rank against old campaign absolute rates on a different host or
   endpoint. Pin all sources/artifacts before timing; record incomplete outcomes.
8. **Investigate RDF regressions.** Classify startup/build, graph propagation,
   reconstruction, evaluator, histogram, I/O and merge costs. Preserve a baseline,
   profile the matching phase, change one factor and rerun A/B with numerical
   checks. Unresolved attribution remains open. Discuss significant public C++
   interface changes with the user before implementing them.

Reuse [benchmark metrics](benchmarks/benchmark_metrics.py),
[process-tree monitoring](benchmarks/process_metrics.py),
[artifact freezing](benchmarks/runtime_artifacts.py),
[input validation](benchmarks/benchmark_inputs.py) and the existing
[minimal comparison](benchmarks/simple_compare.py). Extend their result schema
with framework/backend/task-stage identities rather than duplicating timing or
rewriting physics oracles. A new adapter must normalize its own actual output;
do not report an underlying Coffea result as ColumnFlow validation.

## Ease of use, extensibility and scale acceptance

For each real adapter, record the steps and failures required to install, inspect
schema, author interleaved definitions/selections, configure nuisances, link a
compiled helper, use a model, diagnose a missing column and reproduce an output.
Distinguish physics authoring from harness glue and inherited workflow features;
line counts alone are not a usability score. Check source/model/payload changes
invalidate reuse correctly and preserve configuration/provenance in final files.

HL-LHC-oriented comparisons add controlled multiplicity, region/nuisance/model
count, memory limits and partition recovery. Keep the current six-jet candidate
cap explicit; raising it changes the reconstruction contract and needs a separate
oracle. Single-host scans and synthetic occupancy sweeps cannot establish real
HL-LHC pileup or distributed readiness. Actual Dask/Condor campaigns, ServiceX,
RNTuple, inference fits and larger sample mixtures remain separately scoped work.

## Status log

- **2026-11-06:** Added Bamboo and ColumnFlow to the comparison backlog, reviewed
  official architecture/backend/systematics/ML documentation, selected existing
  CMS/ATLAS/inference contracts and defined environment, correctness, resource,
  timing and workflow gates. No new environment installed, remote job submitted
  or performance measurement made. Next: B0/C0 preflight manifests, then minimal
  HT adapters B1/C1 and smoke equality before any timed campaign.
- **2026-11-06:** User identified `columnflow/agc_cms_ttbar`. Read and pinned
  the existing project, AGC/ColumnFlow gitlinks and actual code; added
  [reference audit](COLUMNFLOW_REFERENCE_AUDIT.md). C0/C1 now reuse/adapt that
  implementation. Its ML producer is unfinished and its older physics/runtime
  defaults require explicit matching; no installation or timing performed.

- **2026-11-06 runtime acceptance:** B0 Bamboo1.1.0 source/native/CLI factory probe
  and dataframe smoke/six-file/edge correctness pass. C0 pins five source repos,
  resolves a compatible isolated Python3.11 stack, and passes real config/task/CLI
  construction plus independent source restoration. ColumnFlow TAF replay passes
  smoke/six files at500k chunks (16actualchunks), with boundary/order tests.
  Full staged pipeline, compiled Bamboo, common suite integration and competitive
  performance remain pending. See each adapter README and frozen acceptance manifest.

- **2026-11-06 compiled/persisted readiness and hold:** Bamboo dataframe and
  generated standalone compiled code pass all smoke/edge/six-file gates, each
  with one event loop. Build and already-built execution are separate; relocated
  compiled reuse and executable identity checks pass. The historical ColumnFlow
  task classes now execute the genuine local persisted chain, preserving its
  additional intermediate I/O and original task bodies. Smoke, six-file,
  boundaries and final timing/I/O instrumentation gates pass. Guides and frozen
  evidence are linked above. Neither framework's readiness clocks are a ranking.
- **2026-11-06 shared harness:** Added eleven explicit backend modes, the direct
  ROOT control, complete current Python/helper/source snapshots, isolated
  environment/module identities, strict input/oracle checks, counterbalanced
  scheduling, fresh worker caches, whole-worker/execute kHz, descendant library
  monitoring and CPU/RSS/host context. Six focused contracts pass. The seven-way
  pre-hold smoke matches the 36,651-event oracle; final eleven-way integration
  and repeated six-file/chunk campaigns are still pending. The user requested
  a hold until the host is quieter; no further benchmark execution is started.
  Queued commands: [FRAMEWORK_COMPARE.md](benchmarks/FRAMEWORK_COMPARE.md).
