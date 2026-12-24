# Analysis specification and implementation inventory

## Upstream versions

| Workload | Reference | Local status |
| --- | --- | --- |
| CMS task 0 | AGC 0.x, 2015 CMS Open Data in POET ntuples | Historical context only |
| CMS task 1 | [IRIS-HEP v1.4.0](https://github.com/iris-hep/analysis-grand-challenge/tree/42a095692d6db879b862e6a78d0cce50c8c47c0c), converted NanoAOD, 25 GeV object thresholds | Historical experiments. No maintained task-1 runner or release measurements |
| CMS task 2, histogram subset | [IRIS-HEP v2.0.0](https://github.com/iris-hep/analysis-grand-challenge/tree/c37bf595519089fb1f20272721c705a20cd34d24) | C++, Python/Numba, bare RDF, and modern Coffea. 20 matched slices with public single-file upstream validation |
| CMS task 2, integrated reconstruction and ML | Same v2.0.0 processor and trained models | C++, Python/Numba and modern Coffea. Nine-sample campaign includes normalized reconstruction, integrated BDT and process-specific templates. Uses common float64 reconstruction and a keyed resolution shift |
| CMS task 2, standalone BDT inference | Same v2.0.0 feature producer and fold models | C++, Python steering and XGBoost, on materialized upstream feature rows |
| ATLAS HZZ | [Sibling HZZ example at v2.0.0](https://github.com/iris-hep/analysis-grand-challenge/tree/c37bf595519089fb1f20272721c705a20cd34d24/analyses/atlas-open-data-hzz) | C++, Python/Numba, bare RDF and Coffea. Direct TTree route with a matched-precision upstream oracle |
| Minimum HT | Subset of CMS task 2, one nominal region | C++, bare RDataFrame, Python/Numba and Python steering, modern and legacy Coffea, PocketCoffea, Bamboo compiled/dataframe, ColumnFlow TAF/persisted workflow |
| HT-only systematics | Local extension of minimum HT | Nominal, one reselected shape and eight analytic weight slices. Seven adapter families. Dedicated validation and campaign gates |
| Diagnostic workloads | Local extensions | I/O branch recipes, warm sessions, storage stress, graph granularity, histogram booking, and local partition/retry. Each has an independent output contract |

The [upstream task history](https://agc.readthedocs.io/en/latest/versionsdescription.html)
also carries WIP labels for task 2. The pinned release processor defines the
executable behavior. [The reference manifest](../agc-reference.json) records
the source, model and correction hashes. The separately maintained
[ROOT upstream implementation](https://github.com/root-project/analysis-grand-challenge/tree/ee7946440d27a730d67a366ee495ca5c0735a57e/analyses/cms-open-data-ttbar)
identifies its main branch as a task-2 work in progress requiring ROOT nightly.
Its task-1 tag targets IRIS-HEP v1.2.0. The local bare RDF graphs share the
matched workload algorithms and offer a direct control at the same ROOT
version as Core.

## CMS task 2

The input is the `Events` TTree in NanoAOD converted from 2015 CMS Open Data.
The pinned MC inventory has 787 files, 940,160,174 entries and about 1.78 TB.
The five nominal processes are ttbar, W+jets and three single-top channels.
Four additional ttbar samples supply the matrix-element, parton-shower and scale
templates. The standard fit uses simulated pseudodata. [Public input tiers and fallbacks](../DATASETS.md).

- Exactly one electron or muon with pT greater than 30 GeV, absolute eta below
  2.1 and SIP3D below 4. Electrons need `cutBased == 4`. Muons need tight ID
  and relative isolation below 0.15.
- At least four jets with pT greater than 30 GeV, absolute eta below 2.4 and
  the tight-lepton-veto bit set. The code uses `jetId & 4`, which retains
  more IDs than the prose shortcut `jetId == 6`. CSVv2 above 0.5 tags a jet.
- Exactly one tag defines the 4j1b control region, with scalar jet HT. At
  least two tags define the 4j2b signal region. For that region, form all
  trijets with at least one tagged constituent and take the invariant mass
  of the trijet with greatest vector pT. Preserve input collection order
  for the indexed b-tag variations and first-candidate tie-breaking.
- Normalize each MC sample using the pinned cross section times 3378
  inverse pb divided by the event count of the selected files. The simplified
  upstream processor uses a constant sample weight. Generator-weight sums
  help audit inputs and do not enter that weight. The normalization in the
  small matched benchmark is unity and the upstream validation removes the
  reference's constant normalization before comparing bins.
- Upstream recalculates selection and reconstruction for a 3% upward jet pT
  scale and a Gaussian 5% pT resolution variation. Four up/down b-tag pairs
  apply to the first four selected jets through correctionlib. W+jets has a
  separate weight pair. The fit includes the alternate ttbar input samples
  and a 3% luminosity uncertainty. The small benchmark uses only scale-up
  and the four b-tag pairs, with algebraically matched b-tag weights.
- The ordinary histograms have 25 bins from 50 to 550 GeV, with weighted
  entries, sumw2 and both flow bins. The fit has two regions with eleven bins
  each after the upstream 110 GeV lower edge and factor-two rebinning. Pseudodata
  averages the two ttbar ME/PS outputs and adds nominal W+jets. The POI is
  `ttbar_norm`. The pinned cabinetry model defines sample scope,
  symmetrization, normalization, shape variations and statistical errors.
- The optional BDT workflow scores 20 features for each allowed assignment
  among at most six selected jets in 4j2b, using the model trained on the
  opposite parity to the event number. The highest score selects the
  assignment and upstream books histograms for the winning features.
  Standalone inference times prebuilt rows. Integrated inference starts
  from NanoAOD and evaluates relevant changed kinematics in the event graph.

The integrated nine-sample code uses an event-keyed resolution draw for
partition-independent reproducibility. Its resolution templates therefore
differ from a particular upstream RNG stream. The common64 kinematic view
and input-float32 audit address bin and ML-winner sensitivity to arithmetic
order. The pinned model and feature contract apply to the analysis-facing
output. Training, Triton, ServiceX delivery and a full 787-file validation
remain upstream workflows or future qualification stages.
[Executable specification](https://github.com/iris-hep/analysis-grand-challenge/blob/c37bf595519089fb1f20272721c705a20cd34d24/analyses/cms-open-data-ttbar/ttbar_analysis_pipeline.py).

## ATLAS HZZ

The twelve files contain a `mini` TTree with data and simulation. Select
four leptons with net charge zero and valid total type. Sum the lepton
four-vectors and convert the mass from MeV to GeV. Data has unit weight.
MC has the sample cross section and luminosity normalization, signed
`mcWeight`, and four efficiency scale factors. The direct-TTree contract
preserves the FuncADL preselection, the 34 mass bins from 80 to 250 GeV,
and the illustrative up/down mass and weight shifts. The common float64
kinematic view was introduced after observed float32 bin migrations. The
cross-framework comparison uses the same precision in the extracted
upstream processor. [ATLAS inputs, selections and validation](../atlas/README.md).

## Where to change the analysis

| Task | Native C++ | Python authoring |
| --- | --- | --- |
| Minimal HT example | [simple/analysis.cc](../simple/analysis.cc) | [simple/analysis.py](../simple/analysis.py) |
| Matched CMS graph, regions and histogram booking | [src/analysis.cc](../src/analysis.cc) | [python/analysis.py](../python/analysis.py) |
| CMS physics kernels | [src/AgcWorkload.h](../src/AgcWorkload.h) | [python/kernels.py](../python/kernels.py) |
| Reconstruction, BDT features, corrections and systematics | [integrated/analysis.cc](../integrated/analysis.cc), [Features.h](../integrated/Features.h), [Systematics.h](../integrated/Systematics.h) | [integrated/analysis.py](../integrated/analysis.py), [kernels.py](../integrated/kernels.py), [systematic_setup.py](../integrated/systematic_setup.py) |
| Configuration and sample weights | [integrated/config/](../integrated/config/) and [sample_contract.py](../integrated/sample_contract.py) | Same configurations |
| ATLAS selection and normalization | [atlas/analysis.cc](../atlas/analysis.cc), [AtlasWorkload.h](../atlas/AtlasWorkload.h) | [atlas/analysis.py](../atlas/analysis.py), [kernels.py](../atlas/kernels.py) |
| Worker execution and model fit | [Worker suite](../benchmarks/run_suite.py) and [fit_ttbar.py](../benchmarks/fit_ttbar.py) | Same drivers |

C++ uses typed callables on Core's graph, with numerical kernels compiled
into the executable. Python declares the same graph and compiles selected
numerical functions with Numba. The simple module, named-column and staged
examples illustrate alternatives for organizing an analysis. Python steering
of a compiled worker is a separate authoring mode. Add a selection at the
column graph or configuration owning it, then check both nominal and
shifted acceptance. Add a histogram in the booking layer, leaving candidate
reconstruction in the kernels. The benchmark drivers own staging, clocks and
cross-framework checks. Their source size reflects experimental controls
as well as physics and is a poor measure of authoring effort.
