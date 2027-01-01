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

