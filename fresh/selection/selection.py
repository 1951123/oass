"""Port of the source study Stage2 scoring/greedy; local imports only, identical arithmetic."""
from __future__ import annotations
import math,itertools,time
from typing import Any
import numpy as np
N=100000
BUDGETS=tuple(range(1,9))
FLOAT_ATOL=1e-9

class Stage2Scorer:
    """Small fixed-set scorer with cached per-graph loss tables and both local extrema."""

    def __init__(self, data, matching_iterator):
        from graphs import greedy_matching
        self.data = data
        self.matching_iterator = matching_iterator
        self.greedy_matching = greedy_matching
        self.cache: dict[tuple[int, ...], dict[str, Any]] = {}
        self.cache_builds = 0
        self.matching_loss_evaluations = 0
        self.order_evaluations = 0

    def _build(self, selected: tuple[int, ...]) -> dict[str, Any]:
        data = self.data
        k = len(selected)
        graph_masks = np.zeros(len(data.truth), dtype=np.uint16)
        for local_index, global_index in enumerate(selected):
            graph_masks |= data.eligible[:, global_index].astype(np.uint16) << local_index
        unique, inverse = np.unique(graph_masks, return_inverse=True)
        order_rows = np.argsort(inverse, kind="stable")
        sizes = np.bincount(inverse, minlength=len(unique))
        boundaries = np.cumsum(sizes)
        groups: dict[int, dict[tuple[int, ...], float]] = {}
        group_sizes: dict[int, int] = {}
        group_matching_counts: dict[int, int] = {}
        f_min_terms, f_max_terms, canonical_terms = [], [], []
        pos = 0
        for group_index, raw_mask in enumerate(unique.tolist()):
            end = int(boundaries[group_index])
            rows = order_rows[pos:end]
            pos = end
            graph = tuple(selected[i] for i in range(k) if raw_mask & (1 << i))
            ids = tuple(data.ids[i] for i in graph)
            endpoints = {cid: data.endpoints[cid] for cid in ids}
            matching_ids = tuple(self.matching_iterator(ids, endpoints))
            if not matching_ids:
                raise AssertionError("every finite graph must have a maximal matching")
            table: dict[tuple[int, ...], float] = {}
            row_min = np.full(len(rows), np.inf, dtype=np.float64)
            row_max = np.full(len(rows), -np.inf, dtype=np.float64)
            for matching_id_tuple in matching_ids:
                matching = tuple(data.index[cid] for cid in matching_id_tuple)
                losses = data.loss_vector(rows, matching)
                table[tuple(sorted(matching))] = math.fsum(float(x) for x in losses)
                np.minimum(row_min, losses, out=row_min)
                np.maximum(row_max, losses, out=row_max)
                self.matching_loss_evaluations += 1
            groups[int(raw_mask)] = table
            group_sizes[int(raw_mask)] = len(rows)
            group_matching_counts[int(raw_mask)] = len(matching_ids)
            f_min_terms.append(math.fsum(float(x) for x in row_min))
            f_max_terms.append(math.fsum(float(x) for x in row_max))
            matching = self.greedy_matching(selected, graph, data.endpoint_indices)
            canonical_terms.append(table[matching])
        self.cache_builds += 1
        return {
            "groups": groups,
            "group_sizes": group_sizes,
            "group_matching_counts": group_matching_counts,
            "f_min": math.fsum(f_min_terms),
            "f_max": math.fsum(f_max_terms),
            "canonical": math.fsum(canonical_terms),
            "graph_count": len(unique),
            "matching_count": sum(group_matching_counts.values()),
            "conflict_pair_count": conflict_count([data.endpoints[data.ids[i]] for i in selected]),
        }

    def fixed(self, selected: tuple[int, ...]) -> dict[str, Any]:
        selected = tuple(sorted(selected, key=lambda i: self.data.ids[i]))
        if selected not in self.cache:
            self.cache[selected] = self._build(selected)
        return self.cache[selected]

    def keep(self, *sets: tuple[int, ...]) -> None:
        keep = {tuple(sorted(items, key=lambda i: self.data.ids[i])) for items in sets}
        self.cache = {key: val for key, val in self.cache.items() if key in keep}

    def score(self, selected: tuple[int, ...], mode: str,
              priority: tuple[int, ...] | None = None) -> tuple[float, dict[str, Any]]:
        from graphs import greedy_matching
        selected = tuple(sorted(selected, key=lambda i: self.data.ids[i]))
        cached = self.fixed(selected)
        if mode == "local_min":
            return cached["f_min"], cached
        if mode == "local_max":
            return cached["f_max"], cached
        if mode == "priority":
            order = selected if priority is None else priority
            terms = []
            for raw_mask, table in sorted(cached["groups"].items()):
                graph = tuple(selected[i] for i in range(len(selected)) if raw_mask & (1 << i))
                terms.append(table[greedy_matching(order, graph, self.data.endpoint_indices)])
            return math.fsum(terms), cached
        if mode not in {"global_min", "global_max"}:
            raise ValueError(mode)
        extrema = orientation_extrema(self.data, selected, cached)
        self.order_evaluations += int(extrema["orientation_count"])
        return extrema["minimum_sum" if mode == "global_min" else "maximum_sum"], {**cached, **extrema}

