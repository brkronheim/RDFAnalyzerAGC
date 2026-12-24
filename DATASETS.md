# CMS Analysis Grand Challenge datasets

The active reference is v2.0.0, commit
`c37bf595519089fb1f20272721c705a20cd34d24`. The
[pinned inventory](https://github.com/iris-hep/analysis-grand-challenge/blob/c37bf595519089fb1f20272721c705a20cd34d24/analyses/cms-open-data-ttbar/nanoaod_inputs.json)
contains 787 files and advertises 940,160,174 events across nine process/variation
samples. The upstream notebook quotes 1.78 TB for the full set.

The [92.7 MB CMS checkpoint](datasets/cms-small.json) and the [15.88 GB
six-file checkpoint](datasets/cms-six.json) now record exact file hashes
and entry counts. The [reproduction guide](docs/REPRODUCING.md) shows
how to stage them and run the four workers.

## Manageable starting points

These sizes and event counts were checked against remote ROOT metadata on
2026-11-04. GB means decimal GB. Only metadata was read; full basket/checksum
validation and complete event processing were not performed.

| Dataset | Files | Input GB | Events | Purpose |
|---|---:|---:|---:|---|
| First normal nominal ttbar file | 1 | 3.30 | 1,334,428 | Single-file throughput |
| First five nominal ttbar files | 5 | 15.78 | 6,389,801 | Multi-file throughput and local/remote comparison |
| Six local nominal ttbar files | 6 | 15.88 | 6,426,452 | Implemented local/CERN campaign |
| One file per process/variation sample | 9 | 22.88 | 10,455,719 | Wider physics/systematic coverage |

The nine-file set includes nominal ttbar and its four alternative samples,
single-top s-channel, t-channel and tW, plus W+jets. It is the standard upstream
`N_FILES_MAX_PER_SAMPLE=1` selection. All nine CERN copies have the expected
entry counts. The five nominal ttbar files were checked at UNL.

The machine-readable [starter manifest](datasets/v2-starter-files.json) contains
complete URLs, individual byte sizes and expected/observed counts. The
probe evidence (local artifact `results/20261104-dataset-probes/`) preserves endpoint/stat/header
and ROOT metadata observations.

The six-file nominal benchmark and the nine-sample normalized run target
different contracts. The former measures the matched 20-slice benchmark,
while the latter carries the full starter-sample composition and integrated ML
with a specified deterministic resolution model. Around 50 GB of local space gives useful headroom for the
22.88-GB input set, ordinary outputs and caches. ML materialization needs a
separate memory/disk budget; it should be streamed in chunks.

## Remote access and local copying

The verified CERN prefix is:

```text
root://eospublic.cern.ch//eos/opendata/cms/upload/agc/1.0.0/
```

The original UNL prefix also works for the five checked ttbar files:

```text
root://xrootd-local.unl.edu:1094//store/user/AGC/nanoAOD/
```

The nominal ttbar first file was statted successfully at both endpoints. The
legacy `red-xcache1.unl.edu` endpoint timed out in an 18-second probe from this
host; its availability elsewhere was not established.

An actual input inconsistency was found: UNL's first s-channel file contains
100 entries in 2,490,229 bytes, despite the manifest advertising 632,000. CERN's
copy contains all 632,000 entries and occupies 1,199,730,902 bytes. Use the CERN
URL supplied for that sample. Do not silently treat these copies as identical
when normalizing yields or checking reference histograms.

To copy one of the verified sets locally, choose the set name and destination
in this example, running from the RDFAnalyzerCore checkout root:

```python
import json
from pathlib import Path
import subprocess
from urllib.parse import urlsplit

manifest = json.loads(Path("analyses/AGC/datasets/v2-starter-files.json").read_text())
files = manifest["datasets"]["one-file-per-sample"]["files"]
destination = Path("/your/local/agc")
destination.mkdir(parents=True, exist_ok=True)
for item in files:
    target = destination / Path(urlsplit(item["url"]).path).name
    subprocess.run(["xrdcp", "--continue", item["url"], str(target)], check=True)
```

This downloads 22.88 GB for the nine-file selection. Use `ttbar-first-file` or
`ttbar-first-five` for the smaller selections. No datasets were downloaded as
part of these metadata checks.

## Larger upstream tiers

The upstream notebook advertises the following tiers, using a per-sample limit,
not a limit on total files:

| Files per sample limit | Actual files | Advertised size | Advertised events |
|---|---:|---:|---:|
| 2 | 18 | 42.8 GB | 19,497,435 |
| 5 | 43 | 105 GB | 47,996,231 |
| 10 | 79 | 200 GB | 90,546,458 |
| 20 | 140 | 359 GB | 163,123,242 |
| All | 787 | 1.78 TB | 940,160,174 |

Those larger tiers have not been remotely validated file by file here. The
counts come from the pinned inventory; size estimates come from the
[reference notebook](https://agc.readthedocs.io/en/latest/cms-open-data-ttbar/ttbar_analysis_pipeline.html).
They are suitable later scaling targets, with remote reads avoiding a full
local copy.

## Additional comparisons

1. Integrated ML feature construction, core scoring, winning-candidate selection
   and20 ML histograms are now implemented and validated on the six files.
   See [integrated benchmark](integrated/README.md); original32 parity is separate.
2. Integrated ttbar normalization, keyed resolution, pT scale and correctionlib
   weights are now validated. Alternative generator/shower/scale samples,
   full W+jets mixture and production calibration coverage remain.
3. The upstream4.1/15/25/50 branch recipes are implemented as validated
   payload-reduction scans. They consume every requested element, include
   reduction overhead and report actual read bytes; recipe labels are not
   measured fractions or zero-compute I/O claims.
4. Compare local versus XRootD input, file transitions, matched CPU/thread/worker
   budgets, chunk sizes and distributed reduction, with correctness checks.
5. The sibling ATLAS H-to-ZZ-to-four-lepton analysis now has a validated
   [direct-processing port](atlas/README.md). ServiceX extraction and fitting
   remain separate comparisons. RNTuple studies are a separate AGC-related direction and
   would require checking the framework's TTree/TChain-based input path first.

The comparison harness now accepts a single local path or `root://` URL, or
`--input-list` pointing to a JSON file list. All four backends process the same
ordered files. Earlier equal-budget IMT/Futures scans and new local disjoint-range/retry
workers extend the one-thread integrated reference; distributed services remain
a separate test. See [the campaign plan](BENCHMARK_PLAN.md)
for runnable local/CERN commands, copy/checksum checks and the ATLAS port plan.

The twelve pinned ATLAS HZZ inputs total 302.33 MB and 943,430 entries. The user's
copies in the local ATLAS input directory match the independent reference
copies byte for byte; all frontends pass the common-precision upstream oracle.
See checksums (local artifact `results/20261104-atlas-input-validation.json`) and
[ATLAS results](atlas/README.md). These paths are NFS, not local disk. Their
original endpoint is UNL; a CERN mirror has not been established. No further
copy is needed for the current ATLAS or six-file ttbar comparisons.

CMS canonical ML preparation is now chunked. The full six-file set produces
136,365 selected events and 7,587,132 permutation rows in 75.35 s with about
596 MiB peak preparation RSS. The feature TTree is about 156 MiB and reference
NPZ about 146 MiB. These are untimed preparation artifacts, separate from the
inference benchmark; they do not establish RDF feature-construction throughput.
See [ML instructions](ML_BENCHMARK.md).
