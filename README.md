# Statistics in Conflict: Order-Aware Selection of Multivariate Statistics for Cardinality Estimation

**OASS · Reproduction package for RQ1–RQ4**

This snapshot contains the numerical inputs, scoring code and analysis used to
rebuild the accuracy, priority sensitivity, selection cost and indexed access-path results.
All inputs are in this repository. No database, credentials, Git LFS or
additional workload downloads are needed for the analysis.

## Run

Use Python 3.12. From the root of a fresh checkout on Linux or macOS:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python3 -m unittest discover -s tests -v
python3 reproduce.py --out runs/paper
python3 verify.py --out runs/paper
```

The last three commands work offline once the packages are installed. Do not use
Python's optimization flag (-O), which disables validation. The script checks
[SHA-256 digests](inputs/SHA256SUMS) before reading the inputs. It exits on a
failed consistency check. The output directory can be changed with `--out`.

| Question | Recomputed from | Files under the output directory |
| --- | --- | --- |
| RQ1. Which statistics and deployment order improve accuracy? | 1,940,000 planner row estimates, Test truths and 328 logical arms | accuracy.csv, rq1-budget-curves.pdf |
| RQ2. How much does a shared order matter? | Per-occurrence coefficients and 47 distinct selected sets across 64 budget slots | risk.csv, rq2-b8-order-spread.pdf, rq2-decomposition.pdf |
| RQ3. What does selection cost? | Per-repeat timings, candidate scores and forced-depth records | timing.csv and the Time and Bound blocks in tables.tex |
| RQ4.1–2. How often do estimates change the chosen path? | Indexed configuration means and paired change counts, with Bitmap injection off and on | indexed.csv, bitmap.csv, priority.csv |
| RQ4.3. Does training on predicate subsets help? | A separate paired DMV11 study with row estimates, truths and fixed-plan costs | tasks.csv |

`tables.tex` contains the ten data blocks used in the manuscript and the
risk decomposition coordinates. It is a LaTeX include file. The PDFs and CSV
files can be viewed without TeX. The standalone decomposition plot uses the
same coordinates as the manuscript.

## Checks to try

* **RQ1.** Compare the Joint-Greedy learned order and canonical diagnostic at B8
  on the same sets. The relative reduction in four-workload mean MALE is about
  8.1%. The deployed Global-Min order comes from Train. Its Test MALE is below
  the minimum over all Test orders of the fixed Nominal set on all four workloads.
* **RQ2.** Average the eight dataset × B5/B8 slots equally before taking ratios.
  Compared with Nominal, Global-Max reduces worst-case MALE by 10.64% and
  uniform-order mean MALE by 4.69%. Canonical MALE increases by 2.58%.
  Test extrema are diagnostic. They never determine a deployment.
* **RQ3.** Check the three algorithms over 2,670 candidate trials and three
  repeats. The 24,030 records agree on objectives and witnesses. Of 852 forced
  rounds, 820 finished and 32 timed out. A timeout is censored at 120 seconds.

* **RQ4.** Enabling Bitmap injection changes 35,063 plans across 680,000
  pairs with no root estimate changes. On Global-Min sets, Train-Min saves
  0.131% in mean TCPC relative to Train-Max with injection on (equal dataset
  weights). In the separate DMV11 experiment, Hybrid saves 0.316% relative
  to Root. TCPC measures modeled cost, not elapsed time.

See the [input dictionary and methods](METHODS.md) and the
[experiment protocol](PROTOCOL.md).

## Scope

This is a reproduction from recorded measurements. It recomputes RQ1 metrics
from individual observations, computes RQ2 risks from coefficients, replays
Train decisions from saved scores and analyzes RQ3 timings. It rebuilds Tables 9–10
from recorded group summaries and Table 11 from paired observations. It does not build
the instrumented PostgreSQL server, recollect coefficients, regenerate all
Train candidate scores, rerun the original timing sessions or rerun the database cost oracle.
The public inputs contain derived numerical measurements and object identifiers.
They omit the original database rows, SQL text and database clusters.

## Paper crosswalk

| Paper | Inspect |
| --- | --- |
| Table 2 | Replay agreement counts in `tables.tex` |
| Table 3 and Figure 2 | `accuracy.csv` and the budget curves |
| Tables 4–6 and Figures 3–4 | `risk.csv`, order spread and decomposition |
| Tables 7–8 | `timing.csv` and the Time and Bound blocks |
| Tables 9–10 | `indexed.csv`, `bitmap.csv`, `priority.csv` and the Cost and Priority blocks |
| Table 11 | `tasks.csv` and the TaskCost block |

[Expected outputs](expected/) let readers inspect results immediately.
The checker compares seven CSVs (floating-point tolerance 1e-10 relative
or 1e-12 absolute), the formatted tables and Figure 4 coordinates. It
checks PDF headers only. Plot rendering can vary with fonts and platform.
Figure 1 is illustrative and Table 1 is a literature comparison.
