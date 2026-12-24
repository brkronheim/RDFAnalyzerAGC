# Public-release assessment

The final v1.1.1 candidate passed the strict independent SDK checkpoints
and completed the 787-file XRootD CMS campaign. The exact final commit
was available locally. The public v1.1.0 tag remains the installation
route for independent readers until v1.1.1 is publicly fetchable.
[Final-candidate results](REMOTE_CAMPAIGN.md) ·
[Earlier candidate qualification](V111_QUALIFICATION.md).

The full run supports a release statement about inventory coverage and
fit reproducibility. All six remote lanes have a complete source receipt
at their declared physics scope. The native run passed 97 of 114
archived deterministic templates at strict bin tolerances, and two event replays
showed inference winner changes caused by different score rounding.
An exact external template equivalence claim would require closing those
differences and establishing a shared resolution draw and inference
ranking contract. A full comparative timing requires verified coverage
for each lane under the stated measurement conditions. The current
[coverage receipts](../evidence/remote/coverage.json) document the status
independently for native Core, matched Coffea and each published lane.

## Public v1.1.0 baseline

The repository can be reviewed as an independent reference implementation
with a named physics scope. The public Core v1.1.0 source tag was cloned,
its CPU SDK and Python binding built, and its library consumed by the
standalone CMake project. The deterministic smoke, single-file CMS oracle,
six-file comparative run, small integrated ML audit and full twelve-file
ATLAS oracle all passed in that environment. The fixture and ATLAS Coffea
route were also rerun from a source-only checkout. The public CMS checkpoint
was independently downloaded from CERN and matched the recorded SHA-256.
Review the [upstream discrepancies](VALIDATION.md) before describing the
nine-sample workflow in a release announcement.

| Area | Status |
| --- | --- |
| Public dependencies | Core v1.1.0 is pinned to a publicly reachable commit. The primary routes use only the Core CPU SDK, public upstream files and the included dependency locks |
| Analysis and small runs | The native C++ and Python code, manifests, exact validation commands and figures are included |
| Benchmarks | Fresh local measurements are supplied with trial-level data. Earlier site measurements retain their original workload labels and historical status |
| Statistical fit | The nine-sample archive was fit through the pinned model configuration. The reproducible external-template gate reports the documented one-event float32 boundary difference |
| Distributed completion | The two-worker loopback Dask retry and merge checkpoint passed for C++, Python and Coffea. Multi-node scaling, full staged data delivery and official full-inventory production remain to be qualified |
| External comparisons | Maintained ROOT task 2 and Coffea Dask-Awkward still need matched runs. Published legacy timings cover their own workload and environment |
| Automated checks | The Python contract and Coffea fixture workflow is configured. The four-backend SDK smoke and public-data checks run locally by command. Hosted execution follows repository publication |
| Historical tooling | The optional phase instruments, facility-specific environments, replay bundles and generated snapshots described by older benchmark work are additional dependencies for reproducing those specific results |

## Publication audit

The candidate follow-up rescanned the proposed working-tree files, including
the new reports and scripts, and the trees reachable from the existing refs.
No new matches for private account paths, credential patterns or large
dataset and runtime artifacts were found in the proposed release files.

The release preparation inspected all four commits reachable from existing
local refs, including the private validation snapshot ref. It checked tracked
tree paths for data, build products, generated logs, archives, model binaries and
credential filenames, and searched tracked text for private-key markers, common
token formats, and absolute private-account or storage paths. The history scan returned zero matches for committed ROOT inputs, generated
binaries, private-key markers or the selected token formats. Public CERN/UNL endpoints are deliberate.
Historical commands use generic `/tmp` and path placeholders. The archive
under the ignored `results/` tree includes local paths, full execution logs and
runtime snapshots and should stay local. Release evidence contains selected
scientific and timing records, with path and command fields removed from the
published measurements. Retain the ignored data and model files locally.

A release owner should select the intended public history and do a final
secret and attribution review of the exact release commit and asset archive.
The existing non-branch validation snapshot is a local provenance ref.
The audit found the existing history suitable for owner review without sanitization.
The Core checkout and independent AGC worktree contained previous
contributions. The AGC release candidate includes those configuration
changes; the working tree should be reviewed as a whole before tagging.

## Core improvements supported by the evidence

The remote campaign adds two focused Core follow-ups. The event replays
show that float probability ties can change the winning BDT candidate in
either direction. A documented raw-margin ranking option would allow a
cross-backend contract while preserving probabilities as outputs. Evaluate
it on both published witnesses before changing the default ranking policy.
The native production run also produced complete per-file entry and cache
statistics in logs. Exposing those structured counters through worker
receipts would improve retry auditing and make ROOT file operations
easier to separate from other process-wide reads.
[BDT score replay and file telemetry](REMOTE_CAMPAIGN.md#full-scale-integration-findings).

The earlier SDK and local campaigns established the following.

1. Improve portability of an installed Python worker snapshot. Copying the
   installed native binding into a runtime directory exposed a missing ONNX
   SONAME on the worker's loader path. The documented SDK library environment
   resolves it. An SDK-supported frozen-runtime entry point could verify
   package and ELF dependencies before launch and reduce analysis-specific
   staging code.
2. Focus on cold Python authoring overhead. The public-file trials spent
   about 10.4–11.3 s compiling four Numba kernels per fresh worker. Qualify
   an ABI-keyed reusable kernel artifact or a persistent worker route against
   the same physics and full worker times. The smaller cold jobs and the
   warm session use different execution boundaries.
3. Retain the histogram-batch API and measure adoption on equal-output
   systematic workloads. The historical A/B found fewer redundant mask and
   Count bookings and lower execution time with explicit reuse. A workload
   with varied acceptance and named counters is required for Core regression
   coverage. [Booking and graph evidence](../PERFORMANCE_REPORT.md#explicit-histogram-reuse-with-integrated-mlsystematics-2026-11-07).
4. Maintain a compact same-physics bare RDF control in release qualification.
   The fresh C++ and bare medians are close relative to the trial range.
   Separate ROOT opening, I/O, graph construction and materialization before
   attributing a difference to Core. The storage-stress profile motivates
   targeted work on per-entry vector transport and action filling, with any
   gain rechecked on real workflows. [Storage stress results](../stress/README.md).

## Ecosystem integration

The [IRIS-HEP AGC repository](https://github.com/iris-hep/analysis-grand-challenge#agc-implementations-and-related-projects)
maintains links to third-party implementations and invites contributions.
The draft in [UPSTREAM_LINK_DRAFT.md](UPSTREAM_LINK_DRAFT.md) proposes a
link and describes the implemented checkpoints. Once a reviewed public URL
exists, that same description can be used in the main Core documentation.
The repository represents an independent implementation and comparison.
