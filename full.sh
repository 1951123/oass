#!/usr/bin/env bash
# Explicit fresh pipeline; numerical implementations live in fresh/.
set -euo pipefail
run=$(realpath -m "${1:?usage: full.sh EMPTY_RUN ARCHIVE UPSTREAM_PG PYTHON PORT [through-stage]}")
archive=$(realpath "${2:?archive}")
upstream=$(realpath "${3:?upstream PostgreSQL clone}")
python_arg=${4:?Python executable}
# Preserve a virtual environment's executable symlink: resolving it would
# select the system interpreter and lose that environment's dependencies.
python=$(cd -- "$(dirname -- "$python_arg")" && pwd)/$(basename -- "$python_arg")
port=${5:?dedicated socket port}
through=${6:-join}
here=$(cd -- "$(dirname -- "$0")" && pwd)
cd "$here"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
mkdir -p "$run/logs" "$run/done" "$run/tmp"
export TMPDIR="$run/tmp"
if test ! -e "$run/code"; then
 cp -a "$here/fresh" "$run/code"
 git rev-parse HEAD > "$run/source-commit.txt"
 printf '%s\n' "$archive" > "$run/archive-path.txt"
fi
code="$run/code"
# Stage scripts run from the writable source copy; Git identity still belongs
# to the public checkout, not to the runtime's filesystem ancestors.
export GIT_DIR="$here/.git"
step() {
 local label=$1; shift
 if test -f "$run/done/$label"; then return; fi
 printf '%s START %s\n' "$(date -u +%FT%TZ)" "$label" | tee -a "$run/progress.log"
 /usr/bin/time -v -o "$run/logs/$label.resources" "$@" > "$run/logs/$label.log" 2>&1
 date -u +%FT%TZ > "$run/done/$label"
 printf '%s COMPLETE %s\n' "$(date -u +%FT%TZ)" "$label" | tee -a "$run/progress.log"
}
py() { local label=$1 file=$2; shift 2; step "$label" "$python" "$code/$file" "$@"; }
step build "$code/prepare/build.sh" "$upstream" "$run/prepare" 4
pg="$run/prepare/pg-install/bin"
step initdb "$pg/initdb" -D "$run/pgdata" --locale=C --encoding=UTF8 -A trust
mkdir -p "$run/socket"
if ! "$pg/pg_ctl" -D "$run/pgdata" status > /dev/null 2>&1; then
 "$pg/pg_ctl" -D "$run/pgdata" -l "$run/postgres.log" -o "-k $run/socket -p $port -c listen_addresses='' -c autovacuum=off -c max_parallel_workers=0 -c max_parallel_workers_per_gather=0 -c default_statistics_target=100" start
fi
trap '"$pg/pg_ctl" -D "$run/pgdata" -m fast stop' EXIT
step createdb "$pg/createdb" -h "$run/socket" -p "$port" oass
export ESS_DATABASE_DSN="host=$run/socket port=$port dbname=oass"
py build-identity coefficients/capture_build.py --install "$run/prepare/pg-install" --patch "$code/prepare/postgresql-16.14-minimal.patch" --official-commit 0d1c00c624fa7367d4a895f44381887757289682 --out "$run/build.json"
py restore prepare/restore.py --archive "$archive" --maps "$here/samples" --out "$run/prepare/recovered"
py prepare prepare/prepare.py --dsn "$ESS_DATABASE_DSN" --recovered "$run/prepare/recovered" --maps "$here/samples" --out "$run/prepare/database"
py orders prepare/check_orders.py --dsn "$ESS_DATABASE_DSN" --prepared "$run/prepare/database" --maps "$here/samples" --out "$run/order-checks.json"
py interfaces prepare/check_interfaces.py --dsn "$ESS_DATABASE_DSN" --out "$run/interfaces"
py fixtures coefficients/check_fixtures.py --dsn "$ESS_DATABASE_DSN" --out "$run/fixtures.json"
if test "$through" = prepare; then exit; fi
py train-inputs coefficients/prepare_train.py --archive "$archive" --s1-config "$code/prepare" --out "$run/train/inputs"
# Four independent sessions, each working on a different dataset.
pids=()
for d in census13 forest10 dmv11 power7; do
 py "train-$d" coefficients/acquire.py --dsn "$ESS_DATABASE_DSN" --dataset "$d" --inputs "$run/train/inputs" --s1-run "$run/prepare" --out "$run/train/$d" & pids+=("$!")
done
failed=0; for pid in "${pids[@]}"; do wait "$pid" || failed=1; done; test "$failed" = 0
for d in census13 forest10 dmv11 power7; do
 py "train-replay-$d" coefficients/verify_replay.py --run "$run/train/$d" --inputs "$run/train/inputs" --out "$run/train/verified/$d"
done
if test "$through" = train; then exit; fi
for d in census13 forest10 dmv11 power7; do
 py "selection-$d" selection/run.py --s2-run "$run/train" --s1-run "$run/prepare" --s1-spec "$code/prepare/datasets.json" --out "$run/selection/raw" --dataset "$d"
