# Integrated BDT benchmark

The worker reads CMS NanoAOD and selects events with one lepton, at least
four jets, and at least two b tags. It builds the ordered jet assignments
from up to six selected jets, evaluates 20 features, scores each candidate
with the opposite event-parity model fold, and fills the feature
distributions for the winning assignment. Core and Coffea use the same
pinned AGC v2.0.0 model files.

The nominal worker uses unit weights. The systematic run uses sample
normalization, two jet-pT shifts, and eight correctionlib weight variations
for the nominal top-quark-pair sample. Kinematic shifts can change which
events pass the selection. Weight-only shifts reuse the nominal features
and model scores.

## Precision and ranking

Selection uses the original float32 inputs. The matched arithmetic
promotes the selected four-vector inputs to float64 for reconstruction and
stores features and scores as float32. Ranking uses the first maximum in
the original candidate order. On the 36,651-event common-precision
checkpoint, the C++ and Python feature matrices matched Coffea bit for bit
for all 47,004 nominal candidates. Repeating the comparison with the
upstream float32 reconstruction can move a feature across a trained tree's
split threshold, so arithmetic choice is part of the workload.

Coffea uses XGBoost probabilities by default. Pass `--raw-ranking` to
`integrated/coffea_analysis.py` to rank by the raw margin while still
writing probabilities in the optional row audit. For a same-feature
FastForest comparison, build the probe from Core's
`docs/performance/agc_fastforest_raw_replay.cc`, set
`AGC_RAW_FOREST_PROBE` to that library, and add `--audit-fastforest`.
Supply the matching XGBoost JSON and FastForest text models for both
folds. The output gives the number of compared rows and different winners
for each shape. In the local 143,316-row audit, the two evaluators selected
the same winner in every event.

Use `integrated/audit_precision.py` to identify changes in saved audit
rows when repeating the comparison with `--audit-original-precision`.

## Run and verify

Follow the [integrated workflow](../docs/REPRODUCING.md#integrated-reconstruction-and-ml)
to build the 1.2 SDK, prepare the public inputs, export the model folds,
and run the native and Coffea workers. The comparison freezes the checked
inputs, executable, analysis sources, and model files. It includes graph
setup and execution in the worker time. Use `--audit-rows` for a separate
validation run that records the candidate features and scores.
