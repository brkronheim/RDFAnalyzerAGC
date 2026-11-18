# CMS reconstruction granularity and ML overhead experiments

The examples that use the historical environment wrapper require the
[original benchmark environment](BENCHMARK_PLAN.md#source-only-checkout).

These are controlled analysis/framework experiments on AGC v2, separate from
full upstream execution and from the original baseline results. No public C++
method signatures changed. The default CMS graph remains bundled.

## CMS reconstruction

`agcGraphLayout` selects the native diagnostic layout:

- `bundled`: the original selection, region, HT, trijet and four jet-pT values
  in one `agc_result` definition.
- `split`: separate quality indices, pT-selected indices, region, HT, first-four
  pT values, trijet and final result. SystematicManager propagates pT dependencies;
  quality is shared because it depends on eta/ID, not pT.
- `factored`: additionally share cos/sin/sinh/cosh and mass-squared geometry.
  This computes geometry even for events without a trijet region, because RDF
  evaluates dependencies before entering the guarded trijet kernel.
- `fused`: invoke the same split subkernels inside one Define, distinguishing
  algorithm/container changes from finer graph granularity.
- `factored-gated`: build the union of trijet-region acceptance across all pT
  variations before computing shared geometry. The acceptance union is an
  explicitly nominal computational guard; physical geometry dependencies still
  use normal variation propagation. This diagnostic supports one or eight
  pT variations and keeps threshold migrations.

All layouts retain the same histogram contract, nominal weights, per-variation
selection and exactly one RDF loop. A Cartesian-kernel regression checks empty
and low-multiplicity events, thresholds, NaN pT and both nominal/shifted outputs.
Every measured native worker reproduces the bundled histograms/counts, flows
and sumw2 at the original strict tolerances.

On the six NFS files (6,426,452 events), three fresh workers per layout on CPU
52, preceded by an untimed full input pass, give:

| Layout | Whole-worker kHz | Execute kHz |
|---|---:|---:|
| Bundled | 486.75 | 510.78 |
| Same subkernels fused | 486.69 | 510.49 |
| Split | 477.48 | 506.17 |
| Shared geometry | 474.18 | 496.95 |

Raw warmed comparison (local artifact `results/20261104-cms-split-warmed/results.json`).
Earlier comparisons without the explicit warmup contain a slow first pass and
change the small ordering between layouts; they remain available in
initial repetitions (local artifact `results/20261104-cms-split-six/results.json`) and
fused control (local artifact `results/20261104-cms-split-control/results.json`).
Input preflight and warmup are outside timing; cache residency/shared-host load
remain uncontrolled. Cold worker setup is included in each reported worker.

An eight-variation stress test uses one real file (1,334,428 events), explicitly
configured pT scales `1.03,1.01,0.99,1.02,0.98,1.04,0.96,1.05`, nominal plus eight
shape slices and eight nominal-kinematics weight slices per region: **34
histograms**. These are deterministic graph-size probes, not calibrated
JES/JER sources. All layouts match the bundled stress reference.

| Layout | Whole-worker kHz | Execute kHz |
|---|---:|---:|
| Bundled | 311.77 | 362.69 |
| Same subkernels fused | 308.27 | 364.13 |
| Split | 301.07 | 349.55 |
| Shared geometry | 301.21 | 351.57 |

Eight-variation results (local artifact `results/20261104-cms-split-eight-variations/results.json`).
The additional acceptance-gated geometry test (local artifact `results/20261104-cms-gated-eight/results.json`)
also fails to improve total throughput: bundled 308.21 versus gated 301.21 kHz
in three alternating pairs. Saved trigonometry does not overcome extra graph
dispatch/intermediates for this selection and object multiplicity. This is not
a claim that splitting can never help a more expensive analysis. Retain coarse
kernels for cheap operations sharing the same dependencies; isolate expensive
invariant work only when representative measurements justify it.
On the full six files with the canonical single pT shift, the gated variant
also regresses: 486.68 → 477.61 kHz in three pairs with an untimed initial pass.
Six-file gated comparison (local artifact `results/20261104-cms-gated-six/results.json`).

Python/Numba implements independent `bundled`, `split` and `factored` physics
kernels, selectable with `--graph-layout`. No custom analysis C++ is called.
Three fresh workers per layout on CPU 54, with frozen native modules, give:

| Layout | Whole-worker kHz | Execute kHz | RSS MiB |
|---|---:|---:|---:|
| Bundled | 276.01 | 381.15 | 982.1 |
| Split | 269.68 | 368.48 | 1002.0 |
| Shared geometry | 262.98 | 360.60 | 1006.3 |

All nine workers pass the same output checks. These are within-Python layout
comparisons; they are not a pure language comparison with the native table.
Frozen Python comparison (local artifact `results/20261104-cms-split-python-frozen/results.json`).
An earlier one-worker-per-layout exploration also runs three graphs per process:

| Layout | First graph kHz | Later graph kHz |
|---|---:|---:|
| Bundled | 262.32 | 400.82 / 397.78 |
| Split | 272.49 | 378.25 / 355.24 |
| Shared geometry | 271.55 | 365.17 / 358.26 |

All graphs agree. These are setup-plus-execution graph rates, not whole-worker
medians, and are not a pure language comparison with the native table. The
first graph includes Numba compilation; later graphs reuse every signature.
Split layouts compile eleven kernels versus four bundled kernels and introduce
more vector intermediates/native calls. The warm measurements show a regression
despite compilation reuse. See Python evidence (local artifact `results/20261104-cms-split-python-six/results.json`).
Its early worker overlapped a native-module rebuild; treat the rates as
exploratory, rather than a final frozen-artifact frontend comparison.

## ML routing, packing and output

All variants use the same 7,587,132 real canonical rows and trained folds.
`snapshot` preserves ZLIB-1 row/score output and validates every score/winner.
The separate `checksum` sink disables the score file and accumulates double
score/squared-score sums; all checksum modes agree in both moments/counts.
Checksum timing is an ablation with a different output contract, not a speedup
for the original snapshot workload.

One exploratory pass per mode/sink gives:

| Mode | Snapshot krows/s | Checksum krows/s |
|---|---:|---:|
| Existing plugin | 268.13 | 282.12 |
| One packed-vector model-routing callback | 284.79 | 304.28 |
| One scalar-input model-routing callback | 274.96 | 308.02 |

Sink/routing ablation (local artifact `results/20261104-ml-routing-ablation/results.json`).
Both routing callbacks are analysis-specific native controls, not new public
framework authoring APIs. A three-repeat snapshot comparison gives plugin
269.09, routed-vector 283.18 and scalar-routed 292.49 krows/s. All scores and
winners agree; raw repetitions (local artifact `results/20261104-ml-routing-repeated/results.json`).
The one-pass ordering is not used to choose a default.

### Reusable grouped-model option

`bdtCombineModels=true` opts `BDTManager::applyAllBDTs` into grouping exactly two
models with identical ordered features and nominal scalar-bool gates. One
feature pack feeds a combined gated evaluation; each original model still has
its named score and `input_<model>` helper. Either, both or neither gate may
pass, retaining the -1 sentinel. Feature shifts propagate through the shared
result. Varied/non-bool gates, caller-supplied input columns and larger groups
fall back to separate evaluation; individual `applyBDT` calls are unchanged.

The default is **false**. The final native three-pair check gives **261.61 →
273.44 krows/s**, or about **4.5% higher whole-worker throughput**. All scores
and winners agree. The prior prototype gives a similar modest improvement;
this is not the much larger evaluator-versus-whole-pipeline gap. Keep explicit
control and benchmark the actual workload before enabling it. Regression
coverage includes feature order, both/one/no gates, paired/explicit input shifts.
Final native results (local artifact `results/20261104-ml-final-native/results.json`).
The same unchanged Python runner, using frozen native modules, improves
**248.81 → 254.65 krows/s** (about 2.3%) in three alternating pairs. No custom
C++ analysis algorithm is called from Python: grouping is core plugin behavior.
Final Python results (local artifact `results/20261104-ml-final-python/results.json`).

### Packed feature input

A separate dataset-layout ablation repackages the identical scalar feature
values as one fixed float32[20] TTree branch. The packed file is 185,538,920 bytes;
its ordering, row/event identities, models and reference scores are preserved.
Preparation is outside timing. This changes the physical input layout and
compression/basket behavior, so it is not a same-input-file framework speedup
or a fresh comparison against the scalar-input Coffea result.

The unchanged model-input contract accepts this through existing `aliasConfig` records:

```text
existingName=features newName=input_score_even
existingName=features newName=input_score_odd
```

Keep the trained `inputVariables=f0,...,f19` model ordering; aliases supply those
packed model inputs. The timed input no longer requires twenty scalar readers
and packs. Three fresh native workers give **314.37 krows/s** through the
ordinary plugin, or **321.05** with the native routing control. All predictions
and winners agree. See packed-input results (local artifact `results/20261104-ml-packed-repeated/results.json`).
This is also relevant when an integrated analysis already constructs a feature
vector in memory: retain that vector instead of expanding and repacking it.
The standalone file experiment does not measure that integrated analysis.
The existing Python plugin runner reaches **297.66 krows/s** on the packed
layout in three fresh workers; Python packed results (local artifact `results/20261104-ml-final-python-packed/results.json`).
ROOT's recorded reads are 133,358,050 bytes / 74 calls for scalar input and
185,555,511 bytes / 18 calls for packed input in representative workers. Packed
input is faster despite reading more compressed bytes. Scalar-reader dispatch,
packing and basket layout matter alongside model evaluation; this does not
isolate a causal wall-time fraction for each. Input layout also changes
compression/basket behavior, which remains an explicit confounder.

## Reproduce

Use the matching ROOT environment and isolated benchmark interpreter:

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  cmake --build build --target rdf-agc-benchmark rdf-agc-inference rdfanalyzer -j4

bash benchmarks/vjet_profile_20261029/with_env.sh .venv/bin/python \
  analyses/AGC/benchmarks/graph_experiments.py cms \
  --input-list analyses/AGC/results/20261104-ttbar-six-local-repeated/six-local.json \
  --reference analyses/AGC/results/20261104-ttbar-six-local-repeated/six-local/results.json \
  --output analyses/AGC/results/split-new --repeats 3 --warmup 1 --cpu 52 \
  --modes bundled fused split factored

bash benchmarks/vjet_profile_20261029/with_env.sh .venv/bin/python \
  analyses/AGC/benchmarks/graph_experiments.py ml --dataset /tmp/rdf-agc-ml-stream-six \
  --output analyses/AGC/results/ml-group-new --repeats 3 --cpu 53 --modes plugin combined
```

Use `--frontend python` for the CMS bundled/split/factored layouts or the ML
plugin/combined/prepacked modes; it freezes the native module. Custom CMS
Python kernels are in `python/kernels.py`. The routing controls remain native
benchmark experiments; they are not custom C++ injected into the Python analysis.
Use `prepare_ml_packed.py --dataset INPUT --output FRESH_DIR` to create the
packed-layout diagnostic. Raw results retain frozen native artifacts, configs,
commands, CPU/wall times, RSS and correctness comparisons. Active production
and user inputs were preserved.

## Validation

Five focused CTests pass after rebuilding the affected tests: BDT manager,
native AGC workload, AGC comparison contracts and Python bindings/authoring.
The contract suite now has 19 Python tests; the optional Numba authoring suite
passes all five tests. Native split-kernel tests cover thresholds, NaNs,
multiplicity and nominal/shifted agreement; grouping tests include ordered
features, both/one/no active gates, paired/explicit feature variations and
fallback for varied gates without broadening other models' variation mappings.
An additional full-data replay enables grouping with caller-provided packed
inputs and validates every score/winner, confirming the fallback contract.
See validation evidence (local artifact `results/20261104-graph-experiment-validation/`).
