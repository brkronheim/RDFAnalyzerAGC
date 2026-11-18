# HT10 sustained campaign: source plan and calibration adapter

The historical commands require [local campaign artifacts](../BENCHMARK_PLAN.md#source-only-checkout)
and run from the RDFAnalyzerCore checkout root.

**The full design contains 78 timed workers and has a 6.5 hour processing-only lower bound at 300 seconds each.** The seven-implementation principal 1M study has 42 workers (3.5 hours minimum); the separate six-variant Coffea/ColumnFlow 500k/1M/2M study has 36 workers (3 hours minimum). Setup, calibration, warm pilots, host gates, input verification, export and slower variants add time. The first 14 workers are running and the remaining 64 are queued behind their accepted report and cleanup.

## Current execution status (2026-11-08 CET)

All11real-six finite and all11two-pass warm rows now pass with complete outputs,
range/loop proofs, actual selected-library observations and physical byte
pre/post checks. Independent warm audit and calibration (local artifact `results/20261107-ht-systematics-preparation/warm-independent-audit-v1/CALIBRATION.md`).
The concrete [warm driver](WARM_DRIVER.md) has completed its real pilot. A
[principal driver/report](PRINCIPAL_DRIVER.md) now implements one14worker paired
principal block, with source/stdlib/independent review and a bounded outer
supervisor required. The actual common-P plan is37passes/237,778,724events;
first-block processing projects1.713–1.770hours. Full78design projects10.68–10.86
processinghours before external overhead. Read
current state (local artifact `results/20261107-ht-systematics-preparation/CURRENT_STATUS.md`)
for launch status. The metadata-only planner's own `--run` remains unsupported;
use the separately reviewed concrete driver rather than interpreting that
planner flag as a campaign launcher. The concrete chunk driver, continuation
supervisor and complete 78-worker offline aggregate are source-validated and
activated in the frozen continuation. At 03:59 UTC six workers are accepted;
read the live monitor (local artifact `results/20261107-ht-systematics-preparation/principal-monitor-v1/LIVE_CAMPAIGN.md`).

The chronological source-stage details below retain their original limitations
and are superseded by this checkpoint where they describe absent warm/principal
wiring. Source readiness or warm acceptance alone did not activate the campaign;
the separate recorded bounded launches did. Short warm rates remain calibration
rather than sustained ranks.

`sustained_campaign.py` implements a metadata-only plan generator, a strict adapter for complete real-file calibration results, a warm multipass calibration adapter, deterministic matched replay declarations, paired order generation, native/array worker argument generation and reusable numerical/coverage/duration/rate validation. **The full78worker launcher and production warm-pilot CLI are absent. A private warm producer source API now exists in `warm_pilot.py`; its mocked producer/consumer tests pass, and it has not run an analysis. A separate private14worker principal paired-block source API now exists in `principal_block.py`, using the stdlib `owned_process.py` metrics/cleanup adapter; its CLI remains gated pending actual native phase-capture and real finite/warm/replay readiness.** `launch_supported=false` is present in every plan and `--run` fails before planning or any side effect. The planner does not launch workers; the optional block controller has its own strict readiness and boundary-resume contract described in [PRINCIPAL_BLOCK_EXECUTOR.md](PRINCIPAL_BLOCK_EXECUTOR.md). The existing `local_correctness.py` remains the finite correctness/calibration coordinator.

## Inputs and calibration gates

First finish byte-identical local-XFS staging and the finite real-six11-row correctness/chunk-scan campaign. Use that accepted `CAMPAIGN.json` as calibration. The adapter requires exactly the same ordered physical input manifest/raw SHA, selected source/native-binary envelope, all seven implementations and every500k/1M/2M array point. Every saved result must retain its recorded hash, compare all ten histograms'27flow-inclusive `sumw`/`sumw2` bins, counts and generator bookkeeping with the full bare oracle, and pass the appropriate one-ROOT-loop or exact actual-file/range proof. Owned execution/host/cleanup records and both input byte pre/postflight records are required. Calibration has at least500k observed events; the accepted15/30/90event fixture timings are deliberately rejected as production calibration.

Existing frozen `execute_s` fields have distinct scopes: ROOT action or `Analysis.run` windows may include deferred ROOT JIT, finalization or saving; Coffea includes opening/schema/reduction and ColumnFlow includes its full ChunkedIO/TAF processing window. `execute_scope_by_backend` records these distinctions. They support provisional coarse processing-window rates, not a claim of pure event-loop time. Setup is never added to these duration denominators, and no guessed JIT/setup value is subtracted. A single-pass calibration rate is `physical_events/execute_s`. A warm multipass rate is `logical_events/execute_s`, where logical events equal physical events times the declared occurrence factor. These remain separately labelled. The generator never calls a multipass pilot a single pass.

A cold calibration alone produces a provisional plan with a warm-pilot blocker. The separate warm pilot must cover the same11points with at least two explicitly tagged passes and a complete oracle scaled by its actual occurrence count. The planned warm metadata contract is `agc-ht10-warm-pilot-v1`, with accepted/unchanged-runtime/actual-alias-identity proof, source manifest SHA, actual tagged replay manifest/path/raw SHA, logical-event count, and11 accepted result/owned-step paths and hashes. Its selected runtime inventory and source/native artifact hashes must match calibration; a `runtime_verified_unchanged` boolean by itself is insufficient. The private pilot producer must produce this evidence after concrete readiness/activation wiring is verified; none is currently claimed from real data. The adapter validates the saved declarations/results/coverage without opening event files. Actual byte/alias checks remain mandatory in the producer and before timed execution.

For the final matched workload, the generator chooses

`P = max(2, ceil(target_execute_s * fastest_measured_event_rate * headroom / physical_events))`

using the fastest rate over both cold calibration and warm pilot, every implementation and every chunk point. Default target is300seconds and default headroom is1.15, matching `COMPARISON_PLAN.md`. One common P and ordered tagged alias manifest applies to every timed variant. Predicted timeout risk separately uses the slowest observed rate plus the maximum known setup (including separately reported native setup); a fast warm observation cannot hide an already observed slow case. This is a known-duration projection, not a bound on unmeasured imports/export or future host noise. At most100,000logical file occurrences are allowed. This remains a provisional prediction until native ROOT loop clocks are independently qualified. Native acceptance needs the validated ROOT loop lower bound to reach300seconds; an enclosing processing window alone is insufficient. Array variants use their explicitly labelled full processing windows. A duration below the corresponding minimum fails even if setup makes wall time several hours. Increase common P and rerun a fresh matched block when that happens; retain the failed block and do not combine incompatible workloads.

The deterministic replay declaration uses the existing `agc-file-replay-v1` alias layout, distinct URL per occurrence and physical source identities. It creates no aliases during planning. The executor must create/validate those exact aliases and raw manifest bytes, guard sources before and after, and retain their identities. Tagged replay loaders already preserve these aliases; ordinary untagged symlink manifests remain a distinct unsupported identity case. Repeated files are cache-reuse workloads, not increased luminosity, independent statistics, measured network bytes or unique-data ingestion.

## Matched ordering and validation

The principal study has seven variants, using1M for Coffea/ColumnFlow; each has three rotated forward orders and the immediate reverse companion of each order. The chunk study independently applies the same design to six array variants. It deliberately includes1M again so the chunk scan has its own balanced comparisons. Each forward/reverse pair balances mean position and both pairwise temporal orders; three rotations do not establish complete carryover balancing. Study membership must remain visible in reports rather than pooling all1M workers as interchangeable repetitions.

The future executor must run children sequentially on CPU82 with sibling26 and physical NIC gates before every worker, one thread/source/decompression/interpretation pool as applicable, idle I/O priority and nice19. It must reuse frozen native binaries, private frontend/binding and cached generated Bamboo executable without rebuilding. Native input/config files and each worker's outputs/logs are job-local. Current source/runtime capture is bounded to explicitly selected artifacts and runtime paths; it is not a capture of every ROOT/ORT/system mapped library. Staging, byte hashing, builds and installations must not overlap timed children.

`verify_sustained_result` already rejects incomplete histograms/flows/variances/counts/bookkeeping, wrong raw input identity or backend, native loop mismatch, missing/overlapping array ranges, chunk mismatch, and insufficient event-execution duration. Generator histograms retain the original unit normalization and analytic weight contract; each occurrence adds one fill, so counts, `sumw`, **sumw2** and separate generator bookkeeping scale linearly with P. It never applies histogram luminosity/genweight normalization.

The private optional block API implements owned process groups, bounded wait/cleanup/logs, sampled owned-tree RSS, pre/post selected source/runtime checks and explicit failure/defer states. Its sampled observed RSS is qualified and is not an exact continuous-time maximum. Production phase activation and full campaign wiring remain gated. A busy host stops at a block boundary; no automatic detached retry is specified. Resume must accept only a contiguous prefix of previously accepted immutable steps with matching whole-plan/replay/source/runtime identities and revalidated complete result hashes/numerics/duration. Gaps, failed rows, plan drift or under-duration results require a fresh matching block. The block API implements this for a contiguous accepted prefix at a host boundary or a completed block; a failed/interrupted active child is retained and requires a fresh block. Full campaign/chunk-study resumption remains unsupported.

## Timing and reporting

Report per-worker `execute_s`, setup seconds, externally measured whole-process seconds, peak process-tree RSS and event/input-pass/chunk provenance. For generated compiled Bamboo, retain Python prelaunch setup and native executable setup separately; its Python `setup_s` alone omits native setup. Never subtract an estimated compile/import/setup value from execution. A future whole-process clock must span actual child launch to exit/reaping and exclude prelaunch host checks, source verification and input hashing.

Processing-window kHz is `logical_events / execute_s /1000`; an independently qualified ROOT loop also has its own loop kHz. No interval is labelled pure kernel CPU time. Process kHz is `logical_events / measured_process_wall_s /1000`. The reusable validator requires an external wall clock, rejects one shorter than execution, and reports both rates plus the original setup scopes. Existing finite step records do not universally contain this external clock or process-tree RSS, so they are not sufficient to manufacture sustained end-to-end results. No setup-only event rate is reported because setup processes no events.

Show per-worker values, paired ratios and dispersion before medians. Investigate every core slowdown against corresponding bare/native, reader, host/resource, graph and runtime records before proposing optimizations. These are concrete HT-only implementations with pinned and sometimes historical dependency stacks; no general ML, complete AGC, distributed or HL-LHC claim follows.

## Safe planning commands

Without calibration, this command prints the finite calibration prerequisite and cost; it reads only JSON/source metadata and creates no output directory or worker:

```bash
python3 -B analyses/AGC/systematics_ht/sustained_campaign.py \
  --input-list analyses/AGC/results/20261105-integrated-systematics-six-nfs/inputs.json \
  --output /tmp/rdf-agc-ht10-sustained-proposal \
  > /tmp/rdf-agc-ht10-sustained-proposal.json
```

Once local staging and the real finite comparison complete, replace `--input-list` with their staged manifest and add `--calibration-campaign /absolute/finite/campaign/CAMPAIGN.json`. A fully specified source plan additionally takes `--warm-pilot /absolute/accepted/warm-pilot.json`. The generator includes a canonical plan SHA as a future drift guard, while keeping the executor blocker explicit. There is no production sustained screen command yet; using `--run` reports that limitation and launches nothing.


## Native loop-clock qualification

`root_phase_adapter.py` verifies and reuses the separately versioned ROOT6.40.04 public INFO parser. Its five-event diagnostic readiness (RDFAnalyzerCore checkout, `benchmarks/ux_nd_facade_sustained_20261108/logging-probe-v4/CLOCK_READINESS.json`) empirically distinguishes a0.5975second outer run from a0.0000379second reported loop with0.5781seconds of reported JIT; no subtraction constructs the loop clock. Missing JIT messages do not prove all compilation absent. This diagnostic is not a native HT10 driver or sustained acceptance.

The wrapper checks parser/readiness source hashes before import and use, exact one-loop/count/raw-manifest identities, the actual INFO stream's SHA and the parser's conservative10ms rendering margin. Compiled Bamboo uses its real `.native.log` child stream; unexpected loop markers elsewhere fail. Native duration acceptance uses `max(0, reported_loop_s-.01)` rather than accepting a rounded300.000second label. A real instrumented native driver and selected loaded-library/shim proof must additionally be accepted before production. Frozen standalone binaries currently need a separately validated activation path; the source adapters do not fabricate this evidence.


## Current source acceptance and target handler path

The third source-only acceptance covers34 unittest methods:12planner,6actual tiny stdlib owned-process methods,5mocked principal controller,3saved INFO-format adapter,4mocked warm producer/consumer and4handler activation/protocol adapter methods. It opens no event dataset or ROOT reader and launches no backend. Historical source-v1/v2 evidence remains unchanged.

`warm_pilot.py` is a bounded private producer API for the11calibration variants with a common tagged multipass workload. Native warm rates require an independently qualified ROOT loop lower bound of at least5seconds; array pilots use their labelled processing windows. It retains complete outputs/coverage, actual process metrics and selected runtime/artifact inventories. A boolean runtime assertion alone fails. A native-qualified warm pilot can remove the provisional loop-calibration blocker; it does not establish a reported300second acceptance.

`root_handler_adapter.py` separately consumes the exact core/bare activation profile (RDFAnalyzerCore checkout, `benchmarks/ux_root_phase_logging_20261108/ACTIVATION_PROFILE.json`). It binds the different versioned RLogEntry parser/control metadata, verifies accepted target/selected artifact bytes, and inserts `env LD_PRELOAD=... RDF_BENCH_ROOT_PHASE_EXE=...` immediately before the actual native executable, after the existing resource/environment wrapper. It never preloads the launcher or enables `LD_DEBUG` for timed work. Its phase parser accepts exactly one actual owned target PID with the shim and selected ROOT mappings; requested environment variables alone cannot qualify it. This profile currently accepts only the exact core/bare15/30event controls. Numba, Bamboo dataframe and compiled Bamboo still need their own valid activation/control paths; attempting a whole native pilot with this profile fails before the first child. The separate INFO parser remains available for a separately accepted Python logger path. No full-library closure or zero instrumentation cost is implied.

Actual logger/readiness/replay wiring, real finite calibration, native-qualified warm calibration, and a bounded reported principal block remain integration gates. Neither production warm nor sustained CLI launch is enabled.


## Post-v3 owned cleanup hardening

Follow-up review found that a durable running-state write immediately after successful process creation could fail before entering the owned cleanup scope. The private process adapter now encloses that write in the same cleanup `try/finally` as the wait/sampling loop. A real tiny stdlib child with an injected post-spawn state-write failure is terminated and reaped; the saved step remains failed. Fresh source-v4 acceptance covers35methods (seven owned-process methods); source-v3 remains the unchanged34method historical record. This is a controller reliability change with no event-path or framework API change.


## Calibrated inventory binding

The principal controller now explicitly compares the actual selected runtime inventory and source/native artifact identities returned by its guards with the accepted finite calibration inventory, before creating a block or launching any worker and again at every guarded boundary. Merely returning a stable unrelated dictionary cannot establish unchanged calibration conditions. The source planner retains the exact accepted calibration artifact closure, while current controller and phase dependencies have their own source guards. Fresh source-v5 covers36methods including rejection of a stable but unrelated inventory; older evidence stays unchanged.
