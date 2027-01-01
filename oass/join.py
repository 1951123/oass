"""Recompute the archived three-table Join study from public numerical inputs."""
import json
import math
import statistics as st
from collections import Counter, defaultdict
from .study import read

RANDOM = [f"R{i}" for i in range(1, 9)]
RISK = ["C", "D", *RANDOM]
ARMS = ["NoExt", "A", "B", *RISK]
PAIRS = ["AD", "BD", "AB", "CD", "AC"]


def loss(rows, truth):
    return abs(math.log(max(1, rows) / max(1, truth)))


def paired(values, design):
    """Estimate a population total from paired contrasts in the input units."""
    total = variance = 0.
    for group, (N, n) in design.items():
        x = values[group]
        assert len(x) == n
        total += N * st.mean(x)
        variance += N * (N - n) * st.variance(x) / n
    width = 1.96 * math.sqrt(variance)
    return dict(estimate=total, ci95=[total-width, total+width])


def concentration(sample_cd, design):
    """Rank sampled occurrences by weighted C minus D savings in seconds."""
    ranked = []
    for q, (h, c, d) in sample_cd.items():
        N, n = design[h]
        ranked.append((N/n * (c - d) / 1000, q))
    ranked.sort(key=lambda pair: (-pair[0], pair[1]))
    net = math.fsum(s for s, _ in ranked)
    assert net > 0
    result = dict(net_seconds=net, top_id=ranked[0][1])
    for k in (1, 10, 100):
        saved = math.fsum(s for s, _ in ranked[:k])
        # Shares can exceed 100% because the denominator includes regressions.
        result[f'top_{k}'] = dict(seconds=saved, share_of_net_pct=100 * saved / net)

    # Descriptive sensitivity check only. After dropping the top k pairs,
    # keep N_h fixed and give each retained pair weight N_h / (n_h - k_h).
    for k in (1, 10):
        retained = defaultdict(list)
        for _, q in ranked[k:]:
            h, c, d = sample_cd[q]
            retained[h].append((c, d))
        before = after = 0.
        for h, (N, _) in design.items():
            before += N * st.mean(c for c, _ in retained[h]) / 1000
            after += N * st.mean(d for _, d in retained[h]) / 1000
        result[f'omit_{k}'] = dict(net_seconds=before - after,
                                    reduction_pct=100 * (1 - after / before))
    return result


