# AGC benchmark with RDFAnalyzerCore 1.2

The CMS Analysis Grand Challenge selects single-lepton events, reconstructs
top-quark pairs, ranks jet assignments with a BDT, and makes nominal and
systematic templates for a fit. The reference is IRIS-HEP AGC v2.0.0 at
`c37bf595519089fb1f20272721c705a20cd34d24`.

## Matched BDT and systematics on two local files

Native Core and Coffea each processed the same 1,371,079 events in three
fresh single-CPU workers, alternating which backend ran first. The jobs
reconstructed candidates, ranked them by BDT probability, and filled
nominal, jet-pT-shifted, and weight-varied templates using the full sample
normalization. All six runs agreed on event counts and 242 weighted
histogram slices, including flows and sumw2.

| Worker | Median wall time | Median worker CPU | Median peak RSS |
| --- | ---: | ---: | ---: |
| Core 1.2 C++ | 18.08 s | 17.58 s | 621 MiB |
| Coffea 2026.9 | 34.08 s | 32.07 s | 892 MiB |

Core used grouped histogram booking and packed, folded model scoring.
Coffea used its matched iterative worker. Both read the same
checksum-verified local files. The times include worker setup, execution,
and output. [Input checksums and all trials](../evidence/core-1.2/local-integrated-bdt.json)

To repeat it, [build and prepare the integrated workflow](REPRODUCING.md#integrated-reconstruction-and-ml).
Use the first and sixth files from the six-file manifest and the complete
nominal top-pair normalization denominator of 276,079,127 events. Run the
integrated comparison with `--backends core coffea --reconstruction
--systematics --book-genweights --strict --native-booking helper
--share-matrix --prune-records --repeats 3 --rotate-order`. Pass
`--native-setting agcHistogramBank=true`, `--native-setting bdtNodeLayout=packed`
and `--native-setting agcFoldScores=true`.

## Matched reconstruction on two local files

The C++, Python/Numba, and Coffea workers processed the same 1,371,079 input
events. Each ran three times as a fresh process on one logical CPU, with
backend order reversed in the second trial. The files were staged and
checksum-verified before timing. All nine trials agreed on the event counts
and 20 weighted histogram slices, including underflow, overflow, and sumw2.

| Worker | Median wall time | Median worker CPU | Median peak RSS |
| --- | ---: | ---: | ---: |
| Core 1.2 C++ | 3.46 s | 3.02 s | 612 MiB |
| Core 1.2 Python/Numba | 10.32 s | 9.22 s | 961 MiB |
| Coffea 2026.9 | 5.56 s | 4.98 s | 411 MiB |

The worker times include graph setup, execution, and output. Python/Numba's
cold setup is included. This comparison tests the reconstruction and
histogram graph on local files. [Input checksums and all trials](../evidence/core-1.2/local-reconstruction.json)

To repeat it, follow the [SDK setup](REPRODUCING.md#build-with-the-public-core-sdk).
Use the first and sixth inputs in [the six-file manifest](../datasets/cms-six.json),
stage them to local disk, and point the manifest at the verified copies.
Run the `agc_compare` command from the [smoke test](REPRODUCING.md#deterministic-smoke-test)
with `--input-list MANIFEST --backends core python coffea --repeats 3`.

## Full CMS analysis

The native Core 1.2 worker processed 940,160,174 events from 787 files in
102 shards. Each source file was accepted once. All shard outputs matched
the previously validated templates, including event counts, signed generator
sums, flows, and sumw2. The merge reproduced all 1,342 weighted histogram
slices across nine sample groups.

The accepted workers used 2.98 CPU-hours. The first 13 shards ran
on the submit host. The remaining 89 ran on 10 Condor hosts with
at most one AGC reader per host. The mixed allocation and retries make the
full run a coverage and production check. The local comparisons above
control the inputs and CPU placement for direct timing comparisons.

The fit scaled the simulated top-quark-pair yield by 0.94510 (0.86595–1.02598), where the
parentheses give the profile-likelihood interval. Its endpoints differed from the reference fit by less than `4e-10`.
The reference templates used
the same file manifest, physics settings, and model folds at Core development
commit `08117ac48ab63f5b2ae21485c8a06dc1f330a3f1`.
[Coverage, timings, and fit receipt](../evidence/core-1.2/full-native.json) · [Full-run instructions](REPRODUCING.md#run-the-full-cms-inventory)
