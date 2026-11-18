# Framework benchmark execution checkpoint

Updated:2026-11-08 06:57 CET. Earlier sustained framework/systematic and
histogram/authoring campaigns are complete. HT10 finite/warm acceptance is
complete;17 of78 sustained workers are accepted. The first14 strict report
passes. Pair1 stopped after3 accepted workers at a second prelaunch host gate:
CPU82 activity12.92% exceeded5%; no next worker step was created.
The failed follow-up outer queue and dependent ND waiter are preserved.

A fresh actual-host29-group audit and independent23-test source review preceded
the new q3 launch05:56:05UTC: outer1058930/coordinator1058938. It retains the
same plan, accepted prefix, source/runtime, host limits and full oracles. It may
wait only at stopped prelaunch boundaries, at most120 admission cycles within
one18h wall. No failed/interrupted/active/partial worker retry is permitted.
Final audits include every completed hash step and retired coordinator.

The new NDv3 waiter launched05:56:27UTC, outer1058991. It binds principalq1 and
followupq3 strict reports/captures/cleanup, metadata-only81waiting until release;
then seed/calibration+finite8-eventbridge serial83. Nine sustained ND workers
remain unlaunched. Its22 focused tests and independent review pass. Earlier
failed queues and waiters stay preserved.

Read current state (local artifact `results/20261107-ht-systematics-preparation/CURRENT_STATUS.md`),
current monitor (local artifact `results/20261107-ht-systematics-preparation/recovery-v1/monitor-v2/LIVE_CAMPAIGN.md`)
and optimization order (RDFAnalyzerCore checkout, `docs/OPTIMIZATION_ACCEPTANCE_QUEUE.md`). Other
native controls, builds, scientific rendering and remote/WAN work remain held
for the active timing window. Captured sources stay fixed.

Initial resumed load average was17.91 on112 logical CPUs. Native acceptance
completed first; short competitive workers and diagnostics ran serially afterward.
This is the active reference alongside
the UX log (RDFAnalyzerCore checkout, `docs/USER_EXPERIENCE_STATUS.md`) and
[the framework comparison plan](FRAMEWORK_COMPARISON_PLAN.md).

## Current scope and acceptance

The sustained framework comparison (local artifact `results/20261106-sustained-validation/ANALYSIS.md`)
accepts33/33 workers across all eleven implementations, three per backend,
each>=300 execution seconds over257,058,080 logical events. Arrays request1M
chunks. These later workers ran concurrently on distinct physical cores across
NUMA nodes, sharing NFS/caches; they are separate from the short serial campaign
and500k/1M/2M scan retained below. The
[performance report](PERFORMANCE_REPORT.md) collects their kHz/RSS and limits.

The integrated core/Numba/Coffea systematic+ML campaign also accepts36 sustained
workers across nominal/weights/shapes/combined modes. The explicit histogram batch
accepts18 sustained workers plus separate PMU and combined-authoring controls.
The regular-body-preserving CPU80 control and twelve-worker combined-candidate
acceptance are complete. Numerical correction-safety and opt-in variable packed
collection acceptance are recorded separately in the UX log; they do not silently
replace the frozen modules used for those performance measurements.

The common workload is the nominal minimal 4j1b HT task: same lepton/jet/tag
thresholds, unit histogram weights, input/selected counts, all-input genWeight
and sign sums, 25 bins plus flows/variance. Use the supplied six ttbar files
(6,426,452 events), with smoke/boundary checks before timing. New trijet/ML/
ATLAS ports remain separate follow-up workloads rather than silently substituted
for this comparison.

| Implementation | Current readiness | Next gate |
|---|---|---|
| RDFAnalyzerCore C++ | Final smoke and three six-file repeats pass | Internal clock optimization paired acceptance |
| RDFAnalyzerCore Python/Numba | Independent physics; all three repeats pass | Final Numba/JIT diagnostic; optimize only with equivalent-output evidence |
| Python-orchestrated compiled C++ | Same binary; all three repeats pass | Progress controls pass; broader production adapters remain |
| Bare C++ RDataFrame | Final smoke and all three repeats pass | Retain as scoped nominal control |
| Modern/legacy Coffea and PocketCoffea | 500k/1M/2M repeated scan passes | Broader workloads; actual chunks and memory remain recorded |
| Bamboo dataframe | Final smoke and all three repeats pass | Full reconstruction/systematic/ML ports remain |
| Bamboo compiled | FullyCompiledBackend smoke and all three repeats pass | Full ports; build remains separate from execution |
| ColumnFlow TAF replay | Final smoke and full chunk scan pass | Explicit kernel/replay diagnostic; broader ports remain |
| ColumnFlow persisted workflow | Real local persisted task chain and chunk scan pass | Broader ports; staged materialization remains separately scoped |

