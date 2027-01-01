# Fresh Smoke and Full measurements

**Acceptance is in progress.** Quick's archived results do not certify this path.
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

```sh
git clone https://github.com/postgres/postgres.git upstream-postgres
# Choose absolute paths and an unused local socket port.
./full.sh /absolute/new-run /absolute/data.tar.gz \
  /absolute/upstream-postgres /absolute/python 5688 prepare
python3 smoke.py --dsn 'host=/absolute/new-run/socket port=5688 dbname=oass' \
  --out /absolute/new-smoke-output
```

The prepare command stops its server on exit. Start its dedicated server before
calling Smoke, and stop it afterwards (use the built `pg_ctl`, existing PGDATA,
`listen_addresses=''`, and the same socket/port). Smoke uses synthetic tables;
it does not claim official workload coverage. It checks native sample replay,
What-if/physical priority agreement, MCV contents/OIDs, real coefficient replay,
selection and three-table paired execution. All response files stay local.

To run the full protocol from an empty directory:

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
