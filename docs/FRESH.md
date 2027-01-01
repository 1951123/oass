# Fresh Smoke and Full measurements

**Independent database validation is complete through RQ3.** RQ4 uses the
paper's archived three-table measurements. A fresh formal Join run was not
executed in this acceptance, so the entire Full workflow is not end-to-end
validated. Quick's archived results do not certify that unexecuted path.
Use a fresh Linux x86-64 checkout, Python 3.12.3 and an empty run directory.
Required existing tools: Git, GCC, make, patch, bison, flex, Perl, pkg-config,
Python development tools and ordinary TeX/plot tools only for optional rendering.
The PostgreSQL build disables readline and zlib. Install Python requirements
from `requirements-fresh.txt` in an environment you control. Do not modify a
shared environment without its owner's permission.

Obtain the AreCEL archive from the benchmark's upstream data link:
<https://www.dropbox.com/s/5bmvc1si5hysapf/data.tar.gz?dl=0>.
Its SHA-256 must be
`5cd33cba7f3d7182ef497e60e7346fb2a7546941590a90a4444913a944958f79`.
The registry also verifies CSV and workload member hashes. The upstream pickle
contains partition containers; only the explicitly requested Train or Test
partition is used, never Valid. Do not accept a different archive silently.

Run the following block from the artifact root as a non-root user with the
Python environment active. Set `archive` to the downloaded file, choose a
new, short absolute `run` path without spaces and use a free port.
`prepare` stops its server on exit. The subshell restarts that same cluster
for Smoke and stops it on exit, including when the check fails.

```bash
(
  set -euo pipefail
  archive=/absolute/data.tar.gz
  run="$HOME/oass-smoke"
  port=5688
  py=$(command -v python3)
  upstream="$PWD/upstream-postgres"
  git clone https://github.com/postgres/postgres.git "$upstream"
  ./full.sh "$run" "$archive" "$upstream" "$py" "$port" prepare

  ctl="$run/prepare/pg-install/bin/pg_ctl"
  opts="-k $run/socket -p $port -c listen_addresses='' -c autovacuum=off"
  opts+=" -c max_parallel_workers=0 -c max_parallel_workers_per_gather=0"
  opts+=" -c default_statistics_target=100"
  "$ctl" -D "$run/pgdata" -l "$run/postgres.log" -o "$opts" -w start
  trap '"$ctl" -D "$run/pgdata" -m fast -w stop' EXIT
  "$py" smoke.py --dsn "host=$run/socket port=$port dbname=oass" \
    --out "$run/smoke"
)
```

Smoke uses synthetic tables. It checks native sample replay,
What-if/physical priority agreement, MCV contents/OIDs, real coefficient replay,
selection and three-table paired execution. All response files stay local.

Run the full protocol from the artifact root with a separate empty output directory.

```sh
./full.sh /absolute/new-full-run /absolute/data.tar.gz \
  /absolute/upstream-postgres /absolute/python 5688 join
```

Stages `prepare`, `train`, `select`, `evaluate`, `benchmark`, `join` are stopping
points. Reinvoke with the same inputs and run to continue. Only recorded completed
steps are skipped. Inspect failed partial steps before retrying; a failed build
or preparation is not silently reused. Join timing always retains its original
12-hour start, including deployments and warmups; it does not retry failed
measurements. Forced-depth search keeps its 120-second round and 6+2-hour caps.

`logs/` contains each command's output and `/usr/bin/time` resource report.
`progress.log` and `done/` show actual completion. The copied source under `code/`
and `source-commit.txt` identify the implementation. Train decisions are frozen
before Test; Test extrema are diagnostic only. Four per-dataset clients can run
concurrently; search/timing stages are serial with one numerical thread.

Full reads no Quick inputs or expected outputs. Its seven samples contain
156,084 positions reconstructed from approved maps. The DMV11 sample totalrows
11,591,540 is distinct from 11,591,877 actual fact rows. Do not force equality.
Statistics are created and analyzed from the restored samples, never copied
from old catalogs or binaries. The fresh Join census determines its own strata
and 512-query sample; a missing illustrative case is reported, not supplemented.

Expect hours to days and substantial local storage; timings depend on hardware.
Allow approximately 60 GiB for builds, raw coefficients, plans and reports, and
retain additional host headroom. Exact budget/stop rules are in the runner.
Do not delete raw evidence before archiving indispensable observations.
Fresh results are acceptance measurements, not replacements for Quick's paper
archive. Report failures, censoring and incomplete pairs without inferred values.


## Executed acceptance coverage

The independently cloned public implementation was tested with the upstream
archive and a new PostgreSQL build/database, without reading private scientific
inputs or Quick numerical files. Existing Python dependencies were read-only.
Synthetic Smoke passed; it is not official workload coverage.

The fresh run completed all 400,000 Train occurrences and 6,728,725 baseline /
singleton EXPLAIN observations. All 256 budget selections and 64 diagnostic
arms were frozen before Test. It then completed 50,050,000 physical Test
observations, with zero Replay residuals; independent scalar metric recomputation
passed. These are new observations, not reused Quick results.

RQ3 completed 84 delivery records and 72 algorithm-comparison searches with the
corrected per-objective rotation. All candidate scores and order witnesses
agreed across algorithms/repetitions; independent occurrence replay differed by
at most 1.46e-11 under the predeclared 1e-9 tolerance. The bounded-depth stage
attempted 852 rounds: 825 complete and 27 timed out, leaving 12 unattempted
suffixes. All 149 distinct cross-score sets completed. At B12, the group-bound
minimum completed 12/12 repetitions; the maximum completed 9/12, with all three
Power7 maximum repetitions timing out. Unpruned shared searches completed 0/12
at B12 for each direction. Timeouts were not retried.

A/B took 1,837.51 seconds including loading and out-of-search checks; the bounded
stage took 7,239.78 seconds with process peak RSS 440.67 MiB. Those measurements
are hardware-dependent and do not replace the paper's archived timings.
The run occupied approximately 9.1 GiB before any Join work. The dedicated server
was stopped at the RQ3 boundary. No new Join preparation, census, sampling or
timing was performed. This is the final validation scope, not a claim that the
remaining three-table Full path passed. The complete Join implementation and
commands above remain available for users to run themselves. Existing run
records and completion markers are retained; archived Join measurements have
not been copied into the fresh run.


### Source versions and archived Join coverage

Synthetic Smoke ran at public commit
`3ecc6558f6ba331d8ffcc557ae013c596cb10d01`.
The independent database run started with
`e0b513c9bfe70c0262a82eb59ce85c1a22b8d0df`; entry-only fixes used
`3ecc6558f6ba331d8ffcc557ae013c596cb10d01`. Before RQ3, reporting/entry fixes
used `c0ef44c69006616f7df084479196ca4c81a2bc6e`; scientific computation modules
were unchanged. The final launcher pins the artifact's Git directory after extracting
the PostgreSQL source so that Git reads the upstream clone during the build.
This startup fix and the revised Smoke instructions have not been used for
another database run.

Quick's RQ4 inputs represent 130,000 archived natural EXPLAIN observations,
512 fully paired sample queries, and 19,968 timed executions (plus 6,656
warmups). Recomputed fixed-Global-Min-set reordering reduces weighted time by
4.55%; the overall strategy comparison reduces it by 2.06%, with its paired
95% interval crossing zero. The top ten queries contribute 89.92% of the net
fixed-set saving. Figure 5 retains the measured archived plans for 001510.
These are archived results, not fresh RQ4 measurements or guarantees for another
machine. Quick recomputes the table, paired intervals and concentration from
those inputs.
