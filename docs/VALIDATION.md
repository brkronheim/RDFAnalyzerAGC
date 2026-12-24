# Validation results

## CMS histogram subset against the pinned processor

The comparator executes the hash-checked `TtbarAnalysis` class from IRIS-HEP
v2.0.0 on the same 36,651-event nominal ttbar file. It compares the two
regions for the nominal, jet scale-up and eight b-tag-weight slices. The
upstream sample normalization is divided out of sumw and squared out of sumw2.
The helper uses the original upstream arithmetic and correctionlib.
[Binned report and upstream histograms](../evidence/cms-small/upstream-validation.json).

| Count | Nominal | Jet scale-up |
| --- | ---: | ---: |
| Input | 36,651 | 36,651 |
| Exactly one selected lepton | 3,017 | 3,017 |
| Exactly one lepton and at least four selected jets | 1,211 | 1,255 |
| 4j1b | 322 | 330 |
| 4j2b | 831 | 867 |

All 12 workers pass input/region counts, the full histogram inventory,
540 storage bins per worker including flows, and their 540 variances.
The maximum absolute upstream difference is about 1.6e-13 for sumw and
3.0e-13 for sumw2. The event-level oracle finds 15 entries migrating
from outside to 4j1b, 29 from outside to 4j2b, and seven from 4j1b to 4j2b.
The JSON also records input lepton/jet/tag multiplicities and raw genWeight
sum and sum of squares, both 36,651. The migration matrix and multiplicities
are auxiliary oracle diagnostics. This benchmark's timed frontends emit
the region efficiencies and templates, which are the quantities checked
against every worker.

The 6,426,452-event comparison repeats the same 20-slice checks across
all 12 workers and one RDF loop per native graph. It has 61,260/63,830
events in 4j1b and 136,365/142,937 in 4j2b for nominal/scale-up. Its
released trial records establish agreement among the matched implementations
on that dataset. [Six-file evidence](../evidence/cms-six/measurements.json).

## Integrated reconstruction and BDT

On the small public file using Core v1.1.0, C++, Python/Numba and
Coffea/XGBoost agree on all 242 histogram slices, their variances
and the per-variation counts. The row audit compares 47,004 nominal,
50,004 scale-up and 46,308 keyed-resolution permutation rows. Feature
values are identical, the maximum FastForest versus XGBoost score difference
is 5.96e-8, and there are zero changed winning candidates in all three states.
All three apply the opposite-parity model. A local two-worker Dask replay
validated range coverage, exactly-once histogram reduction and one retry per
frontend. [Partition validation](../evidence/cms-integrated/local-dask-validation.json).
[Row audit and counts](../evidence/cms-integrated/validation.json).

The historical six-file standalone inference exercise used 136,365 events
and 7,587,132 canonical feature rows. The integrated precision audit found
one changed winning candidate when comparing the common64 calculation
with the upstream original32 view across its larger sample. Floating-point
migration or scoring ties are inspected at row level.
[Integrated contract](../integrated/README.md) · [Standalone inference](../ML_BENCHMARK.md).

## Nine samples, published templates and fit

The 10,455,719-event nine-sample exports come from the recorded November
comparison. The fit and comparison were rerun from all three exports with the
pinned upstream configuration and a common cabinetry 0.6.0, pyhf 0.7.6 and
Minuit environment. This preserves the original-sample identities and all
input variations through the fit adapter.

The upstream [one-file-per-sample publication](https://github.com/iris-hep/analysis-grand-challenge/blob/c37bf595519089fb1f20272721c705a20cd34d24/analyses/cms-open-data-ttbar/reference/histos_1_file_per_process.json)
supplies the complete inventory of 124 histograms, including pseudodata.
Of 114 deterministic templates, 113 agree per bin at the strict tolerance
in each frontend. Ten resolution templates use different random draws
and are outside strict equality. The published JSON records contents.
Sumw2 agreement on these exports is checked across the local workers.
[Machine-readable template and workspace validation](../evidence/cms-nine/validation.json).

The remaining deterministic template is `4j2b_ttbar_scaledown`.
The same nominal scale-down input entry 253,133 yields 370.0 GeV in
the upstream float32 reconstruction and 369.99998990325406 GeV in common64.
This moves a weight of 1.943941185 between the adjacent [350, 370) and
[370, 390) bins and preserves the integral. The public file scan checks all
1,268,248 entries and observes exactly one crossing of that boundary.
The strict bin report retains the failure. The upstream validator's
adjacent-bin conservation policy accepts these templates.
[Public file and mass edge audit](../evidence/cms-nine/mass-edge.json).

The [workspace](../evidence/cms-nine/workspace.json) has two 11-bin channels,
five prediction samples and 34 fit parameters, including the signal
normalization. C++ and Python export identical workspaces. The Coffea
workspace matches their numeric payload at histogram tolerance, with a
maximum absolute difference of 1.47e-9. Both fit results round to 0.976 ± 0.105 at three decimals. Keep the full differences for optimizer comparisons.
The largest Coffea-to-C++ nuisance uncertainty shift is 0.00153.

| Template producer | Fitted ttbar normalization | Uncertainty |
| --- | ---: | ---: |
| C++ | 0.975737 | 0.105354 |
| Python/Numba | 0.975737 | 0.105354 |
| Coffea | 0.975738 | 0.105183 |

This is a common-model parity exercise with generated pseudodata. The public reference provides template contents. An external reference workspace
and fitted parameter covariance remain open validation inputs.

## ATLAS HZZ and additional controls

The fresh Core v1.1.0 SDK run checked all twelve public-file digests. All four
frontends match the pinned direct-TTree oracle under the common float64
kinematic convention and original weight precision. The comparison covers
943,430 input events, 889,079 selected events, 56,263 negatively weighted MC
events after selection, and 60 sample/category histograms with all flows
and variances. The archived original32 check has bin differences in 24
histogram slices. [Release validation](../evidence/atlas/validation.json) ·
[Original analyses and arithmetic audit](../atlas/README.md).

The minimum-HT comparisons also cover generator-weight and sign sums,
histograms and selected counts. The HT-only systematic controls add an
exact deterministic edge fixture, finite six-file coverage and reselected
acceptance checks. See [minimum HT](../simple/README.md) and
[HT systematic correctness](../systematics_ht/LOCAL_CORRECTNESS.md).

## Numerical criteria

Counts and slice inventories must match exactly. Each bin, including flows,
requires `abs(candidate - reference) <= 1e-8 + 1e-10 * abs(reference)` for
sumw and sumw2. This allows last-bit differences from summing positive or
signed floating-point weights in different orders while resolving the
one-event migrations observed in these samples. Axis edges are compared at
1e-12 GeV absolute to allow the regular histogram transform's floating-point
representation. The published measurements use the same bin criteria as the
fixture checks. Row validation checks feature and score differences as well
as the actual argmax decisions. Fit differences are reported independently
from the histogram and workspace checks. The tolerances apply to these
specified samples and arithmetic, with cancellation-sensitive signed samples
requiring separate checks as used in the ATLAS study.
