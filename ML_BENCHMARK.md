# AGC v2 ML benchmarks

The examples that use the historical environment wrapper require the
[original benchmark environment](BENCHMARK_PLAN.md#source-only-checkout).

This benchmark uses the two trained jet-assignment BDTs supplied by
[AGC v2.0.0](https://github.com/iris-hep/analysis-grand-challenge/tree/c37bf595519089fb1f20272721c705a20cd34d24/analyses/cms-open-data-ttbar).
It compares C++ and Python RDFAnalyzerCore `BDTManager` graphs with a Coffea
processor using XGBoost. Python invokes the existing framework inference plugin;
it does not implement an analysis algorithm in C++.

Preparation runs the exact pinned upstream `get_features` and
`get_permutations_dict` functions on nominal events in the v2 4j2b region.
It uses all 20 trained inputs, including jet qgl and lepton kinematics, with
at most six selected jets. It preserves upstream permutation order and its
unwrapped phi differences. Even events are evaluated by the odd training model,
and odd events by the even model. No retraining or toy model is involved.

The benchmark starts from those canonical feature rows. Each timed worker loads
models, reads the same feature TTree, evaluates the routed model and writes
`row,score` to a TTree. `execute_s` includes input and output, rather than being
a pure in-memory kernel timer. Native ROOT compilation and preparation are
outside timing; Python/ROOT startup and model parsing are inside it. Compare
setup, execution, whole-process CPU/wall and peak RSS separately.

This inference-only contract isolates feature-file reading, model evaluation,
routing and output. The integrated comparison below starts from original
NanoAOD and also includes feature construction and systematic ML slices.
Training, Triton serving and statistical inference remain separate workloads.

## Integrated original-event benchmark (2026-11-05)

The [integrated workload](integrated/README.md) now runs selection, all ordered
assignments,20 features, opposite-fold core BDTManager inference, first-maximum
selection and20 ML histograms inside the RDF event loop. Its independent Numba
physics calls no custom C++ analysis code. Modern Coffea runs the pinned upstream
feature function and XGBoost; a released PocketCoffea implementation exercises
Configurator/BaseProcessor/HistManager, with a plain legacy-Coffea control.

On6426452 independent input events, common64 feature arithmetic yields7587132
candidate rows and136365 winners. Every feature row agrees bitwise; score deltas
are at most5.96e-8; every winner and histogram agrees. Three fresh histogram-only
workers give native179.83, Python140.58, modern Coffea106.69 **inputkHz**. Adding
the two AGC pT shapes, central normalization and eight correctionlib weight
variations gives220 histograms and80.77/63.93/44.80 inputkHz respectively.
These are separate controlled campaigns on NFS after checksum preflight; shared
host load and cache residency are uncontrolled. Raw results:
nominal (local artifact `results/20261105-integrated-six-nfs/results.json`),
systematics (local artifact `results/20261105-integrated-systematics-six-nfs/results.json`).
Do not compare these input-event rates with the older flat-row krows/s below.

Common64 is an explicit arithmetic contract after unchanged float32 selections.
It is not exact original32 upstream behavior: a six-file original32 audit finds
one changed winning assignment from mass-feature rounding crossing tree splits.
The same XGBoost evaluator takes different leaves. This precision issue must
remain visible when publishing comparisons or choosing physics defaults.
Row and leaf diagnosis (local artifact `results/20261105-integrated-six-row-audit/precision-diagnosis.json`).

A separate Coffea-only control measures the cost of that arithmetic choice.
Three alternating pairs use the same frozen runtime/models, six input files,
500k requested chunks, pruned records and CPU 70, with histogram output only.
Each mode agrees with its own precision-specific oracle:

| Coffea precision | Input kHz | Whole-worker seconds | Peak tree RSS (MiB) |
|---|---:|---:|---:|
| common64 | 112.49 | 57.13 | 992 |
| upstream original32 | 119.31 | 53.86 | 818 |

Original32 gives 6.1% higher throughput and uses about 174 MiB less memory in
this paired control. This is a measurable cost of common64 in Coffea. The modes
are separate physics contracts, with the changed winner described above; this
is not a cross-contract equivalence test. These rates come from a different
CPU/window than the older RDF comparison and cannot rescale that table.
Results and reproduction (local artifact `results/20261105-coffea-precision-paired-six/README.md`).

Weight-only variations reuse nominal features and scores; pT shifts rebuild
features and reevaluate models through SystematicManager dependencies. A native
runtime call audit confirms1 feature evaluation per one-lepton event for weights
and3 for nominal+two shapes. Full row checks retain all winners under those shapes;
resolution feature differences up to9.54e-7GeV reflect NumPy/libm rounding.
See [complete systematic contract](SYSTEMATICS.md).

Native repeated-feature caching improves119.68→122.81 inputkHz in a separate
paired frozen campaign; sharing one event-local matrix between both fold models
reaches123.29. Python caching alone improves execution but increases compilation,
leaving whole-worker93.54→92.91; cached+shared reaches94.91. These modest changes
explain only their measured costs. Existing direct evaluator controls already
showed similar FastForest/XGBoost kernel speed; flat-file per-row dispatch and
column/serialization overhead explain why that older inference pipeline can
still lose to bulk XGBoost. The integrated workload has different granularity.
Paired measurement (local artifact `results/20261105-feature-cache-paired-nominal-six-cpu95/results.json`).

The complete nine-sample starter mix (local artifact `results/20261105-full-nine-cern-collected-v2/README.md`)
now includes reconstruction alongside ML, exact per-process normalizations,
ttbar scale/ME/PS alternatives and W+jets-specific weight slices. All1342
histograms/counts/flows/variances agree across81 fresh workers on CERN input.
Aggregate median rates are47.23 native,33.97 Python and26.80 Coffea inputkHz.
This campaign validates histograms; the exhaustive per-row/score/winner audits
remain the separate six-file studies above. W+jets and single-top tW expose
cold Python costs that are retained in the collected exception report.

The full286-slice disjoint-range session audit has compilations[10,0,0] and
unchanged outputs, establishing reuse for the complete graph. Deferred ROOT JIT
is distinct: an instrumented small-graph Python run spends1.0006s of its1.1503s
run in JIT, in addition to earlier Numba compilation. Neither diagnostic is a
pure inference-kernel throughput measurement. Current frozen integrated runs
also capture explicit staging-time Git context once; the worker defaults of
ordinary analyses remain live. See the performance report for paired evidence.

## Standalone feature-file inference reproduction and historical results

Use the ROOT environment and matching native Python build. Add the CPU-only
XGBoost package to the isolated Coffea environment:

```bash
/tmp/rdf-agc-env/bin/python -m pip install xgboost-cpu==3.0.5
git clone --branch v2.0.0 --depth 1 \
  https://github.com/iris-hep/analysis-grand-challenge.git /tmp/agc-v2-reference
cmake --build build --target rdf-agc-inference -j4

/tmp/rdf-agc-env/bin/python analyses/AGC/benchmarks/prepare_ml.py \
  --reference /tmp/agc-v2-reference --input /path/to/local-agc.root \
  --output /tmp/agc-ml-input-new

.venv/bin/python analyses/AGC/benchmarks/ml_compare.py run \
  --dataset /tmp/agc-ml-input-new --output /tmp/agc-ml-results-new \
  --coffea-python /tmp/rdf-agc-env/bin/python \
  --rdf-python /tmp/rdf-agc-env/bin/python --cpu 48 --repeats 3
```

Choose an available CPU. Preparation rejects a different or modified upstream
checkout. It records original input/model/source hashes and writes feature,
reference-score and FastForest text artifacts; the suite verifies all their
hashes before running. Model JSONs are copied from the pinned checkout. Generated
assets live in execution directories, not the versioned analysis source.

XGBoost's `binary:logistic` base score is a probability. The exporter converts it
to the raw logit expected by FastForest; directly appending the probability to
the text dump would shift all predictions. The original AGC models have prior
0.5, hence raw base margin zero. XGBoost Booster `inplace_predict` provides the
positive-class probability used by the upstream classifier wrapper, without
requiring scikit-learn in the benchmark environment.

Every prediction is checked against canonical XGBoost scores, including row
inventory and fold routing. Tolerances are recorded (`rtol=2e-5`, `atol=2e-6`).
The report counts all changed argmax indices and rejects a winning candidate
whose canonical score loses more than `2e-6`. Numerically tied candidates can
otherwise change an argmax; this check alone does not certify equality of all
selected-feature histograms. Actual score deltas and exact winner differences
are retained in every result.

An alternating before/after test can select
`--backends core-baseline core --baseline-executable /path/to/frozen-executable`.
Optional `--phase-hooks /tmp/agc-phase-hooks.so` enables the ROOT phase timers
from the main README; keep those diagnostic runs separate from timing results.

The initial investigation found duplicate forest parsing during plugin setup and
JIT compilation of the 20-float input packer. Named models now load once per
manager, and common homogeneous float widths use compiled packers. Other types,
widths and packing layouts retain the generic JIT path. Frozen-executable A/B
runs verify every prediction and winner after each change. Common input vectors
are still constructed independently for each model; per-row RDF dispatch and
packing differ from XGBoost's bulk array evaluation. Cold Python also pays ROOT
expression/action compilation. Use phase traces and total wall/CPU time when
assessing these differences; setup and execution boundaries can move when an
earlier JIT operation is removed.

For a controlled larger load, pass `--event-repeats 20` during preparation, then
run the same harness on that directory. The manifest labels repeated canonical
rows explicitly and keeps the original source-event count; this is an inference
load test rather than a larger independent physics dataset. The published
comparison includes 940,080 rows, with all score and winner checks repeated.

## Streaming preparation and independent six-file results

Use `prepare_ml_stream.py` for large/multiple inputs. It accepts the same JSON
file-list format as the event-processing runner. For example, with the existing
six-file manifest:

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  /tmp/rdf-agc-env/bin/python analyses/AGC/benchmarks/prepare_ml_stream.py \
  --reference /tmp/rdf-agc-reference-v2.0.0 \
  --input-list analyses/AGC/results/20261104-ttbar-six-local-repeated/six-local.json \
  --chunksize 100000 --output /tmp/agc-six-ml-new
```

The manifest contains source events, per-source entry/row ranges, selected-event
and permutation counts, preparation time/RSS, model/reference hashes and package
versions. Preparation uses NanoAODSchema behavior and the unchanged pinned
feature functions. Flat Vector records alone are not an equivalent substitute.
TTree extends and streamed `.npy` entries in the reference NPZ avoid retaining
all features in memory; one event's complete permutation block stays together.

The six real files contain 6,426,452 raw events and yield **136,365 selected
events / 7,587,132 rows**, with no replication. At 100k events per chunk,
preparation takes 75.35 s and 595.9 MiB peak RSS; the largest feature batch is
126,672 rows. Features/reference files occupy about 156/146 MiB. The small-file
stream matches the old eager artifact exactly for every feature and identity,
and the final source in the six-file stream matches those rows after global
entry/row offsets. Validation (local artifact `results/20261104-ml-stream-validation.json`).

Three fresh workers per backend on CPU 53 give:

| Backend | Permutation rows kHz | Selected canonical events kHz | Wall s | Reported peak RSS MiB |
|---|---:|---:|---:|---:|
| C++ core | 258.98 | 4.655 | 29.297 | 735.4 |
| Python / core BDTManager | 248.31 | 4.463 | 30.555 | 735.4 |
| Coffea/XGBoost, requested 500k rows | 323.08 | 5.807 | 23.484 | 829.1 |

Both rates include whole-worker setup and input/output. A permutation row is
not an independent source event: do not compare row kHz to all-input-event kHz
in the histogram benchmark. These runs freeze the executable/native module,
match ZLIB output compression at level 1, and retain backend-default basket
layouts. All nine outputs agree for all scores (maximum absolute delta
`5.960464477539063e-8`) and all 136,365 winners.
Raw runs (local artifact `results/20261104-ml-real-six/results.json`).
RSS uses process `getrusage` high-water marks and can include launch effects;
it is not an allocation profile or a model-only memory measurement.

A separate chunk scan checks three fresh Coffea workers at each setting:

| Requested rows per chunk | Actual chunks | Permutation rows kHz | Selected events kHz | Reported peak RSS MiB |
|---:|---:|---:|---:|---:|
| 100k | 76 | 284.24 | 5.109 | 796.2 |
| 500k | 15 | 323.08 | 5.807 | 829.1 |
| 2M | 4 | 323.79 | 5.819 | 949.8 |

All outputs pass score/winner checks. Actual chunk counts come from completed
Runner logs; this older inference adapter does not record each chunk's entry
count. The two larger settings are close in rate, with more memory at 2M.
This scan does not establish a global optimum. Compare the best measured
323.79 krows/s with RDF, retaining shared-host/run variability.
Machine-readable summary and raw-run links (local artifact `results/20261104-ml-chunk-summary.json`).

### Investigated throughput deficit

RDF is slower than Coffea/XGBoost on this larger independent inference dataset.
Two models currently pack identical ordered features separately. A batch-local
shared-pack candidate preserves gating, feature order and variation mappings,
but three alternating pairs give median **265.75 → 267.09 krows/s**, only 0.5%
whole-worker improvement. CPU falls 27.905 → 27.270 s and execution wall falls
27.907 → 27.059 s; whole-process spread includes a 32.701 s baseline outlier.
This is insufficient evidence for a default optimization, so the candidate is
**not retained**. Its frozen executable, patch and all checked outputs remain
in A/B evidence (local artifact `results/20261104-ml-real-six-pack-ab/results.json`).

A Callgrind event-callback profile (local artifact `results/20261104-ml-inference-profile/profile.json`)
on 47,004 canonical rows isolates `RunAndCheckFilters` from setup/JIT. On the
shared-pack candidate, FastForest evaluation accounts for **26.14% of self
instruction references**. ROOT branch reads, reader proxy/address resolution,
feature-column dispatch, zlib work and snapshot filling account for substantial
additional work. These are instruction counts, not wall-time fractions, and
this diagnostic is not a large-file performance result. In particular, it does
not support blaming the whole gap on forest arithmetic or duplicated packing.
Integrated feature construction would also remove the benchmark's intermediate
20-branch feature-TTree reread, so standalone inference remains a separate
workload. Batched inference/native column access and snapshot/input ablations
are the next investigations; a public C++ batching API needs discussion first.

The candidate's regression test uncovered a correctness issue: packed feature
vectors propagated paired shifts but lost explicitly named labels. The retained
`DataManager::DefineVector` fix propagates explicit inputs too; a downstream
BDT test checks scores, opposite gates, ordered features and paired/explicit
variations. Nominal scores remain unchanged. No public C++ signature changes.

### Direct evaluator comparison: FastForest versus XGBoost

A new diagnostic removes the RDF/Coffea graphs entirely. It preloads the same
7,587,132 canonical rows into contiguous float32 matrices, splits opposite-fold
routing before timing and loads the same models. The native executable links
the **same compiled FastForest objects used by BDTManager**. It evaluates each
row and applies the plugin's logistic transform. XGBoost uses single-threaded
`inplace_predict` on the corresponding matrix for each model. Both produce
probabilities; all predictions are checked against the canonical reference.

Three fresh workers per backend alternate order on CPU 53. Each worker performs
one untimed full warmup followed by three timed passes. Reported rates are the
median of the three worker-median rates:

| Evaluator | Preloaded evaluation krows/s | Median evaluation s |
|---|---:|---:|
| FastForest + logistic transform | 425.08 | 17.849 |
| XGBoost CPU | 428.54 | 17.704 |

**FastForest is only about 0.8% slower in this test.** It does not exhibit the
roughly 25% whole-worker time deficit of the original RDF/Coffea comparison.
The evaluator alone therefore does not explain that deficit for these models.
This supports investigating ROOT's scalar branch readers, per-column dispatch,
feature packs, routing, setup/JIT and output, consistent with the earlier
instruction profile. It does not independently assign a wall-time fraction to
each component. Shared packing's 0.5% whole-worker improvement remains too
small to retain as the proposed default optimization.

Input, model loading, feature construction/packing, fold splitting, correctness
checks and score output are outside these new timers. These are warm, preloaded
evaluation rates, not whole-process or integrated-analysis throughput. Input
ordering is grouped by model here; the original graph reads original-order rows.
Do not subtract the two benchmarks' times as an exact overhead decomposition
or generalize the result to other forests. Maximum score delta is `5.96e-8`;
all six workers pass both-fold score comparisons.

Large diagnostic results (local artifact `results/20261104-ml-kernel-six/results.json`),
small-file check (local artifact `results/20261104-ml-kernel-small/results.json`),
compiler flags and FastForest object hashes (local artifact `results/20261104-ml-kernel-validation/build.json`).
The native artifact and worker source are frozen in the results' ignored
`runtime/` directory. No production evaluator or public C++ interface changed.

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  cmake --build build --target rdf-agc-inference-kernel -j4
bash benchmarks/vjet_profile_20261029/with_env.sh \
  /tmp/rdf-agc-env/bin/python analyses/AGC/benchmarks/ml_kernel_compare.py run \
  --dataset /tmp/rdf-agc-ml-stream-six \
  --output analyses/AGC/results/ml-kernel-new --cpu 53 --workers 3 --repeats 3
```

For systematic-manager participation in each workload, see the separate
[systematic wiring audit](SYSTEMATICS.md). Standalone timed ML is nominal only.

Subsequent [graph/overhead experiments](GRAPH_EXPERIMENTS.md) measure an opt-in
`bdtCombineModels=true` path on the same scalar input (about 4.5% native / 2.3%
Python whole-worker throughput improvement here). The default remains false.
They also test consolidated routing, checksum-versus-snapshot sinks and a
different packed input layout through existing model-input aliases. Packed
input reaches 314.37 native / 297.66 Python krows/s; this changes the input file
layout and is not a same-file optimization or a matched packed-input Coffea
comparison. Every snapshot variant validates all scores and winners.

## Histogram-dispatch attribution after the sustained systematics campaign

The integrated event-loop follow-up separates histogram dispatch from inference.
The accepted weight-only comparison (local artifact `results/20261107-histogram-batch-sustained-v1/WEIGHTS_ACCEPTED.md`)
uses original NanoAOD objects, Numba feature construction, native BDT evaluation,
winning assignments, reconstruction and eight b-tag weight slices. Explicit
histogram batching reduces paired execution time by 17.13% versus ordinary
booking across three sustained repeats. It changes neither the BDT evaluator
nor feature calculations.

The instruction attribution (local artifact `results/20261107-histogram-instruction-profile-v2/ANALYSIS.md`)
on a separate 36,651-event file finds 29.55% fewer collected loop instructions:
repeated histogram selection filters and Count actions are removed; inference,
correction evaluation and histogram-fill instruction costs stay unchanged.
These are instrumented instruction counts, not an isolated evaluator timing or
whole-campaign throughput measurement. Ordinary/control wall-time residuals
remain under native PMU investigation. The optional correction-batch facade is
a separate, later module and was not used in these accepted runs.

The nine-worker PMU follow-up (local artifact `results/20261107-hardware-booking-sustained-v1/DIAGNOSIS.md`)
is accepted. It measures 18.94% shorter paired execution with explicit histogram
batching and29.91% fewer whole-phase main-thread instructions/input, without
changing the evaluator. Ordinary/control timing direction varies on CPU81;
remaining CPU80 residuals and a generated-filter-type confound are still under
investigation. No evaluator or default-deployment conclusion follows.


The main histogram follow-up is now fully accepted for both modes:18/18 workers,
three repeats/profile,57,838,068 inputs and >=300 execute seconds each. With
shape plus weight variations, old/ordinary/batch execute medians are70.62/70.07/
80.78 kHz; batch/ordinary paired time is13.26% shorter in median, all three
pairs faster. All242 histograms, varied selection, signed contents, sumw2/flows
and one-loop checks pass. Weight-only reduction remains17.13%. The evaluator,
features and nuisance definitions are unchanged. Ordinary/control direction
varies; a restored-member CPU80 PMU follow-up is now running. See the
complete report (local artifact `results/20261107-histogram-batch-sustained-v1/SUMMARY.md`) and
inspected figure (local artifact `results/20261107-histogram-batch-plot-v1/README.md`). Correction
batching/variable-axis candidate acceptance is a separate later-module campaign.
