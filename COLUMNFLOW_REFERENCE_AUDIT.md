# Existing ColumnFlow AGC implementation: reference audit

Reviewed: 2026-11-06. This is a read-only source audit, not an installation,
execution or numerical validation. Subsequent [isolated runtime and minimal TAF
acceptance](columnflow/README.md) is recorded separately; full workflow/integrated
parity remains open. Use the existing
[ColumnFlow AGC project](https://github.com/columnflow/agc_cms_ttbar)
as the starting point for tasks C0–C5 in the
[comparison plan](FRAMEWORK_COMPARISON_PLAN.md). Preserve its real configuration,
selectors, producers and task workflow; adapt explicit gaps rather than replace
it with a new blank template or a renamed Coffea processor.

## Pinned identity

The GitHub repository metadata and `master` branch/tree were read live, followed
by source reads at the resulting immutable commit. No setup scripts were run.

| Component | Pinned identity | Evidence |
|---|---|---|
| AGC ColumnFlow project | `9659c4ac888a62424bc96ce84dfaf0418b62b6ba`, authored 2023-11-15 | [Commit](https://github.com/columnflow/agc_cms_ttbar/commit/9659c4ac888a62424bc96ce84dfaf0418b62b6ba) |
| Project tree | `f6aa4a43bc96bba9d3201f3240d03c269e46eda5` | [Recursive Git tree, including gitlinks](https://api.github.com/repos/columnflow/agc_cms_ttbar/git/trees/f6aa4a43bc96bba9d3201f3240d03c269e46eda5?recursive=1) |
| ColumnFlow submodule | `5bec45638903fa8ace2aa0a7d9317dc6c4662a88` | `modules/columnflow` gitlink in the tree above |
| AGC submodule | `be91d2c80225b7a91ce6b153591f8605167bf555`, authored 2023-06-29 | `modules/analysis-grand-challenge` gitlink; [upstream commit](https://github.com/iris-hep/analysis-grand-challenge/commit/be91d2c80225b7a91ce6b153591f8605167bf555) |
| Our comparison target | AGC v2.0.0, `c37bf595519089fb1f20272721c705a20cd34d24` | [Local reference manifest](agc-reference.json), [pinned upstream tree](https://github.com/iris-hep/analysis-grand-challenge/tree/c37bf595519089fb1f20272721c705a20cd34d24) |

The source commit and gitlinks establish that the existing project does **not**
pin our v2.0.0 commit. An exact AGC release tag for its older gitlink was not
established here; retain the commit rather than guessing a release label.
The [submodule declarations](https://github.com/columnflow/agc_cms_ttbar/blob/9659c4ac888a62424bc96ce84dfaf0418b62b6ba/.gitmodules)
identify the repositories. Updating either submodule is a separate migration
experiment, not an innocuous dependency refresh.

## Runtime and workflow evidence

The project already has documented local plotting/datacard tasks and intermediate
reuse. The example limited configuration means two files per dataset, not the
six supplied nominal ttbar files. Its README's inference examples are statistical
model/datacard construction; they do not establish a working ML evaluator.
[Pinned project README](https://github.com/columnflow/agc_cms_ttbar/blob/9659c4ac888a62424bc96ce84dfaf0418b62b6ba/README.md).

The project sandbox adds `xgboost~=1.7.6` to the submodule's requirements.
That pinned ColumnFlow requirement file specifies Awkward 2.4.6, Uproot 5.1.2,
PyArrow 13.0.0, dask-awkward2023.10.1 and Coffea's `v2023.10.0.rc1` Git tag,
with compatible-range requirements for correctionlib and compression libraries.
These constraints are not a complete resolved lock: freeze actual transitive
versions and nested LAW/order gitlinks during C0.
[Project XGBoost requirements](https://github.com/columnflow/agc_cms_ttbar/blob/9659c4ac888a62424bc96ce84dfaf0418b62b6ba/sandboxes/columnar_xgboost.txt),
[pinned ColumnFlow array requirements](https://github.com/columnflow/columnflow/blob/5bec45638903fa8ace2aa0a7d9317dc6c4662a88/sandboxes/columnar.txt),
[nested repository declarations](https://github.com/columnflow/columnflow/blob/5bec45638903fa8ace2aa0a7d9317dc6c4662a88/.gitmodules).

The actual project `law.cfg` sets a 100,000-event chunk and reader pool size 2,
selects its XGBoost sandbox and enables proxy checking. Change the **benchmark
overlay**, preserving the original, to verified 500k/1M/2M chunk requests and
bounded reading. Its default filesystem/source settings do not represent our
requested NFS/CERN legs. Local output paths, supplied-file identities, endpoint
selection and absence of remote submission must be explicit in the probe.
[Pinned law configuration](https://github.com/columnflow/agc_cms_ttbar/blob/9659c4ac888a62424bc96ce84dfaf0418b62b6ba/law.cfg).

## Physics and capability gaps to resolve

| Area | Existing project's actual code | Required benchmark treatment |
|---|---|---|
| Input campaign | Reads `nanoaod_inputs.json` from its AGC gitlink; 2015 ttbar, single-top and W+jets datasets, including ttbar scale alternatives | Map concrete ordered file identities to our supplied six files and CERN copies. Check sample metadata/alternative labels against v2 before extending beyond nominal ttbar. [Campaign source](https://github.com/columnflow/agc_cms_ttbar/blob/9659c4ac888a62424bc96ce84dfaf0418b62b6ba/agc/config/cms_open_data_2015.py) |
| Basic acceptance | Similar 30 GeV lepton/jet cuts and jet tight-lepton-veto bit; btag uses `>=0.5`; selected objects are pT sorted | Our [workload](src/AgcWorkload.h) uses strict `>0.5` and preserves selected input order. Audit boundaries, ties, NaNs and reordering; original-event ML is sensitive to candidate order/capping. [Selector source](https://github.com/columnflow/agc_cms_ttbar/blob/9659c4ac888a62424bc96ce84dfaf0418b62b6ba/agc/selection/default.py) |
| Reconstruction | HT and highest-pT tagged trijet mass already implemented using combinations; trijet tag uses `>=0.5` and stored mass is float32 | Reuse producer structure, align strict tag/precision/tie contract, and compare bins/flows. Equal high-level algorithm does not prove identical arithmetic or winners. [Feature producer](https://github.com/columnflow/agc_cms_ttbar/blob/9659c4ac888a62424bc96ce84dfaf0418b62b6ba/agc/production/features.py) |
| Normalization and work | Default producer includes normalization weights and categories; selectors also collect MC-weight statistics | Minimal local HT uses unit event weights plus declared preselection bookkeeping. Integrated systematics uses its declared cross-section/luminosity/event denominator. Provide separate benchmark configuration; do not silently time extra columns or normalization. [Default producer](https://github.com/columnflow/agc_cms_ttbar/blob/9659c4ac888a62424bc96ce84dfaf0418b62b6ba/agc/production/default.py), [local systematic contract](SYSTEMATICS.md) |
| Histogram layout | Existing HT uses 50 bins 100–600 GeV and trijet 50 bins 50–550 GeV; categories/default variables and reduced-file size are configured | Export matching bins, categories, variance/flows and actions for each local contract. Retain original outputs as a separate reference. [Analysis configuration](https://github.com/columnflow/agc_cms_ttbar/blob/9659c4ac888a62424bc96ce84dfaf0418b62b6ba/agc/config/analysis_agc.py) |
| Jet variations | Fake calibrator scales both pT and mass by ±3%; resolution uses unkeyed NumPy Gaussian draws and symmetric up/down factors. It is not production CMS JEC/JER | Match our keyed pT-only uncertainty contract in an explicit adapter. Chunk/retry invariance must be proved. Keep original prescription separately labeled. [Calibration source](https://github.com/columnflow/agc_cms_ttbar/blob/9659c4ac888a62424bc96ce84dfaf0418b62b6ba/agc/calibration/default.py), [local pT-only/keyed contract](SYSTEMATICS.md) |
| Shift wiring and weights | Config registers scale/JES/JER; aliases only `Jet.pt`, despite calibrator also producing mass shifts. Event-weight mapping is empty and external-files map empty | Audit realized aliases/dependencies through selection/reduction/histograms. Implement the matched analytic/correctionlib weight slices explicitly; imported CMS producers alone do not establish use. [Analysis configuration](https://github.com/columnflow/agc_cms_ttbar/blob/9659c4ac888a62424bc96ce84dfaf0418b62b6ba/agc/config/analysis_agc.py) |
| ML | Setup loads `model_even` and `model_odd`, but producer call is marked TODO and simply returns events; default producer does not invoke it | This is a useful model-loading hook, **not an implemented integrated ML benchmark**. Add full features/candidates/parity evaluation/winners and row audit; use v2 model hashes. [ML producer](https://github.com/columnflow/agc_cms_ttbar/blob/9659c4ac888a62424bc96ce84dfaf0418b62b6ba/agc/production/ml.py), [local integrated contract](integrated/README.md) |
| Statistical inference | Existing model defines two analysis regions and fake data from backgrounds; its `jer` parameter references `config_shift_source="jes"` | Flag source-level mismatch for validation before a shape/datacard comparison. It is not a measured runtime failure, and fixing it is outside this read-only audit. [Inference source](https://github.com/columnflow/agc_cms_ttbar/blob/9659c4ac888a62424bc96ce84dfaf0418b62b6ba/agc/inference/ttbar.py) |

For the normalized ttbar comparison, the existing process definition's inclusive
cross-section is 831.76 pb, whereas our documented benchmark contract uses
396.87+332.97pb and its explicit denominator. This difference must not be
discarded as roundoff. Retain an original workflow row, then align the matched
benchmark configuration and verify signed/weighted sums separately.
[Existing process definitions](https://github.com/columnflow/agc_cms_ttbar/blob/9659c4ac888a62424bc96ce84dfaf0418b62b6ba/agc/config/processes.py).

## Next executable checklist

1. **C0a: freeze the existing implementation and dependency closure.** Check out
   the exact project/gitlinks in an isolated reference area; hash them and resolve
   remaining nested dependencies and package constraints. No production environment
   mutation. Start with its original compatible stack, not current ColumnFlow
   v0.3 assumptions; a modern-stack port gets a different versioned adapter.
2. **C0b: runtime-only local probe.** Capture interpreter, packages, actual CLI,
   task graph and effective chunk/pool settings; overlay local supplied inputs
   and local fresh outputs. Confirm no remote submission or credential-dependent
   discovery is accidentally triggered. Failure to run the old stack is recorded,
   not hidden by silently switching framework versions.
3. **C1a: contract overlay and common exporter.** Reuse the existing selectors,
   categories and producer structure with explicit minimal-HT changes: strict tag,
   binning, input order, unit weight/bookkeeping and only required columns/actions.
   Preserve the original reference tree and archive the adaptation diff.
4. **C1b: smoke correctness before timing.** Compare all input/selected counts,
   bookkeeping, bins, sumw2 and flows on synthetic boundary cases and the 36,651-event
   supplied file. Check stage products and eventual full-pipeline final histograms;
   a direct TAF replay is an additional labeled diagnostic.
5. **C2/C3: match complex nuisances/ML.** Implement keyed shift and eight-weight
   contracts, audit reduced schemas/selection migration, then complete the existing
   ML placeholder and test all feature rows/model folds/winners. Only validated
   subsets enter NFS/CERN/six-file timing or broader workload summaries.

This original source audit did not establish runtime compatibility or v2 parity.
Subsequent minimal TAF acceptance covers the bounded overlay only. The gaps above are source-derived findings;
their frequency and performance cost require execution. No additional user file
copies are required for the initial local comparison.

## Status log

- **2026-11-06:** User supplied the existing ColumnFlow AGC repository. Pinned its
  project tree and two submodules using GitHub read-only tools; inspected actual
  selection/calibration/feature/ML/config/inference code and dependency files.
  Reprioritized C0/C1 around reuse plus an explicit v2 gap audit. Installation,
  adaptation, runtime probes and timing remain pending.
