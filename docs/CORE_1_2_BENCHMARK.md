# AGC benchmark with RDFAnalyzerCore 1.2

The CMS Analysis Grand Challenge selects single-lepton events, reconstructs
top-quark pairs, ranks jet assignments with a BDT, and makes nominal and
systematic templates for a fit. The reference is IRIS-HEP AGC v2.0.0 at
`c37bf595519089fb1f20272721c705a20cd34d24`.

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
