"""Generate paper tables and vector figures from the committed experimental results."""
import json
import statistics
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator, FormatStrFormatter

import argparse
import csv

from oass import join, join_figure
from oass.study import (INPUTS, check_inputs, read, selections, measurements,
                        exact_results, timings, candidate_checks)


datasets = ["Census13", "Forest10", "DMV11", "Power7"]
D = [name.lower() for name in datasets]
selectors = {
    "cords": "CORDS", "statadvisor": "StatAdvisor", "nominal": "Nominal",
    "joint_greedy": "Joint-Greedy", "local_min": "Local-Min", "global_min": "Global-Min",
    "local_max": "Local-Max", "global_max": "Global-Max",
}
def compute():
    global arms, physical, slots, exact, timing
    check_inputs()
    arms = {r["logical_arm_id"]: r for r in read("deployments")}
    assert len(arms) == 328
    selections(arms)
    measurements(arms)
    physical = read("orders")
    exact = exact_results(physical)
    slots = {(a["dataset"], a["method"], a["budget"]): a for a in arms.values()
             if a["role"] == "rq1_primary" and a["budget"] in (5, 8)}
    assert len(slots) == 64
    by_order = {(r["dataset"], tuple(r["order_ids"])): r for r in physical}
    for a in slots.values():
        r = by_order[a["dataset"], tuple(a["deployment_order_ids"])]
        assert a["selected_set_id"] == r["selected_set_id"]
        assert abs(a["root_plan_rows_male"] - r["male_ln"]) < 1e-11
    timing = timings()
    candidate_checks()


def arm(d, m, b):
    if m in ("all", "noext"):
        return arms[f"{d}|{m}"]
    if m in ("canonical", "train-min"):
        return arms[f"{d}|joint_greedy|B{b}|diagnostic-{m}"]
    return arms[f"{d}|{m}|B{b}"]


def deployed(d, m, b):
    return arm(d, m, b)["root_plan_rows_male"]


def risk(d, m, b, key):
    return exact[slots[d, m, b]["selected_set_id"]][key + "_sum"] / 10000


def test_risk(d, m, b):
    return tuple(risk(d, m, b, key) for key in ("uniform_permutation_mean", "G_max", "F_max"))


def report():
    for m in ["canonical", "joint_greedy", "train-min", "local_min", "global_min"]:
        print(m, "B8", statistics.mean(deployed(d, m, 8) for d in D))
    # Test minima diagnose the fixed Nominal sets after selection.
    # Global-Min always uses its frozen Train order.
    nom_best = [risk(d, "nominal", 8, "G_min") for d in D]
    learned = [deployed(d, "global_min", 8) for d in D]
    for d, best, actual in zip(D, nom_best, learned):
        assert arm(d, "nominal", 8)["actual_k"] == arm(d, "global_min", 8)["actual_k"] == 8
        print(d, "B8 Nominal canonical / Test minimum / Global-Min deployed",
              deployed(d, "nominal", 8), best, actual)
    print("B8 Nominal Test minimum mean", statistics.mean(nom_best),
          "Global-Min below fixed-set minimum", sum(x < y for x, y in zip(learned, nom_best)))
    for m in ("nominal", "joint_greedy", "train-min"):
        reference = statistics.mean(deployed(d, m, 8) for d in D)
        print(m, "B8 mean", reference, "Global-Min reduction (%)",
              100 * (1 - statistics.mean(learned) / reference))
    for m in ("train-min", "global_min"):
        print(m, "B5 mean", statistics.mean(deployed(d, m, 5) for d in D))
    for m in ("joint_greedy", "train-min", "local_min"):
        changes = [(d, b, deployed(d, "global_min", b) - deployed(d, m, b))
                   for d in D for b in range(1, 9)]
        print(m, "Global-Min wins", sum(v < -1e-12 for _, _, v in changes),
              "ties", sum(abs(v) <= 1e-12 for _, _, v in changes),
              "losses", [x for x in changes if x[2] > 1e-12])
    print("Orientations and orders", sum(x["orientation_representatives"] for x in exact.values()),
          sum(x["permutation_count"] for x in exact.values()))
    frozen = [r for r in physical if {"complete_factorial", "frozen_sample"}.intersection(r["roles"])]
    print("Frozen orders and changed rows", len(frozen), sum(r["plan_rows_changed_vs_canonical"] for r in frozen))
    print("Sets varying in Plan Rows", len({r["selected_set_id"] for r in physical
                                           if r["plan_rows_changed_vs_canonical"]}))


