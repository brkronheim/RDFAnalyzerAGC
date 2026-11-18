# Bounded tagged replay preparation

[replay_guard.py](replay_guard.py) supplies the concrete `verify_replay()`
callback required by the private warm-pilot/principal-block APIs. Fourteen
focused tests passed on six temporary one-byte files with fake gates and fake
owned-child orchestration. Actual bounded CLI integration then passed three
preflight children: six one-byte inputs and six accepted 15-event ROOT fixture
files preparing 180/270-event tagged replays. After separately owned compiled
180/270-event controls, both fresh postflight children passed, preserving each
manifest, alias inventory, physical stat identity and interpreter identity.
All five hash children returned zero, reported sampled RSS and were reaped.
Those lifecycle/RSS/PID observations belong to each original tool namespace;
reported tool PIDs are not host PIDs. See the immutable
namespace qualification (local artifact `results/20261107-ht-systematics-preparation/replay-guard-cli-v1/NAMESPACE_QUALIFICATION.json`).
Future real replay callbacks and workers must share the persistent reviewed
host namespace and bounded outer supervisor.
See preflight acceptance (local artifact `results/20261107-ht-systematics-preparation/replay-guard-cli-v1/PREFLIGHT_ACCEPTANCE_V2.json`)
and postflight acceptance (local artifact `results/20261107-ht-systematics-preparation/replay-guard-cli-v1/POSTFLIGHT_ACCEPTANCE.json`).
The one-byte case used actual outer host gates and a deliberately fake per-file
gate; both ROOT-fixture cases used actual per-file CPU/NIC gates for preflight
and postflight. The separate compiled controls checked complete scaled physics
outputs; this adapter checked bytes, aliases and ownership. No event worker or
production sixteen-GB byte scan has been launched by this adapter. Production
preparation still requires root's resource-coordination go and a reviewed
source/runtime inventory.

The factory has no filesystem effects, opens no data and stats no data. It
captures the plan and returns a no-argument callback. There is no command-line
execution mode. Example integration, with caller-supplied reviewed guards:

```python
callback = replay_guard.make_replay_guard(
    plan,
    gate=actual_frozen_cpu82_and_nic_gate,
    verify=actual_selected_source_and_runtime_guard,
    gate_helper=frozen_child_gate_path,
    source_sha256={path: reviewed_hashes[path] for path in
                   replay_guard.required_sources(frozen_child_gate_path)},
    python=pinned_python,
    interpreter_identity=reviewed_plan["replay_interpreter"],
    timeout=3600,
)
```

The five exact required source paths are this adapter, `owned_process.py`, the
explicit child gate, `input_hash_worker.py` and the existing
`benchmarks/replay_inputs.py`. Optional explicit helper paths support privately
copied source layouts. The inventory is checked before helper import and before/
after each owned child. The caller's `verify` additionally binds the selected
runtime/toolchain identities; this source inventory is not a full dependency
closure. The interpreter is an explicit absolute path. Its separate reviewed
identity has exact fields `path`, `resolved_target` and `sha256`; the path must
match the child argv token. Before/after checks bind its actual resolved target
and streaming binary SHA without applying the small JSON/source size cap. A
system-Python controller is never assumed to match an analysis's LCG/venv Python.

Only an explicit callback call may create files or start a process. Its default
policy requires CPU82, nice19 and idle I/O priority. It first checks the actual
host gate, plan immutability, helper hashes, source JSON identity/order when
provided, and exact planned replay JSON serialization/SHA. The first call creates
`OUTPUT/replay-guard/physical-inputs.json`, containing the six physical files,
then runs the hardened hash worker through `owned_process.run_owned`. That child
has a private session, bounded timeout, logs, signal cleanup/reaping and durable
state. It runs under ionice3/nice19/CPU82, with the frozen gate before each file.
Parent source/JSON reads have explicit metadata size bounds; the parent never
hashes or reads physical event-file bytes.

