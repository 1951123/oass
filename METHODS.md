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

## RQ4 · Indexed paths

The indexed runs used a B-tree per candidate attribute. OFF multiplies
BitmapAnd child selectivities. ON uses applicable multivariate statistics
to estimate heap fetches. The planner chooses a plan first. True cardinality
plan cost (TCPC) then prices that fixed plan using exact counts with the hook
disabled and no reoptimization. All costs use planner units.

### Four workloads (Tables 9 and 10)

`indexed.json.gz` contains numerical summaries for 10,000 Test occurrences
per dataset and setting. [indexed.py](oass/indexed.py) checks set IDs against
the RQ1 B8 deployments. Use the indexed root measurements here, since these
came from separate planner runs. These inputs do not include individual plans
or the full cost ledger for the original 176 logical cases (160 unique
configurations, 1.6 million measurements, 167,523 distinct pricing keys).

* `primary` has 136 rows (NoExt plus eight reference and eight reversed
  deployments on four datasets with two hook settings). Table 9 uses ON.
  Savings are 100 times one minus the ratio of each mean to the same dataset
  and setting's NoExt mean. Average reference percentages and MALE equally
  across datasets. The 64 `reverse` rows give paired reference versus reverse
  counts. Sum changes over 40,000 pairs per selector and setting.
* `switches` has 68 paired OFF versus ON counts, including NoExt. These
  compare hook settings while holding the deployment fixed.
* `priority` contains 16 matched Train-Min/Train-Max summaries for
  Joint-Greedy and Global-Min sets. For both metrics in Table 10, divide
  the Train-Min test mean by the Train-Max test mean before computing the
  percentage saving. Average four percentages and sum plan switches.
  For paired costs, `wtl` counts lower, equal and higher costs for the
  first order (reference or Train-Min).

### DMV11 training tasks (Table 11)

All three Global-Min B8 treatments used 55 candidates and the same 10,000
sampled Train parents. Root was refit on this sample. Subsets used three
uniformly sampled strict subsets of at least two attribute groups for each
of 8,175 eligible parents. Hybrid weighted the two mean losses equally
under one priority. The primary comparison is Hybrid versus Root.

`task-sample.json.gz` has one record per Test occurrence in occurrence ID
order. Each record contains [truth, Root, Hybrid, Subsets, scopes]. Each
treatment stores [estimated rows, TCPC]. Each scope stores [truth, Root rows,
Hybrid rows, Subsets rows]. Only numerical fields are distributed. Test uses
injection ON and common BitmapAnd candidate subsets, up to three per parent.
For each of 8,226 covered parents average absolute log error over its scopes
before averaging across parents (24,506 scopes total). Floor truths at one.
Root MALE and cost use all 10,000 parents. Costs in tasks.csv are relative
to the separate Root control for savings and paired counts. The concentration
share divides the sum of the largest 100 absolute cost differences by the
total absolute difference. A blank share means no differences.

During subset truth collection, the first 7,294 of 8,714 new COUNT tasks
did not explicitly disable parallel workers. The remaining 1,420 did.
All succeeded on the fixed snapshot. These records support accuracy and
cost analysis only. Changes in selected objects preclude isolating a causal
effect of subset accuracy on cost.
