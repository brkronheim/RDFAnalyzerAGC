# AGC benchmark campaign

Reference: AGC v2.0.0, commit `c37bf595519089fb1f20272721c705a20cd34d24`.
The CMS histogram workload, standalone ML inference and ATLAS HZZ port are
separate comparisons. Passing the current histogram comparison does not establish
agreement with the full upstream analysis.

The [Bamboo and ColumnFlow comparison plan](FRAMEWORK_COMPARISON_PLAN.md) adds
both frameworks to the backlog, with pinned environment probes, minimal HT,
CMS/ATLAS, integrated ML, nuisance and workflow/reuse comparisons. B0/C0 isolated
runtime probes now pass. Bamboo dataframe and ColumnFlow TAF-only minimal HT
adapters match smoke and six-file counts/histograms/bookkeeping. The next gates
are common timed-suite integration/Bamboo compiled execution and ColumnFlow's full
persisted task chain. No new competitive campaigns are included below.
For ColumnFlow, reuse the existing AGC implementation using the
[pinned source and contract-gap audit](COLUMNFLOW_REFERENCE_AUDIT.md); preserve
its original stack and label any v2/current-stack adaptation separately.

## Source-only checkout

AGC supplies analysis source, comparison harnesses, contracts and dataset
inventories. For framework builds, place AGC at `analyses/AGC` in a compatible
RDFAnalyzerCore checkout and select it with `-DRDF_ANALYSES=AGC`. Run examples
that use `analyses/AGC/...` from the RDFAnalyzerCore checkout root. C++ and
Python/Numba workers need the corresponding ROOT and RDFAnalyzerCore build.
The comparison harnesses also need their backend-specific Python environments.

Local artifact paths are relative to the AGC directory. The source-only tree
excludes `results/` and the generated Bamboo and ColumnFlow offline captures.
Dated status notes describe their recorded checkpoints. Historical commands
can depend on the original ordered input manifest, reference outputs, frozen
runtime files, or host profiles from those captures. A source checkout alone
cannot replay commands that consume these files.

The historical `benchmarks/vjet_profile_20261029/with_env.sh` wrapper was
specific to the RDFAnalyzerCore benchmark checkout and is absent at that path
in the source-only tree. Commands using it need a matching environment with
the appropriate ROOT, Python bindings and native libraries. References labeled
“RDFAnalyzerCore checkout” are relative to that checkout and can point to
separately retained benchmark evidence.

Use the [dataset inventories](DATASETS.md) to identify input files. The ROOT
inputs are separate downloads or local copies. The [ML preparation
guide](ML_BENCHMARK.md) describes the pinned upstream model inputs and
generated feature data. The [ColumnFlow adapter](columnflow/README.md) requires
its pinned upstream source closure and a separate runtime.

## Six-file ttbar campaign: implemented

The six nominal ttbar files in the local
`TT_TuneCUETP8M1_13TeV-powheg-pythia8` directory total
15,876,140,320 bytes and 6,426,452 events. The campaign derives the same ordered
file list at `root://eospublic.cern.ch//eos/opendata/cms/upload/agc/1.0.0/`.
It never copies, renames or modifies those inputs.

| Stage | File indices | Events | Question |
|---|---|---:|---|
| `smoke` | 5 | 36,651 | Access, output agreement and startup overhead |
| `one` | 0 | 1,334,428 | Throughput without file transitions |
| `six` | 0–5 | 6,426,452 | Sustained processing and file transitions |
| `all` | Each stage above | — | Complete staged campaign |

Every stage supports local and CERN access and runs bare C++ RDataFrame, C++
RDFAnalyzerCore, Python/Numba RDFAnalyzerCore and Coffea. The default is three
fresh processes per backend, alternating backend order. Each run uses one CPU,
one RDF thread or Coffea iterative worker. The historical baseline requested 100,000-event
Coffea chunks; its separate scan tested 25k, 50k, 100k, 250k and 500k. New
tests default to 500,000-event requests; new default scans use 500k/1M/2M.
Smaller chunk points remain available through explicit scan arguments.
Only compare runs with the same analysis contract and CPU budget.

