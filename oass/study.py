"""Rebuild the results from the bundled measurement and search records."""
import gzip
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from statistics import median

import numpy as np

from .replay import evaluate

ROOT = Path(__file__).resolve().parents[1]
INPUTS = ROOT / "inputs"
DATASETS = ("census13", "forest10", "dmv11", "power7")


def check_inputs():
    if not __debug__:
        raise RuntimeError("Run Python without -O to enable the checks")
    for line in (INPUTS / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split()
        if hashlib.sha256((INPUTS / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Input checksum mismatch: {name}")


def read(name):
    with gzip.open(INPUTS / (name + ".json.gz")) as f:
        return json.load(f)


def selections(arms):
    """Replay decisions using frozen Train scores, with no Test feedback."""
    chosen = {}
    for r in read("train"):
        d, m = r["dataset"], r["method"]
        if m == "cords":
            for k in range(1, 9):
                chosen[d, m, k] = r["ranked_ids"][:k]
        elif m == "statadvisor":
            chosen[d, m, r["budget"]] = sorted(set().union(*r["selected_groups"]))
        else:
            k = r["round"]
            prefix = chosen.get((d, m, k-1), [])
            scores = r["candidate_scores"]
            assert len(scores) == r["candidate_count"]
            best = min(scores, key=lambda s: s["objective_sum"])
            if best["objective_sum"] < r["previous_objective_sum"]:
                assert r["winner_id"] == best["candidate_id"] and not r["stop_reason"]
                chosen[d, m, k] = prefix + [r["winner_id"]]
            else:
                assert r["stop_reason"]
                for j in range(k, 9):
                    chosen[d, m, j] = prefix
    assert len(chosen) == 256
    for (d, m, k), ids in chosen.items():
        arm = arms[f"{d}|{m}|B{k}"]
        assert sorted(ids) == sorted(arm["selected_object_ids"]), (d, m, k)
        if m == "joint_greedy":
            assert ids == arm["deployment_order_ids"]


def measurements(arms):
    count = 0
    for ds in DATASETS:
        truth = read(ds)
        y = np.maximum(1, [truth[i][0] for i in sorted(truth)])
        plans = read(ds + "-plans")
        base = plans[arms[ds + "|noext"]["physical_configuration_id"]]
        count += len(plans)
        for a in arms.values():
            if a["dataset"] != ds:
                continue
            p = np.array(plans[a["physical_configuration_id"]])
            assert len(p) == len(y) == 10000 and min(p) >= 1
            error = np.maximum(p/y, y/p)
            changed = int(np.count_nonzero(p != base))
            assert changed == a["plan_rows_change_count_vs_noext"]
            for key, value in zip(("root_plan_rows_male", "q_error_p95_linear", "q_error_p99_linear"),
                                  (np.log(error).mean(), *np.percentile(error, [95, 99]))):
                assert math.isclose(a[key], value, abs_tol=1e-11, rel_tol=1e-12)
                a[key] = float(value)
    changed = sum(a["plan_rows_change_count_vs_noext"] for a in arms.values()
                  if a["role"] == "rq1_primary")
    assert count == 194 and changed == 1039433
    print("RQ1: 194 deployments, 328 arms. Changed rows (logical budget arms):", changed, "/ 2560000")


def exact_results(physical):
    results = {}
    cols = read("columns")
    assert len(physical) == len({(r["dataset"], tuple(r["order_ids"])) for r in physical}) == 4971
    assert all(r["replay_match_count"] == r["query_denominator"] == 10000 for r in physical)
    for ds in DATASETS:
        records = list(read(ds).values())
        for ref in read("sets"):
            if ref["dataset"] != ds:
                continue
            sid = ref["selected_set_id"]
            tests = [r for r in physical if r["selected_set_id"] == sid]
            assert tests
            values = evaluate(ref["selected_object_ids"], cols, records, tests)
            for k in values.keys() & ref.keys():
                assert abs(values[k] - ref[k]) < 1e-8, (sid, k)
            chain = [values[k + "_sum"] for k in ("F_min", "G_min", "Z_canonical", "G_max", "F_max")]
            assert all(x <= y + 1e-8 for x, y in zip(chain, chain[1:]))
            results[sid] = values
        print("RQ2:", ds, "checked")
    assert len(results) == 47 and sum(x["permutation_count"] for x in results.values()) == 850116
    return results


def timings():
    t = read("timing")
    for ds in DATASETS:
        for r in t["stage_b_greedy"][ds].values():
            for label, lhs, rhs in [("full_over_orientation_dfs", "full_permutation", "orientation_dfs"),
                                    ("orientation_dfs_over_group_bound", "orientation_dfs", "group_bound"),
                                    ("full_over_group_bound", "full_permutation", "group_bound")]:
                a, b = [r["methods"][m]["selection_seconds_per_repeat"] for m in (lhs, rhs)]
                assert len(a) == len(b) == 3
                value = median(x/y for x, y in zip(a, b))
                key = "median_speedup_" + label
                assert abs(value - r[key]) < 1e-10
                r[key] = value
    status = Counter()
    for track in t["tracks"].values():
        for rep in track["repeats"]:
            depths = rep["depths"]
            status.update(x["status"] for x in depths)
            assert [x["depth"] for x in depths] == list(range(1, len(depths)+1))
            assert len(depths) == 12 or depths[-1]["status"] == "timeout"
            assert rep["completed_depth_count"] == sum(x["status"] == "complete" for x in depths)
    assert status == {"complete": 820, "timeout": 32}
    print("RQ3 forced rounds:", dict(status))
    return t


def candidate_checks():
    """Check all recorded Train trials, including the last non-improving step."""
    oracle = {(r["dataset"], r["method"], r["round"], x["candidate_id"]): x["objective_sum"]
              for r in read("train") for x in r.get("candidate_scores", [])}
    seen = set()
    for x in read("selection-checks"):
        d, m, k, cid = x["dataset"], x["method"], x["depth"], x["candidate_id"]
        key = d, m, k, cid, x["repeat"]
        assert key not in seen and 1 <= x["repeat"] <= 3
        seen.add(key)
        if m == "joint_greedy_reorder":
            m = "joint_greedy"
        assert oracle[d, m, k, cid] == x["objective_sum"]
    assert len(seen) == 29046
    witnesses = {}
    methods = Counter()
    for x in read("ablation"):
        key = x["dataset"], x["direction"], x["depth"], x["candidate_id"]
        assert oracle[key] == x["objective_sum"]
        assert witnesses.setdefault(key, x["witness_ids"]) == x["witness_ids"]
        methods[key, x["algorithm"], x["repeat"]] += 1
    assert len(witnesses) == 2670 and len(methods) == 24030
    for key in witnesses:
        for algo in ("orientation_dfs", "full_permutation", "group_bound"):
            assert all(methods[key, algo, j] == 1 for j in (1, 2, 3))
    print("RQ3: 2,670 paired trial sets, 24,030 scores and order witnesses checked")