def conflict_count(edges: list[tuple[str, str]]) -> int:
    return sum(bool(set(edges[i]).intersection(edges[j]))
               for i in range(len(edges)) for j in range(i + 1, len(edges)))

def lex_first_linear_extension(size: int, precedence: list[tuple[int, int]]) -> tuple[int, ...]:
    """Lexicographically first complete order satisfying one conflict orientation."""
    outgoing = [set() for _ in range(size)]
    indegree = [0] * size
    for left, right in precedence:
        if right not in outgoing[left]:
            outgoing[left].add(right)
            indegree[right] += 1
    order = []
    available = {i for i, degree in enumerate(indegree) if degree == 0}
    while available:
        node = min(available)
        available.remove(node)
        order.append(node)
        for nxt in sorted(outgoing[node]):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                available.add(nxt)
    if len(order) != size:
        raise AssertionError("orientation representative produced a cyclic precedence graph")
    return tuple(order)

def orientation_extrema(data, selected: tuple[int, ...], details: dict[str, Any]) -> dict[str, Any]:
    from graphs import conflict_pairs, representatives
    from graphs import greedy_matching
    edges = [data.endpoints[data.ids[i]] for i in selected]
    pairs = conflict_pairs(edges)
    lo, hi = math.inf, -math.inf
    lo_order = hi_order = None
    rep_count = 0
    for representative in representatives(edges):
        precedence = []
        rank = {candidate: rank for rank, candidate in enumerate(representative)}
        for left, right in pairs:
            precedence.append((left, right) if rank[left] < rank[right] else (right, left))
        order_local = lex_first_linear_extension(len(selected), precedence)
        order = tuple(selected[i] for i in order_local)
        terms = []
        for raw_mask, table in sorted(details["groups"].items()):
            graph = tuple(selected[i] for i in range(len(selected)) if raw_mask & (1 << i))
            terms.append(table[greedy_matching(order, graph, data.endpoint_indices)])
        value = math.fsum(terms)
        rep_count += 1
        order_ids = tuple(data.ids[i] for i in order)
        if value < lo or (value == lo and (lo_order is None or order_ids < lo_order)):
            lo, lo_order = value, order_ids
        if value > hi or (value == hi and (hi_order is None or order_ids < hi_order)):
            hi, hi_order = value, order_ids
    if lo_order is None or hi_order is None:
        raise AssertionError("orientation space must contain a complete priority")
    return {"minimum_sum": lo, "maximum_sum": hi,
            "minimum_order_ids": list(lo_order), "maximum_order_ids": list(hi_order),
            "orientation_count": rep_count, "conflict_pair_count": len(pairs),
            "permutation_count": math.factorial(len(selected))}