Before timing, validate exact byte sizes, `Events` entry counts and required
branches. A known incomplete copy is rejected before opening it with ROOT/Uproot.
Local files are hashed completely with SHA-256 and Adler32; the size, inode and
modification time must remain stable. CERN Adler32 values come from server
queries. Paired campaigns require equal sizes, counts and Adler32 checksums.
Every backend must process the validated total and agree on selection counts,
all 20 histograms, sumw2 and flow bins. Each RDF graph must run once.

Validation and hashing are excluded from timing. The supplied `/data` path is an **NFS mount**, not a local disk. Hashing
pre-reads those files, but their cache residency is uncontrolled: compare
**NFS paths after preflight** with **CERN XRootD reads**, not cold local storage. CERN server caches and shared-host load
are uncontrolled. Never drop system caches on this production host.

From the RDFAnalyzerCore checkout root, with the matching ROOT environment and isolated
benchmark interpreter containing Numba, Coffea and the Python XRootD client:

```bash
/path/to/agc-env/bin/python analyses/AGC/benchmarks/ttbar_campaign.py \
  --local-dir /path/to/local/agc/TT_TuneCUETP8M1_13TeV-powheg-pythia8 \
  --stage all --output analyses/AGC/results/ttbar-campaign-new \
  --coffea-python /path/to/agc-env/bin/python \
  --rdf-python /path/to/agc-env/bin/python --cpu 48 --repeats 3
```

Use `--stage six --preflight-only` to check readiness without timing. Use
`--locations local` or `--locations cern` for individual legs. The CERN-only
leg accepts an omitted `--local-dir`. Output directories
must be fresh. `--timeout` limits each backend process, not the entire campaign.
An optional `--phase-hooks /path/to/phase-hooks.so` records ROOT JIT and event-loop
wall/CPU time. To build the timer in the matching compiler environment, run
`g++ -std=c++17 -shared -fPIC analyses/AGC/benchmarks/phase_hooks.cc -ldl -o /tmp/rdf-agc-phase-hooks.so`.

`campaign-inputs.json`, per-stage manifests, exact commands/configs, raw logs,
per-backend results and `*-cross-location.json` preserve the evidence. The
comparison harness freezes executables and the Python native module into each
run's `runtime/` directory so later builds cannot alter those workers. Recorded
hashes identify the source artifacts. Early exploratory runs preceding this
addition should be interpreted with their recorded artifact information.

Next repetitions should serialize local and remote legs on the same affinity,
repeat the CERN six-file stage three times, and report medians and ranges.
The NFS suite now has three repetitions; the initial CERN pass is exploratory. The chunk scan runs three fresh processes at each of 25k/50k/100k/250k/500k,
rotates execution order, validates every output, records actual chunk entry
counts and compares the best measured setting separately for NFS and CERN.
It validates and hashes inputs once before the scan, outside timing. Start it
with `benchmarks/coffea_chunk_scan.py --input-list INPUTS.json
--reference-results VALIDATED_RESULTS.json --output FRESH_DIRECTORY --cpu 48`.
The completed NFS scan is extended with 1M/2M requests because the first scan
was fastest at its upper boundary. Both larger requests produce six whole-file
chunks here, and reach a plateau near 361 kHz (about 691 MiB peak RSS).
The CERN extension is also complete: 1M/2M give 39.28/38.41 kHz, using the same
six whole-file partitions. All 21 CERN scan outputs pass validation.

The validated CERN collection (local artifact `results/20261104-cern-collected/README.md`)
automatically collects both scans as they finish, preserving copied raw JSON,
source hashes, actual chunk counts and ranges. It remains explicitly preliminary
until the original and large-chunk scans are both complete; native CERN rates
remain single-pass reference measurements.

