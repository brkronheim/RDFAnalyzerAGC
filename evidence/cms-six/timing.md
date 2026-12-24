## Timing

| Backend | Trials | Wall median [min–max], s | Execute median, s | Input kHz, wall | Input kHz, execute | Peak RSS median, MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Coffea virtual arrays | 3 | 37.339 [27.955–62.803] | 34.769 | 172.11 | 184.83 | 676 |
| RDFAnalyzerCore Python/Numba | 3 | 39.561 [34.469–52.298] | 26.657 | 162.45 | 241.08 | 958 |
| RDFAnalyzerCore C++ | 3 | 19.639 [17.470–23.295] | 19.107 | 327.23 | 336.35 | 579 |
| Bare RDataFrame | 3 | 18.641 [17.826–32.047] | 18.172 | 344.74 | 353.64 | 587 |
