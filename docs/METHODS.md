# Methods and numerical inputs

## Scope

The artifact covers Census13, Forest10, DMV11 and Power7 from
[AreCEL](https://github.com/sfu-db/AreCELearnedYet/tree/aa52da7768023270bad884232972e0b77ec6534a):
100,000 Train and 10,000 Test occurrences per dataset, including duplicates.
The unindexed cardinality study uses PostgreSQL 16.14, exact restored ANALYZE
samples, two-column MCV objects with target 100 and serial planning. Candidate
counts are 78/45/55/21; Forest10 retains 25 objects without MCV payload.

Quick recomputes archived numerical results without benchmark values. Full
reconstructs values from user-supplied upstream inputs and performs new
measurements. Quick's recorded Replay agreements are not a new execution of
PostgreSQL or an independent recertification of raw diagnostics.

## Quick input dictionary

Gzip JSON files are read by `oass.study.read(stem)`; `inputs/SHA256SUMS`
checks their bytes. Expected outputs are never calculation inputs.

| Stem | Content |
|---|---|
| columns | Stable candidate IDs and attribute pairs |
| train | Train candidate loss vectors, baseline rankings and selected groups |
| deployments | Set, insertion/deployment identities, logical arm roles and summary checks |
| dataset-plans | Per-occurrence Q-error and opaque Plan Rows equality classes, by physical configuration |
| census13, forest10, dmv11, power7 | For each fixed set and eligibility group, per-occurrence maximal-matching losses and opaque row equality classes |
| sets | The 47 RQ2 selected sets |
| orders | Measured MALE, order roles, recorded Replay agreement counts and row-change counts |
| coverage | Logical, physical and Replay denominators |
| timing | Three-repeat durations, stops and forced-depth censoring |
| selection-checks, ablation | Recorded trial scores and exact-order witnesses from timed searches |
| join-design | Candidate identities, priorities, table projections and frozen stratified sample |
| join-census | Per-table/final-join log errors, fact estimates and physical plan hashes |
| join-timing | Three execution measurements per query/arm, completion and plan checks |
| join-case | Predicate-free ordered plan nodes, rows/loops and observed MCV identity mappings |

No raw truths, SQL literals, sample attribute values or actual MCV payloads are
bundled. Equality classes preserve only within-occurrence comparisons. Full
measurements retain their complete raw responses locally under the run directory.

## RQ1 and RQ2

With physical rows p and true rows t, Q-error is
`max(max(1,p)/max(1,t), max(1,t)/max(1,p))`; MALE is mean log Q-error.
Percentiles use NumPy linear interpolation. RQ1 has 193 physical deployments,
256 budget arms, eight references and 64 same-set diagnostics. Its row-change
count uses 2,560,000 logical budget-arm cells, not the physical denominator.

Quick independently enumerates each eligibility graph's maximal matchings and
checks the supplied loss-table coverage. Local extrema reduce per occurrence;
shared extrema first sum under a common priority. Uniform means weight acyclic
orientations by their linear-extension counts, whose sum must equal k!.
There are 30,857 orientations and 850,020 permutations across 47 sets.
The independent bounded DFS checks shared extrema and their witnesses.

The main physical population has 4,780 preselected orders and 56 required orders.
Table 3 adds 38 newly measured extremal witnesses: 48,740,000 recorded Replay
checks. Two other extrema coincide with RQ1-only deployments and are not new
Table 3 checks. The complete union requires 50,050,000 physical observations.
Exact uniform risk is computed from weighted orientations, not sampled orders.

Full computes coefficients in PostgreSQL and independently replays arithmetic:
successive division by accepted simple selectivities, multiplication of MCV
selectivities in stable-ID order, relation size, then final clamp/rint. Raw zero
selectivity is retained. Fresh physical estimates remain the comparison target.

## RQ3

Loading and coefficient acquisition are separate from search. Delivery times
are medians of three rotating single-thread runs, including required reorder
work. Global-Min and Global-Max each use the same corrected within-objective
rotation. Speedups are computed per paired repeat, then summarized by median.
Forced B12 runs disable ordinary greedy early stopping; 120-second round
limits are right-censored. Missing repeats never create a formal paired ratio.
Archived timings reflect one measurement environment and are not speed guarantees.

## RQ4

The lossless three-table split has registration (11,591,877 rows), geography
(1,775 rows) and registration_status (4,309 rows). The fact has a 30,000-row
sample; dimensions use all rows. Two foreign-key indexes support the joins.
No TCPC or Bitmap injection is used. The 17 two-column candidates share B8.
The Train objective uses 250,878 nonempty local filter occurrences; it does not
supervise join truth, runtime or plan cost. Nominal selects 5/0/3 objects across
the tables; Global-Min selects 7/0/1.

A/B use the Nominal set at Canonical/Train-Min. C/D use the Global-Min set at
Canonical/Train-Min. R1–R8 are frozen uniform shuffles of the latter, with
replacement; retain duplicate draws and their 1/8 weights. NoExt is empty.

The census has 13 × 10,000 cells. The archived 512-query sample contains
128/384 occurrences from changed/unchanged strata of sizes 801/9,199.
Each arm has one warmup and three timings. Use the per-query median and
inverse-inclusion weights N_h/n_h. Paired normal 95% intervals incorporate
finite-population variance within strata. They are conditional on the frozen
draws and this execution, not a model of variation across machines.

`join-summary.json` includes every declared contrast, same-plan/changed-plan
contributions, >2/>5/>10 risk comparisons and concentration. Ranked savings are
C minus D; shares may exceed 100% because regressions remain in the denominator.
Omit-top sensitivity reweights retained observations within the original strata.
Figure 5 uses recorded node counters, ordered child edges and observed MCV
identities. Predicate-free labels do not independently prove predicate equality.