The scanner waits for the reference suite to finish before using the same CPU and input
location. Reports update after each completed point. Primary throughput is
all input events / whole-process wall seconds / 1000, in **kHz**; execution-only
kHz is separately labelled and includes any execution JIT and I/O.

Equal 1/2/4/8-core scans are now implemented in `benchmarks/parallel_scan.py`,
with native/Python RDF IMT and Coffea Futures workers, two requested chunk sizes,
three fresh workers per point, exact affinity budgets and cross-budget output
checks. The scan also samples aggregate process-tree RSS and records reaped CPU
time. See [additional comparisons](ADDITIONAL_BENCHMARKS.md). This is single-host
scaling; it does not test Dask or distributed scheduling.

## ATLAS HZZ: direct-processing port implemented

Use a separate `analyses/AGC/atlas/` implementation, with shared benchmarking
utilities and separate result labels. This is the sibling ATLAS Open Data
analysis in the pinned release, not another CMS ttbar task.

The [pinned source](https://github.com/iris-hep/analysis-grand-challenge/blob/c37bf595519089fb1f20272721c705a20cd34d24/analyses/atlas-open-data-hzz/HZZ_analysis_pipeline.py)
uses twelve `mini` TTrees: four data periods, Zee/Zmumu/ttbar backgrounds, ZZ,
and ggH/VBFH/WH/ZH signal. The [inventory](datasets/atlas-v2-files.json) preserves
the sample names and source hash. All twelve UNL XRootD files passed metadata
and required-branch checks on 2026-11-04: 302,330,349 bytes, 943,430 entries.
The initial readiness check was metadata validation only. See
readiness evidence (local artifact `results/20261104-ttbar-atlas-readiness.json`). A CERN mirror
for these ATLAS-specific files has not been established.

All twelve user copies in the local ATLAS input directory now match the
independent downloaded copies by SHA-256. The four frontends and upstream
oracle agree on 60 histograms, counts, flows and sumw2 under a common float64
kinematic contract; original float32 bin migrations are recorded explicitly.
Three repetitions per frontend and a Coffea 50k/100k/250k/500k chunk scan are
complete. See [implementation, results and caveats](atlas/README.md).
Repeated live Git scans per Analyzer were identified and addressed with an
explicit caller-owned snapshot, verified by alternating A/B with equal outputs.

The contract and remaining extensions are:

1. **Pin the physics contract and normalization.** Preserve `lep_n == 4`, total
   charge zero and summed lepton type in 44/48/52. Form the invariant mass from
   the first four leptons using pt/eta/phi/energy and convert MeV to GeV. Do not
   introduce additional pairing or mass-window requirements. Use 34 bins from
   80 to 250 GeV, with flows and variances checked. Normalize MC using
   `10000 * xsec / (sumw * red_eff)` from the pinned `utils/infofile.py`, multiplied
   by `mcWeight` and ELE/MUON/LepTRIGGER/PILEUP scale factors. Data is unweighted.
   Include nominal, scale-factor ×1.1/×0.9 and mass ×1.01/×0.99 MC variations.
2. **Implement three analysis frontends plus a control.** Native C++ and
   Python/Numba graphs both use RDFAnalyzerCore; Coffea uses an appropriate flat
   ATLAS schema, not `NanoAODSchema`. A bare RDF control separates framework
   overhead. Keep thresholds/binning in analysis-owned configuration. Custom
   Python mass/selection functions must use Numba, with the same arithmetic
   precision as C++; no analysis-specific C++ injected from Python.
3. **Validate sample by sample, then combine.** Check all input/selected counts,
   per-category and per-variation sumw/sumw2/flows, negative MC weights and
   normalization. Keep sample identity for the filename-dependent normalization.
   First use synthetic boundary cases, then one data, ZZ and signal file, then
   the complete twelve-file dataset. Require the same original inputs and
   selections in every frontend.
4. **Separate direct reading and ServiceX.** The canonical FuncADL path applies
   the four-lepton preselection. The pinned alternative UprootRaw query does
   not visibly contain that cut; resolve this discrepancy explicitly rather
   than treating both query outputs as equivalent. First compare direct TTree
   processing. Then use one identical ServiceX-produced skim for all frontends,
   with selection/column-extraction latency and cache hits reported separately.
   No ServiceX deployment is needed for the direct comparison.
5. **Measure short-job usability and complete runs.** Record cold-worker and
   persistent-process timing, JIT/import/setup/event processing, RSS, bytes read,
   calls and histogram reduction. ATLAS's modest size makes startup and data
   preparation especially relevant. Compare local and UNL reads only after
   verifying identical copies; preserve the same selection when studying skims.

## Current extension status (2026-11-05)

The execution log (RDFAnalyzerCore checkout, `docs/AGC_DEVELOPMENT_LOG.md`) is the current continuation
reference. The original campaign and ATLAS contracts above remain unchanged.

| Workload | Current status | Remaining work |
|---|---|---|
| Integrated original-event CMS ML | Implemented and validated on all six files, independent native/Numba features, core flat-row BDT inference,20 histograms and full row audits | Original32 strict parity; full sample mixture |
| Integrated systematics | Normalized ttbar, keyed5% resolution,3%pT scale, eight registered correctionlib weight slices,220 histograms; runtime call audit confirms reuse | Alternative samples/W+jets, calibrated production-CMS comparison, Pocket systematic configuration |
| Released PocketCoffea | Real Configurator/BaseProcessor/HistManager nominal ML and minimal HT implementations; plain legacy-Coffea control; separate pinned environment | Broader authoring examples and nuisance coverage |
| Worker reuse | Bounded AnalysisSession, isolated disjoint jobs and matched fresh-process A/B | Cross-process compiled artifacts; model/correction resource reuse |
| Local partition/retry | Gap/overlap-free entry ranges, core/Numba/Coffea workers, post-compute fault injection, atomic result commit, exact one-result-per-partition reduction | Actual Dask/Condor deployment, memory limits, canonical ROOT merge artifacts |
| Histogram scaling | Synthetic NDHistogramManager sparse/dense/ROOT versus Coffea Hist driver; independent region/occupancy/weight/shape sweeps | Representative analysis multiplicity/region tails; production storage recommendations require completed results |
| Installation/automation | Python install component, native API2 check, actual Numba/CMS doctor, persistent TH1D output, suite manifests and frozen dynamic runtimes | Hosted CI execution and distribution beyond matching ROOT/Python environments |
| Statistical inference / ServiceX / RNTuple | Separate future workloads | Pin input/model/service contracts and validate numerical meaning before timing |

The nine-file starter set remains the next full sample-mixture input:22.88GB
before accounting for reuse of the nominal ttbar file already copied. No new
local data copies are needed for current ttbar/ATLAS/worker/stress comparisons.
Remote processing and/or additional local copies can extend that coverage after
its process-specific normalization and alternative-sample labels are implemented.

Synthetic stress tests and repeated model rows are CPU/storage diagnostics, not
additional independent physics events or HL-LHC pileup simulation. The current
ML contract caps candidates at six selected jets; it cannot establish arbitrary
high-multiplicity reconstruction scaling. Larger42.8/105/200GB tiers, true
scheduler/network scaling and complex production nuisance models remain distinct.

For every RDF slowdown, preserve a baseline and classify import/JIT, graph
construction, CPU kernel, I/O, histogramming or reduction cost. Use phase timers,
reader diagnostics and profiles as appropriate, then change one factor and
repeat A/B with output checks. Unresolved attribution must remain explicit in
the report. Significant public C++ interface changes require discussion with
the user. Current framework changes preserve public C++ signatures and include
focused provenance, BDT packing and explicit-variation regression checks.
