# Statistics in Conflict: Order-Aware Selection of Multivariate Statistics for Cardinality Estimation

**OASS · Reproduction package for RQ1–RQ3**

This snapshot contains the numerical inputs, scoring code and analysis used to
rebuild the accuracy, priority sensitivity and selection cost results.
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
```

The last two commands work offline once the packages are installed. Do not use
Python's optimization flag (-O), which disables validation. The script checks
[SHA-256 digests](inputs/SHA256SUMS) before reading the inputs. It exits on a
failed consistency check. The output directory can be changed with `--out`.

| Question | Recomputed from | Files under the output directory |
| --- | --- | --- |
| RQ1. Which statistics and deployment order improve accuracy? | 1,940,000 planner row estimates, Test truths and 328 logical arms | accuracy.csv, rq1-budget-curves.pdf |
| RQ2. How much does a shared order matter? | Per-occurrence coefficients and 47 distinct selected sets across 64 budget slots | risk.csv, rq2-b8-order-spread.pdf, rq2-decomposition.pdf |
| RQ3. What does selection cost? | Per-repeat timings, candidate scores and forced-depth records | timing.csv and the Time and Bound blocks in tables.tex |

`tables.tex` contains the seven data blocks used in the manuscript and the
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

See the [input dictionary and methods](METHODS.md) and the
[experiment protocol](PROTOCOL.md).

## Scope

This is a reproduction from recorded measurements. It recomputes RQ1 metrics
from individual observations, computes RQ2 risks from coefficients, replays
Train decisions from saved scores and analyzes RQ3 timings. It does not build
the instrumented PostgreSQL server, recollect coefficients, regenerate all
Train candidate scores, rerun the original timing sessions or cover RQ4.
The public inputs contain derived numerical measurements and object identifiers.
They omit the original database rows, SQL text and database clusters.

The [expected outputs](expected/) provide a quick inspection path. To compare
the seven formatted tables and decomposition coordinates after a run:

```sh
diff -u expected/tables.tex runs/paper/tables.tex
```

CSV files retain extra precision. Small rounding differences can occur between
platforms. PDF metadata and fonts depend on the plotting environment.
