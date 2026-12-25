"""Grouped bounds used in the timed search, adapted to accept local IDs."""
import math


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


def exact_dfs_extreme(ids, groups,
                      conflicts: tuple[int, ...], direction: str, use_bound: bool) -> dict:
    """Exact conflict-orientation DFS with safe group bounds and lex ties."""
    n = len(ids)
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
        local_ids = tuple(ids[i] for i in order)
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
        if better or (value == best and (best_order is None or local_ids < tuple(ids[i] for i in best_order))):
            best, best_order = value, order

    visit(0, (0,) * n)
    if best_order is None:
        raise AssertionError("orientation space empty")
    return {"objective_sum": best,
            "witness_ids": [ids[i] for i in best_order],
            "conflict_pair_count": len(pairs),
            "orientation_count": counters["leaves_scored"],
            **counters}
