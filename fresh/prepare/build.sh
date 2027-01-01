#!/usr/bin/env bash
# Input is an upstream Git clone containing the official Stamp 16.14 commit.
# Nothing is checked out or changed in that clone. Output is task-owned only.
set -euo pipefail
source_repo=${1:?usage: build.sh UPSTREAM_GIT_REPO EMPTY_RUNTIME_ROOT [JOBS]}
run_root=${2:?runtime root required}
jobs=${3:-4}
base=0d1c00c624fa7367d4a895f44381887757289682
here=$(cd -- "$(dirname -- "$0")" && pwd)
mkdir -p "$run_root"
test ! -e "$run_root/pg-source"
mkdir "$run_root/pg-source" "$run_root/pg-build" "$run_root/logs"
git -C "$source_repo" archive "$base" | tar -x -C "$run_root/pg-source"
(cd "$run_root/pg-source" && patch --batch --fuzz=0 -p1 < "$here/postgresql-16.14-minimal.patch") > "$run_root/logs/patch.log"
(cd "$run_root/pg-build" && ../pg-source/configure --prefix="$run_root/pg-install" --without-readline --without-zlib) > "$run_root/logs/configure.log" 2>&1
make -C "$run_root/pg-build" -j"$jobs" > "$run_root/logs/build.log" 2>&1
make -C "$run_root/pg-build" install > "$run_root/logs/install.log" 2>&1
"$run_root/pg-install/bin/postgres" --version
sha256sum "$here/postgresql-16.14-minimal.patch" "$run_root/pg-install/bin/postgres"