def bounded_greedy(data, scorer: Stage2Scorer, mode: str, budget: int = 8) -> dict[str, Any]:
    selected: tuple[int, ...] = ()
    insertion: list[int] = []
    current, _ = scorer.score(selected, mode=mode)
    rows = {0: {"indices": [], "insertion": [], "objective_sum": current, "stop_reason": None}}
    rounds = []
    stop_reason = "budget_reached"
    for depth in range(1, budget + 1):
        started = time.monotonic()
        best_value, best_index = current, None
        candidate_scores = []
        for index in range(len(data.ids)):
            if index in selected:
                continue
            trial = tuple(sorted((*selected, index), key=lambda i: data.ids[i]))
            score, details = scorer.score(trial, mode=mode)
            candidate_scores.append((data.ids[index], float(score)))
            if score < best_value:
                best_value, best_index = score, index
            # Keep just the frozen prefix and current winner trial in memory.
            if best_index is None:
                scorer.keep(selected)
            else:
                scorer.keep(selected, tuple(sorted((*selected, best_index), key=lambda i: data.ids[i])))
        elapsed = time.monotonic() - started
        print('greedy', mode, 'depth', depth, 'winner', best_index, 'seconds', round(elapsed,2), flush=True)
        if best_index is None:
            stop_reason = "no_strict_improvement"
            rounds.append({"depth": depth, "candidate_count": len(candidate_scores),
                           "previous_objective_sum": current, "winner_id": None,
                           "stop_reason": stop_reason, "elapsed_seconds": elapsed,
                           "candidate_scores": candidate_scores})
            for post_budget in range(depth, 9):
                rows[post_budget] = {"indices": list(selected), "insertion": list(insertion),
                                     "objective_sum": current, "stop_reason": stop_reason,
                                     "reused_after_early_stop": post_budget > depth}
            break
        previous = current
        selected = tuple(sorted((*selected, best_index), key=lambda i: data.ids[i]))
        insertion.append(best_index)
        current, winner_details = scorer.score(selected, mode=mode)
        scorer.keep(selected)
        rounds.append({"depth": depth, "candidate_count": len(candidate_scores),
                       "previous_objective_sum": previous, "winner_id": data.ids[best_index],
                       "objective_sum": current, "improvement": previous - current,
                       "stop_reason": None, "elapsed_seconds": elapsed,
                       "graph_count": winner_details["graph_count"],
                       "matching_count": winner_details["matching_count"],
                       "conflict_pair_count": winner_details["conflict_pair_count"],
                       "candidate_scores": candidate_scores})
        rows[depth] = {"indices": list(selected), "insertion": list(insertion),
                       "objective_sum": current, "stop_reason": None}
    return {"budgets": rows, "rounds": rounds, "final_stop_reason": stop_reason,
            "objective_evaluations": sum(row["candidate_count"] for row in rounds),
            "scorer_cache_builds": scorer.cache_builds,
            "matching_loss_evaluations": scorer.matching_loss_evaluations,
            "order_evaluations": scorer.order_evaluations}

def joint_greedy(data) -> dict[str, Any]:
    from graphs import iter_maximal_matchings
    scorer = Stage2Scorer(data, iter_maximal_matchings)
    selected: tuple[int, ...] = ()
    insertion: list[int] = []
    current, _ = scorer.score(selected, "priority", ())
    budgets = {0: {"indices": [], "insertion": [], "objective_sum": current}}
    rounds = []
    stopped = None
    for depth in BUDGETS:
        best_value, best_index = math.inf, None
        candidate_scores = []
        started = time.monotonic()
        for index in range(len(data.ids)):
            if index in selected:
                continue
            trial_order = (*insertion, index)
            trial_set = tuple(sorted(trial_order, key=lambda i: data.ids[i]))
            value, _ = scorer.score(trial_set, "priority", trial_order)
            candidate_scores.append((data.ids[index], float(value)))
            if value < best_value:
                best_value, best_index = value, index
            if best_index is None:
                scorer.keep(selected)
            else:
                scorer.keep(selected, tuple(sorted((*insertion, best_index), key=lambda i: data.ids[i])))
        elapsed = time.monotonic() - started
        print('joint', depth, 'seconds', round(elapsed,2), flush=True)
        if best_index is None:
            raise AssertionError("Joint-Greedy candidate set unexpectedly empty")
        if best_value >= current:
            stopped = "first_non_improving_priority_prefix"
            rounds.append({"depth": depth, "candidate_count": len(candidate_scores),
                "winner_id": data.ids[best_index], "previous_objective_sum": current,
                "best_objective_sum": best_value, "improvement": current - best_value,
                "stop_reason": stopped, "elapsed_seconds": elapsed,
                "candidate_scores": candidate_scores})
            for budget in range(depth, 9):
                budgets[budget] = {"indices": list(selected), "insertion": list(insertion),
                                   "objective_sum": current, "stop_reason": stopped,
                                   "reused_after_early_stop": budget > depth}
            break
        previous = current
        insertion.append(best_index)
        selected = tuple(sorted(insertion, key=lambda i: data.ids[i]))
        current = best_value
        budgets[depth] = {"indices": list(selected), "insertion": list(insertion),
                          "objective_sum": current, "stop_reason": None}
        scorer.keep(selected)
        rounds.append({"depth": depth, "candidate_count": len(candidate_scores),
            "winner_id": data.ids[best_index], "objective_sum": current,
            "previous_objective_sum": previous, "improvement": previous - current,
            "stop_reason": None, "elapsed_seconds": elapsed,
            "candidate_scores": candidate_scores})
    for budget in BUDGETS:
        budgets[budget]["ids"] = [data.ids[i] for i in budgets[budget].pop("indices")]
        budgets[budget]["insertion_order"] = [data.ids[i] for i in budgets[budget].pop("insertion")]
        budgets[budget]["actual_k"] = len(budgets[budget]["ids"])
    for round_row in rounds:
        round_row["candidate_scores"] = [{"candidate_id": cid, "objective_sum": value}
                                          for cid, value in round_row["candidate_scores"]]
    return {"budgets": budgets, "rounds": rounds,
            "final_stop_reason": stopped or "budget_8_reached",
            "selection_seconds": math.fsum(float(row["elapsed_seconds"]) for row in rounds),
            "objective_evaluations": sum(row["candidate_count"] for row in rounds),
            "matching_loss_evaluations": scorer.matching_loss_evaluations,
            "order_evaluations": scorer.order_evaluations}

