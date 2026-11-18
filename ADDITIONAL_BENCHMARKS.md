# Additional AGC comparisons

The examples that use the historical environment wrapper require the
[original benchmark environment](BENCHMARK_PLAN.md#source-only-checkout).

Two further comparisons now use RDFAnalyzerCore, its Python/Numba frontend,
a bare-RDF control and Coffea. They reuse the available CMS ttbar files. Neither
requires additional copies of the user datasets or a public C++ API change.
The reference remains AGC v2.0.0, commit
`c37bf595519089fb1f20272721c705a20cd34d24`.

## Equal CPU budgets

`benchmarks/parallel_scan.py` compares RDF implicit multithreading with Coffea
`FuturesExecutor` at 1/2/4/8 physical-core budgets. All processes and their helper
threads share exactly that affinity. It rejects SMT siblings, duplicate CPUs
and allocations outside the caller's allowed CPU set. The coordinator and
executor helper processes count against the same Coffea CPU budget.

The workload is the existing 20-histogram CMS subset, including the jet-pT
shape shift with migrated acceptance and four analytic b-tag weight pairs.
It does not add physics variations. Native C++, Python/Numba and Coffea outputs
must agree with the single-core reference, including counts, flows and sumw2.
Floating histogram accumulation retains the existing comparison tolerance.
Every RDF graph must execute once. Coffea's actual chunk inventory is recorded.

The default requested chunk sizes, 500k and 1M, expose the effect of task granularity
on scaling. This is a bounded comparison, not an assertion that either is
optimal at every core count. The existing iterative-executor chunk scans remain
relevant. One-worker Futures is measured explicitly so its setup is included
in its speedup denominator. Native backends only need one measurement series
per CPU budget because they have no Coffea chunk parameter.

The completed initial scan uses explicit 100k/500k diagnostic points;
its 500k series is the primary comparison. All timed runners now share a 500k
default from `benchmark_inputs.DEFAULT_CHUNKSIZE`. Smaller requests require an
explicit override. The default chunk-only scan uses 500k/1M/2M.

The default is three fresh processes per case. Backend order alternates within
each case. Primary throughput is all input events divided by whole-worker wall
seconds, in kHz. Execution-only throughput is reported separately. Speedup and
efficiency include import/JIT, file access, event processing and reduction.
The scan records CPU topology, frozen native artifacts, source hashes, exact
commands, and output validation. Inputs are validated once outside all timing.

Resource measurements distinguish worker-self `cpu_s`/`peak_rss_mib` from
`aggregate_cpu_s` (launcher RUSAGE_CHILDREN delta for reaped processes) and
`sampled_tree_peak_rss_mib` (50 ms sampled sum of coordinator/descendant RSS).
Shared memory pages are counted in each process; this is not unique physical
memory or a guaranteed instantaneous peak. These runs impose a CPU affinity,
not an enforced memory limit. They do not measure a distributed executor,
Dask scheduling, failures/retries, or HL-LHC cluster scalability.

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  /tmp/rdf-agc-env/bin/python analyses/AGC/benchmarks/parallel_scan.py \
  --input-list analyses/AGC/results/20261104-ttbar-six-local-repeated/six-local.json \
  --output /tmp/agc-parallel-new \
  --cpu 32,34,36,38,40,42,44,46 --repeats 3
```

Use fresh output directories and available physical cores. The ordered prefix
of the CPU list supplies each budget. The same tool accepts a CERN manifest;
remote scaling is a separate storage/network comparison.

## Upstream branch recipes

`io/recipes.json` copies the exact `benchmarking.IO_BRANCHES` inventories from
pinned upstream `utils/config.py`, retaining its source SHA-256. The `4.1`,
`15`, `25` and `50` labels are recipe names, not measured fractions of every
file's bytes. They request 7, 3, 5 and 28 branches respectively; they are not
nested supersets. In particular, the `15` recipe reads LHE PDF weights,
generator particle IDs and corrected-MET jet phi, rather than the normal
analysis columns.

The upstream I/O path materializes those branches without event processing.
This port additionally reduces the same four payload moments for every branch:
element count, signed sum, squared sum and absolute sum. C++ and Numba visit
every element; Coffea uses the same per-event reduction order via Numba after
NanoEvents materialization. This makes skipped columns and changed payloads
detectable. It is a **branch-payload scan with reduction overhead**, not a
zero-compute pure-I/O rate. It includes no event selection, physics weights,
systematic variations or ML inference. Counts are exact; moment tolerances
allow floating reduction grouping. Nonfinite payloads are rejected explicitly.
Moments are a numerical coverage check, not a cryptographic payload checksum;
whole-file checksums are verified outside timing.

All four frontends consume the same branch inventory, in one event loop/pass.
Coffea uses NanoAODSchema and an iterative executor with a configurable chunk
size. Python implements its reduction as Python/NumPy source compiled by Numba;
it calls no custom C++ analysis helper. Its lazy scalar sums are provided by
the Python frontend's new `Analysis.sum`/`Analysis.sums` interface. Sums use
scalar-double columns, nominal acceptance and the existing action lifecycle;
there is no automatic variation expansion. The C++ port uses existing Analyzer
and dataframe APIs.

ROOT global TFile read bytes/calls and Coffea/Uproot metrics are retained.
They have different instrumentation boundaries and include different metadata
operations; neither is wire traffic. A read-rate difference must be interpreted
with compressed basket bytes, reduction/compilation time, caching and actual
chunks. `/data` paths are NFS and pre-read by checksum validation; cache
residency and shared-host load are uncontrolled. CERN scans use root:// URLs
without rewriting them through pathlib.

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  cmake --build build --target rdf-agc-io rdfanalyzer -j4
bash benchmarks/vjet_profile_20261029/with_env.sh \
  /tmp/rdf-agc-env/bin/python analyses/AGC/io/compare.py \
  --input-list /path/to/input-manifest.json --output /tmp/agc-io-new \
  --repeats 3 --chunksize 500000 --cpu 48
```

Use `--recipes 4.1 50`, `--chunksize 1000000` or `--core-option
rootInputBackend=root` for focused comparisons. Reader controls apply to core
and Python; bare RDF keeps stock ROOT policy. The tool freezes native artifacts
before timing and rejects incomplete files, missing branches, changed moments,
different input totals and extra RDF event loops. Reports update after each
validated worker and mark the campaign complete only after all requested cases.

## New worker, Pocket and storage comparisons (2026-11-05)

The [integrated ML port](integrated/README.md) now includes original-event feature
construction and core inference, plus normalized ttbar, common deterministic
resolution, correctionlib weights and dependency-aware variations. Released
PocketCoffea and a plain legacy-Coffea control are implemented for nominal ML.
A [minimal HT workload](simple/README.md) compares short-analysis authoring.

`benchmarks/session_compare.py` runs disjoint input groups through a bounded
AnalysisSession and one fresh process per group. `benchmarks/partition_compare.py`
adds exact entry-range coverage,1/2/4 persistent worker groups, post-compute fault
injection, atomic commits and one committed result per partition. Its reduction
compares every count/bin/variance/flow against a completed full-pass oracle.
Whole-parent process-tree RSS/CPU includes child workers. These are local worker
experiments; they do not measure a distributed service/network scheduler or
produce the canonical provenance-aware ROOT merged artifact triplet.

`benchmarks/histogram_stress.py` independently varies synthetic histogram region
counts, occupied cells and weight/shape fan-out. It compares NDHistogramManager
Boost sparse/dense, ROOT sparse and Coffea Hist, including signed cancellation
and observable flows. See [storage stress](stress/README.md). Synthetic entries
are not added to the real AGC event inventory or labelled HL-LHC simulation.

Alternative generator mixtures, full production calibration benchmarks, ATLAS
ServiceX extraction, canonical production merging and matched statistical fits
remain separate acceptance work. The execution log (RDFAnalyzerCore checkout, `docs/AGC_DEVELOPMENT_LOG.md`)
records current campaigns; older descriptions below retain their historical
contracts and frozen artifacts.

## Measurements

The combined results and diagnosis (local artifact `results/20261104-additional-summary.md`)
separate whole-worker latency from event execution. The completed six-file
scaling campaign validates all 60 workers. Native and module SHA-256 values
are identical across its eight points. Its lower 100k points are explicit
historical scan points; 500k is used for the primary comparison.

`benchmarks/python_warm_scan.py` diagnoses repeated graphs in the same Python
worker, retaining Numba's existing signature cache. It revalidates input identity,
checks each graph against its cold output and the native reference, and verifies
one event loop per graph. Multithreaded reductions use the same histogram
comparison tolerance as independent workers. The amortized worker rate counts
all repeated input passes; graph-only warm rates exclude process startup and
are labelled separately. This is a persistent-process/cache diagnostic with
multiple input passes, not the same work contract as a single-pass worker.

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  /tmp/rdf-agc-env/bin/python analyses/AGC/benchmarks/python_warm_scan.py \
  --suite analyses/AGC/results/20261104-parallel-six-nfs/cores8-chunk100000 \
  --output /tmp/agc-python-reuse-new --cpu 32,34,36,38,40,42,44,46
```

The `chunk100000` suite name here identifies the archive holding the native
reference and frozen Python module; Python's graph has no Coffea chunk setting.
