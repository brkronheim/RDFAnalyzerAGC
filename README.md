# RDFAnalyzerAGC

This independent project implements the IRIS-HEP AGC CMS top-quark-pair analysis
and the companion ATLAS four-lepton analysis. It provides reproducible physics
checks, native C++ and Python/Numba examples, and matched measurements with
bare RDataFrame and modern Coffea.
[IRIS-HEP Analysis Grand Challenge](https://agc.readthedocs.io/en/latest/).

The public quickstart uses **RDFAnalyzerCore v1.1.0**. The strict remote
campaign uses the final **v1.1.1 candidate `423daba36b`**. The earlier SDK
qualification tested legacy and strict behavior at `35a9ed598f`. All pin
the upstream **AGC v2.0.0** task.
[Public installation](docs/REPRODUCING.md) ·
[Final SDK and exact remote pins](docs/REMOTE_CAMPAIGN.md) ·
[Earlier cross-release qualification](docs/V111_QUALIFICATION.md).

The 36,651-event CMS checkpoint agrees with the pinned upstream processor
across 20 nominal and systematic slices, including flow bins and sumw2.
The event audit also agrees on which events enter or leave each region, the
reconstructed values, and the analytic weight alternatives. The ATLAS
direct-TTree port uses the common float64 kinematic convention and validates
signed weights. The candidate also regenerated 1,342 matching slices from
nine CMS files covering 10.46 million events and rebuilt the two-region
statistical model. [Physics scope and workflows](docs/SPECIFICATION.md) ·
[Validation evidence](docs/V111_QUALIFICATION.md).

![CMS control-region HT and signal-region trijet mass](evidence/cms-small/physics.png)

## Six-file comparison

Median fresh-process wall time across three interleaved trials on 6,426,452
nominal ttbar events. Each worker used one logical CPU and filled the same
20 histogram slices. [Per-trial data and full timing ranges](evidence/v111/six/timing.md).

| Frontend | Wall time, s | Execute input kHz |
| --- | ---: | ---: |
| Coffea 2026.9.0, virtual arrays | 40.78 | 189.33 |
| Core v1.1.1 Python/Numba, strict | 42.29 | 258.27 |
| Core v1.1.1 C++, legacy | 23.51 | 284.56 |
| Core v1.1.0 C++ | 22.18 | 302.26 |
| Core v1.1.1 C++, strict | 19.97 | 336.59 |
| Bare RDataFrame | 17.14 | 391.55 |

The shared host and overlapping timing ranges limit the precision of the
Core version comparison. Cold Python/Numba took longer end to end than
Coffea and used 960 MiB median peak RSS versus 687 MiB. Its backend event
processing was faster. [Scope, integrated BDT, and startup results](docs/V111_QUALIFICATION.md#performance).

## Remote XRootD and published implementations

The final Core v1.1.1 candidate passed the strict CMS and ATLAS checkpoints.
Core strict C++ processed the full official CMS inventory over XRootD.
It covered 787 files and 940,160,174 entries, regenerated 1,342 histogram
slices, and fit `ttbar_norm = 0.94516 ± 0.07806`. The strict external
comparison passed 97 of 114 deterministic templates. A direct
RDataFrame control completed the same workload and matched all 23,760
shard-level slices. Matched Coffea processed the same inventory and
agreed on all reconstruction slices.
Its integrated BDT templates differ in 27 shards, with reproduced cases
of model-score rounding changing the winning candidate. On the nine-sample
remote checkpoint, the matched implementations agreed on all 1,342
slices per backend and rebuilt the common fit. The published Coffea processor and published
Dask-Awkward analysis each matched 114 deterministic upstream templates
on the nine-sample checkpoint. Both published Coffea routes completed the full inventory. They match
all 114 deterministic templates against each other and each passes 98
against the archive. The published ROOT reconstruction completed the
full inventory through a resumable recovery. Its 124 templates include selection and arithmetic
differences, and its strict comparison passed 37 of 114 deterministic
templates.

The controlled six-file XRootD comparison had medians of 86.42 s for
strict C++, 93.79 s for bare RDF, 122.20 s for strict Python/Numba, and
176.23 s for matched Coffea. These are two trials per worker on a shared
host. The [remote campaign report](docs/REMOTE_CAMPAIGN.md) includes the
source-range receipts, the separate 242-slice FastForest comparison,
and a published virtual-array versus Dask-Awkward reconstruction trial
with each backend's resolution draws.

## Remote execution follow-up

On the same 30.3-million-event subset across all nine CMS groups and eight
logical CPUs, native Core and direct RDF took 66.71 s and 68.95 s for
reconstruction with standard systematics. With integrated BDT inference,
they took 126.11 s and 121.98 s. Standard ROOT basket prefetch plus asynchronous
next-file opening had the lowest elapsed time in the three-file CERN
transport comparison. Persistent strict Python/Numba reduced its own
27-file elapsed time from 250.59 s to 158.15 s and matched the native outputs.
The resumed eight-CPU Python run also covered all **787 files and
940,160,174 events** in **38 min 43 s** to validated output. It matched all
1,342 merged native histogram slices and rebuilt the common
statistical fit. The run's interrupted intervals limit its CPU accounting.
[Methods, per-trial measurements, XrdAdaptor latency tests and numerical follow-up](docs/PERFORMANCE_CAMPAIGN.md).

## RDFAnalyzerCore 1.2 performance evidence

The matched full-inventory Core comparison covers 787 files and 940,160,174
entries. The qualified native worker used 11.79% less CPU than the frozen
v1.1.1 development control. The release summary records the exact Core
revisions, the analysis overlays, and the timing and physics boundaries.
The integrated Coffea worker also includes opt-in XGBoost raw-margin ranking,
with probability ranking as the default. The separate 27-shard audit compared
795,046,788 candidate rows and found zero FastForest/XGBoost winner differences
on identical features under first-maximum tie breaking.
[Core 1.2 benchmark summary](https://github.com/brkronheim/RDFAnalyzerCore/blob/v1.2.0/docs/performance/AGC.md) ·
[Coffea raw-margin reproduction](integrated/README.md#coffea-raw-margin-ranking)

## Try or adapt the analysis

After [building the public SDK and setting up the runner](docs/REPRODUCING.md#build-with-the-public-core-sdk),
run the [deterministic smoke test](docs/REPRODUCING.md#deterministic-smoke-test)
from the repository root. It generates its own input and compares all four workers.

```bash
agc_compare --synthetic-events 1200 --repeats 1 --output "$AGC_WORK/smoke"
```

- [Read the native C++ graph](src/analysis.cc) and [Python/Numba graph](python/analysis.py)
- [Explore the integrated BDT implementation](integrated/README.md), the
  [ATLAS workflow](atlas/README.md), and [strict histogram authoring](docs/V111_AUTHORING.md)
- [Regenerate nine CMS samples and fit the shared model](docs/REPRODUCING.md#nine-sample-run-and-fit)

The [release assessment](docs/RELEASE.md) records the publication checks
and the status of independent full-inventory comparisons. Multi-node
scaling remains future work. The repository includes the
[MIT license](LICENSE), [upstream notices](NOTICE), and [citation file](CITATION.cff).