The child hashes each of the six physical sources once in one-MiB blocks. Its
open-descriptor/path identities must remain unchanged. The adapter verifies
distinct physical dev/inode pairs, canonical local URLs, declared sizes/hashes,
and current stat equality with the child proof. Read-induced atime is excluded;
the retained stat fields are `dev`, `ino`, `mode`, `size`, `mtime_ns`, `ctime_ns`.
Declared entry counts are preserved; this is not a ROOT entry-count inspection.

Only then does the existing `create_replay_inputs` helper create the fresh
campaign-owned aliases. Its complete dictionary and serialized bytes must match
`sustained_campaign.planned_replay` exactly, including source metadata, ordering,
pass/file tags and logical denominator. Existing `load_replay_items` validates
every raw alias URL and target. The adapter additionally rejects escaped parent
directories, extra pass/file entries and later symlink replacement, retaining an
ordered lstat inventory. It never deduplicates the alias URLs or hashes bytes
through each alias.

Later callback calls preserve the manifest/aliases, validate their identities
and run a fresh six-physical-source hash child. Thus pre/post checks perform six
hashes each, regardless of replay pass count. A changed source, alias, raw JSON,
helper, plan or selected runtime fails closed. Failed/incomplete preparation is
retained and cannot be automatically retried/resumed. A busy initial host gate
creates nothing. A durable-state failure before spawning creates no child; after
a child returns, its process runner has already reaped it before adapter state
publication can fail.

The warm producer now invokes its first preparation callback before checking
the manifest it creates. Preflight and postflight therefore perform two physical
checks without an extra sixteen-GB preparation scan. A principal-block caller
with an already prepared replay must coordinate its own call order explicitly.

## Interchange proof

Each successful check publishes `replay-guard/proof-NNNN.json` with schema
`agc-ht10-tagged-replay-proof-v1` and these literal fields:

| Field | Meaning |
| --- | --- |
| `accepted`, `actual_aliases_verified`, `physical_bytes_verified` | All true |
| `manifest_path`, `manifest_sha256` | Exact replay JSON path/raw SHA256 |
| `identity_sha256` | Compact sorted canonical SHA of `{physical_files, replay_manifest}` |
| `report`, `report_sha256` | Six-source hash-worker JSON and its SHA256 |
| `owned_step`, `owned_step_sha256` | Reaped hash-child state JSON and its SHA256 |
| `physical_manifest_sha256`, `physical_files_hashed` | Source-only child manifest SHA and integer6 |
| `interpreter_identity` | Reviewed child token, resolved target and binary SHA |
| `scope` | Byte/alias readiness; declared events remain uninspected |

The callback return adds `proof_path` and `proof_sha256`, the published proof's
path and SHA. `STATE.json` retains that proof and the physical/alias baselines.
Source-byte proof files can remain after a later controller-state failure, but
the callback returns no accepted proof unless final durable state saving succeeds.

The hash report has `accepted: true` and six ordered `files` rows. Each row has
`url`, `bytes`, `sha256`, `entries_declared`, `host_gate`, and identical `before`/
`after` stat dictionaries. Consumers must bind proof/report/owned-state hashes,
the manifest raw SHA and canonical identity. A compiled late-child launcher can
then use cheap alias/physical-stat checks before/after processing while the
external callback owns the actual physical byte scans. It must retain raw alias
URLs and must not turn a cached byte proof into a unique-data-ingestion claim.

## Focused tests

```bash
nice -n 19 taskset -c 81 env PYTHONPATH=analyses/AGC/systematics_ht \
  python3 -B -m unittest discover -s analyses/AGC/systematics_ht \
  -p test_replay_guard.py -v
```

Tests exercise exact two-pass dictionaries/raw JSON, copied helper inventory,
six-only hashing, busy gates, physical hard-link duplicates, content mutation,
helper/source/plan drift, alias escape/reorder/replacement, bounded metadata
reads, failed child ownership and durable state failures. Hash-worker logic runs
directly on temporary one-byte inputs inside the fake process callback; these
are not claims of an actual production child or real-file campaign.
