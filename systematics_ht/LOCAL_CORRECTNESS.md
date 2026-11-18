# Finite local HT10 correctness coordinator

The historical commands require [local campaign artifacts](../BENCHMARK_PLAN.md#source-only-checkout)
and run from the RDFAnalyzerCore checkout root.

`local_correctness.py` is prepared for review. **No real-six execution has been performed by this coordinator.** Its default operation reads JSON/source metadata and prints a plan; it does not open datasets, import ROOT/array frameworks, create its campaign directory or launch a child. A plan with no listed blockers still needs source/plan verification and fresh host gates before launch; it is not a performance result. These are operational checks within the user-authorized benchmarking work, without an additional user approval step.

The seven implementations now have accepted actual 15-event fixture and 30-event two-alias replay evidence: bare RDF, RDFAnalyzerCore C++, RDFAnalyzerCore Python/Numba, Bamboo Dataframe, Bamboo generated compiled code, Coffea Runner and historical ColumnFlow ChunkedIO. The final shared replay record is `ALL7_REPLAY_ACCEPTANCE.json` (local artifact `results/20261107-ht-systematics-preparation/all-backend-replay-v1/ALL7_REPLAY_ACCEPTANCE.json`). It checks all ten histograms' 27 flow-inclusive `sumw` and `sumw2` bins, input/nominal/shape counts30/10/12, separate generator bookkeeping, contract and ordered raw input identities. Array readers additionally record exact0..15 ranges for each distinct alias. These tiny checks establish correctness only.

The finite real-file plan uses the six-file manifest with6,426,452 declared events and15,876,140,320 declared bytes. Dataset entry counts are declarations during byte preflight, then checked by observed native input counts and array ranges. No normalization is introduced: nominal/shape histograms use unity and eight analytic b-tag weights follow the common HT10 contract; generator-weight/sign sums remain independent bookkeeping. This is the bounded HT half of the original AGC task, without trijet reconstruction, correctionlib, resolution, ML or a full ColumnFlow persisted task lifecycle.

The principal plan has one row per implementation, array chunk request1M. `--scan-chunks` produces11 rows: each native implementation once, plus Coffea and ColumnFlow at500k/1M/2M. Bamboo compiled is automatically included when its separate accepted15+30event lifecycle records exist. Partial/incompatible records fail closed. `--include-bamboo-compiled` requires this row; `--exclude-bamboo-compiled` records an explicit omission. Its accepted `--stage run --execute` command reuses the cached built executable and retains inner source/build/runtime guards; it does not compile. Every numerical output is compared with the complete bare-RDF result, including flows, variances and possibly negative or near-zero generator sums.

Explicit execution requires the current complete plan's canonical SHA256, a fresh output directory, CPU82 affinity, nice19 and idle I/O priority. CPU82, sibling26 and physical NIC activity must satisfy the frozen five-second host gate before hashing and before each backend. Actual input sizes/SHA256 are checked both before and after event work by separate owned process groups, with an explicit wall timeout, logs, reaping and a new host gate before each file. Six physical targets must be distinct. These byte scans can warm the page cache; this campaign is not a cold-I/O measurement. Host contention, source drift, nonzero exits, timeouts or numerical/coverage mismatches stop the campaign and retain failure evidence; there is no automatic retry or detached submission.

Worker paths are resolved against the repository during planning. Prior source manifests and native binaries are verified; the controller guards its own source/helpers and records selected Python interpreter/binding/frontend hashes. **This is a bounded runtime inventory, not a complete capture of every mapped ROOT, ONNX Runtime or system shared library.** The cached Bamboo executable's own accepted inner lifecycle guards still apply. No new installation, shared build, remote access or data copy is performed.

## Review a plan

The following command prints the proposed11-row finite campaign. It does not execute event work or hash dataset bytes:

```bash
python3 -B analyses/AGC/systematics_ht/local_correctness.py \
  --output analyses/AGC/results/20261107-ht10-six-local-reviewed \
  --scan-chunks --include-bamboo-compiled \
  > /tmp/agc-ht10-six-reviewed-plan.json
```

Review the complete JSON, its resolved commands, accepted source/runtime records and `plan_sha256`. Choose a fresh campaign path before this review if the example already exists. The saved plan is a verification artifact; execution recomputes the plan and rejects its hash if sources, metadata, timeouts or options differ. A direct API caller cannot mutate the stored plan without invalidating the same canonical hash.

## Screen command after source/plan verification and fresh host gates

After source/plan verification, set `reviewed_sha` to the verified plan's SHA256 and execute the command below with fresh host gates. The SHA256 is a drift guard, not a request for additional user permission. This documentation has not launched it. It is a finite correctness/chunk-scan job; no sustained performance claim follows from its times.

```bash
reviewed_sha='PASTE_THE_REVIEWED_PLAN_SHA256_HERE'
screen -S agc-ht10-six -dm bash -c '\
  exec ionice -c 3 nice -n 19 taskset -c 82 python3 -B \
    analyses/AGC/systematics_ht/local_correctness.py \
    --output analyses/AGC/results/20261107-ht10-six-local-reviewed \
    --scan-chunks --include-bamboo-compiled --run --reviewed-plan-sha256 "$1" \
    > analyses/AGC/results/20261107-ht10-six-local-reviewed.launch.log 2>&1' \
  _ "$reviewed_sha"
```

Inspect `CAMPAIGN.json`, `input-preflight.json`, `input-postflight.json`, per-step state/logs and every full result. A successful campaign must have `phase=complete`, `accepted=true`, all expected rows and `accepted_for_timing=false`. A host gate failure is a deferral, not an implementation performance result. Do not rerun into the same directory or overwrite failed artifacts.

After this finite gate, [COMPARISON_PLAN.md](COMPARISON_PLAN.md) describes the separate sustained campaign: common replay occurrences calibrated to at least300 event-execution seconds for the fastest worker, balanced orders, host/resource controls, per-backend source/runtime captures and an eventual remote/distributed/unique-data-ingestion comparison. That runner and its launch remain outstanding. The parent process is also preparing staging onto local XFS to avoid measuring a16GB byte scan over the1Gbps NFS links. Once staging passes its own source/host/byte guards, regenerate this plan with the staged local manifest via `--input-list`; the original NFS example plan and its SHA256 must not be reused for different input URLs.
