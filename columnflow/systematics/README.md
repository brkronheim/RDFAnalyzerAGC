# Candidate ColumnFlow HT systematics comparison

This new source slice implements the same **4j1b HT-only ten-state contract** as
the new Bamboo and native/bare controls. It includes a genuine pinned ColumnFlow
TAF kernel and dedicated ChunkedIO file worker. **Array/native oracle acceptance and timing are
pending.** No event workers, ROOT input, native build, package installation,
persisted task execution or timing campaign was run for this slice.

The existing nominal ColumnFlow adapters and their accepted results are unchanged.
This directory belongs to the root-owned, ignored AGC project in this checkout;
it is not a separate analysis Git repository.

## Shared physics contract

The canonical declaration is
[systematics_ht/contract.json](../../systematics_ht/contract.json).
`contract_data.py` reads that declaration and computes its canonical JSON hash at
runtime; it does not bake a hash into the kernel. `specification.json` is a local
review snapshot, checked against the canonical declaration and the independent
[Bamboo stdlib fixture/oracle](../../bamboo/systematics/contract.py) by the offline
audit. The finalized contract hash is
`da35661aae084986bbdfb0efd4535269c8dc507e95e962000671d4e76fad765e`.

- Labels: `nominal`, `pt_scale_up`, then `btag_var_{0..3}_{up,down}`.
- Exactly one selected electron/muon, at least four selected jets, exactly one
  strict CSVv2 tag above0.5. Original selected-jet order is retained.
- Jets require pT>30GeV, |eta|<float32(2.4), and `jetId & 4`. The inherited
  electron/muon selectors retain the existing strict quality and isolation cuts.
- The shape uses `float32(pt * float32(1.03))`, reselects jets and recomputes HT.
  HT sums selected pT promoted to double.
- Eight analytic weight slices use
  `1 +/- 0.075 * double(nominal_selected_jets[index].pt) / 50`, with index0–3.
  They reuse nominal objects and HT. Shapes and weights are applied one at a time.
- All ten histograms have25 bins over50–550GeV plus under/overflow and sumw2.
  Histogram keys are `4j1b/{label}`; count keys are `input`, `4j1b/nominal`, and
  `4j1b/pt_scale_up`.
- Unit nominal/shape histogram weights; generator-weight/sign sums are separate
  bookkeeping before selection. No luminosity or cross-section normalization.

This contract excludes4j2b/trijet, correctionlib evaluation, stochastic resolution,
ML, detector-calibration systematics and statistical models. The integrated AGC
ML benchmark's correctionlib and keyed-resolution contract is a later, separate
extension; its results cannot be substituted for this workload.

## Actual framework integration

`kernel.py` registers a real `columnflow.production.producer` for the float32
shape and uses real `set_ak_column`. It calls the existing matched
`minimal_selection`, `minimal_features`, and `select_and_produce` helpers, which
use the pinned Selector/SelectionResult dependency machinery and
`create_collections_from_masks`. The original historical selector sorts jets and
uses a non-strict b-tag boundary; those differences are already corrected by the
existing minimal overlay and are preserved here.

`SystematicHTKernel.process(events)` consumes a caller-supplied NanoAOD chunk. It
does two selection/HT computations and one shape production; the eight weights
reuse the nominal HT and nominal first-four pT values. It currently reruns the
invariant lepton selectors inside each of the two existing selection calls.
The kernel itself installs no file reader or scheduler. Selected-event indices
are optional, chunk-local audit metadata, enabled explicitly by the array tests;
the histogram-only file worker avoids their allocation/export.

`worker.py` implements a dedicated real `ChunkedIOHandler` loop over the ordered
manifest. It uses the same pinned `coffea_root` source/schema and reader setup as
the accepted nominal minimal-HT adapter: requested chunks>=500k, pool1,
`MultithreadedFileSource` with one actual source worker, and trivial
decompression/interpretation executors. It checks actual configuration and
contiguous entry coverage per manifest occurrence, including repeated paths.
All ten full histograms, counts, preselection bookkeeping, raw manifest SHA,
ordered URLs, actual chunks, module/package paths and timing scopes are exported.
`event_loops=1` means one ChunkedIO input pass over the ordered manifest; it is
explicitly distinguished from ROOT RDF `GetNRuns`.

`run_worker.py` establishes the existing isolated `run_local.environment` without
setup scripts or installation. Both wrapper and worker are **plan-only by
default**. Planning imports no array frameworks, opens no ROOT inputs, creates no
work directory and launches no child. `--run` is required to execute; it requires
fresh work/output paths. The wrapper retains stdout/stderr and `LAUNCH.json`,
validates full output/manifest/chunk coverage after a zero exit, and never marks
independent native parity or timing acceptance. Runtime failure and timeout
records remain distinct from successful processing.

This is an **explicit event-kernel replay**, not ColumnFlow's persisted shift
scheduler or general dependency-aware variation manager. Its timing scope must
eventually include the complete ROOT-to-histogram loop and be reported separately
from the existing persisted task chain's multiple reads/writes and merges.

## Evidence and deferred validation

The current offline audit (local artifact `columnflow/systematics/offline-v4/READINESS.json`) checks canonical/shared
declaration equality, the ten histograms'27-cell stdlib oracle, shape acceptance
migrations, an overflow bin with a negative down-weight and positive sumw2, and
all15 fixture events. Expected selections are nominal `[0,3,4,9,14]` and shape
`[0,2,4,5,9,14]`.

Four stdlib array-launcher guard tests pass with every child-process call mocked:
the virtualenv path is retained, an existing work directory is rejected before
launch, child failures propagate, and a zero exit without loaded-runtime evidence
cannot become array acceptance. The retained log (local artifact `columnflow/systematics/offline-v4/launcher-tests.log`)
contains only these mocked launches.