## Execution policy

- Preserve root/CMS dirty state and active production. No public C++ redesign,
  data modification, cache flushing, scheduler/remote submission or deployment.
- Independent agents own Bamboo, ColumnFlow and shared harness readiness. Parent
  owns native build, coordination, controlled campaign and slower-RDF diagnosis.
- Finish compilation/readiness probes before competitive measurements. Run
  contenders serially on the same physical-core budget; observe SMT sibling/load.
- Freeze adapters, binaries, Python frontends, required project libraries,
  dependencies and ordered inputs. Validate byte sizes, entries and hashes outside
  timing. Local /data is NFS and hashing pre-reads inputs; do not call it cold SSD.
- At least three fresh-process repeats, counterbalanced order, default500k chunks.
  Array-only chunk scan500k/1M/2M. State Numba disk-cache policy separately from
  process freshness. No hidden decompression/BLAS/ROOT worker oversubscription.
- Report all-input kHz from whole-worker time plus execution-only input kHz,
  CPU and sampled process-tree RSS. Build/JIT/first-use and already-built execution
  are separate. All numerical payloads must pass existing tolerances before rates.
- Full ColumnFlow staged materialization and single-pass processing have different
  storage work; report its stages/end-to-end separately from matched kernel/TAF
  rows. A reuse/cache hit is not processing throughput.
- Every slower RDF result requires phase/graph/JIT/I/O/algorithm investigation;
  preserve unresolved attribution and use equivalent-output A/B before a speedup.

## Active records

- Final shared eleven-way smoke COMPLETE: results/20261106-framework-resumed-smoke-v1,
  all eleven counts/histogram/variance/bookkeeping payloads match and all native
  paths report one loop. CPU97/sibling41 chosen from near-idle resumed samples.
  This single small-input run establishes readiness, not a performance ranking.
- Accepted competitive campaign: results/20261106-framework-resumed-six-v1, six files,
  6,426,452 entries, eleven backends,500k requested array chunks, three rotated
  fresh-process repetitions. Launch log in results/20261106-resumed-validation/.
- Main six-file campaign now COMPLETE:33/33 payloads match; frozen runtime verified
  unchanged. Median worker input kHz: core564.77, Python359.59, hybrid585.82,
  bare701.08, Bamboo dataframe399.54/compiled656.73, Coffea331.94,
  legacy309.62, Pocket278.18, ColumnFlow TAF244.56/persisted117.70.
  Rates are scoped nominal minimal-HT measurements, not full-AGC rankings.
- Array1M/2M scan COMPLETE30/30: results/20261106-framework-resumed-chunks-v1,
  frozen runtime unchanged; continuation session49156
  exited0. Main+scan63 repeated rows accepted. Tuned median worker kHz:
  Coffea386.96(request1M), legacy366.23(2M), Pocket336.00(1M), ColumnFlow
  TAF298.84(2M), persisted139.41(2M). Full tables in resumed MEASUREMENTS.md;
 500k baseline and actual partitions retained, not replaced by tuned rows.
- Follow-on serial gates completed: UX controls began after scan acceptance;
  phase diagnostics began after
  benchmarks/ux_resumed_controls_20261106/controls-complete.json complete:true.
  Evidence locations are benchmarks/ux_resumed_controls_20261106 and
  benchmarks/ux_resumed_phases_20261106. No overlapping native timing/builds.
- Resumed execution: results/20261106-resumed-validation/host records current
  load/SMT samples. Native acceptance evidence: benchmarks/ux_native_acceptance_20261106
  from repository root:23 installed native/Numba tests,20 focused CTests, full-root
  Python/PythonController/CMS installation, both installed tutorial CLIs, doctor
  and isolated mypy checks PASS. All native tests/builds finished before six-file
  competitive workers started; binaries remain frozen for the campaign.