def derive():
    design_input, census, timed = read("join-design"), read("join-census"), read("join-timing")
    assert set(design_input["orders"]) == set(ARMS)
    assert design_input["risk_set"] == RISK
    assert len(design_input["candidates"]) == 17 and design_input["budget"] == 8
    orders = design_input["orders"]
    assert not orders["NoExt"] and sorted(orders["A"]) == sorted(orders["B"])
    assert orders["A"] == sorted(orders["A"]) and orders["C"] == sorted(orders["C"])
    assert all(sorted(orders[a]) == sorted(orders["C"]) for a in RISK)
    assert all(len(orders[a]) == len(set(orders[a])) == 8 for a in ARMS if a != "NoExt")
    for a, order in orders.items():
        for table in design_input["table_order"]:
            assert [s for s in order if s.startswith("public."+table+":")] == design_input["projected_orders"][a][table]
    assert len(census) == 10000
    plans, fact, local, joins = {}, {}, defaultdict(list), defaultdict(list)
    for q, row in census.items():
        assert set(row["arms"]) == set(ARMS)
        plans[q] = {a: v["physical_sha256"] for a, v in row["arms"].items()}
        fact[q] = {a: row["arms"][a]["fact_estimate"] for a in ("C", "D")}
        for a, v in row["arms"].items():
            assert set(v["base"]) == set(design_input["table_order"])
            for log_error, nonempty in v["base"].values():
                assert log_error >= 0
                if nonempty:
                    local[a].append(log_error)
            joins[a].append(v["join_loss"])
    assert all(len(local[a]) == 25123 and len(joins[a]) == 10000 for a in ARMS)
    metrics = {a: dict(base=st.mean(local[a]), join=st.mean(joins[a])) for a in ARMS}
    changed = {q for q, p in plans.items() if len(set(p.values())) > 1}
    switches = {a+b: sum(p[a] != p[b] for p in plans.values()) for a, b in PAIRS}
    estimates = sum(v["C"] != v["D"] for v in fact.values())
    sample = {x["query_id"]: x for x in design_input["sample"]}
    assert len(sample) == len(timed) == 512
    design = {"changed": (len(changed), 128), "unchanged": (len(plans)-len(changed), 384)}
    assert Counter(x["stratum"] for x in sample.values()) == {k: v[1] for k,v in design.items()}
    times, risks = defaultdict(list), defaultdict(list)
    splits = {p: {k: {"sample_pairs":0,"weighted_delta_seconds":0.} for k in ("same_plan","changed_plan")} for p in PAIRS}
    differences = {k: defaultdict(list) for k in [*PAIRS, "risk_pp", "risk_pp_gt5", "risk_pp_gt10"]}
    sample_cd = {}
    for r in timed:
        q, h = r["query_id"], r["stratum"]
        assert q not in sample_cd and set(r["arms"]) == set(ARMS)
        assert h == sample[q]["stratum"] == ("changed" if q in changed else "unchanged")
        N, n = design[h]
        w = N/n
        assert (r["N_h"], r["n_h"]) == (N, n) and r["weight"] == w == sample[q]["weight"]
        t = {}
        for a, v in r["arms"].items():
            assert v["complete"] and v["statuses"] == {"ok": 4} and len(v["execution_ms"]) == 3
            assert v["physical_sha256"] == plans[q][a] and min(v["execution_ms"]) > 0
            t[a] = st.median(v["execution_ms"])
            times[a].append(w*t[a]/1000)
        sample_cd[q] = (h, t["C"], t["D"])
        for a, b in PAIRS:
            differences[a+b][h].append((t[b]-t[a])/1000)
            item=splits[a+b]["same_plan" if plans[q][a]==plans[q][b] else "changed_plan"]
            item["sample_pairs"]+=1;item["weighted_delta_seconds"]+=w*(t[b]-t[a])/1000
        fastest = min(t[a] for a in RISK)
        for threshold in (2,5,10):
            slow = {a: int(t[a] > threshold*fastest) for a in RISK}
            for a, value in slow.items():
                risks[a,threshold].append(w*value/len(plans))
            key="risk_pp" if threshold==2 else f"risk_pp_gt{threshold}"
            differences[key][h].append(100*(slow["D"]-st.mean(slow[a] for a in RANDOM))/len(plans))
    assert sample_cd.keys() == sample.keys()
    for a in ARMS:
        metrics[a]["seconds"] = math.fsum(times[a])
        if a in RISK:
            for threshold in (2,5,10):metrics[a][f"risk_gt{threshold}"] = math.fsum(risks[a,threshold])
    metrics["random_mean"] = {k: st.mean(metrics[a][k] for a in RANDOM) for k in metrics["D"]}
    contrasts = {k: paired(v, design) for k,v in differences.items()}
    for a,b in PAIRS:
        contrasts[a+b]["reduction_pct"] = 100*(1-metrics[b]["seconds"]/metrics[a]["seconds"])
    shares=concentration(sample_cd,design)
    shares["plan_change_share_of_net_pct"]=-100*splits["CD"]["changed_plan"]["weighted_delta_seconds"]/shares["net_seconds"]
    return dict(source="archived-three-table-join", metrics=metrics, physical_switches=switches,
                strata_population_sample=design, deployments=len(ARMS), timed=len(sample),
                changed_fact_estimates_CD=estimates, savings_concentration_CD=shares,
                contrasts_seconds_or_risk_pp=contrasts, plan_switch_contributions=splits)


def export(out, write_csv):
    result = derive()
    (out/"join-summary.json").write_text(json.dumps(result, indent=2, sort_keys=True)+"\n")
    write_csv("join.csv", [dict(arm=a, base=v["base"], join=v["join"], seconds=v["seconds"], risk_gt2=v.get("risk_gt2")) for a,v in result["metrics"].items()])
    write_csv("join-contrasts.csv", [dict(pair=k, estimate=v["estimate"],
              ci95_low=v["ci95"][0], ci95_high=v["ci95"][1], reduction_pct=v.get("reduction_pct"))
              for k,v in result["contrasts_seconds_or_risk_pp"].items()])
    labels = [("NoExt", "NoExt", "---"), ("A", r"\midrule Nominal", "Canonical"),
              ("B", "", "Train-Min"), ("C", r"\midrule Global-Min", "Canonical"),
              ("D", "", "Train-Min"), ("random_mean", "", "Random")]
    rows = []
    for key,name,order in labels:
        m=result["metrics"][key]
        rows.append([name, order, f"{m['base']:.4f}", f"{m['join']:.4f}", f"{m['seconds']:,.0f}"])
    return rows