Eight further file-worker guard tests (local artifact `columnflow/systematics/offline-v4/worker-tests.log`) cover strict
local manifests, optional untimed file hashes using plaintext fixtures, replay
occurrence coverage, gaps/overlaps/incomplete input, empty inputs, complete
ten-histogram accumulation, malformed output rejection before state mutation,
default planning without child/file execution, virtualenv path retention and
explicit-wrapper failure guards. Actual subprocess calls are mocked throughout.

It verifies five relevant AGC/ColumnFlow source files byte-for-byte against the
original archived source-lock tarballs and checks all five recorded component
pins. This establishes those source contracts, not the complete installed runtime
closure. `offline-v1/` retains the earlier declaration before explicit lepton
cuts/HT arithmetic were added; it is historical evidence, not current acceptance.
`offline-v2/` retains the final physics declaration before launcher guard coverage
was added. `offline-v3/` retains the TAF-only source before the dedicated reader
and its guards were added. No framework imports occur in these offline audits.

Reproduce only the offline check with a fresh output directory:

```bash
nice -n 19 taskset -c 83 python \
  analyses/AGC/columnflow/systematics/offline_audit.py \
  --output /tmp/cf-ht-systematics-offline-FRESH
```

The prepared `test_arrays.py` suite is **not yet run**. It invokes actual TAFs
on typed synthetic Awkward arrays and independently compares all counts, cells,
sumw2, selected indices and bookkeeping with the shared stdlib oracle. Cases
include empty input, no selected events, nominal-fail/shape-pass events, reordered
and partitioned input, and instrumentation of actual selector/producer calls.
The explicit launcher uses the existing isolated environment helper without
sourcing setup scripts or installing anything. It preserves the virtualenv Python
path instead of resolving its symlink to the base interpreter. A fresh work
directory retains logs, actual loaded modules/packages and array-readiness JSON.

After the current host hold, the first runtime command is:

```bash
nice -n 19 taskset -c 83 python \
  analyses/AGC/columnflow/systematics/run_array_tests.py \
  --reference /tmp/rdf-columnflow-reference-v1 \
  --python /tmp/rdf-columnflow-env-v1/bin/python \
  --work /tmp/cf-ht-systematics-arrays-FRESH
```

The finite shared ROOT-fixture comparison must additionally wait for the original
and follow-up queues to finish accepted and pass the preparation runbook's host
gate. The following command **only plans** the file worker; the manifest must
already exist, but no ROOT input is opened:

```bash
nice -n 19 taskset -c 83 python \
  analyses/AGC/columnflow/systematics/run_worker.py \
  --reference /tmp/rdf-columnflow-reference-v1 \
  --python /tmp/rdf-columnflow-env-v1/bin/python \
  --work /tmp/cf-ht-systematics-file-FRESH \
  --input-list /path/to/shared15/inputs.json \
  --output /tmp/cf-ht-systematics-file-result-FRESH.json \
  --chunksize 500000 --verify-input-sha256
```

Append `--run` only in the gated finite correctness queue. Input byte-size checks
and optional SHA verification are outside `execute_s`; correctness uses the
verification flag, while later timed campaigns must control hashing/cache state
consistently across frameworks. Source/runtime checks remain a prerequisite.
Source freeze must retain this directory's Python files, the canonical
`systematics_ht/contract.json`, the inherited `minimal_overlay.py`, `run_local.py`
and `local-law.cfg`, the shared Bamboo stdlib contract used by offline audits,
and the source-lock manifest plus original AGC/ColumnFlow archives. Preserve the
AGC-relative directory layout. The isolated interpreter and pinned reference
remain external runtime dependencies and must be guarded/recorded as well.

Before any timing, remaining gates are:

1. Pass the synthetic-array suite in the pinned ColumnFlow environment. Resolve
   any empty-array, dtype, or threshold differences before adding file processing.
2. Compile and run the independent native/bare HT-only controls and compare all
   outputs on the same generated ROOT fixture. The old full CMS task computes
   trijet/4j2b work, so it is unsuitable as this HT-only timing control.
3. Freeze and run the new dedicated ChunkedIO file worker, verifying ordered input
   identities, branch inventory, actual reader threads/pools/chunks, bookkeeping
   and complete output accumulation. Stage the canonical contract and inherited
   minimal overlay. Its source implementation is complete; actual-reader
   correctness is still unvalidated.
4. Validate the local six-file workload at requested chunks>=500k, including
   zero-selected files and reordered/chunked replay. Compare the complete native,
   bare, Coffea, Bamboo and ColumnFlow payloads before competitive timing.
5. Calibrate and freeze a common repeated-input workload for>=300 execute seconds
   per worker, then run controlled serial trials. Report all-input-event kHz,
   setup/execute/process time separately, and count input events once per replay,
   rather than once per systematic slice.

For a later persisted comparison, create a separate configuration/overlay with
the matching pT alias and weight routes before task planning. The existing
identity calibrator does not produce these shifts and the nominal overlay sets
`config.x.event_weights = {}`. Historical AGC calibration also varies jet mass
and uses a global random stream, so it cannot stand in for the declared pT-only
contract. Audit persisted `keep_columns`, Select/Reduce shift acceptance,
ProduceColumns and CreateHistograms routes, fresh-store/cache-hit semantics and
all final templates. Preserve the original task implementations and measure
whole-workflow throughput separately from the TAF kernel.

For a source-only checkout, pass `--lock /path/to/frozen-reference` to `run_array_tests.py`. This selects the manifest and archives produced by `columnflow/freeze_reference.py`. Use the matching restored source tree for `--reference`.