- Root/CMS starting statuses: /tmp/rdf-benchmark-ready-{root,cms}-start.txt.
- Native configure/build logs: results/20261106-framework-readiness/.
- Shared harness: benchmarks/framework_compare.py; six contract tests pass. Seven-way pre-hold smoke is archived at results/20261106-framework-harness-ready-v1/ (not a throughput conclusion).
- Bamboo readiness: results/20261106-bamboo-ready-v3/README.md; both modes pass smoke/edge/six gates.
- ColumnFlow readiness: results/20261106-columnflow-ready-v1/README.md; real persisted and TAF gates pass.
- Both competitive campaigns are complete (33+30 accepted rows). Follow-on
  controls completed serially: progress12workers, modules28jobs, result78rows,
  original phase33graphs, module-loop28jobs, kernel-route24graphs and zero-entry
  JIT9graphs. Reports:
  benchmarks/ux_resumed_controls_20261106, ux_resumed_phases_20261106 and
  ux_numba_kernel_controls_20261106 from repository root. The clock regression
  proves57 discarded reads per19 entry-local calls on original code, zero after
  the internal guard. Four focused CTests and23 fresh-installed authoring tests
  pass. Five paired default-statistics six-file A/B runs COMPLETE10/10 on
  CPU97/session38801 at benchmarks/ux_inputcache_clock_20261106/ab-v1. Median
  paired execute time3.14% lower; CPU lower in all5pairs, wall-time outliers kept.
  Deferred local benchmark/test queue complete; remaining attribution/ports stay open.
  No builds overlap timing; no public C++ interface or reporting-default change.

### Historical saturated-host readiness checkpoint

- Native targets/bindings finished successfully; configure/build logs above.
- Host load observed115 runnable tasks on112 logical CPUs; all sampled physical
  core pairs are heavily occupied (CPU95/sibling39 both100% in initial sample).
  Affinity controls our workers, not other users. Every timed row retains CPU/SMT
  observations; shared-host results are provisional and cannot establish a quiet
  dedicated-node ranking. No other workload will be changed.
- Bamboo compiled controller avoids an unnecessary PyROOT import at reuse, with
  native JSON export. Compilation and already-built execution remain separate.
- ColumnFlow genuinely executes original persisted task bodies through local
  Luigi. Its local multiprocessing IPC needs sandbox escalation; this does not
  authorize remote submission or input modification.

## Earlier user hold and resumed execution

The latest user instruction lifts the hold and authorizes all deferred local
testing/benchmarks. Historical hold notes below describe why work was queued;
they no longer prohibit execution. Record actual completions and failures here.

The user explicitly paused benchmark execution after the saturation finding.
All agent event/build runs finished before the hold; no campaign is active.
Readiness source/contracts/documentation may be completed. Next development is
UX-07 detached common results (see UX status log).

When resuming, resample load and per-CPU/SMT utilization, check active production
read-only, recheck source/runtime identities and Python environments. Affinity is
not exclusivity. Then run, serially:

1. Full eleven-backend small-input smoke through the final frozen common harness;
   includes real persisted ColumnFlow under local-IPC-only sandbox escalation.
2. Six-file campaign: all eleven backends, at least three counterbalanced fresh
   processes each, requested500k chunks on array paths. Build Bamboo once in a
   new campaign directory, separate from already-built native execution.
3. Array chunk scan500k/1M/2M with three repeats; retain actual partition sizes.
   Full ColumnFlow task-chain rows remain separately labeled persisted I/O.
4. Phase-profile every slower RDF case using frozen artifacts after the serial
   campaign. Confirm output equality for any optimization A/B.
5. UX-07 native Python/session/compiled result equivalence and no-extra-loop
   checks, plus installed-path validation when builds are permitted again.

Exact queued commands and measurement boundaries are in
[benchmarks/FRAMEWORK_COMPARE.md](benchmarks/FRAMEWORK_COMPARE.md).
The host observations are retained at results/20261106-framework-readiness/host/. No remote submission, input
copy, cache flush or production deployment is required for these local tests.

### Other outstanding comparison coverage

Bamboo and ColumnFlow complex trijet/shape-and-weight systematics, integrated
ML, ATLAS, remote/scaling/retry comparisons remain separate planned ports.
ColumnFlow wholly zero-selected dataset handling has not yet been tested (the
accepted mixed fixture contains a zero-selected file). No full-AGC or distributed
performance conclusion follows from the common nominal minimal-HT contract.

UX-07 result/native/install/tutorial acceptance and progress/result controls now
pass. The grouped-module ordinary execution residual remains unresolved after a
controlled trigger change removes it; no speculative performance fix is claimed.
See docs/USER_EXPERIENCE_STATUS.md from repository root for current work.
