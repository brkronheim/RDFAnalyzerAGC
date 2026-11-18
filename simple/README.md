# Minimal AGC authoring comparison

The examples that use the historical environment wrapper require the
[original benchmark environment](../BENCHMARK_PLAN.md#source-only-checkout).

This is a short nominal AGC-derived analysis: exactly one selected lepton,
at least four quality-selected jets, exactly one CSVv2 tag, and one HT histogram
(25 bins,50–550GeV, including flows/variance). Unit event weights are used.
Every frontend also computes genWeight and sign(genWeight) sums before selection,
matching PocketCoffea's mandatory MC bookkeeping. No ML, trijet reconstruction,
calibration or systematic slices are hidden in the work contract.

Native C++ and independent Python/Numba run RDFAnalyzerCore. Modern and legacy
Coffea use actual ProcessorABC/Runner. Pocket uses actual
Configurator/BaseProcessorABC/HistManager. The two array implementations share
selected-object expressions; neither is renamed to masquerade as Pocket.
The minimal declared Jet record avoids unrelated legacy Jet materialization.

Every count, histogram bin, flow and variance matches the4j1b nominal slice of
the independently validated original20-histogram benchmark. All bookkeeping
sums also agree. Three fresh workers per frontend,6426452 input events on NFS,
500k requested chunks, CPU70:

| Frontend | Whole-worker inputkHz | Execution inputkHz | Sampled tree RSS MiB |
|---|---:|---:|---:|
| Native core | 415.11 | 456.08 | 577 |
| Python/Numba core | 267.61 | 364.00 | 961 |
| Modern Coffea | 262.93 | 275.35 | 529 |
| Legacy Coffea control | 240.36 | 249.46 | 744 |
| Released PocketCoffea | 219.16 | 235.62 | 1251 |

Raw six-file results (local artifact `results/20261105-simple-pocket-six/results.json`).
These are workload-specific cold workers on a shared host. Affinity does not
reserve a physical core; SMT activity is recorded. Hashing pre-reads NFS data
outside timing; cache residency is uncontrolled. No timing claim is made by
comparing a different campaign's absolute rates.

The36651-event smoke illustrates startup sensitivity: native22.84,
Python4.94, modern21.25, legacy12.90, Pocket9.62 inputkHz (one pass).
Small correctness run (local artifact `results/20261105-simple-pocket-smoke-v2/results.json`).
Python's execution advantage at scale coexists with slower small-job cold
latency and higher RSS. Session reuse addresses repeated-job compilation;
packing a few actions into many separate kernels can add startup cost.

## Reproduce

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  cmake --build build --target rdf-agc-simple rdfanalyzer -j2
bash benchmarks/vjet_profile_20261029/with_env.sh \
  /path/to/modern-python analyses/AGC/benchmarks/simple_compare.py \
  --input-list /path/to/six-inputs.json \
  --validation-source /path/to/original-subset/results.json \
  --pocket-python /path/to/pocket-python --output /tmp/agc-simple-new \
  --repeats 3 --chunksize 500000 --cpu 70
```

The validation source must contain all completed comparison records and the
same input hashes. The harness freezes the executable, frontend/module,
Python kernels, benchmark helpers and project-owned shared libraries. Coffea
and Pocket retain their isolated package runtimes. Native compilation is outside
worker timing; Python compilation is included.

## Authoring observations

The [module example](module_analysis.py) wraps the named/staged workload in an
optional declared module contract. Its graph and original physics kernels are
unchanged; composition checks and timing evidence (RDFAnalyzerCore checkout, `benchmarks/ux_modules_20261105/README.md`)
are separate from the historical Coffea/Pocket campaign above.

The optional [named-output example](named_analysis.py) adds `KernelOutputs` and
`CollectionRef` to the [staged example](staged_analysis.py). It uses the original
Numba functions and delays the HT projection until after the acceptance filter.
These names resolve during construction; no additional event operations are
introduced. See the helper guide (RDFAnalyzerCore checkout, `docs/NAMED_OUTPUTS_AND_COLLECTIONS.md`)
and bounded parity/timing control (RDFAnalyzerCore checkout, `benchmarks/ux_columns_20261105/README.md`).

The compact Numba graph names two kernels and books one histogram. Its session,
config validation and persistence are reusable framework features. C++ still
needs explicit graph/action/result handling. Pocket requires more initial
configuration and lifecycle hooks for this tiny analysis, but supplies standard
cutflow, MC bookkeeping and histogram/category machinery. Its released legacy
stack has a separate runtime and memory profile; the plain legacy control is
necessary to assess Pocket overhead. These examples are references for an
analyst, not a line-count score: imports, serialization and benchmarking support
are not physics authoring, and reusing an existing Pocket workflow changes effort.
