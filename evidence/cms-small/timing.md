## Timing

| Backend | Trials | Wall median [min–max], s | Execute median, s | Input kHz, wall | Input kHz, execute | Peak RSS median, MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| RDFAnalyzerCore Python/Numba | 3 | 14.472 [13.251–14.925] | 1.895 | 2.53 | 19.34 | 918 |
| Coffea virtual arrays | 3 | 3.645 [3.593–3.746] | 1.540 | 10.05 | 23.80 | 231 |
| RDFAnalyzerCore C++ | 3 | 1.266 [0.914–1.369] | 0.643 | 28.94 | 57.01 | 535 |
| Bare RDataFrame | 3 | 1.219 [1.215–1.318] | 0.634 | 30.08 | 57.81 | 534 |
