# RDFAnalyzerAGC

RDFAnalyzerAGC implements the IRIS-HEP Analysis Grand Challenge using
RDFAnalyzerCore 1.2. It includes a CMS top-quark-pair analysis, an ATLAS
four-lepton example, and comparison workers in native C++, Python/Numba,
bare RDataFrame, and Coffea. The public reference is
[AGC v2.0.0](https://github.com/iris-hep/analysis-grand-challenge/tree/c37bf595519089fb1f20272721c705a20cd34d24).

## Run the analysis

[Build the Core 1.2 SDK and run the smoke test](docs/REPRODUCING.md).
The smoke test generates its own input and checks event counts, bin contents,
flow bins, and weighted variances across the supported workers. The guide
also shows how to download public files, run the integrated BDT workflow,
and rebuild the CMS fit.

The CMS analysis selects single-lepton events, reconstructs top-quark
candidates, evaluates a BDT, and fills nominal and systematic templates.
Its two regions use different jet and b-tag multiplicities. The same
input and histogram definitions feed the matched worker comparisons.
[Physics definitions](docs/SPECIFICATION.md) · [Integrated BDT](integrated/README.md) ·
[ATLAS workflow](atlas/README.md)

## Benchmarks

The full CMS workload contains 787 files and 940,160,174 events.
It exercises remote input, reconstruction, systematic histogramming, and
the merge and fit. A smaller same-input benchmark isolates the cost of the
native C++, Python/Numba, and Coffea workers on one CPU. The
[benchmark report](docs/CORE_1_2_BENCHMARK.md) records the settings, timings,
and physics checks for each comparison.

The integrated Coffea worker can rank BDT candidates using raw XGBoost
margins. Its default uses probabilities. A validation pass on 36,651 events
compared 143,316 candidate rows with FastForest and found zero winner
differences when both implementations ranked the same feature tensors
by raw margin. [Ranking options](integrated/README.md#coffea-raw-margin-ranking)

[MIT license](LICENSE) · [Upstream notices](NOTICE) · [Citation](CITATION.cff)
