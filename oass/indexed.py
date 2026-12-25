"""Indexed Test analysis from numeric measurements (Tables 9–11)."""
from math import fsum, isfinite, log
from statistics import fmean

from .study import DATASETS, read

EXTREMES = ("joint_greedy", "global_min")


def index(rows, keys, expected):
    result = {}
    for r in rows:
        key = tuple(r[k] for k in keys.split())
        assert key not in result and r["denominator"] == 10000, key
        if "wtl" in r:
            assert len(r["wtl"]) == 3 and sum(r["wtl"]) == 10000 and min(r["wtl"]) >= 0
            assert r["same_plan_nonzero_tcpc_delta_count"] == 0
        result[key] = r
    assert set(result) == expected, set(result) ^ expected
    return result


def reduction(value, baseline):
    assert isfinite(value) and isfinite(baseline) and value >= 0 and baseline > 0
    return 100 * (1 - value / baseline)


def indexed_scores(data, selectors, arm):
    """Compare against each dataset's own NoExt within each hook setting."""
    modes = ("off", "on")
    roles = ("reference", "reverse")
    pairs = {(d, m, mode) for d in DATASETS for m in selectors for mode in modes}
    slots = {(d, m, mode, role) for d, m, mode in pairs for role in roles}
    slots |= {(d, "noext", mode, "empty") for d in DATASETS for mode in modes}
    keys = "dataset method bitmap_injection"
    primary = index(data["primary"], keys + " order_role", slots)
    reverse = index(data["reverse"], keys, pairs)
    priority = index(data["priority"], keys, {k for k in pairs if k[1] in EXTREMES})
    switches = index(data["switches"], "dataset method order_role",
                     {(d, m, role) for d, m, _, role in slots})
    for (d, m, mode, role), r in primary.items():
        assert r["tcpc_certified_denominator"] == 10000
        if m != "noext":
            pair = reverse[d, m, mode]
            assert r["selected_set_id"] == pair["selected_set_id"] == arm(d, m, 8)["selected_set_id"]
            assert r["mean_tcpc"] == pair[role + "_mean_tcpc"]
        assert r["root_male"] == primary[d, m, "on", role]["root_male"]
    comparisons = []
    for (d, m, mode), pair in sorted(reverse.items()):
        ref, rev = [primary[d, m, mode, role] for role in roles]
        base = primary[d, "noext", mode, "empty"]["mean_tcpc"]
        comparisons.append(dict(dataset=d, method=m, bitmap=mode,
            ref_saving_pct=reduction(ref["mean_tcpc"], base),
            rev_saving_pct=reduction(rev["mean_tcpc"], base),
            ref_male=ref["root_male"], ref_plans_vs_noext=ref["plan_changes_vs_noext"],
            rows_changed=pair["plan_rows_changed"], plans_changed=pair["physical_plan_changed"]))
    extremes = []
    for (d, m, mode), r in sorted(priority.items()):
        assert r["selected_set_id"] == arm(d, m, 8)["selected_set_id"]
        wins, ties, losses = r["wtl"]
        extremes.append(dict(dataset=d, method=m, bitmap=mode,
            male_saving_pct=reduction(r["train_min_test_root_male"], r["train_max_test_root_male"]),
            cost_saving_pct=reduction(r["train_min_mean_tcpc"], r["train_max_mean_tcpc"]),
            plans_changed=r["plan_changes"], lower=wins, equal=ties, higher=losses))
    return comparisons, extremes, list(switches.values())


def loss(estimate, truth):
    assert estimate >= 1 and truth >= 0
    return abs(log(estimate) - log(max(1, truth)))


def subset_errors(sample, column):
    # Average within a parent before giving every covered parent equal weight.
    return fmean(fmean(loss(s[column], s[0]) for s in r[-1]) for r in sample if r[-1])


def task_scores(sample):
    """Use the separately trained DMV11 Root arm as the paired control."""
    assert len(sample) == 10000 and all(len(r) == 5 and len(r[-1]) <= 3 for r in sample)
    assert sum(bool(r[-1]) for r in sample) == 8226
    assert sum(len(r[-1]) for r in sample) == 24506
    result = []
    base = fmean(r[1][1] for r in sample)
    for col, label in enumerate(("Root", "Hybrid", "Subsets"), 1):
        costs = [r[col][1] for r in sample]
        assert all(isfinite(c) and c > 0 for c in costs)
        delta = [r[col][1] - r[1][1] for r in sample]
        magnitudes = sorted(map(abs, delta), reverse=True)
        share = fsum(magnitudes[:100]) / fsum(magnitudes) if any(magnitudes) else None
        result.append(dict(training=label, root_male=fmean(loss(r[col][0], r[0]) for r in sample),
            subset_male=subset_errors(sample, col), mean_tcpc=fmean(costs),
            saving_pct=reduction(fmean(costs), base), lower=sum(x < 0 for x in delta),
            equal=delta.count(0), higher=sum(x > 0 for x in delta), top100_abs_share=share))
    return result


def tables(block, write_csv, selectors, arm):
    comparisons, extremes, switches = indexed_scores(read("indexed"), selectors, arm)
    tasks = task_scores(read("task-sample"))
    write_csv("indexed.csv", comparisons)
    write_csv("priority.csv", extremes)
    write_csv("bitmap.csv", switches)
    write_csv("tasks.csv", tasks)
    print("Bitmap OFF to ON: root and plan changes across", 10000 * len(switches), "pairs:",
          sum(r["root_plan_rows_changed"] for r in switches),
          sum(r["canonical_plan_changed"] for r in switches))

    rows = []
    for method, label in selectors.items():
        by_dataset = {r["dataset"]: r for r in comparisons if r["method"] == method and r["bitmap"] == "on"}
        row = [label]
        for d in DATASETS:
            r = by_dataset[d]
            row.extend([f"{r['ref_saving_pct']:.3f}", f"{r['rev_saving_pct']:.3f}"])
        rows.append(row + [f"{fmean(x['ref_saving_pct'] for x in by_dataset.values()):.3f}",
                           f"{fmean(x['ref_male'] for x in by_dataset.values()):.4f}",
                           f"{sum(x['rows_changed'] for x in by_dataset.values()):,}",
                           f"{sum(x['plans_changed'] for x in by_dataset.values()):,}"])
    block("Cost", rows)

    rows = []
    for d in (*DATASETS, "overall"):
        row = [d.replace("dmv", "DMV") if d == "dmv11" else d.capitalize()]
        for m in EXTREMES:
            group = [r for r in extremes if r["bitmap"] == "on" and r["method"] == m
                     and (d == "overall" or d == r["dataset"])]
            row.extend([f"{fmean(x['male_saving_pct'] for x in group):.2f}",
                        f"{fmean(x['cost_saving_pct'] for x in group):.3f}",
                        sum(x["plans_changed"] for x in group)])
        rows.append(row)
    block("Priority", rows)
    block("TaskCost", [[r["training"], f"{r['root_male']:.5f}", f"{r['subset_male']:.5f}",
                        f"{r['mean_tcpc']:,.2f}", "--" if r["training"] == "Root" else f"{r['saving_pct']:.3f}"]
                       for r in tasks])
