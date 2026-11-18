# Systematic coverage and framework wiring

The benchmark has several declared contracts. The integrated ML comparison adds
normalization, correctionlib weight registration and stochastic-resolution-like
shapes; it does not silently change the older histogram subset or ATLAS tests.

| Workload | Variation | Framework path |
|---|---|---|
| Original CMS histogram subset | Jet pT ×1.03 | Register `agc_pt -> agc_pt_scale`; native Define/Numba definitions propagate to reconstruction and acceptance masks. |
| Original CMS histogram subset | Four analytic b-tag up/down pairs | Separate nominal-object histogram weights; not registered on a central weight. Unit normalization. |
| Integrated CMS ML | Jet pT ×1.03 | Float32 multiplication, then common64 features. Register pT shape before feature/inference definitions; rebuild selection, features, scores and winner. |
| Integrated CMS ML | Jet pT ×Normal(1,0.05) | Event/run/lumi/jet-keyed SplitMix64+Box-Muller, seed1741, double pT. Same independent draws in native, Numba and Coffea. Register pT shape; all downstream dependencies propagate. |
| Integrated CMS ML | Four correctionlib b-tag up/down pairs | Pinned `corrections.json`, `event_systematics` btag_var. Core CorrectionManager evaluates double scalar factors. Registered on central `agc_weight`; nominal features/inference reused. |
| ATLAS HZZ MC | Combined SF ×1.1/×0.9 | Explicit final weight columns registered; histogram booking resolves mappings. Signed MC weights and per-sample normalization included. |
| ATLAS HZZ MC | Final m4l ×1.01/×0.99 | Explicit final mass columns registered. No lepton-energy or object-acceptance propagation. |
| Standalone feature-file ML | Nominal only | Systematics disabled; separate score-file output contract. |
| CMS typed-authoring test | Native JEC/JER, JER up/down and Type-1 MET | Existing CMS native managers, non-unity mock correctionlib payload, data run dependence, corrected mass and selection migration. Correctness integration, not a production-performance measurement. |

## Integrated ML contract

`integrated/compare.py --systematics` normalizes the nominal ttbar slice with
`(396.87 + 332.97) pb * 3378 inverse_pb / input_events`. The denominator is all
input events, as specified for this pinned ttbar task; this is not a generic
signed-generator-weight normalization prescription. The default nominal ML test
uses unit weights. The Pocket nominal comparison additionally matches genWeight
and sign(genWeight) bookkeeping across all frontends, without changing event weights.

Shape shifts change only jet pT; mass/eta/phi stay unchanged. The resolution
Gaussian has the upstream-prescribed distribution but a declared common keyed
random stream, not the notebook's unspecified global NumPy sequence. This
makes disjoint/reordered processing reproducible. It is an AGC prescription,
not calibrated detector JES/JER or a full production-CMS correction model.

B-tag correction weights use the first four selected nominal jets and the pinned
payload. Eight labels plus nominal and two shapes yield11 slices ×20 features
=220 histograms. Each slice represents one nuisance applied to nominal others;
there is no Cartesian product of every shape and weight variation. Weight-only
slices do not recompute shape-dependent features or model outputs.

On all six files, every count/histogram/flow/sumw2 agrees across native C++,
Numba and modern Coffea. The row audit checks:

| State | Selected events | Candidate rows | Feature agreement |
|---|---:|---:|---|
| Nominal | 136365 | 7587132 | Bitwise |
| pT scale | 142937 | 8147676 | Bitwise |
| pT resolution | 135993 | 7565220 | Maximum absolute delta9.54e-7GeV |

Every winning assignment agrees; score differences are at most5.96e-8.
Resolution's residual is consistent with independent NumPy/libm rounding and is
not called bitwise agreement. Full row audit (local artifact `results/20261105-integrated-systematics-six-row-audit/results.json`).

An untimed native `--audit-calls` diagnostic counts actual feature executions.
For3017 one-lepton events: weights-only3017 calls; shapes-only9051; combined9051.
This demonstrates runtime reuse beyond a column-name inventory. Corresponding
sources/results are under `integrated/Features.h` and
`results/20261105-integrated-call-audit-{weights,shapes,all}`. Numba graph inspection
also shows no weight-only copies of features or BDT score columns.

## Dependency granularity and migrations

SystematicManager uses declared column dependencies. It creates shifted
columns for affected inputs and shares unaffected definitions. ROOT evaluates
requested columns lazily and caches shared results within an entry; this is not
a per-event dependency search or a separate full event loop for each variation.
It cannot inspect inside a bundled C++/Numba kernel to reuse only one subexpression.

`Analyzer::Filter` retains the union of relevant acceptances and records each
variation's mask. Histograms apply the appropriate mask, preserving nominal-fail/
shift-pass events. The integrated one-lepton prefilter is invariant under the
jet-only shapes. A production lepton shift would require its own dependencies
and acceptance union rather than reusing that assumption.

The original reconstruction uses one packed `agc_result`. Optional split/factored
experiments separate columns but regressed for this cheap workload. See
[GRAPH_EXPERIMENTS.md](GRAPH_EXPERIMENTS.md). Integrated ML has a more expensive
feature vector and uses core collection inference; caching repeated feature
geometry and optionally sharing the input matrix are measured separately.

## Remaining coverage

The new full-sample driver implements ttbar scale/ME/PS alternative samples,
per-process normalization and W+jets scale_var weights, with both reconstruction
observables alongside ML. All1342 slices in the real nine-file CERN campaign
are validated across81 workers. Alternative
samples run only their own nominal graph and remain separate template slices.
W+jets scale_var is a weight pair1.025/0.975 from the pinned payload. Reconstruction
uses all selected jets, whereas ML remains capped at six. The keyed jet-pT shapes
and one-nuisance-at-a-time convention are unchanged.

Real calibration-payload production comparisons, tau/photon shifts and complete
fit-template/statistical nuisance models remain outside these timing contracts.
Released Pocket's present integrated adapter is nominal only. CMS Python payload
tests now include electrons, muons and AK8, including data/MC, non-unity values,
empty collections and derived selections. These mock tests establish interface
correctness rather than production calibration performance. Do not call toy
AGC shifts a production-CMS systematics benchmark or infer statistical validity
from histogram agreement.

Sources: [integrated native graph](integrated/analysis.cc),
[integrated Numba graph](integrated/analysis.py),
[systematic setup](integrated/systematic_setup.py),
[Coffea shapes](integrated/coffea_systematics.py),
[original graph](src/analysis.cc), [ATLAS graph](atlas/analysis.cc),
shared Define propagation (RDFAnalyzerCore checkout, `core/interface/detail/DefineVariations.h`).
