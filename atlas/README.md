# ATLAS HZZ benchmark

This ports the sibling ATLAS Open Data HZZ analysis in AGC v2.0.0
(`c37bf595519089fb1f20272721c705a20cd34d24`). It compares C++ RDFAnalyzerCore,
Python/Numba RDFAnalyzerCore, Coffea/BaseSchema and a bare C++ RDataFrame control.
There is no CMS-specific selection or CMS extension requirement in this analysis.

## Inputs and physics contract

The twelve input files contain 943,430 events and total 302,330,349 bytes.
The [input manifest](../datasets/atlas-v2-files.json) records their SHA-256 digests.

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
`atol=1e-8`. Each RDF sample graph executes once. The original and promoted-precision upstream processors have identical selected
counts; 24 histogram slices have some bin-content differences. The reported agreement uses the common float64 kinematics.

The pinned notebook defaults to UprootRaw, whose query omits the visible
`lep_n == 4` preselection found in the FuncADL query. This benchmark makes its
preselection explicit. Direct reading, ServiceX extraction/cache behavior and
statistical fitting must remain separate timing components.

## Results and reproduction

[Upstream histogram oracle](../evidence/atlas/upstream-histograms.json) · [Validation receipt](../evidence/atlas/validation.json) · [Build and run with Core 1.2](../docs/REPRODUCING.md#atlas)
