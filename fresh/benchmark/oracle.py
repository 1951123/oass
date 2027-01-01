"""Port of the source study exact solver paths, local S3 matching/loss semantics; no dependency repo."""
from __future__ import annotations
import itertools,math,time
from typing import Any
import numpy as np

def conflict_masks(endpoints: list[tuple[int, int]]) -> tuple[int, ...]:
    return tuple(sum(1 << j for j, other in enumerate(endpoints)
                     if j != i and set(edge).intersection(other))
                 for i, edge in enumerate(endpoints))


def add_arc(reach: tuple[int, ...], before: int, after: int) -> tuple[int, ...] | None:
    if before == after or reach[after] & (1 << before):
        return None
    result = list(reach)
    successors = reach[after] | (1 << after)
    for node in range(len(reach)):
        if node == before or reach[node] & (1 << before):
            result[node] |= successors
    return tuple(result)


def build_group_tables(data: Any, selected: tuple[int, ...]):
    """Build the same occurrence-mask/matching-loss table for all Stage B arms."""
    k = len(selected)
    conflicts = conflict_masks([data.endpoint_indices[i] for i in selected])
    occurrence_masks = np.zeros(len(data.truth), dtype=np.uint16)
    for local, global_index in enumerate(selected):
        occurrence_masks |= data.eligible[:, global_index].astype(np.uint16) << local
    unique, inverse = np.unique(occurrence_masks, return_inverse=True)
    row_order = np.argsort(inverse, kind="stable")
    sizes = np.bincount(inverse, minlength=len(unique))
    boundaries = np.cumsum(sizes)
    from graphs import iter_maximal_matchings
    matching_iterator = iter_maximal_matchings
    groups = []
    start = 0
    for group_index, raw_mask in enumerate(unique.tolist()):
        end = int(boundaries[group_index])
        rows = row_order[start:end]
        start = end
        edge_ids = tuple(data.ids[selected[i]] for i in range(k) if raw_mask & (1 << i))
        endpoints = {cid: data.endpoints[cid] for cid in edge_ids}
        local_table = {}
        for matching_ids in matching_iterator(edge_ids, endpoints):
            mask = 0
            matching = tuple(sorted(data.index[cid] for cid in matching_ids))
            for i, global_index in enumerate(selected):
                if global_index in matching:
                    mask |= 1 << i
            losses = data.loss_vector(rows, matching)
            local_table[mask] = math.fsum(float(value) for value in losses)
        groups.append((int(raw_mask), local_table))
    return groups, conflicts


def possible(mask: int, graph_mask: int, conflicts: tuple[int, ...], reach: tuple[int, ...]) -> bool:
    rejected = graph_mask & ~mask
    while rejected:
        bit = rejected & -rejected
        edge = bit.bit_length() - 1
        blockers = mask & conflicts[edge]
        if not blockers or not (blockers & ~reach[edge]):
            return False
        rejected ^= bit
    return True


def exact_dfs_extreme(data: Any, selected: tuple[int, ...], groups: list[Any],
                      conflicts: tuple[int, ...], direction: str, use_bound: bool) -> dict[str, Any]:
    """Exact conflict-orientation DFS with safe group bounds and lex ties."""
    n = len(selected)
    pairs = tuple((i, j) for i in range(n) for j in range(i + 1, n)
                  if conflicts[i] & (1 << j))
    counters = {"nodes_visited": 0, "bound_evaluations": 0,
                "nodes_pruned": 0, "leaves_scored": 0}
    best = math.inf if direction == "min" else -math.inf
    best_order: tuple[int, ...] | None = None

    def topo(reach: tuple[int, ...]) -> tuple[int, ...]:
        remaining = (1 << n) - 1
        order = []
        while remaining:
            available = remaining
            bits = remaining
            while bits:
                bit = bits & -bits
                available &= ~reach[bit.bit_length() - 1]
                bits ^= bit
            if not available:
                raise AssertionError("cyclic orientation closure")
            bit = available & -available
            order.append(bit.bit_length() - 1)
            remaining ^= bit
        return tuple(order)

    def visit(pos: int, reach: tuple[int, ...]) -> None:
        nonlocal best, best_order
        counters["nodes_visited"] += 1
        if use_bound and best_order is not None:
            counters["bound_evaluations"] += 1
            bounds = []
            for graph_mask, table in groups:
                feasible = [loss for matching, loss in table.items()
                            if possible(matching, graph_mask, conflicts, reach)]
                if not feasible:
                    raise AssertionError("orientation state has no feasible matching superset")
                bounds.append(min(feasible) if direction == "min" else max(feasible))
            bound = math.fsum(bounds)
            # Strict comparison is intentional: equal bounds may hide a
            # lexicographically smaller exact witness.
            if ((direction == "min" and bound > best) or
                    (direction == "max" and bound < best)):
                counters["nodes_pruned"] += 1
                return
        while pos < len(pairs):
            left, right = pairs[pos]
            pos += 1
            if reach[left] & (1 << right) or reach[right] & (1 << left):
                continue
            lr = add_arc(reach, left, right)
            rl = add_arc(reach, right, left)
            if lr is None or rl is None:
                raise AssertionError("unordered pair lacks an acyclic orientation")
            visit(pos, lr)
            visit(pos, rl)
            return
        order = topo(reach)
        local_ids = tuple(data.ids[selected[i]] for i in order)
        value_terms = []
        for graph_mask, table in groups:
            accepted = 0
            for edge in order:
                bit = 1 << edge
                if graph_mask & bit and not (accepted & conflicts[edge]):
                    accepted |= bit
            value_terms.append(table[accepted])
        value = math.fsum(value_terms)
        counters["leaves_scored"] += 1
        better = value < best if direction == "min" else value > best
        if better or (value == best and (best_order is None or local_ids < tuple(data.ids[selected[i]] for i in best_order))):
            best, best_order = value, order

    visit(0, (0,) * n)
    if best_order is None:
        raise AssertionError("orientation space empty")
    return {"objective_sum": best,
            "witness_ids": [data.ids[selected[i]] for i in best_order],
            "conflict_pair_count": len(pairs),
            "orientation_count": counters["leaves_scored"],
            **counters}


