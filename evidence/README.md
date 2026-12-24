# Release evidence

- [CMS small](cms-small/) contains the same-file trial measurements, physics
  and timing figures, and per-bin comparison with the pinned reference.
- [CMS six-file](cms-six/) contains 12 full-worker trials on 6,426,452
  inputs, their internal parity checks and figures.
- [CMS integrated](cms-integrated/validation.json) records the Core v1.1.0
  row-level and histogram validation on the small file. The row audit is
  a physics checkpoint.
- [CMS nine-sample](cms-nine/) contains the fit, upstream template
  comparison, explained precision discrepancy and a reproducible pyhf
  workspace. These use the November source campaign's exports.
- [ATLAS](atlas/) records the fresh SDK physics validation and bins from
  the common-precision upstream oracle.

The [historical systematic trials](historical-integrated/systematic-trials.json)
retain background campaign measurements for four modes; they used development
builds and repeated reads of the same physical sample.

Input files, model binaries, local worker logs and frozen runtime directories
are generated or downloaded by the [reproduction guide](../docs/REPRODUCING.md).
