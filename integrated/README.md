# Integrated CMS ML benchmark

The public reproduction guide uses the standalone Core v1.1.0 SDK. It covers the small row audit, the nine-sample run and fitting. [Release instructions](../docs/REPRODUCING.md#integrated-reconstruction-and-ml).

The examples that use the historical environment wrapper require the
[original benchmark environment](../BENCHMARK_PLAN.md#source-only-checkout).

Reference: AGC v2.0.0, commit c37bf595519089fb1f20272721c705a20cd34d24.

This workload starts from original NanoAOD, applies the pinned 4j2b selection,
constructs all ordered jet-assignment candidates (maximum six selected jets),
constructs twenty features, evaluates the opposite training fold, picks the first
maximum score and fills all twenty upstream ML-feature histograms. C++ and
Python/Numba use RDFAnalyzerCore BDTManager; Coffea calls the audited upstream
feature functions and XGBoost. No feature ntuple is read by a timed worker.

The default contract is **nominal, unit weight**. `--systematics` enables
normalized ttbar, two jet-pT shapes and eight correctionlib weight slices through
the existing SystematicManager. These are the AGC uncertainty prescriptions,
not production JES/JER. Alternative generator samples and full sample mixture
remain outside this workload. See [systematic coverage](../SYSTEMATICS.md) and
the execution log (RDFAnalyzerCore checkout, `docs/AGC_DEVELOPMENT_LOG.md`).

## Numerical contract

Object selection retains original float32 thresholds and quality fields. The
selected pt/eta/phi/mass values are promoted to float64 for Vector's polar
four-vector arithmetic; final feature matrices and model scores are float32.
The Coffea oracle runs the pinned functions on that same precision view.
Independent C++ and Numba implement the polar addition, including intermediate
mass reconstruction. Delta-R's phi difference is intentionally unwrapped.
Upstream retains the second W-exchange-equivalent assignment, so w1's index is
larger than w2's. B-tag acceptance uses every selected jet before capping the
candidate inputs to six; neither port silently sorts or reorders input jets.

On the 36,651-event reference, all 47,004 feature rows match bitwise in both RDF
ports. All scores agree to at most 5.96e-8, all 831 winners agree, and all twenty
histograms, variances and flow bins match. An explicit original-float32 audit
records feature differences up to 0.00317 GeV; scores, winners and histograms
remain unchanged on this small sample. This does not establish original-float32
bitwise equivalence on larger inputs. See
small audit (local artifact `results/20261105-integrated-smoke-validated/results.json`).

## Collection inference

The opt-in native setting `bdtInputLayout=flatRows` evaluates an event-local,
row-major `RVec<float>` already defined as `input_<model name>`. Width/order come
from the model's existing `inputVariables`. Scores are an `RVec<float>`, one per
row. An inactive gate yields -1 per row; empty inputs yield an empty vector;
lengths not divisible by feature width fail explicitly. Feature/gate shifts
use existing systematic dependency propagation. Public C++ signatures and the
scalar default are unchanged. Scalar `bdtCombineModels` grouping is bypassed for
collection inputs. This avoids twenty scalar branches or a separate RDF event
for each candidate.

## Running and validation

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  cmake --build build --target rdf-agc-integrated rdfanalyzer -j4
bash benchmarks/vjet_profile_20261029/with_env.sh \
  /tmp/rdf-agc-env/bin/python analyses/AGC/integrated/compare.py \
  --input-list /path/to/inputs.json --output /tmp/agc-integrated-new \
  --models /path/to/canonical-model-assets --repeats 3 --cpu 48
```

The harness checks file identities and model hashes, freezes the executable,
native module, Python frontend, analysis scripts, configuration and model files,
and uses fresh workers in alternating order. Coffea defaults to 500k requested
events per chunk. Timing includes object/feature construction and inference;
validation/input hashing stays outside timing. Reported rates count all input
NanoAOD events in kHz, not selected events or permutation rows.

Use `--audit-rows` for equal extra snapshots of all selected candidate features
and scores, and `--audit-original-precision` for the upstream float32 audit.
Snapshot timing is a different output contract from histogram-only processing.
The original32 audit can legitimately differ; its findings are reported without
silently relaxing the common64 acceptance tolerances. The harness currently
requires one thread; scaling follows output-contract validation.

The six-file histogram-only campaign processes 6,426,452 independent input events,
136,365 selected events and 7,587,132 candidates. Three-repeat whole-worker
medians: native **179.83 kHz**, Python/Numba **140.58 kHz**, Coffea **106.69 kHz**.
NFS paths are pre-read for hashing; cache residency and shared-host load remain
uncontrolled. Raw six-file results (local artifact `results/20261105-integrated-six-nfs/results.json`).
The separate six-file row audit (local artifact `results/20261105-integrated-six-row-audit/results.json`)
also passes: all 7,587,132 common64 feature rows match bitwise, maximum score
delta is 5.96e-8, and all 136,365 winners agree.

The original32 audit exposes a real numerical limitation: 53 candidate scores
differ by more than 2e-6, 20 by more than 1e-3, and one winning assignment changes.
The maximum feature delta is 0.05269 GeV and maximum score delta is 0.18760.
The leaf diagnostic (local artifact `results/20261105-integrated-six-row-audit/precision-diagnosis.json`)
finds different leaves in the same XGBoost trees for slightly different mass
features; this is feature rounding crossing trained split thresholds. It is
not an evaluator comparison. Several histogram bins migrate, so common64 is an
explicit separate precision contract, not strict original32 parity. Snapshot
audit rates must not be mixed with the histogram-only medians above.

## Integrated systematics and dependency reuse

`--systematics` uses `(396.87 + 332.97) pb * 3378 / input_events`, two pT shifts
and eight b-tag correctionlib slices. All220 histograms match in the six-file
three-repeat campaign: native80.77, Python63.93, modern Coffea44.80 inputkHz.
Raw histogram results (local artifact `results/20261105-integrated-systematics-six-nfs/results.json`).
The separate full row audit validates nominal136365/7587132, scale142937/
8147676 and resolution135993/7565220 selected-events/candidate-rows. Nominal
and scale features are bitwise equal; resolution differs by at most9.54e-7GeV
from NumPy/libm rounding. Scores differ by at most5.96e-8; every winner agrees.
Full row audit (local artifact `results/20261105-integrated-systematics-six-row-audit/results.json`).

Weight-only changes are registered on central `agc_weight`; the expensive feature
and score columns are not cloned. Untimed `--audit-calls --systematics
--systematic-mode weights|shapes|all` instrumentation measures3017,9051,9051
feature calls respectively for3017 one-lepton events in the small file. The
shape union preserves nominal-fail/shift-pass events. See SYSTEMATICS.md for
random-stream and weight/shape-combination limits.

`--share-matrix` sets `bdtFlatRowsInputColumn=agc_features`, so both parity models
read one existing vector without copied aliases. It is optional; models must
have identical ordered feature lists. Independent gates/sentinels and variation
propagation remain intact. Native geometry caching avoids repeated lepton+jet
masses and pair delta-R evaluation within candidate loops. A paired frozen
three-repeat test on CPU95 gives uncached119.68, cached122.81, cached+shared
123.29 native inputkHz. Python gives93.54,92.91,94.91: its small execution gain
from caching alone is absorbed by additional cold compilation. Do not compare
these absolute rates to a different CPU/socket campaign.
Paired optimization (local artifact `results/20261105-feature-cache-paired-nominal-six-cpu95/results.json`).

## Released PocketCoffea control

`--backends core python coffea legacy-coffea pocket` adds a real
Configurator/BaseProcessorABC/HistManager implementation. Released Pocket0.9.13
uses Coffea0.7.29/Awkward1; modern Coffea2026.9.0 uses Awkward2. Separate Python
interpreters and the plain legacy-Coffea control prevent attributing stack
changes to Pocket's framework. Both use XGBoost CPU3.0.5, the same models and
common64 physics. Matched genWeight/sign bookkeeping is enabled for all backends.
Pins: [requirements-pocket-py311.lock](../requirements-pocket-py311.lock).

An optional `--prune-records` declares the minimal Jet record before slicing.
The full six-file audit matches all7587132 feature rows bitwise, all scores,
winners and histograms against unpruned modern Coffea. Legacy/Pocket read bytes
fall from3.273GB to1.124GB (modern1.129GB before pruning); these are reader
metrics, not wire traffic. Validated pruning (local artifact `results/20261105-pruned-pocket-six-row-audit/results.json`).
Repeated histogram-only rates are recorded separately from snapshot audits.

The500k/1M/2M matrix in
raw matrix (local artifact `results/20261105-pocket-six-matrix-v2/suite.json`) preserves identical
runtime hashes and validates every output. Its2M timing is host-state-confounded:
even RDF controls, which have no chunk request, slowed substantially.1M/2M deliver
the same six chunks. This is not evidence of a2M chunk penalty.500k delivers14
chunks (up to614354 entries);1M/2M deliver6 (up to1337402).

## Reuse and runtime provenance

`analysis.build(analysis)` books the Numba graph for AnalysisSession;
`coffea_analysis.create_processor(args)` prepares a reusable real processor.
Models/corrections in separate RDF graphs are still job-owned, while compiled
Numba signatures are process-owned and bounded by the session's recycle budget.
`--runtime-source` reuses a completed checksummed runtime; `--validation-source`
uses matching inputs/models and completed outputs as an external oracle.
New runs also freeze the project-owned adaptor and ONNX shared libraries and
verify actual loaded paths. External ROOT/XRootD/compiler ABIs remain supplied
by the environment. Older runtime snapshots explicitly retain their narrower
freezing scope; new copies cannot reconstruct an unrecorded historical closure.

## Full CMS starter sample mix

`benchmarks/full_compare.py` adds all nine pinned starter samples: nominal ttbar,
its scale-up/scale-down/matrix-element/parton-shower alternatives, three single-top
processes and W+jets. Each dataset gets the exact pinned process cross section,
3378/pb luminosity and selected-file event-count denominator. These are the
challenge's weights; signed generator weights are not silently substituted.

`--reconstruction` books both4j1b HT and4j2b highest-pT tagged-trijet mass before
the ML-region filter. Reconstruction uses all selected jets; only the trained
ML assignments have the six-jet cap. Native and Python/Numba implementations
are independent; Coffea uses the pinned Vector/Awkward prescription. Weight-only
slices retain nominal reconstruction/features/scores. Shape slices migrate jet
selection, reconstruction, features and inference through SystematicManager.

Nominal input samples have242 histograms (22 observables ×11 slices); W+jets adds
the correctionlib `scale_var` up/down weights1.025/0.975, giving286. Each ttbar
alternative runs its own normalized nominal graph only, giving22 observables
under its sample-variation identity. Across nine samples this is1342 slices.
Alternative samples are separate process contributions, not extra weights added
to nominal ttbar. No combined weight-times-shape Cartesian expansion is implied.

```bash
bash benchmarks/vjet_profile_20261029/with_env.sh \
  /tmp/rdf-agc-env/bin/python analyses/AGC/benchmarks/full_compare.py \
  --output analyses/AGC/results/full-nine-new --cpu 95 --repeats 3
```

The starter mix contains10,455,719 events in22.88GB and can be read directly from
CERN. The completed campaign and outputs (local artifact `results/20261105-full-nine-cern-collected-v2/README.md`)
validate all1342 slices across81 workers. `collect_full_outputs.py` accepts only a completed nine-sample suite and
exports standard TH1Ds per backend, preserving process/variation identities and
read-checking flows and sumw2. Those analysis exports are distinct from the
separate canonical ROOT metadata-merge test.

This completes additional event-processing/ML task coverage in source. It does
not implement training, statistical fitting, production CMS calibrations or
exact original32 arithmetic. Common64 and keyed-resolution limits still apply.

Frozen integrated runs now supply an explicit Git hash/dirty snapshot collected
once by the staging caller, with its collection time retained in results.json.
`--live-provenance` restores discovery in each worker. Runtime reuse preserves
the source snapshot when available; legacy sources retain their artifact hashes
as the authoritative identity. This avoids repeatedly querying an unrelated live
working tree without adding a silent framework-wide provenance cache.

## Coffea raw-margin ranking

Add `--raw-ranking` to the integrated Coffea worker command for a matched
comparison with Core raw-margin ranking. The worker ranks candidates using the
XGBoost margin and emits probabilities in the row-audit tree. The same ranking
is used for nominal and varied histograms. The default remains probability
ranking. The output JSON records the ranking mode.

For a same-feature FastForest decision audit, compile Core's
`docs/performance/agc_fastforest_raw_replay.cc` against the matching FastForest
sources, set `AGC_RAW_FOREST_PROBE` to the probe library, and pass
`--raw-ranking --audit-fastforest`. Supply the matching XGBoost JSON and
FastForest text model folds in the models directory. The audit records compared
rows, bitwise margin differences and winner differences per shape.