def score_order(order: tuple[int, ...], groups: list[Any], conflicts: tuple[int, ...]) -> float:
    terms = []
    for graph_mask, table in groups:
        accepted = 0
        for edge in order:
            bit = 1 << edge
            if graph_mask & bit and not (accepted & conflicts[edge]):
                accepted |= bit
        terms.append(table[accepted])
    return math.fsum(terms)


def update_outer_greedy_min(current_best: float, current_winner: int | None,
                            candidate_index: int, candidate_risk: float) -> tuple[float, int | None]:
    """Outer strict-improvement greedy always minimizes its chosen risk."""
    if candidate_risk < current_best:
        return candidate_risk, candidate_index
    return current_best, current_winner


def run_global_greedy_ablation(data: Any, direction: str, method: str, repeat: int) -> dict[str, Any]:
    """Run one B8 Global selector with a fixed inner exact-scoring algorithm."""
    started = time.perf_counter()
    all_rows = np.arange(len(data.truth), dtype=np.int64)
    current = math.fsum(float(x) for x in data.loss_vector(all_rows, ()))
    selected: tuple[int, ...] = ()
    insertion: list[int] = []
    rounds = []
    stop_reason = "budget_reached"
    for depth in range(1, 9):
        candidate_rows = []
        # Both Global-Min and Global-Max are *risk objectives* minimized by
        # the outer strict-improvement greedy.  The name selects the inner
        # shared-order extremum (min G or max G), not the outer direction.
        best_value = math.inf
        winner = None
        for index in range(len(data.ids)):
            if index in selected:
                continue
            trial = tuple(sorted((*selected, index), key=lambda i: data.ids[i]))
            table_started = time.perf_counter()
            groups, conflicts = build_group_tables(data, trial)
            table_seconds = time.perf_counter() - table_started
            search_started = time.perf_counter()
            if method == "full_permutation":
                scored = full_permutation_extreme(data, trial, groups, conflicts,
                    "min" if direction == "global_min" else "max")
            elif method == "orientation_dfs":
                scored = exact_dfs_extreme(data, trial, groups, conflicts,
                    "min" if direction == "global_min" else "max", False)
            elif method == "group_bound":
                scored = exact_dfs_extreme(data, trial, groups, conflicts,
                    "min" if direction == "global_min" else "max", True)
            else:
                raise ValueError(method)
            search_seconds = time.perf_counter() - search_started
            value = float(scored["objective_sum"])
            candidate_rows.append({"candidate_id": data.ids[index], "objective_sum": value,
                "witness_ids": scored["witness_ids"], "table_build_seconds": table_seconds,
                "search_seconds": search_seconds,
                "orientation_count": scored.get("orientation_count"),
                "leaves_scored": scored.get("leaves_scored"),
                "nodes_visited": scored.get("nodes_visited"),
                "nodes_pruned": scored.get("nodes_pruned"),
                "bound_evaluations": scored.get("bound_evaluations")})
            best_value, winner = update_outer_greedy_min(best_value, winner, index, value)
        strict = winner is not None and best_value < current
        committed = data.ids[winner] if strict else None
        row = {"depth": depth, "candidate_count": len(candidate_rows),
            "previous_objective_sum": current, "best_candidate_objective_sum": best_value,
            "best_candidate_id": data.ids[winner] if winner is not None else None,
            # Match the frozen runner's winner field: a candidate is a winner
            # only when it is committed under strict improvement.
            "winner_id": committed,
            "committed_id": committed, "stop_reason": None if strict else "no_strict_improvement",
            "candidate_scores": candidate_rows,
            "round_seconds": math.fsum(float(x["table_build_seconds"]) + float(x["search_seconds"])
                                        for x in candidate_rows)}
        rounds.append(row)
        if not strict:
            stop_reason = "no_strict_improvement"
            break
        current = best_value
        selected = tuple(sorted((*selected, winner), key=lambda i: data.ids[i]))
        insertion.append(winner)
    ids = [data.ids[i] for i in selected]
    return {"dataset": data.dataset, "direction": direction, "method": method,
        "repeat": repeat, "actual_k": len(selected), "selected_ids": ids,
        "insertion_order_ids": [data.ids[i] for i in insertion],
        "stop_reason": stop_reason, "rounds": rounds,
        "selection_seconds": time.perf_counter() - started,
        "score_seconds_sum": math.fsum(r["round_seconds"] for r in rounds),
        "candidate_score_count": sum(r["candidate_count"] for r in rounds),
        "verification": "pending_outside_timer"}


def full_permutation_extreme(data: Any, selected: tuple[int, ...], groups: list[Any],
                             conflicts: tuple[int, ...], direction: str) -> dict[str, Any]:
    best = math.inf if direction == "min" else -math.inf
    best_order = None
    for order in itertools.permutations(range(len(selected))):
        value = score_order(order, groups, conflicts)
        ids = tuple(data.ids[selected[i]] for i in order)
        better = value < best if direction == "min" else value > best
        if better or (value == best and (best_order is None or ids < best_order[0])):
            best, best_order = value, (ids, order)
    if best_order is None:
        raise AssertionError("permutation space is empty")
    return {"objective_sum": best, "witness_ids": list(best_order[0]),
            "permutation_count": math.factorial(len(selected))}


