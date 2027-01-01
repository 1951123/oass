"""Direct streaming enumeration of maximal matchings.

Each selected resource edge is a vertex in the compatibility graph; two
vertices are adjacent exactly when their resource endpoints are disjoint.
Maximal matchings are therefore maximal cliques in that graph.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from fractions import Fraction
from time import monotonic, perf_counter


class MatchingEnumerationTimeout(TimeoutError):
    """Raised when a bounded maximal-matching enumeration expires."""

    def __init__(
        self,
        message: str,
        *,
        partial_matchings: int = 0,
        compatibility_edges: int | None = None,
        graph_build_seconds: float | None = None,
        enumeration_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.partial_matchings = partial_matchings
        self.compatibility_edges = compatibility_edges
        self.graph_build_seconds = graph_build_seconds
        self.enumeration_seconds = enumeration_seconds


@dataclass(frozen=True)
class MaximalMatchingResult:
    loss: Fraction
    witness: tuple[str, ...]
    maximal_matchings: int
    compatibility_edges: int
    graph_build_seconds: float
    enumeration_seconds: float


@dataclass(frozen=True)
class CompatibilityGraph:
    candidate_ids: tuple[str, ...]
    neighbors: tuple[int, ...]
    edge_count: int


def _check_deadline(deadline: float | None) -> None:
    if deadline is not None and monotonic() >= deadline:
        raise MatchingEnumerationTimeout("set_wall_timeout")


def build_compatibility_graph(
    candidate_ids: Iterable[str],
    endpoints: Mapping[str, tuple[str, str]],
) -> CompatibilityGraph:
    """Build a bitset graph connecting resource pairs with disjoint endpoints."""
    ordered = tuple(sorted(set(candidate_ids)))
    if any(candidate_id not in endpoints for candidate_id in ordered):
        raise KeyError("missing endpoints for a selected candidate")
    normalized: list[tuple[str, str]] = []
    for candidate_id in ordered:
        edge = tuple(endpoints[candidate_id])
        if len(edge) != 2 or edge[0] == edge[1]:
            raise ValueError(f"candidate {candidate_id!r} must have two distinct endpoints")
        normalized.append(edge)

    neighbors = [0] * len(ordered)
    edge_count = 0
    for left in range(len(ordered)):
        left_endpoints = set(normalized[left])
        for right in range(left + 1, len(ordered)):
            if left_endpoints.isdisjoint(normalized[right]):
                neighbors[left] |= 1 << right
                neighbors[right] |= 1 << left
                edge_count += 1
    return CompatibilityGraph(ordered, tuple(neighbors), edge_count)


def _iter_graph_maximal_cliques(
    graph: CompatibilityGraph, deadline: float | None
) -> Iterable[tuple[str, ...]]:
    ordered, neighbors = graph.candidate_ids, graph.neighbors
    size = len(ordered)

    def visit(chosen: int, possible: int, excluded: int):
        _check_deadline(deadline)
        if possible == 0 and excluded == 0:
            yield tuple(ordered[i] for i in range(size) if chosen & (1 << i))
            return

        union = possible | excluded
        pivot = -1
        best = -1
        while union:
            bit = union & -union
            union ^= bit
            vertex = bit.bit_length() - 1
            score = (possible & neighbors[vertex]).bit_count()
            if score > best:
                best, pivot = score, vertex

        candidates = possible if pivot < 0 else possible & ~neighbors[pivot]
        while candidates:
            _check_deadline(deadline)
            bit = candidates & -candidates
            candidates ^= bit
            vertex = bit.bit_length() - 1
            yield from visit(
                chosen | bit,
                possible & neighbors[vertex],
                excluded & neighbors[vertex],
            )
            possible &= ~bit
            excluded |= bit

    yield from visit(0, (1 << size) - 1, 0)


def iter_maximal_matchings(
    candidate_ids: Iterable[str],
    endpoints: Mapping[str, tuple[str, str]],
    *,
    deadline: float | None = None,
) -> Iterable[tuple[str, ...]]:
    """Yield each maximal matching once without materializing the family."""
    graph = build_compatibility_graph(candidate_ids, endpoints)
    yield from _iter_graph_maximal_cliques(graph, deadline)



from itertools import combinations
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

def greedy_matching(order: tuple[int, ...], graph: tuple[int, ...], endpoints: list[tuple[int, int]]) -> tuple[int, ...]:
    occupied: set[int] = set()
    accepted = []
    for edge in order:
        if edge not in graph:
            continue
        a, b = endpoints[edge]
        if a not in occupied and b not in occupied:
            accepted.append(edge)
            occupied.update((a, b))
    return tuple(sorted(accepted))
