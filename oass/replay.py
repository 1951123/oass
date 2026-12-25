"""Rebuild exact Test risks directly from the two-column replay inputs."""
from collections import defaultdict
from itertools import combinations
import math

import numpy as np
from .bounds import conflict_masks, exact_dfs_extreme


def conflict_pairs(edges):
    return [(i, j) for i, j in combinations(range(len(edges)), 2)
            if set(edges[i]).intersection(edges[j])]


def representatives(edges):
    """One lexicographically first topological order per acyclic orientation."""
    k = len(edges)
    pairs = conflict_pairs(edges)

    def visit(pos, reach):
        # reach[u] is the bitset of strict successors in the current closure.
        while pos < len(pairs):
            i, j = pairs[pos]
            pos += 1
            if reach[i] >> j & 1 or reach[j] >> i & 1:
                continue  # Only the direction implied by this path is legal.
            for u, v in ((i, j), (j, i)):
                new = reach.copy()
                targets = reach[v] | (1 << v)
                for x in range(k):
                    if x == u or reach[x] >> u & 1:
                        new[x] |= targets
                yield from visit(pos, new)
            return

        remaining = (1 << k) - 1
        order = []
        while remaining:
            blocked = 0
            for u in range(k):
                if remaining >> u & 1:
                    blocked |= reach[u]
            available = remaining & ~blocked
            first = available & -available
            if not first:
                raise AssertionError("cycle in orientation")
            order.append(first.bit_length() - 1)
            remaining ^= first
        yield tuple(order)

    yield from visit(0, [0] * k)


def extension_count(k: int, precedence: list[tuple[int, int]]) -> int:
    pred = [0] * k
    for before, after in precedence:
        pred[after] |= 1 << before
    dp = [0] * (1 << k)
    dp[0] = 1
    for mask in range(1 << k):
        if not dp[mask]:
            continue
        for vertex in range(k):
            bit = 1 << vertex
            if not mask & bit and pred[vertex] & mask == pred[vertex]:
                dp[mask | bit] += dp[mask]
    return dp[-1]


def maximal_matchings(mask: int, endpoints: list[tuple[str, str]]) -> list[tuple[int, ...]]:
    available = [i for i in range(len(endpoints)) if mask & (1 << i)]
    result: list[tuple[int, ...]] = []
    for subset in range(1 << len(available)):
        chosen = tuple(available[j] for j in range(len(available)) if subset & (1 << j))
        used: set[str] = set()
        valid = True
        for i in chosen:
            a, b = endpoints[i]
            if a in used or b in used:
                valid = False
                break
            used.update((a, b))
        if not valid:
            continue
        maximal = True
        for i in available:
            if i in chosen:
                continue
            if not (set(endpoints[i]) & used):
                maximal = False
                break
        if maximal:
            result.append(chosen)
    return result


def greedy_matching(order: tuple[int, ...], mask: int, endpoints: list[tuple[str, str]]) -> tuple[int, ...]:
    used: set[str] = set()
    chosen = []
    for i in order:
        if not mask & (1 << i):
            continue
        a, b = endpoints[i]
        if a not in used and b not in used:
            chosen.append(i)
            used.update((a, b))
    return tuple(sorted(chosen))



