## Timing

| Backend | Trials | Wall median [min–max], s | Execute median, s | Input kHz, wall | Input kHz, execute | Peak RSS median, MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Coffea virtual arrays | 3 | 40.777 [40.340–43.522] | 33.943 | 157.60 | 189.33 | 687 |
| Core Python/Numba strict | 3 | 42.289 [41.659–45.554] | 24.883 | 151.97 | 258.27 | 960 |
| Core C++ legacy | 3 | 23.513 [17.683–24.392] | 22.584 | 273.31 | 284.56 | 581 |
| Core 1.1.0 C++ | 3 | 22.179 [20.388–23.233] | 21.261 | 289.75 | 302.26 | 585 |
| Core C++ strict | 3 | 19.968 [18.316–20.052] | 19.093 | 321.84 | 336.59 | 580 |
| Bare RDataFrame | 3 | 17.136 [16.818–22.277] | 16.413 | 375.02 | 391.55 | 590 |
