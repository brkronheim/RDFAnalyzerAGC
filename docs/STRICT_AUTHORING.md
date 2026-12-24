# Strict graph and histogram authoring in Core development

The integrated C++ checkpoint uses the checked definition and filter APIs,
propagates jet-pT columns through reconstruction and packed BDT inputs,
defines the winner from the resolved model scores, and uses
`rdf::BookHistogramVariations` for the portable TH1D banks. The
[Python graph](../integrated/analysis.py) uses typed configuration,
compiled Numba definitions, and the native histogram batch interface.
Both are exercised with strict checking. The small CMS C++ benchmark
retains manual terminal booking for its same-source version and bare-RDF
comparison. Its upstream graph definitions and cumulative filters are checked.

## What strict checking caught

The existing AGC graphs passed their initial checked bookings. The
qualification found no duplicate producer or stale mapping in those paths.
The [fault-injection program](../tests/strict_booking_probe.cc) exercises the
candidate using the same SDK and inputs. It preserves the actual messages in
[the diagnostics](../evidence/development/strict-diagnostics.txt).

| Probe | Result |
| --- | --- |
| Reuse an existing nominal producer | Rejected by the checked Analyzer definition |
| Register a shift whose physical column is missing, then consume it | Rejected when defining the dependent column |
| Rebind an existing shift after helper booking | Rejected with the logical variable, old and new bindings, and histogram name |
| Add a new label after booking an all-variation bank | Rejected with an axis-lock diagnostic |
| Resolve a physical name and book a raw RDF histogram before rebinding | The first action keeps the old physical column and the later action uses the new one |

The last case is a documented coverage boundary. Manual ROOT bookings do not
register their dependency or an axis with Core. The same class of obligation
applies to third-party plugins and to terminal nominal operations. The AGC
uses direct correctionlib factors from existing Core plugin calls. Its analytic
b-tag shifts intentionally use the nominal jet ordering and apply one nuisance
direction at a time. The explicit mapping connects those physical weights
before any checked consumer. A new calibration combination would require an
explicit analysis decision.

The probe's all-axis lock is useful for AGC template inventories. A general
analysis with a diagnostic bank for two labels and a later independent region
could instead use an explicit, immutable subset of requested labels. Such an
API would need to distinguish an unavailable label from the nominal fallback
for an unaffected column before booking any action.

## Equivalent analysis operations

In the integrated analysis, one logical definition follows each jet-pT
variation. Register the calibrated column before declaring its first
consumer. These excerpts adapt the booking boundary from the integrated graph and its
Python systematic setup.

```cpp
analysis.DefineNominal("agc_pt_scale", agcml::scalePt, {"Jet_pt"});
analysis.getSystematicManager().registerVariationColumn(
    "agc_pt", "pt_scale_up", "agc_pt_scale");
analysis.Define("agc_reco_observable",
    [](const ROOT::VecOps::RVec<double>& values) { return values[1]; },
    {"agc_reconstruction"});
auto templates = rdf::BookHistogramVariations<double, double>(
    analysis, {"reco/4j1b", "", 25, 50, 550},
    "agc_reco_observable", "agc_weight", "agc_reco_pass_0");
```

```python
analysis.define_numba("agc_pt_scale", kernels.scale_pt, ["Jet_pt"],
                      return_type="RVec<double>", nominal=True)
analysis.register_variation("agc_pt", "pt_scale_up", "agc_pt_scale")
analysis.project("agc_reco_observable", "agc_reconstruction", 1)
analysis.histogram_batch([
    dict(name=key, variable="agc_reco_observable", bins=25, low=50, high=550,
         selection="agc_reco_pass_4j1b", weight="agc_weight", variation=label)
    for label, key in templates
])
```

- **New observable.** Define its numerical inputs explicitly. C++ accepts a
  typed callable. Python uses a projection, expression or compiled Numba
  function. Bare RDF binds the relevant columns for each separate branch.
  Coffea computes the array expression over the chosen object collection.
- **Selection and migration.** Change the common selection once and propagate
  the shifted inputs before downstream graphs are booked. The framework's
  filter retains the union and the histogram resolves the individual masks.
  Bare RDF carries the nominal and shifted branches explicitly. Coffea builds
  each shifted object collection and region mask together.
- **Weight nuisance.** The AGC defines the terminal alternative factor once
  and registers it on the logical event weight. The checked C++ helper resolves
  both weight and observable. Python's item dictionaries still list the slices
  and their external keys. Coffea can fill multiple templates from a common
  observable array.
- **Inference-dependent outputs.** The integrated ML bank books winning
  features after BDT scoring and the ML acceptance filter. Reconstruction
  is booked before that filter, so its independent event population is
  preserved. A new score threshold would be a separately declared boolean
  selection on the propagated score. This qualification preserves the
  standard AGC regions.
- **Stable external keys.** The helper creates the full available axis and
  appends the variation to the ROOT object name. The AGC adapter pairs the
  returned handles with that same axis and maps them to the existing
  `variation/observable` export names. It uses no manual physical-column
  resolution for the migrated banks.

The final TH1D inventories, counts, flows, and sumw2 agree in the manual and
helper modes. The helper adds propagated observable/selection columns to
the shared Analyzer node. Counts of defined columns on this node exclude
private definitions on terminal raw RDF branches. The result is still
one event loop. For signed weights the strict ATLAS C++ path also uses
the helper and agrees with the matched-precision processor.

## Recommendations for Core

1. Offer a caller-selected label subset and a result keyed by label for
   portable TH1 booking. Preserve validation of axis contents and keep
   explicit masks available for special cases. The existing AGC output
   adapter otherwise retains explicit label-to-key translation even after
   moving column resolution into the helper.
2. Provide a supported resolved-binding API for specialized consumers that
   need structured per-state outputs. A raw action currently cannot tell
   the strict manager which binding it has captured, as the probe shows.
   An analysis can use the checked helper for standard TH1 banks today.
3. Keep independent action populations part of regression coverage. The AGC
   books reconstruction and ML at different graph stages and exercises
   migrated acceptance, signed weights, and projection through collection
   inference.
4. Expose reusable stage and kernel diagnostics without materializing extra
   results. Whole-worker Python costs and the ND storage diagnostics remain
   distinct from the semantics of TH1 variation booking.

The TH1 helper covers a portable one-dimensional output. The storage stress
test uses `NDHistogramManager::bookND` and its sparse coordinate representation.
