# Benchmark entry points

The release benchmark guide links the Core v1.1.0 trial data and describes the clock boundaries. [Release instructions](../docs/BENCHMARKS.md).

The framework-level execution log (RDFAnalyzerCore checkout, `docs/AGC_DEVELOPMENT_LOG.md`) records
current campaign status and continuation checkpoints. The analysis-level
[performance report](../PERFORMANCE_REPORT.md) distinguishes each output contract.

- `run_suite.py plan|run`: environment probes, command manifests and sequential
  case orchestration. Timed Coffea defaults/request scans start at500k.
- `agc_compare.py`, `parallel_scan.py`, `coffea_chunk_scan.py`: original20-histogram
  subset, equal CPU budgets and requested/actual chunk inventory.
- `../integrated/compare.py`: original-event ML, core collection inference,
  normalization/correctionlib/systematic propagation, modern/legacy/Pocket.
- `full_compare.py`: all nine pinned CMS starter samples with process-specific
  normalization, reconstruction and integrated ML; alternatives stay separate.
- `collect_full_outputs.py`: accepted process/variation TH1D exports and every
  slower RDF repetition's measured phase/CPU/compiler observations.
- `precision_compare.py`: separate original32/common64 Coffea arithmetic-cost
  control; each mode validates its own physics contract.
- `simple_compare.py`: one nominal HT histogram through all five frontends.
- `session_compare.py`: disjoint groups in a bounded session versus fresh processes.
- `integrated_session_audit.py`: disjoint full-systematic graphs, one loop each,
  complete histogram equivalence and signature reuse; an untimed audit.
- `partition_compare.py`: exact range coverage, optional actual Dask local cluster,
  fault injection, committed-result reduction and bounded worker processes.
- `range_compare.py`: counterbalanced filter/source A/B using identical frozen
  runtime, exact ranges and validated outputs; source mode is experimental.
- `merge_partition_outputs.py`: actual framework ROOT merge of persistent Python
  histogram outputs, including hierarchical merges and duplicate-retry rejection.
- `histogram_stress.py`: synthetic storage/occupancy/variation diagnostics.
- `multiplicity_compare.py`: fixed leading objects with uncapped trijet tails
  and capped-six-jet ML, small synthetic files and a sampled case memory limit.
- `phase_replay.py`, `phase_hooks.cc`: instrumented, physics-checked ROOT JIT/run
  attribution; explicit replay outputs preserve accepted references.
- `provenance_compare.py`: alternating live versus caller-owned Git context,
  including actual metadata-mode validation and output equivalence.
- `dask_memory_probe.py`: actual small nanny RSS kill/restart/recovery probe.

Every comparison must validate its declared output. Source/build edits do not
change a frozen runtime. New integrated/session/simple/stress/range workers
freeze project-owned dynamic dependencies; ROOT/XRootD/compiler ABIs remain
external. Older results retain their recorded, narrower artifact-freezing scope.

Dask uses a separately pinned driver environment, spawn processes, one task thread
per worker, CPU affinity and explicit nanny limits. Local loopback scheduling is
an actual distributed protocol test, not evidence of multi-node network scaling.
Native child trees additionally have a sampled RSS guard; this is not one
aggregate cgroup hard limit. Fault retries and worker-budget recycling have
separate status/evidence in the execution log. Do not infer support from a driver
existing or configuration parsing without successful execution.

Completed Dask batches release results before replacing the LocalCluster context
at the configured attempt budget (`--max-jobs-per-worker`, default64). In-place
`Client.restart` remains an unresolved Python/Numba compatibility issue; the
supported bounded path replaces cluster contexts. A retry consumes the budget.
Use `--backends python --persist-histograms` for a separate persistent-output
contract, then run `merge_partition_outputs.py --suite <results.json> --workers
<count> --output <new-directory>`. Only committed outputs are merged; logical
IDs derive from input hash/range, independent of retry output paths. Keep the
ROOT file, hashed compressed sidecar and `.merge.json` completion together when
relocating an accepted merge. JSON reduction alone does not test this contract.

Use modern Python3.12 and released Pocket Python3.11 separately; requirements
locks are in the parent directory. Supplied `/data` paths are NFS. Checksums
pre-read local inputs outside worker timing, while cache residency and host/SMT
contention remain uncontrolled. Input kHz counts all original input events;
flat-feature ML rates are krows/s and must not be interchanged with event rates.

New integrated/full cases collect explicit Git context once during staging and
record its cost separately. `--live-provenance` restores queries inside every RDF
worker; ordinary framework Analysis defaults remain live. Old timing campaigns
keep their recorded mode. Do not attribute the short-job snapshot gain to model
evaluation or silently relabel old results after changing a default.
