# Reproducing the analysis

## Provenance

The bundled inputs are a versioned numerical extract of the paper's experiments
on the [AreCEL](https://github.com/sfu-db/AreCELearnedYet/tree/aa52da7768023270bad884232972e0b77ec6534a) workloads. Each
dataset contributes 100,000 Train and 10,000 Test occurrences. Repeated queries
retain separate IDs. The collection used an instrumented PostgreSQL 16.14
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
