# Paired array chunk-size study

`chunk_driver.py` prepares metadata by default. An explicit saved plan, matching
source readiness and whole-plan hash are required for execution. This separate
controller supports one 12-worker paired block: Coffea and ColumnFlow at requested
chunk sizes 500,000, 1,000,000 and 2,000,000, in the sustained plan's rotated
forward order and its reverse companion. One million remains the principal size.
It does not start or orchestrate all 78 campaign workers.

The source uses the same accepted finite calibration, warm pilot, physical input
normalization, common replay factor, exact occurrence coverage and full ten-state
histogram oracle as the principal study. Each array worker must process its
labelled window for at least 300 seconds; those windows include reader/schema and
reduction work. They are not isolated array-kernel clocks. Setup and total child
wall time retain separate metrics. Repeated physical files are logical workload
occurrences, not independent events or unique-data ingestion.

Metadata planning can proceed while the first 14-worker principal block runs.
The saved chunk plan records a mandatory first-principal-plan reference and the
status `awaiting-execution-validation`. Execution remains blocked until the
matching `principal-pair0` has a complete accepted checkpoint and its immutable
report freshly revalidates all 14 workers. This check happens before policy,
dataset hashing or child creation. The prior report's evidence is then guarded
throughout execution. Chunk reporting revalidates it again; a deleted or modified
first-block result or byte-proof artifact prevents acceptance.

The private controller uses CPU 82, idle I/O priority, nice 19, and library thread
counts of one. A finite global deadline is checked after source and host guards,
before each child. A worker needs at least 330 seconds remaining; hashing needs
one. Input hashes run in owned bounded children over the six physical inputs,
once before and once after the block. Existing identical replay aliases are
verified. Each child has its own timeout, logs, sampled tree RSS and process-group
cleanup. An external supervisor still bounds the whole controller, including
source verification and any blocked kernel I/O. A deadline is not a guarantee
that arbitrary kernel waits can be interrupted.

Only a contiguous accepted worker prefix may resume after a clean host-boundary
deferral. Failed, interrupted or active checkpoints are rejected before a data
scan. A final postflight failure still requires a new block; it is not silently
resumed or accepted. Source/build/runtime artifacts stay frozen, with the same
bounded selected-runtime closure as the accepted principal study. No binaries
are rebuilt. Accepted outputs must have full occurrence ranges and all 27 sumw
and sumw2 bins for each of the ten histograms, including flows.

Example metadata-only invocation under the ordinary host environment:

```bash
/usr/bin/python -B analyses/AGC/systematics_ht/chunk_driver.py \
  --sustained-plan /absolute/path/SUSTAINED_PLAN.json \
  --principal-plan /absolute/path/PRINCIPAL_PAIR0_PLAN.json \
  --activation-profile /absolute/path/ACTIVATION_PROFILE_V2.json \
  --compiled-controller-profile /absolute/path/COMPILED_WINDOW_ACTIVATION_PROFILE_V1.json \
  --block chunk-pair0 --deadline 10800
```

The emitted plan shows block and full-campaign cost estimates before launch.
After source/plan verification, fresh host gates and successful first-block
acceptance, the explicit run form takes `--plan`, `--readiness`,
`--reviewed-plan-sha256` and `--run`. Controllers must preserve host PATH selection
and leave each backend's accepted environment prefix intact. Do not wrap the
whole controller in the ROOT environment script or preload its process.

`chunk_report.py --driver-plan PLAN.json` is an offline immutable-evidence
reporter. It rechecks all 12 workers, historical input proofs, owned step wall
time/RSS/cleanup, decoder bytes and first-principal evidence. It reports kHz and
paired 500k/1M and 2M/1M ratios separately for each backend and direction; one
pair is not the complete three-pair study. RSS is sampled, not a continuous peak
or PSS measurement. Metadata tests are not actual event or timing acceptance.