def run_objective_method(data, method: str) -> dict[str, Any]:
    mode = {"nominal": "priority", "local_min": "local_min", "local_max": "local_max",
            "global_min": "global_min", "global_max": "global_max"}[method]
    from graphs import iter_maximal_matchings
    scorer = Stage2Scorer(data, iter_maximal_matchings)
    started = time.monotonic()
    result = bounded_greedy(data, scorer, mode)
    result["selection_seconds"] = time.monotonic() - started
    result["scorer_cache_builds"] = scorer.cache_builds
    result["matching_loss_evaluations"] = scorer.matching_loss_evaluations
    result["order_evaluations"] = scorer.order_evaluations
    for budget in BUDGETS:
        row = result["budgets"][budget]
        indices = row.pop("indices")
        insertion = row.pop("insertion")
        row["ids"] = [data.ids[i] for i in indices]
        row["insertion_order"] = [data.ids[i] for i in insertion]
        row["actual_k"] = len(indices)
    for rnd in result["rounds"]:
        rnd["candidate_scores"] = [{"candidate_id": cid, "objective_sum": value}
                                   for cid, value in rnd["candidate_scores"]]
    return result

def full_permutation_extrema(data, scorer: Stage2Scorer, ids: list[str]) -> dict[str, Any]:
    from graphs import greedy_matching
    selected = tuple(sorted((data.index[cid] for cid in ids), key=lambda i: data.ids[i]))
    details = scorer.fixed(selected)
    lo, hi = math.inf, -math.inf
    lo_order = hi_order = None
    count = 0
    for local_order in itertools.permutations(range(len(selected))):
        order = tuple(selected[i] for i in local_order)
        terms = []
        for raw_mask, table in sorted(details["groups"].items()):
            graph = tuple(selected[i] for i in range(len(selected)) if raw_mask & (1 << i))
            terms.append(table[greedy_matching(order, graph, data.endpoint_indices)])
        value = math.fsum(terms)
        order_ids = tuple(data.ids[i] for i in order)
        count += 1
        if value < lo or (value == lo and (lo_order is None or order_ids < lo_order)):
            lo, lo_order = value, order_ids
        if value > hi or (value == hi and (hi_order is None or order_ids < hi_order)):
            hi, hi_order = value, order_ids
    return {"minimum_sum": lo, "maximum_sum": hi,
            "minimum_order_ids": list(lo_order), "maximum_order_ids": list(hi_order),
            "permutation_count": count}

