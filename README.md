# Order-Aware Statistics Selection for Cardinality Estimation

**OASS · Offline reproduction of the paper's RQ1–RQ4**

Recompute accuracy, shared-priority sensitivity, selection cost, and the
three-table DMV11 Join execution results from archived measurements.
All numerical inputs are included. No database, credentials, private repository,
Git LFS, benchmark rows or extra downloads are needed after dependency installation.
This reproduces recorded timings; it does not promise identical execution times
on other hardware.

## Run

Use Python 3.12. In a fresh checkout on Linux or macOS:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python3 -m unittest discover -s tests -v
python3 reproduce.py --out runs/paper
python3 verify.py --out runs/paper
```

The last three commands work offline. The declared NumPy and Matplotlib versions
are the versions tested for this snapshot. Run without `-O`, which disables
assertions. `inputs/SHA256SUMS` identifies every bundled input. Outputs go only
to the requested `--out` directory.

| Paper question | Numerical inputs | Outputs |
|---|---|---|
| RQ1: selection and deployed accuracy | 1,930,000 physical estimates and 328 logical arms | `accuracy.csv`, `rq1-budget-curves.pdf` |
| RQ2: shared-order uncertainty | matching loss tables and 47 selected sets | `risk.csv`, `rq2-b8-order-spread.pdf`, `rq2-decomposition.pdf` |
| RQ3: selection cost | saved candidate scores and per-repeat search timings | `timing.csv`, Time and Bound table blocks |
| RQ4: downstream Join execution | 130,000 natural-plan cells and 19,968 timing values | `join.csv`, `join-contrasts.csv`, `join-summary.json`, `join-priority-case.pdf` |

`tables.tex` supplies the data rows of Tables 3–10 and Figure 4 coordinates.
Figure 5 also exports SVG and ordered DOT trees. These are generated from
predicate-free case nodes, not a redistributed finished figure.

## Checks to try

- **RQ1–RQ3:** replay frozen Train choices; recompute physical MALE/Q-error,
  exact shared-order distributions and timing summaries. The 256 budgeted arms
  have 2,560,000 logical cells, distinct from 1,930,000 unique physical cells.
- **Replay (Table 3):** 4,836 main orders and 38 additional Test-extremum-only
  orders. Orders with a main role count there even if also extremal. Total
  recorded agreement: 48,740,000 cells. Only 4,780 preselected orders enter the
  sampled priority-sensitivity population.
- **Join (Table 10):** medians of three executions, weighted by 801/128 and
  9,199/384. Global-Min Canonical → Train-Min reduces estimated workload time
  by 4.55% (difference −348 s, paired 95% CI [−574, −121] s).
  Nominal Canonical → Global-Min Train-Min gives 2.06%, with a CI crossing zero.
- **Concentration:** the top 1/10/100 sampled C−D contributions account for
  28.31%/89.92%/109.41% of net savings. Negative contributions allow >100%.
  Omitting the top 1/10 and reweighting to original stratum sizes gives
  3.33%/0.51%; this is descriptive sample sensitivity.
- **Figure 5:** query `001510`, Canonical 9.017 s versus Train-Min 0.730 s,
  12.35× using unrounded medians. It is not the largest contributor `004516`.

## Paper crosswalk

| Paper | Artifact |
|---|---|
| Tables 1–2; Figure 1 | literature, strategy comparison and illustration; no measured table rows |
| Table 3 | Replay block, main/additional orders separated |
| Table 4; Figure 2 | Accuracy block, `accuracy.csv`, budget curves |
| Tables 5–7; Figures 3–4 | Risk/Structure/Comparisons blocks, `risk.csv`, spread/decomposition |
| Tables 8–9 | Time/Bound blocks, `timing.csv` |
| Table 10; Figure 5; §6.6 | JoinRuntime block, Join CSV/JSON and `join-priority-case.pdf` |

[Expected outputs](expected/) are validation targets, not calculation inputs.
`verify.py` compares five CSVs, the complete Join summary, formatted table rows
and Figure 4 coordinates. It checks the four generated PDFs' headers; rendering
may differ with fonts and platform. Unit tests also check Figure 5's underlying
MCV mappings, ordered tree structure, rows and loops.

See [METHODS.md](docs/METHODS.md) for fields and formulas and [PROTOCOL.md](docs/PROTOCOL.md)
for the measurement scope. Earlier indexed/Bitmap/TCPC and predicate-subset
studies remain [historical material](historical/README.md), outside current-paper
RQ4 defaults and verification.

## Fresh measurements

The `fresh/` code and licensed `samples/` maps provide the separate database
path. Real synthetic Smoke passed. A fresh independent run completed preparation,
Train selection, RQ1–RQ2 physical evaluation and RQ3. This is the final scope
of independent database validation. RQ4 uses the paper's archived three-table
measurements, recomputed by Quick. **The full end-to-end workflow including a
fresh formal Join run has not been validated.** These levels are not implied by Quick. See [fresh-run commands and actual coverage](docs/FRESH.md) and
[rights and inputs](docs/NOTICES.md).

## Limits

The default Quick command recomputes saved observations; it does not start
PostgreSQL, rerun selection or recollect execution times.
Original rows, SQL literals, full plans, MCV values and machine paths are excluded.
Plan hashes and recorded certifications preserve identity links; redacted nodes
alone cannot independently re-certify predicate equivalence. MCV payload hashes
check recorded equality, without redistributing the value-bearing payloads.
The Join Test workload is retrospective; selections and deployment priorities
were frozen on the new three-table Train tasks before this run's Test census.
