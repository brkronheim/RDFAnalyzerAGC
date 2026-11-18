# Interpreting the HT10 comparison

This note accompanies the running matched campaign. Complete numerical
agreement is required, but does not make framework versions, algorithms or
processing windows identical. Preserve the frozen results and use separate
controls to investigate these differences. This note changes no running worker.

## What is matched

Every worker receives the same ordered repeated-input workload: six physical
files, 37 passes and 237,778,724 logical input events. The input population,
selection cuts, float32 pT shift, eight analytic weight labels, ten histograms,
flow bins, variances, selected counts and generator bookkeeping are checked.
The selection requires at least four jets and exactly one tagged jet. This is
an HT-only AGC demonstration subset, with no production calibration or integrated
ML claim. The independent oracle and contract remain authoritative.

Every timed worker independently needs at least 300 processing seconds. Native
backends additionally require the conservative lower bound from a verified public
ROOT loop clock. Array backends use their labelled whole Runner/ChunkedIO windows.
Do not silently compare those windows as isolated kernel timings. Setup, deferred
JIT, processing and externally measured owned-process wall retain their scopes.

## Differences that need controls

| Difference | Evidence and interpretation |
|---|---|
| Core and bare optional features | Core retains framework counters, systematic masks/selection unions and default input diagnostics. Bare uses direct analysis-owned branches/actions. The config-only stats/counter factorial can isolate optional costs; disabling features is diagnostic, not an equivalent default implementation. |
| Compiled Bamboo graph | Its generated graph calculates HT after the accepted selection and shifts pT inline. Frozen core/bare summaries accumulate HT before selection and materialize a shifted RVec. These are equal physics outputs with different work. The private split-HT candidate isolates scheduling; it has not run. |
| Python/Numba value transport | Frozen Python adds a by-value identity RVec column. ROOT's selected array-return bridge also performs an allocation/copy/free route absent from native fixed-size summaries. Their individual time shares are unknown. Numeric input RVecs are views; small C++ RVec returns can use inline storage. |
| Numba wrapper selection | The current frozen HT10 worker does not save positive CFunc-versus-ctypes evidence. Performance and a static backend label cannot identify that choice. New signature-specific diagnostics and strict controls are separate source revisions, not retrospective proof. |
| Chunk interpretation | For the same requested 1M, the accepted forward Coffea result has 222 whole-file chunks and ColumnFlow has 407 contiguous chunks over the same 222 aliases and total events. Five larger physical files are split in ColumnFlow. This is framework partition behavior, not missing events. |
| Array package generations | Modern Coffea and the historical ColumnFlow environment use different Python/Coffea/Awkward/NumPy generations. The newer installed package source inspection is explicitly separate from historically authenticated worker files. A same-environment control is needed before attributing the entire gap to framework overhead. |
| Array selection work | The inspected ColumnFlow adapter repeats lepton selection/sorting and computes jet selections for the full population. Coffea reuses the lepton result and restricts jet work earlier. Both reuse nominal kinematics for the eight weights; neither performs ten complete kinematic reconstructions. These are analysis/reader work differences, not a proven intrinsic ColumnFlow penalty. |
| ColumnFlow cleanup policy | Its reader explicitly calls garbage collection twice per chunk: 814 per-chunk calls for 407 chunks, in addition to open/close work. The cost is unmeasured. Removing default cleanup could change memory behavior and is not silently folded into the baseline. |

The array-path saved-evidence audit (RDFAnalyzerCore checkout, `benchmarks/ux_ht10_array_path_audit_20261108/README.md`)
binds semantic worker acceptances, result/owned-step hashes, the common ordered
manifest, complete per-alias ranges and selected source identities. It identifies
which package internals are current installation inspection rather than old
worker attestation. It does not assign seconds to these mechanisms.

The older Numba control audit (RDFAnalyzerCore checkout, `benchmarks/ux_numba_bridge_policy_20261108/prior-controls-audit-v1/README.md`)
shows why short nominal scalar controls and an all-native JIT-flush experiment
cannot quantitatively explain this sustained vector/systematic workload. Its
historical validation-log hash defect is recorded without rewriting old evidence.

## Separate followups

The optimization queue (RDFAnalyzerCore checkout, `docs/OPTIMIZATION_ACCEPTANCE_QUEUE.md`) tracks
the counter/statistics factorial, accepted-only HT, Numba identity-copy control,
Boost entry accounting and ND facade controls. None changes the active matrix.

The legacy eager-Coffea candidate (RDFAnalyzerCore checkout, `benchmarks/ux_ht10_legacy_coffea_20261108/README.md`)
is a future same-environment control, not a completed measurement. Its old Runner
can read a whole file before slicing; the candidate therefore requires a 1M
request and verifies exactly one complete chunk per alias. An unrestricted chunk
scan could repeat eager full-file reads. Its restricted schema/branch inventory
still needs real fixture and I/O checks. No implicit fallback or speedup is claimed.

Repeated local data measures cache-reuse processing, not independent statistics,
unique-data ingestion, cold storage or WAN throughput. Shared-host CPU affinity
does not reserve memory bandwidth, NUMA placement or an exclusive machine.
Observed sampled RSS is not a continuous maximum or PSS. Retain paired runs,
per-worker observations and full output checks, and keep HL-LHC/distributed
claims separate from this study.
