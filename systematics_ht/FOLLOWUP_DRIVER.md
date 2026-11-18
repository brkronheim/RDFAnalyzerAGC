# Remaining paired-block continuation

`followup_driver.py` prepares metadata by default. It supports only the five
already planned blocks: principal pairs 1 and 2, followed by chunk pairs 0, 1 and
2. The first principal pair remains owned by its existing immutable launcher.
This continuation uses its accepted common factor of 37, 237,778,724 logical
input occurrences per worker, and the same six physical inputs. The remaining
64 workers have a warm-observation processing projection of about 9.0–9.1 hours.
That projection excludes setup, export, source/host guards, byte checks and any
wait for the first block. It is not a guaranteed completion time.

The reviewed per-block limits remain 9,900 seconds for each principal pair and
10,200 seconds for each chunk pair. Their sum is 50,400 seconds. The controller's
64,560-second invocation budget sits within an 18-hour external supervisor limit
of 64,800 seconds plus a 60-second termination grace. The first-queue metadata
wait is explicitly bounded to at most 9,900 seconds. No exact block plan is
mutated to shorten a deadline: a block starts only if its entire reviewed limit
plus a 60-second reserve fits the remaining global budget. A boundary deferral
stops the continuation; it does not repeatedly retry the host gate.

Before any worker or input hash starts, the controller requires the first
`principal-queue-v1/STATE.json` to be complete and accepted. A complete inner
checkpoint while the queue is still reporting remains pending. Acceptance also
requires the exact source capture and root review, the saved report's raw SHA
and full immutable 14-worker revalidation, successful coordinator/reporter
cleanup and current absence of all their recorded owned groups, including the
14 workers and two physical hash children. Historical group IDs are only
checked for absence, never signalled. The current PID namespace must match the
recorded actual host namespace. A failed queue or invalid completed evidence
stops execution immediately.

The source-bound scheduler calls the existing block drivers in its own process;
it does not add another nested coordinator session. Each block retains its owned
worker/hash sessions, signals, logs, deadlines and cleanup. The outer supervisor
must still bound guard callbacks and kernel waits. If a forced controller kill
prevents inner cleanup, the continuation fails and requires an explicit host
post-audit of separate recorded worker groups. Coordinator-group absence alone
does not prove all descendants were cleaned up.

The waiting/controller process should run on CPU 81 at nice 19. It only reads
small first-queue state metadata while that queue is running on CPU 82. The
accepted worker and physical-hash commands themselves explicitly select CPU 82;
this preserves the measured worker assignment without overlapping first-queue
postprocessing. After the full first-queue gate, the continuation records and
changes only its own affinity from exact CPU 81 to exact CPU 82 before calling
the existing drivers, whose controller policy requires that affinity. No parent
or other process affinity changes. Use the ordinary host interpreter and PATH, explicit
`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, and no inherited
`LD_PRELOAD`, `LD_DEBUG` or `RDF_BENCH_ROOT_PHASE_EXE`. Backend environment prefixes
remain unchanged. No shared library is rebuilt.

Planning creates no files or child processes:

```bash
/usr/bin/python -B analyses/AGC/systematics_ht/followup_driver.py \
  --directory /absolute/path/sustained-real-v1 \
  --output /absolute/path/followup-real-v1/campaign
```

After source/plan verification, the explicit run form requires saved `--plan`,
`--readiness`, `--reviewed-plan-sha256` and `--run`; `--wait-first 9900` enables the
bounded metadata wait. The external actual-host wrapper must bind its own exact
sources, PID namespace, interpreter/PATH, environment and absolute wall budget.
The saved plan is metadata preparation, not launch or timing acceptance.

The controller writes `STATE.json` atomically and uses a kernel-held `LOCK` to
reject simultaneous owners. The state contains only a contiguous prefix of
accepted blocks. After each block, its strict report is saved as
`<block>-REPORT.json` and its raw SHA is checkpointed. Restarting a clean boundary
or deferred state revalidates every existing report before continuing the
unaccepted suffix. Failed or active states cannot implicitly resume. A completed
state must have all five accepted reports. Missing or changed reports, inputs,
source/readiness metadata, oracle outputs or first-block evidence fail closed;
there is no failure skip or automatic retry. Each reporter retains the original
processing-clock scopes, full histogram/variance and occurrence coverage gates.

The focused tests use temporary metadata and mocked dispatch only. Their success
does not establish actual worker execution, numerical acceptance or performance.
