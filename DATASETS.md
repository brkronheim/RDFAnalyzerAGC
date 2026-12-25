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

## Local checkpoints

| Dataset | Files | Size | Events |
| --- | ---: | ---: | ---: |
| Small nominal top-quark-pair file | 1 | 92.7 MB | 36,651 |
| Nominal top-quark-pair checkpoint | 6 | 15.88 GB | 6,426,452 |
| One file per process and variation | 9 | 22.88 GB | 10,455,719 |

The [nine-file starter manifest](datasets/v2-starter-files.json) covers
nominal top-quark pairs, four alternative samples, single-top s-channel,
t-channel and tW, and W+jets. Around 50 GB of scratch space leaves room for
the nine inputs and ordinary outputs. Stream feature preparation in chunks
for larger inputs.

## Remote access

Use the CERN URLs in the manifests. The six-file manifest includes UNL
alternates for the nominal top-quark-pair files. Keep the expected entry
counts and checksums when changing endpoints. The CERN s-channel copy
contains 632,000 entries, while one UNL copy was observed with 100.

The [full inventory](evidence/remote/cms-v2-inventory.json) records every
source and its full sample normalization. The
[full-run guide](docs/REPRODUCING.md#run-the-full-cms-inventory) uses
XRootD reads directly.

## ATLAS HZZ

The [ATLAS manifest](datasets/atlas-v2-files.json) pins the 12 ATLAS Open Data
files. The [ATLAS workflow](atlas/README.md) describes the selection and
the [reproduction guide](docs/REPRODUCING.md#atlas) shows how to stage them.
