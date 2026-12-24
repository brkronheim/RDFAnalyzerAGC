# ATLAS HZZ benchmark

For the standalone Core v1.1.0 SDK route, use the public reproduction guide. The input manifest contains the pinned file hashes. [Release instructions](../docs/REPRODUCING.md#atlas-and-partitioned-execution).

The examples that use the historical environment wrapper require the
[original benchmark environment](../BENCHMARK_PLAN.md#source-only-checkout).

This ports the sibling ATLAS Open Data HZZ analysis in AGC v2.0.0
(`c37bf595519089fb1f20272721c705a20cd34d24`). It compares C++ RDFAnalyzerCore,
Python/Numba RDFAnalyzerCore, Coffea/BaseSchema and a bare C++ RDataFrame control.
There is no CMS-specific selection or CMS extension requirement in this analysis.

## Inputs and physics contract

All twelve user files in the local ATLAS input directory were checked against
the validated remote inventory and the independently downloaded reference
copies. Their byte-level SHA-256 values match. The dataset is 302,330,349 bytes
and 943,430 events; see input checks (local artifact `results/20261104-atlas-input-validation.json`).

The direct-TTree graphs reproduce the FuncADL selection/query semantics:

- Require `lep_n == 4`, total lepton charge zero, and total lepton type 44/48/52.
  No additional lepton pairing, object-quality or mass-window cut is introduced.
- Sum four pt/eta/phi/energy vectors and convert MeV to GeV. Book 34 bins from
  80 to 250 GeV, retaining underflow, overflow and sumw2.
- Data is unweighted. MC uses the pinned sample normalization
  `10000*xsec/(sumw*red_eff)`, `mcWeight`, and the ELE/MUON/LepTRIGGER/PILEUP
  scale-factor product. The eight normalization records are checked against
  the pinned `utils/infofile.py`; sample identities remain distinct.
- MC has nominal, scale-factor ×1.1/×0.9, and mass ×1.01/×0.99 histograms.
  These are the upstream technical demonstration's variations.

[selection.yaml](config/selection.yaml) owns integer constants, binning and exact
variation ratios. Both RDF frontends consume the native `intConfig` columns.
[normalizations.json](config/normalizations.json) owns the pinned sample table;
normalization is passed in double precision, then explicitly converted where
needed to reproduce upstream float32 weight arithmetic.

The full sample contains 932,487 exactly-four-lepton events and 889,079 final
selected events, including 56,263 selected negative-weight MC events. The output
contract has **60 histograms**: 44 per sample and 16 per category/variation.

## Numerical fidelity

The unmodified upstream `HZZAnalysis`, `lepton_filter` and `get_xsec_weight`
functions run as an untimed oracle. The query aliases and scale-factor products
are constructed explicitly; ServiceX itself is not run or timed.

The initial float32 check exposed bin migrations from Vector's repeated
rho/phi/eta conversions versus Cartesian summation. The validated benchmark
therefore uses a **common float64 kinematic view in every implementation and
the upstream processor**, retaining the original float32 weight arithmetic.
The RDF code promotes input values before trigonometry; Coffea/oracle promote
the corresponding Awkward fields. Four-vector addition and mass shifts use the
same precision. No tolerance was loosened to hide bin differences.

All twelve final workers (three repetitions × four backends) match the oracle
for counts, all histogram bins and variances, including flows, at `rtol=1e-10`,
`atol=1e-8`. Each RDF sample graph executes once. Original float32 behavior is
retained in the initial failed check (local artifact `results/20261104-atlas-initial/results.json`)
and the precision audit (local artifact `results/20261104-atlas-precision-audit.json`).
The original and promoted-precision upstream processors have identical selected
counts; 24 histogram slices have some bin-content differences. This is a
matched-precision port, not a claim of bitwise agreement with unmodified
float32 arithmetic.

The pinned notebook defaults to UprootRaw, whose query omits the visible
`lep_n == 4` preselection found in the FuncADL query. This benchmark makes its
preselection explicit. Direct reading, ServiceX extraction/cache behavior and
statistical fitting must remain separate timing components.

## Results

Three fresh workers per backend, affinity CPU 52, one RDF thread or Coffea
iterative worker, with NFS inputs and local `/tmp` worker outputs:

| Backend | Whole-process kHz | Execute kHz | Peak RSS MiB |
|---|---:|---:|---:|
| Bare C++ RDF | 328.13 | 586.29 | 705.6 |
| C++ RDFAnalyzerCore | 366.56 | 543.37 | 689.7 |
| Python/Numba RDFAnalyzerCore | 107.92 | 214.94 | 1307.3 |
| Coffea, requested chunk 500k | 234.21 | 292.90 | 665.6 |

Rates count **all input events**, including rejected events. Whole-process kHz
includes worker startup/setup and execution. Execute kHz includes deferred JIT
and input waits. Input validation and the parent's artifact copying are outside
worker timing. Stage-out is recorded separately (`stageout_s`,
`throughput_with_stageout_khz`); it took roughly 0.007–0.046 s per final run.
The host is shared and cache residency is uncontrolled.

Raw results (local artifact `results/20261104-atlas-snapshot-final/results.json`) and
summary (local artifact `results/20261104-atlas-snapshot-final/README.md`). Native executables
use the audited ROOT registry optimization, while Python retains stock ROOT.
This is a frontend/framework comparison, not an isolated language benchmark.
The native core/bare difference should not be read as a faster physics kernel:
their input setup, counting, cache policy and lifecycle differ.

An ATLAS-specific Coffea scan also checks three fresh workers per smaller
request; every output passes the same oracle checks:

| Requested chunk | Actual chunks | Whole-process kHz | Execute kHz | Peak RSS MiB |
|---:|---:|---:|---:|---:|
| 50k | 27 | 124.32 | 139.19 | 836.3 |
| 100k | 19 | 161.78 | 196.90 | 668.2 |
| 250k | 13 | 203.79 | 253.53 | 661.1 |
| 500k | 12 | 234.21 | 292.90 | 665.6 |

The 500k request already yields one chunk per file, so larger requests would
retain the same partition. Read payload falls from 352.0 MB at 50k to 132.4 MB
at 250k; repeated basket reads and chunk setup matter on this small dataset.
The 500k setting is the best measured point, not a universal recommendation.
Raw scans: 50k (local artifact `results/20261104-atlas-coffea-chunk50000/results.json`),
100k (local artifact `results/20261104-atlas-coffea-chunk100000/results.json`),
250k (local artifact `results/20261104-atlas-coffea-chunk250000/results.json`).

### Investigated slow cases

The initial native core run was slower than Coffea. Writing metadata to local
scratch did not remove the main delay. It came from **repeating `git status`
for each of twelve Analyzer instances** on the NFS checkout. The framework now
accepts an explicit caller-owned Git snapshot, collected once for a fixed
worker/bundle, with validated hash/dirty fields and an explicit provenance
source. Live Git remains the default when no snapshot is supplied.

An alternating A/B test (local artifact `results/20261104-atlas-provenance-ab/results.json`)
uses the same frozen executable and inputs, with all outputs checked:

| Provenance mode | Worker kHz, median of 3 | Including once-per-worker snapshot collection |
|---|---:|---:|
| Live Git scan per Analyzer | 167.29 | 167.16 |
| Explicit snapshot | 377.54 | 334.97 |

The snapshot's first run is an outlier (180.96 worker kHz); subsequent runs are
377.54/379.85 kHz. Keep the raw range alongside the median. The final campaign's
snapshot collection took 0.501 s outside worker timing; the A/B envelope above
explicitly measures that cost once per worker. See
metadata configuration (RDFAnalyzerCore checkout, `docs/METADATA.md#explicit-analysis-git-snapshots`).

Python remains slower. It compiles four Numba kernels once per fresh process,
about 2.95 s total, and reuses them across subsequent sample graphs. A
phase trace (local artifact `results/20261104-atlas-python-phases/phases.json`) measures
2.102 s deferred ROOT JIT inside 4.368 s of graph execution across twelve graphs.
Persistent workers and avoiding repeated graph/JIT wrappers are the next
Python priorities. These measured costs remain in reported rates. The remaining
non-JIT difference is not independently attributed to allocation or bridges.

## Reproduce

Use the matching ROOT environment, native Python module and benchmark Python
environment containing Coffea, Numba, Uproot, Vector and Hist:

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  cmake --build build --target rdf-agc-atlas rdfanalyzer -j4

bash benchmarks/vjet_profile_20261029/with_env.sh \
  /tmp/rdf-agc-env/bin/python analyses/AGC/atlas/compare.py \
  --inputs /path/to/local/agc/atlas \
  --reference /tmp/rdf-agc-reference-v2.0.0 \
  --output analyses/AGC/results/atlas-new --cpu 52 --repeats 3
```

Use fresh output directories. `--worker-storage output` retains the direct
output-filesystem diagnostic, and `--live-git-provenance` repeats live provenance
collection. `--phase-hooks /tmp/rdf-agc-phase-hooks.so` enables diagnostic timing.
The runner freezes the native executable/module and records source hashes and
exact commands/configurations. Python analysis physics is in
[kernels.py](kernels.py), compiled through `Analysis.define_numba`; it does not
call an analysis-specific C++ implementation.

ServiceX extraction, persistent-process ATLAS runs,
distributed execution, statistical fitting and template export
remain future components. The ttbar chunk sweep does not establish an ATLAS
optimum; the separate scan above checks this dataset. All ATLAS runs here use the local NFS copies; no new UNL/CERN latency
comparison is claimed.