done
py selection-freeze selection/freeze.py --run "$run/selection/raw" --out "$run/selection/frozen"
py selection-check selection/verify_results.py --evidence "$run/selection/frozen" --s2-run "$run/train" --out "$run/selection/verification.json"
if test "$through" = select; then exit; fi
py priorities evaluation/freeze_matrix.py --primary "$run/selection/frozen" --s2 "$run/train" --s1 "$run/prepare" --out "$run/matrix.json"
py test-inputs evaluation/prepare_test.py --archive "$archive" --s1-config "$code/prepare" --train-inputs "$run/train/inputs" --out "$run/test/inputs"
pids=()
for d in census13 forest10 dmv11 power7; do
 py "test-coefficients-$d" evaluation/acquire.py --dsn "$ESS_DATABASE_DSN" --dataset "$d" --inputs "$run/test/inputs" --s1-run "$run/prepare" --out "$run/test/$d" & pids+=("$!")
done
failed=0; for pid in "${pids[@]}"; do wait "$pid" || failed=1; done; test "$failed" = 0
pids=()
for d in census13 forest10 dmv11 power7; do
 (
  py "risk-$d" evaluation/analyze.py --matrix "$run/matrix.json" --train "$run/train" --test "$run/test" --dataset "$d" --out "$run/risks"
  py "physical-$d" evaluation/physical.py --dsn "$ESS_DATABASE_DSN" --dataset "$d" --matrix "$run/matrix.json" --coefficients "$run/test" --risks "$run/risks" --s1 "$run/prepare" --maps "$here/samples" --out "$run/physical"
 ) & pids+=("$!")
done
failed=0; for pid in "${pids[@]}"; do wait "$pid" || failed=1; done; test "$failed" = 0
py rq1-rq2-summary evaluation/summarize.py --matrix "$run/matrix.json" --physical "$run/physical" --coefficients "$run/test" --risks "$run/risks" --out "$run/rq1-rq2"
py rq1-rq2-check evaluation/verify.py --evidence "$run/rq1-rq2" --out "$run/rq1-rq2/verification.json"
py rq1-rq2-figures evaluation/figures.py --evidence "$run/rq1-rq2" --out "$run/rq1-rq2/figures"
if test "$through" = evaluate; then exit; fi
# Serial timing: no overlap with database acquisition or physical evaluation.
py benchmark-ab benchmark/run.py --s2 "$run/train" --primary "$run/selection/frozen" --out "$run/benchmark/ab"
py benchmark-ab-check benchmark/verify_ab.py --s2 "$run/train" --primary "$run/selection/frozen" --runtime "$run/benchmark/ab" --out "$run/benchmark/ab-verification.json"
resume=()
if test -f "$run/benchmark/c/environment.json"; then resume=(--resume); fi
py benchmark-forced benchmark/run_c.py --s2 "$run/train" --primary "$run/selection/frozen" --out "$run/benchmark/c" "${resume[@]}"
step collection-summary "$python" -c 'import json,sys,pathlib;p=pathlib.Path(sys.argv[1]);(p/"summary.json").write_text(json.dumps({"datasets":{n:{"acquisition":json.loads((p/n/"summary.json").read_text())} for n in ("census13","forest10","dmv11","power7")}}))' "$run/train"
py benchmark-summary benchmark/summarize.py --runtime "$run/benchmark" --out "$run/rq3" --s2summary "$run/train/summary.json"
py benchmark-check benchmark/verify_summary.py --report "$run/rq3" --out "$run/rq3/verification.json"
if test "$through" = benchmark; then exit; fi
# This separate database is freshly built from this run's upstream recovery.
step createdb-join "$pg/createdb" -h "$run/socket" -p "$port" oass_join
export ESS_DATABASE_DSN="host=$run/socket port=$port dbname=oass_join"
mkdir -p "$code/join/evidence" "$run/join/runs/train-v1"
py join-freeze-train join/freeze_train.py --train-input "$run/train/inputs/dmv11-train.jsonl.gz"
py join-prepare join/prepare.py --dsn "$ESS_DATABASE_DSN" --s1 "$run/prepare" --maps "$here/samples" --runtime "$run/join" --build "$run/build.json"
py join-train join/train.py --runtime "$run/join"
py join-selection join/run_selection.py --runtime "$run/join" --s1 "$run/prepare"
py join-train-check join/check_train.py --runtime "$run/join"
py join-train-archive join/archive.py --runtime "$run/join" --stage train
py join-test-inputs join/prepare_test.py --archive "$archive"
py join-census join/run.py census --runtime "$run/join"
py join-truth join/run.py test-truth --runtime "$run/join"
py join-freeze-sample join/run.py freeze-sample --runtime "$run/join"
py join-census-archive join/archive.py --runtime "$run/join" --stage pre-timing
py join-timing join/run.py timing --runtime "$run/join"
py join-archive join/archive.py --runtime "$run/join" --stage complete
py join-analysis join/analyze.py
py join-concentration join/concentration.py
py join-verification join/verify.py
py join-case join/figure_case.py
printf '%s Full pipeline finished; inspect coverage and missingness before claiming acceptance.\n' "$(date -u +%FT%TZ)" | tee -a "$run/progress.log"
