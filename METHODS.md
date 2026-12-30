# Reproducing the analysis

## Provenance

The bundled inputs are a versioned numerical extract of the paper's experiments
on the [AreCEL](https://github.com/sfu-db/AreCELearnedYet/tree/aa52da7768023270bad884232972e0b77ec6534a) workloads. Each
dataset contributes 100,000 Train and 10,000 Test occurrences. Repeated queries
retain separate IDs. The unindexed study used an instrumented PostgreSQL 16.14
build, fixed ANALYZE samples, target 100, serial planning and no indexes.
The candidate universe covers co-occurring column pairs. Census13, Forest10,
DMV11 and Power7 have 78, 45, 55 and 21 candidates respectively. Forest10
retains 25 candidates without a materialized MCV payload.

All numerical inputs used by the analysis are local to this checkout. The
commit and [digest manifest](inputs/SHA256SUMS) identify this release.
The pinned Python dependencies run the analysis. The original benchmark
environment is recorded separately in the timing input.

## Input dictionary

Files under `inputs/` with the suffix `.json.gz` contain one gzip-compressed
JSON value. Read them with `oass.study.read(name)` using the stem.

| Stem | Contents |
| --- | --- |
| columns | Stable candidate ID to two attribute names. Use this map as names can contain underscores. |
| train | Frozen round-level candidate losses, baseline rankings and selected groups. |
| deployments | Ordered object IDs, set and physical identities, arm roles and reference checks for every RQ1 arm. |
| census13, forest10, dmv11, power7 | Test ID to [truth, raw baseline rows, relation tuples, base selectivity, eligible coefficients]. Each coefficient is [simple selectivity, MCV selectivity]. Coverage is restricted to the RQ2 sets. |
| dataset-plans | For each dataset, physical configuration ID to measured root Plan Rows in lexicographic Test ID order. |
| sets | The 47 RQ2 sets and published Test totals used as validation targets. |
| orders | Measured MALE, replay agreement counts, order roles and changed-row counts by physical order. |
| timing | Natural stops, ablations, force-add depth records and benchmark environment. |
| selection-checks, ablation | Trial scores from timed runs, including the witnesses for the three exact algorithms in the ablation. |

`preparation.json` captures acquisition counts, elapsed seconds, sample digests,
eligibility and three independent coefficient load measurements per dataset.
The singletons and baselines required 6,728,725 Train EXPLAIN calls.

## RQ1 · Accuracy

[study.py](oass/study.py) checks strict-improvement greedy choices using
the recorded Train score vector at each step. Ties retain the first minimum
in the stored candidate order. For CORDS and StatAdvisor-style it checks the
recorded ranking prefixes and selected groups. Each budget is a cap.
The order in deployments is frozen separately from selection membership.

For each Test occurrence let y be the truth floored at one and p the planner
row estimate. Q-error is max(p/y, y/p). MALE is the mean natural log of
Q-error. Percentiles use linear interpolation. We recompute these metrics
from all 194 measured configurations before mapping the results to the 256
budget arms, eight reference arms and 64 Joint-Greedy diagnostics. Changes
versus NoExt use 2,560,000 logical budget-arm cells as their denominator.

## RQ2 · Shared priorities

[replay.py](oass/replay.py) groups occurrences by eligible selected objects.
For each maximal matching it divides the base selectivity by the corresponding
simple selectivities and multiplies by the MCV selectivities in stable ID
order. It preserves zero MCV selectivity. Final rows are rounded to nearest
with ties to even and floored at one. Local bounds reduce losses per occurrence
before summing. Shared objectives sum losses under a common priority before
taking the extremum. Uniform means weight orientations by their counts of
linear extensions. The weights must sum to k! for each set.

The analysis covers 850,116 orders through acyclic orientations.
[bounds.py](oass/bounds.py) independently searches for both extrema with
group bounds. Tests also compare against small exhaustive instances.
The physical order population comprises 4,876 frozen orders plus 55 additional
required orders and 40 additional extremal witnesses. Each has 10,000 observations.
The distribution over physical orders is not used to estimate the uniform mean.
The script verifies per-order MALE and changed-row counts. The Replay table
aggregates recorded agreement counts. The 49.71 million individual physical
RQ2 rows are not redistributed.

## RQ3 · Computation

The selection benchmark used an Intel Core i7-14650HX guest, Python 3.12.3
and NumPy 2.5.4. Numerical libraries were restricted to one thread. The
delivery table uses the median of three rotating runs including the shared
Joint-Greedy prefix and any required reordering. Preprocessing and loading
are separate. The ablation reports medians of paired ratios of complete
selection times. The forced-depth study disables early stopping through B12.
Its 120-second per-round limit produces right-censored observations.
No unattempted depth is counted as a completed round.

For example, inspect one depth trajectory with:

```sh
python3 - <<'PY'
from oass.study import read
track = read("timing")["tracks"]["census13/global_min_group_bound"]
for trial in track["repeats"]:
    print([(r["depth"], r["status"], round(r["round_seconds"], 3))
           for r in trial["depths"]])
PY
```

## RQ4 · Three-table Join execution

The only Join measurement source is the archived three-table shared-B8 study
at research source commit `316d55d5417240b77ca5f1038801931238998ae5`.
`join-provenance.json.gz` lists source-relative filenames and their digests for
traceability; reproduction never fetches them. The measurement engine is
PostgreSQL 16.14 revision `f2555611449524e8ccf357308317b212ce816653`.

The lossless split has `registration` (11,591,877 rows, five filter attributes),
`geography` (1,775 distinct rows, two attributes), and `registration_status`
(4,309 distinct rows, four attributes). Two dimension primary keys and the
fact's `geo_id` and `status_id` foreign-key indexes support the joins. The
fact has a fixed 30,000-row ANALYZE sample; dimensions use their complete
contents. Bitmap injection, What-if and intra-query parallelism were disabled.

The original 100,000 Train occurrences produce 250,878 equally weighted,
nonempty table-local filter tasks (68,481 distinct local SQLs). Duplicates and
single-attribute tasks remain in the denominator. Pairwise MCV candidates
number 10/1/6 across the three tables; all 17 have payloads. Target is 100
and the object-count cap is eight **shared across tables**, without table quotas.
Training supervises base filters, not join truth, runtime or plan cost.

Eight selection methods were trained. Only Nominal and Global-Min sets enter
this predeclared execution comparison. Nominal allocates 5/0/3 objects;
Global-Min allocates 7/0/1. The arm map is:

| Arms | Set | Shared priority |
|---|---|---|
| NoExt | empty | ordinary statistics only |
| A / B | Nominal | Canonical / exact Train-Min for that set |
| C / D | Global-Min | Canonical / exact Train-Min for that set |
| R1–R8 | same Global-Min set | eight independent uniform shuffles, with replacement |

Only within-table relative priority matters. Duplicate or equivalent draws
retain their original weight 1/8; they are not resampled. Inner exactness for
one set is not global optimality of outer greedy selection.

### Public input fields

All five files are ordinary gzip JSON read by `oass.study.read`:

- `join-design`: candidate IDs/columns, global orders and table projections,
  fixed seeds, engine/source revisions, and 512 frozen sample IDs with
  stratum, N_h, n_h and inverse-inclusion weight. No protocol paths or SQL.
- `join-census`: occurrence ID → final truth and 13 arms. Each arm holds
  each table's `[Plan Rows, truth, nonempty_filter]`, final Join Plan Rows,
  and full ordered physical-plan identity hash. All 130,000 cells are present.
- `join-timing`: 512 occurrences ×13 arms with all three server Execution Time
  values in milliseconds, recorded status counts and plan identity hash.
  The four successful statuses represent one COUNT warmup and three executions;
  warmup durations do not enter the execution medians.
- `join-case`: query `001510` C/D deployments, original OID-to-candidate mapping,
  payload hashes and selected MCV events; natural and all three measured trees
  retain only operator, parent relationship, relation/index, Plan Rows, Actual
  Rows and Actual Loops. Predicates and value-bearing fields are removed.
- `join-provenance`: source commit and input hashes, with relative filenames.

### Recalculation

`oass/join.py` adapts the paper's original derivation. It never reads expected
outputs. Base MALE averages 25,123 nonempty filters; final Join MALE averages
10,000 occurrences. Both use `abs(log(max(1, estimate)/max(1, truth)))`.
The COUNT Aggregate output is not used as Join cardinality, and parameterized
per-loop scan estimates are not substituted for full base-filter estimates.

Recompute the plan-change stratum from all 13 hashes: 801 changed and 9,199
unchanged occurrences. The frozen sample is 128 and 384, respectively.
For each occurrence/arm take the median of three recorded execution times,
then sum with weights N_h/n_h. These are workload-total estimates, not full
Test runtime measurements. Random averages the eight order-level metrics.

For paired differences y=B−A (seconds), estimate `sum_h N_h mean(y_h)`.
Its design-based variance is `sum_h N_h (N_h−n_h) s_h²/n_h`; report the
normal interval ±1.96 standard errors. All 512×13 pairs are complete.
The interval concerns query sampling with finite-population correction, not
cross-host variation or the uncertainty of resampling the eight orders.

Risk uses only P={C,D,R1,…,R8}. For each query m is the smallest median in P.
Compute D's indicator `T_D>2m` minus the mean of eight random indicators, and
apply the same paired stratified calculation in percentage-point units.
A, B and NoExt never enter m. This per-query minimum is not deployable as
one shared priority.

For concentration, rank the sampled occurrences by weighted C−D savings.
Divide top-k savings by the **net** sum, including regressions. For omission
checks retain original N_h and replace weights by N_h/(n_h−k_h), separately
for each stratum; these are sample sensitivity checks, not new measurements.

`oass/join_figure.py` uses the execution whose time equals each arm's median.
It resolves MCV events through deployment OIDs, checks recorded payload equality,
and preserves ordered outer/inner inputs. Materialize shares its child's box;
its loop count includes the first execution. Only COUNT is omitted. This
rebuilds Figure 5 from counters and structure, without publishing predicates.