def make_figures():
    plt.rcParams.update({"pdf.fonttype": 42, "font.size": 8, "axes.linewidth": .55,
                         "xtick.labelsize": 7, "ytick.labelsize": 7})
    colors = ["#777777", "#946c38", "#833d91", "#247343", "#559ad0", "#124979", "#e69359", "#aa3f17"]
    for curves, filename in [(True, "rq1-budget-curves"), (False, "rq2-b8-order-spread")]:
        fig, axes = plt.subplots(1, 4, figsize=(7, 1.95 if curves else 1.82))
        fig.subplots_adjust(left=.055 if curves else .117, bottom=.17, top=.76 if curves else .77,
                            right=.982, wspace=.39 if curves else .16)
        for ax, d, label in zip(axes, D, datasets):
            ax.set_title(label, fontsize=8, pad=3, weight="bold")
            ax.spines[["right", "top"]].set_visible(False)
            ax.tick_params(length=2, pad=2)
            ax.grid(axis="y" if curves else "x", lw=.4, color=".86")
            ax.set_axisbelow(True)
            if curves:
                ax.set_xticks(range(1, 9))
                ax.set_xlim(.8, 8.2)
                ax.yaxis.set_major_locator(MaxNLocator(5, steps=[1, 2, 4, 5, 10]))
                ax.yaxis.set_major_formatter(FormatStrFormatter("%.2f"))
            else:
                ax.set_yticks(range(8), list(selectors.values()) if ax is axes[0] else [])
                ax.set_ylim(7.55, -.55)
                ax.tick_params(axis="y", length=0)
                ax.xaxis.set_major_locator(MaxNLocator(4))
                ax.xaxis.set_major_formatter(FormatStrFormatter("%.2f"))
                ax.margins(x=.08)
            for j, (m, name) in enumerate(selectors.items()):
                if curves:
                    ax.plot(range(1, 9), [deployed(d, m, b) for b in range(1, 9)],
                            color=colors[j], label=name, marker="os^Dvs^o"[j], ms=3,
                            lw=1, mew=.7, mfc="white" if j in (0, 2, 4, 6) else colors[j],
                            ls="--" if j in (1, 3, 4, 6) else "-")
                else:
                    lo, mu, hi = [risk(d, m, 8, k) for k in ("G_min", "uniform_permutation_mean", "G_max")]
                    ax.plot([lo, hi], [j, j], color=colors[j], lw=1.6, solid_capstyle="butt")
                    ax.plot([lo, hi], [j, j], "|", ms=4, color=colors[j])
                    ax.plot(mu, j, "o", color="black", ms=2.7)
                    ax.plot(deployed(d, m, 8), j, "s", mfc="none", mec="black", ms=4.6, mew=.65)
            if curves:
                ax.axhline(deployed(d, "noext", 0), color=".25", lw=.9, ls=":", label="NoExt")
        if curves:
            handles, labels = axes[0].get_legend_handles_labels()
            axes[0].set_ylabel("MALE", fontsize=7, labelpad=1)
        else:
            handles = [Line2D([], [], color=".3", marker="|", lw=1.5),
                       Line2D([], [], marker="o", color="k", ls="", ms=3),
                       Line2D([], [], marker="s", color="k", mfc="none", ls="", ms=4.6)]
            labels = ["Exact range", "Uniform mean", "Deployed order"]
        fig.legend(handles, labels, loc="upper center", ncol=len(labels), frameon=False,
                   fontsize=6.7 if curves else 7.5, columnspacing=.95, handlelength=1.7, handletextpad=.35)
        fig.savefig(out / (filename + ".pdf"), metadata={"CreationDate": None})
        plt.close(fig)


