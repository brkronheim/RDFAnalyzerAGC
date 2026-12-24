# Benchmark methodology and results

## Reproduced comparisons on the public Core release

The [two local comparisons](REPRODUCING.md) used ROOT 6.40.04,
GCC 11.5.0 Release builds, Python 3.12.11, Numba 0.68.1 and
Coffea 2026.9.0 virtual NanoEvents with one iterative worker.
A fresh process executed each trial. All four backends used the same
files, output bins and variances, one logical CPU, and the same physics.
Native Core and bare ROOT use the same compiled kernels in this test.
The report records allocator differences between the native executable and
Python binding. The host was a shared EL9 system with a Xeon Gold 6326
and approximately 125 GiB of RAM. The inputs were staged on local ext4.
Preflight hash reads happen outside the clocks. Page cache residency,
SMT contention and CPU frequency were uncontrolled. Backend order
reversed on alternating trials.

| Dataset | Raw trials | Medians and full range | Plot |
| --- | --- | --- | --- |
| 36,651 public entries, one file | [JSON](../evidence/cms-small/measurements.json) | [Table](../evidence/cms-small/timing.md) | [Wall times](../evidence/cms-small/timing.png) |
| 6,426,452 public entries, six files | [JSON](../evidence/cms-six/measurements.json) | [Table](../evidence/cms-six/timing.md) | [Wall times](../evidence/cms-six/timing.png) |

![Wall time of the four frontends on six nominal ttbar files](../evidence/cms-six/timing.png)

The small-file Core C++ and bare-RDF medians were 1.27 s and 1.22 s,
respectively. On six files they were 19.64 s and 18.64 s. The trial
ranges overlap, and the bare mode shares the native binary's loader
and allocator configuration. The [minimal HT bare executable](../simple/bare_analysis.cc)
provides a separate ROOT-only control. In the six-file comparison
Python/Numba completed execution in 26.66 s versus Coffea's 34.77 s
median, yet Python's median whole-process time was higher, 39.56 s
versus 37.34 s. Its reported Numba compilation costs were 8.17–15.31 s
across those trials. Coffea's wall-time range was 27.95–62.80 s.
Treat the rank between those cold workers as sensitive to run conditions.

Peak worker RSS was about 579 MiB for Core C++, 587 MiB for bare RDF,
676 MiB for Coffea and 958 MiB for Python/Numba on the six-file set.
The small-file Coffea worker used about 231 MiB. The measured C++
ROOT and Python package imports, JIT, input and output stages contribute
to these outcomes. Decompression and per-allocation costs remain unresolved in this comparison. Startup amortization and histogram backend are
different questions, covered by the diagnostic runs below.

## Clock and resource boundaries

- Whole-process wall time covers worker launch, library load, graph or array
  setup, I/O, computation, histogram materialization and worker output.
  The parent records input preflight, cross-framework comparison and report
  generation outside the worker clock. Workspace building and fits are
  separate stages.
- Backend `execute_s` includes backend-specific deferred work, such as ROOT
  JIT and Coffea Runner read/partition setup. These reported durations measure backend-specific execution work. Record setup and compile counters as
  well as whole-process time. The optional ROOT phase shim belongs in a
  separate diagnostic run.
- Rates use all processed input events. Use aggregate child CPU time
  when a backend spawns processes. Report main worker RSS and separately
  sampled process-tree RSS where available. Process-tree RSS is sampled
  and may count shared pages more than once.
- The nominal short trial requests 500k events per Coffea chunk, giving one
  chunk. The six-file trial requests 1M, giving six whole-file chunks.
  Compare recorded chunk shapes, affinity and environment snapshots when
  reproducing results. For larger requests, use the chunk-size scan and choose
  an idiomatic setting under the same CPU and memory budget.
- Use files on the same storage tier and separate local, cold-cache,
  warm-cache and remote studies. Record whether byte hashing warms buffers.
  For controlled cold-cache work, use a dedicated host and describe its
  cache reset and filesystem conditions. Define whether scheduled worker
  startup and merge are inside the timed distributed boundary.
- Report trial order, medians and variability. Require output equivalence
  and input identity before interpreting performance. The small and six-file
  trials have the same single-CPU allocation, so their input rates are also
  rates per allocated logical CPU. Use separate thread/size/worker sweeps
  to estimate scaling.

## Comparisons and historical context

The [older campaign report](../PERFORMANCE_REPORT.md) covers local and remote
input, 1/2/4/8-core budgets, chunk sizes, steady-process reuse and extended
workloads. These used development snapshots and site conditions. The
minimal HT campaign includes Bamboo 1.1.0's compiled and dataframe workers,
ColumnFlow's TAF replay and persisted workflow, and the legacy Coffea 0.7.29
and PocketCoffea 0.9.13 controls. ColumnFlow's persisted row includes
materialization and task-stage work. The original ROOT AGC implementation
and the [calver Coffea Dask-Awkward demo](https://github.com/iris-hep/calver-coffea-agc-demo/tree/803e59b29785097f943e4320b52973c9142c64ba)
use separate setup and workflow definitions.

IRIS-HEP published direct comparisons of Dask-Awkward, virtual arrays
and legacy Coffea, with local and remote input, variable chunk sizes and
distributed workers. Those measurements are independent of the local Core
trials. A same-work Core-versus-Dask-Awkward timing remains an open comparison.
The early AGC scaling publication likewise describes its own conditions.
[Recent Coffea comparisons](https://arxiv.org/abs/2609.19753) ·
[Early AGC measurements](https://arxiv.org/abs/2304.05214).

## Systematic and inference extensions

The [historical sustained integrated campaign](../SUSTAINED_SYSTEMATICS.md)
tests zero variations, eight weight-only slices, two kinematic shifts, and
both together. The shapes rebuild event selection and affected inference;
weight-only slices consume the same nominal BDT result. The distinction
is supported by graph audits and bin checks. Where instrumented, actual
feature-call counts are reported in the [graph experiments](../GRAPH_EXPERIMENTS.md).
The graph configurations and resolved variations are reproducible independently
of the standard task. Large variation counts remain to be measured.
[Historical trial data](../evidence/historical-integrated/systematic-trials.json).

Pure scoring on prebuilt inputs times different work from original-event
feature construction. The [inference study](../ML_BENCHMARK.md) includes
a case where XGBoost has higher pure execution throughput. The [histogram
stress study](../stress/README.md) sweeps storage occupancy and toy shifts.
Coffea is substantially faster in that diagnostic's end-to-end workload,
which records an additional native ROOT output. The archived instruction
profile identifies histogram filling and per-event transport costs.
Their shares of the wall-time gap remain unmeasured.