def evaluate(ids, columns, records, physical):
    """Score all orientations, with one loss table per eligibility mask."""
    ids = sorted(ids)
    edge_endpoints = [columns[c] for c in ids]
    n = len(records)
    assert n == 10000
    truth, baseline, rel_tuples, base_sel = np.array([r[:4] for r in records]).T
    truth = np.maximum(truth, 1)
    grouped = defaultdict(list)
    by_id_simple = {cid: np.full(n, np.nan) for cid in ids}
    by_id_stat = {cid: np.full(n, np.nan) for cid in ids}
    for i, (_, _, _, _, coefs) in enumerate(records):
        mask = 0
        for j, cid in enumerate(ids):
            if cid in coefs:
                simple, stat = coefs[cid]
                assert simple > 0 and stat >= 0
                by_id_simple[cid][i], by_id_stat[cid][i] = simple, stat
                mask |= 1 << j
        grouped[mask].append(i)
    rows_by_match = {}
    match_loss = {}
    f_min = f_max = 0.0
    for mask, indices_list in grouped.items():
        idx = np.asarray(indices_list, dtype=np.int64)
        values: dict[tuple[int, ...], float] = {}
        row_losses: list[np.ndarray] = []
        for match in maximal_matchings(mask, edge_endpoints):
            if not match:
                raw = baseline[idx]
            else:
                remaining = base_sel[idx].copy()
                product = np.ones(len(idx), dtype=np.float64)
                for j in sorted(match, key=lambda z: ids[z]):
                    remaining /= by_id_simple[ids[j]][idx]
                    product *= by_id_stat[ids[j]][idx]
                raw = rel_tuples[idx] * (product * remaining)
            if np.isnan(raw).any() or (raw < 0).any():
                raise ValueError("Invalid model replay value")
            estimate = np.minimum(np.maximum(np.rint(raw), 1.0), 1e100)
            rows_by_match[mask, match] = estimate
            losses = np.abs(np.log(estimate) - np.log(truth[idx]))
            values[match] = math.fsum(map(float, losses))
            row_losses.append(losses)
        if not values:
            raise ValueError(f"No maximal matching for eligibility mask {mask}")
        stacked = np.vstack(row_losses)
        f_min += math.fsum(map(float, np.min(stacked, axis=0)))
        f_max += math.fsum(map(float, np.max(stacked, axis=0)))
        match_loss[mask] = values


    canonical = tuple(range(len(ids)))
    def score(order):
        return math.fsum(table[greedy_matching(order, mask, edge_endpoints)]
                         for mask, table in match_loss.items())

    def estimate_rows(order):
        rows = np.zeros(n)
        for mask, positions in grouped.items():
            rows[positions] = rows_by_match[mask, greedy_matching(order, mask, edge_endpoints)]
        return rows

    def signature(order):
        rank = {v: i for i, v in enumerate(order)}
        return tuple((a, b) if rank[a] < rank[b] else (b, a) for a, b in pairs)

    pairs = conflict_pairs(edge_endpoints)
    classes = {}
    for order in representatives(edge_endpoints):
        key = signature(order)
        assert key not in classes
        classes[key] = (score(order), extension_count(len(ids), key), order)
    weight = sum(w for _, w, _ in classes.values())
    assert weight == math.factorial(len(ids))
    mean = math.fsum(v*w for v, w, _ in classes.values()) / weight
    reference = estimate_rows(canonical)
    # Reuse one row vector at a time per observed orientation class.
    observed = defaultdict(list)
    for r in physical:
        assert sorted(r["order_ids"]) == ids
        observed[signature(tuple(ids.index(cid) for cid in r["order_ids"]))].append(r)
    for key, orders in observed.items():
        value, _, order = classes[key]
        changed = np.count_nonzero(estimate_rows(order) != reference)
        for r in orders:
            assert abs(value/n - r["male_ln"]) < 1e-11
            assert changed == r["plan_rows_changed_vs_canonical"]
    values = [v for v, _, _ in classes.values()]
    groups = [(mask, {sum(1 << i for i in match): loss for match, loss in table.items()})
              for mask, table in match_loss.items()]
    for mode, goal in [('min', min(values)), ('max', max(values))]:
        result = exact_dfs_extreme(ids, groups, conflict_masks(edge_endpoints), mode, True)
        assert result['objective_sum'] == goal
        assert score(tuple(ids.index(x) for x in result['witness_ids'])) == goal
    return dict(F_min_sum=f_min, G_min_sum=min(values), Z_canonical_sum=score(canonical),
                G_max_sum=max(values), F_max_sum=f_max, uniform_permutation_mean_sum=mean,
                selected_count=len(ids), orientation_representatives=len(classes),
                permutation_count=weight, conflict_pair_count=len(pairs),
                linear_extension_weight_sum=weight)