def make_tables():
    blocks = []

    def block(name, rows):
        lines = [" & ".join(map(str, row)) + r" \\" for row in rows]
        blocks.append(r"\newcommand{\rows" + name + "}{%\n" + "\n".join(lines) + "\n}")

    def replay_row(name, orders):
        # An extremal order already covered by another role stays in the main check.
        extrema = {"test_extreme_min", "test_extreme_max"}
        assert all(r["roles"] for r in orders)
        main = [r for r in orders if set(r["roles"]) - extrema]
        sets = {r["selected_set_id"] for r in main}
        assert sets == {r["selected_set_id"] for r in orders}
        return [name, len(sets), f"{len(main):,}", len(orders) - len(main),
                f"{sum(r['replay_match_count'] for r in orders):,}"]

    rows = [replay_row(name, [r for r in physical if r["dataset"] == d])
            for d, name in zip(D, datasets)]
    total = replay_row(r"\midrule Total", physical)
    assert total[1:] == [47, "4,931", 40, "49,710,000"]
    rows.append(total)
    block("Replay", rows)
    rows = []
    labels = {"noext": "NoExt", "all": "All"}
    for m, name in selectors.items():
        labels[m] = name
        if m == "joint_greedy":
            labels["train-min"] = "Reorder"
    # Compare unrounded MALE, including Reorder, within each budget.
    best = {(d, b): min(deployed(d, m, b) for m in [*selectors, "train-min"])
            for d in D for b in (5, 8)}
    for m, label in labels.items():
        for b in ([0] if m in ("noext", "all") else [5, 8]):
            row = [label if b != 8 else "", "--" if m == "all" else b]
            for d in D:
                a = arm(d, m, b)
                score = deployed(d, m, b)
                male = f"{score:.5f}"
                if b in (5, 8) and score == best[d, b]:
                    male = r"\textbf{" + male + "}"
                row.extend([a["actual_k"], male,
                            f"{a['q_error_p95_linear']:.2f}", f"{a['q_error_p99_linear']:.2f}"])
            rows.append(row)
    block("Accuracy", rows)
    rows = []
    for m, name in selectors.items():
        row = [name]
        for b in (5, 8):
            for key in ("F_min", "G_min", "Z_canonical", "uniform_permutation_mean", "G_max", "F_max"):
                row.append(f"{statistics.mean(risk(d,m,b,key) for d in D):.5f}")
        rows.append(row)
    block("Risk", rows)
    rows = []
    for m, name in selectors.items():
        row = [name]
        for d in D:
            t = exact[slots[d, m, 8]["selected_set_id"]]
            row.extend([t["selected_count"], t["conflict_pair_count"], t["orientation_representatives"],
                        f"{(t['G_max_sum']-t['G_min_sum'])/10000:.4f}"])
        rows.append(row)
    block("Structure", rows)
    rows = []
    for key, label in [("Z_canonical", "Canonical"), ("uniform_permutation_mean", "Uniform"),
                       ("G_max", "Worst")]:
        values = [statistics.mean(risk(d,m,b,key) for d in D for b in (5,8))
                  for m in ("nominal", "global_max", "local_max")]
        n, g, l = values
        rows.append([label, *[f"{x:.5f}" for x in values],
                     f"{100*(1-g/n):+.2f}", f"{100*(1-g/l):+.2f}"])
    block("Comparisons", rows)

    rows = []
    for key, label in [("nominal", "Nominal"), ("joint_greedy", "Joint-Greedy"),
                       ("joint_greedy_reorder", "Reorder"), ("local_min", "Local-Min"),
                       ("global_min", "Global-Min"), ("local_max", "Local-Max"),
                       ("global_max", "Global-Max")]:
        row = [label]
        for d in D:
            result = timing["stage_a"][d][key]
            k = result["actual_k"]
            # Stage A charges the shared Joint prefix and Python bookkeeping.
            wall = statistics.median(result["wall_seconds_per_repeat"])
            row.append(f"{wall:.2f}" + (f" ({k})" if k < 8 else ""))
        rows.append(row)
    block("Time", rows)

    def completions(dataset, track):
        repeats = timing["tracks"][f"{dataset}/{track}"]["repeats"]
        assert len(repeats) == 3
        return sum(r["completed_depth_count"] == 12 for r in repeats)

    rows = []
    for d, name in zip(D, datasets):
        for key in ("global_min", "global_max"):
            ablation = timing["stage_b_greedy"][d][key]
            ratios = [ablation["median_speedup_" + pair] for pair in
                      ("full_over_orientation_dfs", "orientation_dfs_over_group_bound",
                       "full_over_group_bound")]
            plain = completions(d, key + "_unpruned")
            bounded = completions(d, key + "_group_bound")
            rows.append([name if key == "global_min" else "", selectors[key],
                         *[f"{x:.2f}" for x in ratios], f"({plain}, {bounded})"])
    block("Bound", rows)
    block("JoinRuntime", join.export(out, write_csv))
    join_figure.draw(join_figure.case(), out)

    # Figure 4 uses the full permutation distribution, including tied orders.
    bars = []
    for label, d in zip(datasets, D):
        for b in (5, 8):
            mn, gn, _ = test_risk(d, 'nominal', b)
            mg, gg, _ = test_risk(d, 'global_max', b)
            avg = mn - mg
            excess = (gn - mn) - (gg - mg)
            assert avg >= 0 and excess >= 0 and gn - gg <= .14
            bars.append((label, b, avg, excess, gn - gg, gn))
    fig, ax = plt.subplots(figsize=(7, 2.7), layout="constrained")
    positions = range(len(bars))
    ax.bar(positions, [r[2] for r in bars], label="Mean reduction", color="#124979")
    ax.bar(positions, [r[3] for r in bars], bottom=[r[2] for r in bars],
           label="Excess above mean", color="#e69359")
    ax.set_xticks(positions, [f"{r[0]}\nB{r[1]}" for r in bars])
    ax.set_ylabel("Worst-order MALE reduction")
    ax.legend(frameon=False)
    fig.savefig(out / "rq2-decomposition.pdf", metadata={"CreationDate": None})
    plt.close(fig)
    gain = sum(r[4] for r in bars)
    print(f'Mean share: {sum(r[2] for r in bars)/gain:.4%}')
    rest = [r for r in bars if r[0] != 'DMV11']
    print(f'Excluding DMV11: {sum(r[4] for r in rest)/sum(r[5] for r in rest):.4%}')
    lines = [rf'\riskbar{{{i}}}{{{label}}}{{{b}}}{{{avg:.9f}}}{{{total:.9f}}}'
             for i, (label, b, avg, _, total, _) in enumerate(bars)]
    blocks.append(r'\newcommand{\riskbars}{%'+'\n'+'\n'.join(lines)+'\n}')
    (out/'tables.tex').write_text('\n\n'.join(blocks)+'\n')


