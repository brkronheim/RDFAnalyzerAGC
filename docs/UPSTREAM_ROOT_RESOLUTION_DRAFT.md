# ROOT AGC draft on quantized jet pT and the resolution variation

In the [CMS task-2 helper at ee794644](https://github.com/root-project/analysis-grand-challenge/blob/ee7946440d27a730d67a366ee495ca5c0735a57e/analyses/cms-open-data-ttbar/helpers.h), the jet resolution variation takes a Gaussian quantile from the last three decimal digits of the jet pT. This makes the draw reproducible. Its distribution also depends on how NanoAOD represents pT. For example, on a 1/16 GeV grid the fractional digits repeat every 16 points. Integer pT takes the extreme low quantile once per cycle. The resulting fractional smearing is neither centered nor independent of the input pT.

This reproducer compares the pinned helper with the digit formula on three exactly representable grids. It checks all 4,480 returned float32 factors. It can be run without an input dataset.

```bash
python benchmarks/audit_root_resolution.py \
  --root-checkout "$ROOT_AGC" --formula-check-only
```

The [paired public-data audit](../evidence/remote/published-root-resolution-audit.json) also tests the same eligible jets under both the published ROOT prescription and a deterministic event-and-jet-keyed Gaussian. Above 80 GeV the input has 16 distinct fractional digit values. The measured mean fractional shift is approximately −1.49% for the pT-derived prescription. With the common object and region selections, 4,100 events took a different migration path between the two prescriptions. ROOT assigned 112 fewer events to the 4j1b region and 175 fewer to 4j2b in this audit. The audit reports counts, moments, and digit occupancies by pT and around the 30 GeV selection threshold.

Would an event-and-jet-keyed draw be appropriate for a separately versioned resolution prescription? A key containing the source identity, event identity and original jet index would make the draw independent of pT quantization and worker order. Paired per-jet distributions and region migrations can qualify the change. The current published ROOT benchmark and its output retain the pinned prescription.
