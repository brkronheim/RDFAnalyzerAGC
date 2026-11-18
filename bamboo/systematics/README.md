# Bamboo automatic nuisances: bounded4j1b HT extension

The examples that use the historical environment wrapper require the
[original benchmark environment](../../BENCHMARK_PLAN.md#source-only-checkout).

[SOURCE_READINESS_V3.json](SOURCE_READINESS_V3.json) accepts source/API inspection and
10 native-free stdlib tests. **The Bamboo graph has not been executed, native
correctness is unaccepted, and timing is unaccepted.** Everything here is new;
existing Bamboo adapters, accepted comparisons and frozen outputs were unchanged.
The AGC directory belongs to this root checkout's ignored analysis tree, not a
separate nested repository (root HEAD at start:
`b13662d2e015245381103786d4f9598f74649199`).

This is a source candidate for the next small part of B2 in
[FRAMEWORK_COMPARISON_PLAN](../../FRAMEWORK_COMPARISON_PLAN.md), using the actual
pinned Bamboo1.1.0 `DataframeBackend`, `op.systematic`, varied selections and
`Plot.make1D`. All event physics uses Bamboo expressions. It is not bare RDF
presented as Bamboo. The existing native RDF scalar actions provide input/
selected counts and generator bookkeeping on the same graph.

The contract follows the original AGC histogram task's4j1b half, as implemented
in [AgcWorkload.h](../../src/AgcWorkload.h) and
[the independent original Python graph](../../python/analysis.py). It is distinct
from the integrated normalized correctionlib/resolution/ML contract.

| Slice | Objects, observable and weight |
|---|---|
| `nominal` | Original selected jets, double HT, unit histogram weight |
| `pt_scale_up` | Multiply each input pT by float32(1.03), round to float32, reselect jets/tags/event, sum shifted selected pT in double; unit weight |
| `btag_var_0_up/down` through `btag_var_3_up/down` | Nominal selection/HT; weight `1 ± 0.075 * double(nominal_selected_pt[index]) / 50` |

There are10 slices, each one nuisance at a time, with no Cartesian product.
Jets retain input order. Require pt>30f, abs(eta)<2.4f, jetId bit4, at least4
selected jets and exactly1 CSVv2>.5 tag. Electron/muon cuts match the original
strict float32 boundaries and require exactly1 selected lepton. The invariant
lepton filter precedes varied jet acceptance; nominal acceptance does not
prefilter away shape-only events. Indexed b-tag factors attach after the
nominal4-jet guard; their jet inputs intentionally exclude the pT nuisance.
The native replay must confirm generated definitions preserve this guard.

`genWeight` and sign(genWeight) are separate **preselection bookkeeping**; neither
weights histograms. No luminosity/cross-section normalization is applied.
There is no4j2b/trijet, stochastic resolution, correctionlib weighting, ML,
production JEC/JER, `bambooRun` workflow or fully compiled backend in this step.
The existing compiled minimal adapter was not modified or relabeled as supporting
these nuisances.

## Sources and offline evidence

- [analysis.py](analysis.py): real Bamboo automatic nuisance graph, plan-only by
  default; `--run` explicitly enables native execution. Requests the exact
  DataframeBackend and package/module version1.1.0, checks all9 nuisance labels,
  requires an actual shifted acceptance branch, then verifies one event loop.
- [contract.py](contract.py): independent stdlib float32 fixture oracle and shared
  interchange contract. RDFAnalyzerCore/Bamboo/ColumnFlow physics implementations
  remain independent; this oracle is for tests and comparisons only.
- [fixture.py](fixture.py): deferred tiny unsigned-counter ROOT fixture writer
  with standard unsigned event IDs (`event`:ULong64_t, `run`/`luminosityBlock`:UInt_t);
  defaults to planning and requires `--write-root` to import ROOT/write data.
- [readiness.py](readiness.py): file-only full-output comparator. Counts,
  generator sums, all10 histograms'27 flow-inclusive cells and sumw2 must match.
  Input manifest hash/ordered URLs/declared entries must match. It never accepts
  timing, and does not pretend that declared SHA256/bytes equal rehashed inputs.
- [api_check.py](api_check.py): reads installed source without importing Bamboo
  or ROOT. Five relevant installed files match the original pinned runtime probe
  byte-for-byte; required function/class definitions exist. This is source
  identity, not native or ABI validation.
- `offline-v3/tests-final.log` (local artifact `bamboo/systematics/offline-v3/tests-final.log`):10 passing stdlib
  tests, nice19 CPU83. Tests include complete output/mismatch rejection and a
  file-only CLI replay with explicitly fabricated backend metadata; that replay
  provides no native acceptance. `offline-v1/tests.log` preserves the first Python3.9
  `zip(strict=...)` compatibility failure, fixed before the accepted test run.

The original [v1 source acceptance](SOURCE_READINESS.json) and exact six-source
snapshot under `offline-v1/source/` remain preserved. V2 adds standard NanoAOD
IDs required by Coffea NanoAODSchema: event IDs1–15, run1 and luminosityBlock1.
A new offline test checks unsigned widths/ROOT leaf codes and stable row IDs.
The initial source-only step wrote no ROOT fixture. A later gated native replay
exposed an incorrect `st_size()` call after writing its ROOT output. The root
agent corrected that stat accessor to `.st_size`; V3 adds an offline guard
against calling this integer field. Exact v2 source/hash evidence is preserved
in `offline-v2/source/`, including the original failed writer. Native runtime
results belong to the separately staged preparation tree; this V3 record is
source-only and does not certify the frozen private-v4 capture. The physics
contract and oracle remain unchanged.

The15-event oracle selects nominal indices `[0,3,4,9,14]` and shifted indices
`[0,2,4,5,9,14]`. It tests shape-only acceptance, shape-induced second-tag
rejection, changed multiplicity/HT, strict float thresholds, empty collections,
unsorted first-four jet order and overflow. One analytic down-weight is negative;
its signed content and positive sumw2 are checked. Generator weights include
signed/zero values but cannot affect histogram contents.

The shared result schema is `agc-4j1b-systematics-result-v1`: exact count keys
`input`, `4j1b/nominal`, `4j1b/pt_scale_up`; histogram keys `4j1b/{label}` with
`sumw`/`sumw2` arrays of27 values; bookkeeping keys `genweight_sum` and
`genweight_sign_sum`; plus `contract_sha256`, input identity and one event loop
for native workers. The oracle (local artifact `bamboo/systematics/offline-v1/fixture-oracle.json`) records the current
contract digest. The new RDFAnalyzerCore/bare control and ColumnFlow sources
are being aligned separately with this interchange.

## Remaining native gates before timing

1. On a quiet host, use the existing ROOT-compatible environment to write the
   tiny fixture and run the actual pinned Bamboo dataframe graph. Verify the
   generated float multiplication type, selection branches and safe indexed
   accesses. Compare every cell/count/bookkeeping value against the fixture
   oracle and independent RDFAnalyzerCore/bare RDF controls.
2. Inspect actual branch/call reuse: weight-only slices must share nominal jet
   selection/HT; pT shape must rebuild acceptance and HT. A column inventory alone
   cannot prove expensive runtime calls were reused.
3. Freeze sources, package/native libraries and input manifests. Independently
   verify exact input bytes/SHA256, entry counts and ordering outside worker
   timing, then validate smoke/six-file outputs across all implementations.
   The worker currently records manifest identity, not actual dataset hashes.
4. Add a separate generated compiled-backend implementation and acceptance;
   this dataframe source candidate does not support compiled execution.
5. Only after these pass, run matched counterbalanced sustained comparisons,
   ≥300 native execute seconds for every worker, common repeated inputs, separate
   startup/build/execution clocks and rates in kHz. Record target/sibling load.

No native check above was run during this source-only step. No new data copies
are requested. Remote processing and existing production remain untouched.

Commands below are for a later quiet-host correctness replay, not evidence they
were run:

```bash
# Plan without importing ROOT or touching inputs:
python -B analyses/AGC/bamboo/systematics/analysis.py \
  --input-list /path/to/inputs.json --output /tmp/new-bamboo-systematics.json

# Native fixture creation, then native Bamboo processing (deferred):
bash benchmarks/vjet_profile_20261029/with_env.sh /tmp/rdf-agc-env/bin/python \
  analyses/AGC/bamboo/systematics/fixture.py --output /tmp/new-shape-fixture --write-root
bash benchmarks/vjet_profile_20261029/with_env.sh \
  env ROOT_INCLUDE_PATH=/cvmfs/sft.cern.ch/lcg/releases/Boost/1.88.0-7f2c3/x86_64-el9-gcc11-opt/include \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  /tmp/rdf-bamboo-env-20261106/bin/python analyses/AGC/bamboo/systematics/analysis.py \
  --input-list /tmp/new-shape-fixture/inputs.json --output /tmp/new-bamboo-systematics.json --run
python -B analyses/AGC/bamboo/systematics/readiness.py \
  --candidate /tmp/new-bamboo-systematics.json --reference /tmp/new-shape-fixture/oracle.json \
  --reference-kind fixture --input-list /tmp/new-shape-fixture/inputs.json \
  --output /tmp/new-bamboo-systematics-comparison.json
```