def write_csv(name, rows):
    with (out / name).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, lineterminator="\n", fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def export():
    write_csv("accuracy.csv", [{k: a[k] for k in ("logical_arm_id", "actual_k",
              "root_plan_rows_male", "q_error_p95_linear", "q_error_p99_linear",
              "plan_rows_change_count_vs_noext")} for a in arms.values()])
    write_csv("risk.csv", [dict(logical_arm_id=a["logical_arm_id"], **{
              (k if k.startswith("linear") else k.removesuffix("_sum")): v/10000 if k.endswith("_sum") and not k.startswith("linear") else v
              for k, v in exact[a["selected_set_id"]].items()}) for a in slots.values()])
    prep = json.loads((INPUTS / "preparation.json").read_text())
    print("Train EXPLAIN count", sum(r["baseline_and_singleton_explain_calls"] for r in prep.values()))
    write_csv("timing.csv", [dict(dataset=d, method=m, k=row["actual_k"],
              wall_seconds=statistics.median(row["wall_seconds_per_repeat"]),
              loading_seconds=statistics.median(prep[d]["loader_seconds"]),
              acquisition_seconds=prep[d]["coefficient_acquisition_seconds"])
              for d in D for m, row in timing["stage_a"][d].items()])
    learned = statistics.mean(deployed(d, "joint_greedy", 8) for d in D)
    canonical = statistics.mean(deployed(d, "canonical", 8) for d in D)
    print(f"B8 Joint-Greedy same-set reduction: {100*(1-learned/canonical):.3f}%")
    for key in ("Z_canonical", "uniform_permutation_mean", "G_max"):
        nominal, robust = [statistics.mean(risk(d, m, b, key) for d in D for b in (5, 8))
                           for m in ("nominal", "global_max")]
        print(f"Global-Max vs Nominal {key} reduction: {100*(1-robust/nominal):+.3f}%")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/paper"))
    out = parser.parse_args().out
    out.mkdir(exist_ok=True, parents=True)
    compute()
    report()
    export()
    make_tables()
    make_figures()
    print("Results in", out)