def selected_set_metrics(data, scorer: Stage2Scorer, ids: list[str], learned_order: list[str] | None = None) -> dict[str, Any]:
    selected = tuple(sorted((data.index[cid] for cid in ids), key=lambda i: data.ids[i]))
    details = scorer.fixed(selected)
    shared = orientation_extrema(data, selected, details)
    z_canonical, _ = scorer.score(selected, "priority", selected)
    z_learned = None
    if learned_order is not None:
        z_learned, _ = scorer.score(selected, "priority", tuple(data.index[cid] for cid in learned_order))
    fmin, fmax = float(details["f_min"]), float(details["f_max"])
    gmin, gmax = float(shared["minimum_sum"]), float(shared["maximum_sum"])
    if not (fmin <= gmin + FLOAT_ATOL and gmin <= z_canonical + FLOAT_ATOL
            and z_canonical <= gmax + FLOAT_ATOL and gmax <= fmax + FLOAT_ATOL):
        raise AssertionError(f"five-objective inequalities failed for {data.dataset}/{ids}")
    ambiguous_groups = [mask for mask, count in details["group_matching_counts"].items() if count > 1]
    ambiguous_occurrences = sum(details["group_sizes"][mask] for mask in ambiguous_groups)
    return {
        "selected_ids": sorted(ids), "actual_k": len(ids),
        "deployment_canonical_ids": sorted(ids),
        "shared_minimum_order_ids": shared["minimum_order_ids"],
        "shared_maximum_order_ids": shared["maximum_order_ids"],
        "z_canonical_sum": z_canonical, "z_canonical_mean": z_canonical / N,
        "z_learned_sum": z_learned, "z_learned_mean": None if z_learned is None else z_learned / N,
        "f_min_sum": fmin, "f_min_mean": fmin / N,
        "g_min_sum": gmin, "g_min_mean": gmin / N,
        "g_max_sum": gmax, "g_max_mean": gmax / N,
        "f_max_sum": fmax, "f_max_mean": fmax / N,
        "lower_relaxation_gap_sum": gmin - fmin,
        "lower_relaxation_gap_mean": (gmin - fmin) / N,
        "lower_relative_relaxation_gap": (gmin - fmin) / gmin if gmin else 0.0,
        "upper_relaxation_gap_sum": fmax - gmax,
        "upper_relaxation_gap_mean": (fmax - gmax) / N,
        "upper_relative_relaxation_gap": (fmax - gmax) / gmax if gmax else 0.0,
        "inequality_checks": {"F_min_le_G_min": fmin <= gmin + FLOAT_ATOL,
                              "G_min_le_Z_canonical": gmin <= z_canonical + FLOAT_ATOL,
                              "Z_canonical_le_G_max": z_canonical <= gmax + FLOAT_ATOL,
                              "G_max_le_F_max": gmax <= fmax + FLOAT_ATOL},
        "conflict_pair_count": shared["conflict_pair_count"],
        "orientation_representatives": shared["orientation_count"],
        "full_permutation_count": shared["permutation_count"],
        "eligible_graph_count": details["graph_count"],
        "maximal_matching_evaluations": details["matching_count"],
        "ambiguous_graph_count": len(ambiguous_groups),
        "ambiguous_occurrences": ambiguous_occurrences,
        "scheme_ambiguity_fraction": ambiguous_occurrences / N,
    }

def select_statadvisor(data, advisor_api, budgets=BUDGETS) -> tuple[dict[int, dict[str, Any]], dict[str, Any]]:
    # Same fixed-benefit adaptation as Stage0; the selected groups are independently
    # formed at each budget and then merged under the frozen shared-object rule.
    query_to_row = {qid: i for i, qid in enumerate(data.query_ids)}
    eligible = {data.query_ids[i]: [data.ids[j] for j in np.flatnonzero(data.eligible[i])]
                for i in range(len(data.truth))}

    def loss(qid, selected_ids):
        row = query_to_row[qid]
        indices = tuple(sorted((data.index[cid] for cid in selected_ids
                                if data.eligible[row, data.index[cid]]), key=lambda i: data.ids[i]))
        from graphs import greedy_matching
        matching = greedy_matching(indices, indices, data.endpoint_indices)
        estimate = float(data.baseline_raw[row])
        if matching:
            remaining, product = float(data.base_sel[row]), 1.0
            for index in matching:
                remaining /= float(data.simple[row, index])
                product *= float(data.stat[row, index])
            estimate = float(data.rel_tuples[row]) * (product * remaining)
        plan_rows = min(max(float(np.rint(estimate)), 1.0), 1e100)
        return abs(math.log(plan_rows) - math.log(max(1, int(data.truth[row]))))

    out = {}
    for budget in budgets:
        print(f"{data.dataset}: StatAdvisor B{budget}",flush=True)
        started = time.monotonic()
        fixed = advisor_api.statadvisor_style_select(candidate_ids=data.ids,
            eligible_by_task=eligible, weights={}, task_loss=loss, budget=budget)
        insertion = list(dict.fromkeys(cid for group in fixed.selected_groups for cid in group))
        out[budget] = {"ids": sorted(fixed.selected), "insertion_order": insertion,
                       "actual_k": len(fixed.selected), "stop_reason":
                           ("budget_reached" if len(fixed.selected) >= budget
                            else "no_positive_feasible_fixed_benefit_group"),
                       "task_group_count": len(fixed.task_groups),
                       "selected_groups": [list(g) for g in fixed.selected_groups],
                       "group_benefits": [{"ids": list(g), "benefit": float(v)}
                                          for g, v in sorted(fixed.group_benefits.items())],
                       "selection_seconds": time.monotonic() - started}
    return out, {"independent_budget_runs": len(budgets)}

