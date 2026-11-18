# Quiet local staging for the HT10 comparison

The historical commands require [local campaign artifacts](../BENCHMARK_PLAN.md#source-only-checkout)
and run from the RDFAnalyzerCore checkout root.

[stage_local_inputs.py](stage_local_inputs.py) prepares a byte-identical local
copy of the six-file declared sample. **Actual staging completed and passed:**
15,876,140,320 bytes across six files in 2212.05 seconds, retaining the declared
6,426,452 input events. Every file passed streaming copy SHA256, local target
readback SHA256 and unchanged source identities. The manifest is
`/tmp/rdf-agc-ht10-local-20261107-v1/inputs.json`, SHA256
`0f24c3053d713cb0c9a402d860a8f428ec80907574597da1882918be6dec474b`.
The managed child returned zero with complete acceptance; timeout984745,
manager984746 and child984784 were independently confirmed absent afterward.
Durable progress is in the target's `PROGRESS.json`; launch and final acceptance
evidence are retained in
`STAGING_ACCEPTANCE.json` (local artifact `results/20261107-ht-systematics-preparation/staging-local-live-v1/STAGING_ACCEPTANCE.json`).
No benchmark workers are queued by this staging run. Do not repeat its command
or reuse its target; the examples below describe a fresh future run.

Default execution reads the small input manifest and frozen gate/source metadata
only: it does not open/stat source data, query target capacity, create the target,
copy files, import ROOT, build libraries or launch benchmarks. The explicit run
requires an internally reviewed current plan hash and runtime resource gates.
These are operational checks within the already authorized task, not another
user approval requirement.

The source `/data` filesystem was observed by root to be NFS, while `/tmp` is
local XFS with sufficient available capacity. Both physical NICs were observed
at 1000 Mb/s. These host observations are context, not guarantees: the helper
checks its actual target mount, available capacity and CPU/NIC counters when it
runs. It requires a fresh direct `/tmp/rdf-agc-ht10-local-*` directory and at least
`2 * declared_input_bytes + 64 GiB` free before reading sources. Source files must
be regular, match declared sizes and be six distinct physical dev/inode pairs.

## Prepare and review without touching datasets

From the repository root, choose a unique name and save a metadata-only plan:

```bash
python3 -B analyses/AGC/systematics_ht/stage_local_inputs.py \
  --input-list analyses/AGC/results/20261105-integrated-systematics-six-nfs/inputs.json \
  --output /tmp/rdf-agc-ht10-local-FRESH --rate-mib 8 --timeout 7200 \
  > /tmp/ht10-stage-FRESH-plan.json
```

For the recorded 15,876,140,320-byte manifest, the initial free-space requirement
is 100,471,757,376 bytes. The 8 MiB/s file-byte cap gives approximately 31.5 minutes
of copying plus about five minutes of mandatory gate windows, local checksum
readback and any source delays. This is an estimate, not completion acceptance.
No real dataset or storage stat is used to produce the plan.

After root reviews the current source/plan, the following is the **future**
foreground command. Replace `REVIEWED_SHA256` with the saved plan's
`plan_sha256`; the helper recomputes the plan and rejects source/manifest drift.
Do not execute this block before that internal review/go checkpoint:

```bash
ionice -c 3 nice -n 19 taskset -c 82 python3 -B \
  analyses/AGC/systematics_ht/stage_local_inputs.py \
  --input-list analyses/AGC/results/20261105-integrated-systematics-six-nfs/inputs.json \
  --output /tmp/rdf-agc-ht10-local-FRESH --rate-mib 8 --timeout 7200 \
  --reviewed-plan-sha256 REVIEWED_SHA256 --run
```

The staging helper uses the standard library. It resolves the frozen gate bundle
under the AGC results directory by default. For a detached source capture, pass
the reviewed bundle directory explicitly with `--preparation`. The command
stays in the foreground and owns one
copy-child process group. It never daemonizes, retries indefinitely, resumes or
replaces an existing target. A later persistent host launcher can run this same
foreground manager with an outer deadline of at least two hours. No background
launch has been made by this preparation step.

## Copy, resource and publication contract

The child streams at most 1 MiB per read and paces each read at no more than
8 MiB/s of file bytes. A paused gate or blocked NFS read earns no credit to make
subsequent reads catch up; the largest initial/resume burst is one block. This
is not a kernel/network QoS limit: NFS read-ahead, protocol overhead, other traffic
and storage caches affect observed NIC bytes independently.

Before the first source open and after each 256 MiB aggregate copy window, the
existing frozen gate samples CPU82 and sibling26 plus actual up physical
non-loopback NIC counters over five idle seconds. CPU nonidle must be at most
5%; aggregate RX+TX at most 10 MiB/s. Missing/reset/busy observations abort with
retained evidence. There is one final gate before the manifest is published.
The helper does not keep polling for a quiet host or interrupt production work.

Each file is copied into its own exclusive `.partial`, hashing as it reads.
Unbuffered short writes are completed before accounting bytes. Data is fsynced,
then streamed back from the local target for an independent checksum. Source
path/open-descriptor stat identities (dev, inode, mode, size, mtime_ns, ctime_ns)
must match before and after copying/readback; read-induced atime is excluded.
A fresh final filename is published with same-filesystem `link` then partial
unlink and directory fsync. This provides atomic no-overwrite publication; a
plain POSIX rename could overwrite an unexpected existing final filename.

`PROGRESS.json` is durably replaced with phase, copied bytes, elapsed time, ETA,
active source/partial, host observations and source proofs. The ETA extrapolates
observed file bytes and does not predict later hashing/storage delays. The
sibling `*-control/` directory retains the reviewed plan, child PID/process group,
stdout/stderr and terminal `STATE.json`. Completed files and failed partials are
kept on failure for diagnosis; there is no automatic deletion or resume.

Only after all six files pass byte/checksum/stat/readback gates does fresh
`inputs.json` appear. It retains declared event counts, SHA256 and bytes, with
local URLs plus original source URLs/proofs. The helper does not inspect ROOT
entries: byte identity carries the existing manifest's declared count contract.
It does not update a correctness/timing campaign or queue a backend test.

The child checks a monotonic deadline; the manager has a bounded overall wait
(maximum two hours with cleanup budget), forwards interruptions and sends
SIGTERM then SIGKILL only to its own group. A kernel-level uninterruptible NFS
operation can delay signal delivery/reaping; cleanup failure is recorded and
never reported as acceptance. Use an external managed launcher as an additional
wall-clock boundary; no Python sleep/read check can hard-bound a blocked kernel
operation. A timeout or failed gate leaves partial evidence and no newly
completed manifest unless all six files had already passed publication gates.

## Focused verification

[test_stage_local_inputs.py](test_stage_local_inputs.py) exercises tiny temporary
files with fake clocks/gates/capacity. It checks default no-data-open/stat,
metadata/rate/deadline limits, six-file byte identity, source proofs, no catch-up
pacing, busy/missing gates, partial retention, checksum/readback failures, source
mutation, duplicate physical aliases, short writes and no-overwrite publication.
No real sample, NFS reads, actual host gates, native build or event worker is
used by this suite:

```bash
nice -n 19 taskset -c 83 env PYTHONPATH=analyses/AGC/systematics_ht \
  python3 -B -m unittest discover -s analyses/AGC/systematics_ht \
  -p test_stage_local_inputs.py -v
```
