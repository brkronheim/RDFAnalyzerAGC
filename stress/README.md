# Synthetic histogram storage and dependency stress

The examples that use the historical environment wrapper require the
[original benchmark environment](../BENCHMARK_PLAN.md#source-only-checkout).

This diagnostic uses actual RDFAnalyzerCore NDHistogramManager and Coffea/Hist.
It is separate from the official AGC physics workloads. One million independent
integer entries deterministically generate signed weights, observable flows,
region/category coordinates and toy shifted-observable sources. It does not
simulate HL-LHC pileup or add physics events to the AGC sample inventory.

The nine cases vary one parameter from a declared baseline:0/4/16 weight pairs,
0/2/8 shifted observables,1/16/64 region-axis bins, and64/512/4096 active nominal
cells. The observable has64 bins and the sample axis4 bins. Baseline is4 weight
pairs, no shapes,16 regions and64 active cells. There is one histogram, packed
with nominal and one-at-a-time nuisance slices; no all-nuisance Cartesian product.
The region/cardinality sweep deliberately holds occupancy fixed to distinguish
empty grid capacity from populated cells. It does not represent overlapping
physics selections or claim every region bin is populated.

Every occupied cell, including zero signed content with nonzero variance, must
agree. Observable under/overflow, systematic labels, cell inventory and input
counts are checked. Native additionally retains its normal canonical metadata
and THnSparseF output; both workers serialize the common sparse JSON cell map.
Timing includes normal lifecycle work and these outputs. The extra native ROOT
output is an explicit contract difference, not silently subtracted.

## Completed matrix

Raw million-entry matrix (local artifact `results/20261105-histogram-stress-million/results.json`)
contains108 validated workers:9 cases ×4 modes ×3 fresh repetitions, CPU72.
Boost sparse/dense and ROOT sparse use NDHistogramManager. Coffea uses a real
ProcessorABC/Runner, BaseSchema and500k requested chunks.

| Case | Boost sparse inputkHz | Boost dense inputkHz | ROOT sparse inputkHz | Coffea inputkHz |
|---|---:|---:|---:|---:|
| baseline | 277.89 | 288.69 | 234.58 | 783.66 |
| weights0 | 490.37 | 444.47 | 506.66 | 822.85 |
| weights16 | 216.56 | 229.51 | 140.71 | 595.75 |
| shapes2 | 273.88 | 285.99 | 219.16 | 756.06 |
| shapes8 | 254.53 | 258.31 | 172.25 | 703.80 |
| regions1 | 288.47 | 293.32 | 237.33 | 788.49 |
| regions64 | 291.24 | 283.90 | 228.62 | 786.08 |
| occupancy512 | 264.86 | 278.31 | 221.34 | 757.51 |
| occupancy4096 | 269.03 | 281.32 | 227.71 | 633.69 |

The baseline pays~2.4s native setup versus~0.77s Coffea setup, and~1.04s native
Boost-sparse execution versus~0.27s Coffea execution. Native cold JIT and
per-entry vector/graph transport matter even when the actual physics is trivial.
Coffea amortizes array and histogram operations across chunks. Dense storage
helps some occupied grids but cannot remove graph/setup costs; the measured
cases do not justify changing sparse defaults for unknown production occupancy.
Peak RSS and every worker's phase/resource/SMT observations remain in raw JSON.

An untimed Callgrind window over1000 events after1000 warmup records7.79M
instructions. BHnMulti filling contributes25.09%self instructions; other work
is distributed over RDF Define/readers, vector transport, tree traversal and
JIT addresses. These are instruction shares, not wall-time fractions or a
complete causal allocation of the Coffea gap.
Profile and exact executable hash (local artifact `results/20261105-histogram-callgrind/manifest.json`),
annotated instruction table (local artifact `results/20261105-histogram-callgrind/self.txt`).

## Retained optimization

A native nine-float scalar pack avoids compiling the common nominal+four-pair
weight vector with Cling. Public C++ signatures, casts/order and generic fallback
are unchanged. Existing width/order tests now include9. In a fresh alternating
three-pair A/B, baseline sparse278.01→315.38 inputkHz,
dense256.22→339.92; execution1000.31→1083.08 and1046.67→1147.54 inputkHz.
The zero-weight-variation control remains507.83→507.31 sparse and
518.55→521.72 dense. Shared-host setup variation is visible, so the larger dense
whole-worker percentage is not a universal expected gain. Exact output checks
pass. Coffea remains758.86 inputkHz for the baseline: the measured optimization
addresses a portion of the weakness, not the whole gap.
Paired A/B (local artifact `results/20261105-histogram-pack9-paired-v2/results.json`).
The first paired campaign overlapped a focused test during its initial workers;
its early timings are diagnostic only. The fresh run starts after those checks.

## Reproduce

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  cmake --build build --target rdf-agc-hist-stress -j2
bash benchmarks/vjet_profile_20261029/with_env.sh \
  /path/to/modern-python analyses/AGC/benchmarks/histogram_stress.py \
  --output /tmp/agc-storage-new --entries 1000000 --repeats 3 --cpu 72
```

Use `--cases baseline weights16 occupancy4096` to bound a run.
`--baseline-executable` with `--modes boost-sparse-baseline boost-sparse ...`
freezes both binaries and alternates them. The harness hashes its generated
input, analysis/helper sources and project-owned dynamic libraries before timing.
Native compilation is outside worker time; runtime JIT remains included.
`stressCallgrind=true` instruments entries1000–1999 only when built with optional
Callgrind headers and run under `valgrind --tool=callgrind --instr-atstart=no`.
Keep instrumented results separate from throughput measurements.
