"""Exhaustive fixed-set oracle for tiny synthetic instances."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import permutations
from math import fsum, isfinite
from typing import NamedTuple

Pair = tuple[str, str]
Matching = frozenset[Pair]


@dataclass(frozen=True)
class Task:
    eligible: frozenset[Pair]
    loss: Mapping[Matching, float]


class Risks(NamedTuple):
    local_min: float
    shared_min: float
    fixed: float
    shared_max: float
    local_max: float


def _loss(task: Task, order: Sequence[Pair]) -> float:
    used = set()
    accepted = set()
    for pair in order:
        if pair in task.eligible and used.isdisjoint(pair):
            accepted.add(pair)
            used.update(pair)
    value = task.loss[frozenset(accepted)]
    if not isfinite(value) or value < 0:
        raise ValueError("Expected a finite nonnegative loss")
    return value


def risks(reference: Sequence[Pair], tasks: Sequence[Task]) -> Risks:
    """Sum occurrence losses. The reference order defines the selected set."""
    seen = set()
    for pair in reference:
        key = frozenset(pair)
        if len(pair) != 2 or len(key) != 2 or key in seen:
            raise ValueError("Expected distinct two-column objects")
        seen.add(key)
    # permutations yields the input order first, including for an empty set.
    rows = [tuple(_loss(t, order) for t in tasks)
            for order in permutations(reference)]
    totals = list(map(fsum, rows))
    return Risks(fsum(map(min, zip(*rows))), min(totals), totals[0],
                 max(totals), fsum(map(max, zip(*rows))))
