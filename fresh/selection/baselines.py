"""Frozen paper adaptations for pairwise-MCV exploitation-aware selection."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from math import ceil
from numbers import Real
from typing import Any, Callable, Mapping, Sequence

from typing import Any as RelationSample


_NULL = ("__ess_null__",)
_OTHER = ("__ess_other__",)


def _value_key(value: Any) -> tuple[str, str]:
    return type(value).__name__, repr(value)


def _categorize(values: Sequence[Any], *, numeric: bool, h: int) -> tuple[Any, ...]:
    nonnull = [value for value in values if value is not None]
    counts = Counter(nonnull)
    if len(counts) <= h:
        return tuple(_NULL if value is None else ("value", value) for value in values)
    if numeric:
        ordered = sorted(nonnull)
        boundaries = sorted({
            ordered[min(len(ordered) - 1, ceil(k * len(ordered) / h) - 1)]
            for k in range(1, h)
        })
        import bisect

        return tuple(
            _NULL if value is None else ("bucket", bisect.bisect_left(boundaries, value))
            for value in values
        )
    retained = {
        value for value, _ in sorted(counts.items(), key=lambda item: (-item[1], _value_key(item[0])))[: h - 1]
    }
    return tuple(
        _NULL if value is None else ("value", value) if value in retained else _OTHER
        for value in values
    )


def cords_scores(
    sample: RelationSample,
    candidates: Mapping[str, tuple[str, str]],
    *,
    numeric_columns: frozenset[str] | set[str] = frozenset(),
    h: int = 32,
) -> dict[str, tuple[float, float]]:
    """Return (mean-square contingency, original distinct-count factor).

    Scores use the Train sample only. NULL is its own category. Numeric
    high-cardinality values use deterministic equi-depth cut points; categorical
    values retain the h-1 most frequent values and pool the rest.
    """
    if isinstance(h, bool) or h < 2:
        raise ValueError("h must be an integer of at least two")
    if not sample.rows:
        raise ValueError("CORDS scoring requires a nonempty frozen sample")
    positions = {column: index for index, column in enumerate(sample.columns)}
    values_by_column = {
        column: tuple(row[index] for row in sample.rows)
        for column, index in positions.items()
    }
    categories = {}
    for column, values in values_by_column.items():
        inferred_numeric = all(value is None or isinstance(value, Real) for value in values)
        categories[column] = _categorize(
            values, numeric=column in numeric_columns or inferred_numeric, h=h
        )
    result: dict[str, tuple[float, float]] = {}
    n = len(sample.rows)
    for candidate_id in sorted(candidates):
        left, right = candidates[candidate_id]
        if left == right or left not in positions or right not in positions:
            raise ValueError(f"candidate {candidate_id!r} must name two sampled columns")
        left_values = values_by_column[left]
        right_values = values_by_column[right]
        left_categories = categories[left]
        right_categories = categories[right]
        cells = Counter(zip(left_categories, right_categories))
        left_margins = Counter(left_categories)
        right_margins = Counter(right_categories)
        d_left, d_right = len(left_margins), len(right_margins)
        if min(d_left, d_right) < 2:
            primary = 0.0
        else:
            chi_square = 0.0
            # Pearson's statistic ranges over the complete Cartesian support
            # of the observed marginals.  In particular, a zero-observed cell
            # with positive expected mass contributes expected to chi-square.
            for a, left_count in left_margins.items():
                for b, right_count in right_margins.items():
                    expected = left_count * right_count / n
                    if expected > 0:
                        observed = cells.get((a, b), 0)
                        chi_square += (observed - expected) ** 2 / expected
            primary = chi_square / (n * (min(d_left, d_right) - 1))
        distinct_left = len(set(left_values))
        distinct_right = len(set(right_values))
        distinct_pair = len(set(zip(left_values, right_values)))
        adjustment = distinct_left * distinct_right / distinct_pair
        result[candidate_id] = (primary, adjustment)
    return result


def cords_ranked_selection(
    scores: Mapping[str, tuple[float, float]], budget: int
) -> tuple[str, ...]:
    if isinstance(budget, bool) or budget < 0:
        raise ValueError("budget must be a nonnegative integer")
    for candidate_id, (primary, adjustment) in scores.items():
        if not candidate_id or primary < 0 or adjustment <= 0:
            raise ValueError("invalid CORDS score")
    ranked = sorted(scores, key=lambda key: (-scores[key][0], -scores[key][1], key))
    return tuple(candidate_id for candidate_id in ranked if scores[candidate_id][0] > 0)[:budget]


@dataclass(frozen=True)
class StatAdvisorStyleResult:
    selected: frozenset[str]
    selected_groups: tuple[tuple[str, ...], ...]
    task_groups: Mapping[str, tuple[str, ...]]
    group_benefits: Mapping[tuple[str, ...], float]
    status: str = "completed"


def statadvisor_style_select(
    *,
    candidate_ids: Sequence[str],
    eligible_by_task: Mapping[str, Sequence[str]],
    weights: Mapping[str, float],
    task_loss: Callable[[str, frozenset[str]], float],
    budget: int,
) -> StatAdvisorStyleResult:
    """Fixed-benefit group selection from per-task canonical local greedies."""
    ordered_candidates = tuple(sorted(set(candidate_ids)))
    if len(ordered_candidates) != len(candidate_ids):
        raise ValueError("candidate IDs must be unique")
    known = set(ordered_candidates)
    if isinstance(budget, bool) or budget < 0:
        raise ValueError("budget must be a nonnegative integer")
    task_groups: dict[str, tuple[str, ...]] = {}
    benefits: dict[tuple[str, ...], float] = {}
    for task_number, task_id in enumerate(sorted(eligible_by_task)):
        if task_number % 10000 == 0:
            print(f"StatAdvisor task {task_number}/{len(eligible_by_task)}", flush=True)
        eligible = tuple(sorted(set(eligible_by_task[task_id])))
        if set(eligible) - known:
            raise ValueError(f"task {task_id} contains an unknown candidate")
        weight = float(weights.get(task_id, 1.0))
        if weight <= 0:
            raise ValueError("task weights must be positive")
        selected: frozenset[str] = frozenset()
        current = float(task_loss(task_id, selected))
        for _ in range(min(budget, len(eligible))):
            best_id = None
            best_loss = current
            for candidate_id in eligible:
                if candidate_id in selected:
                    continue
                value = float(task_loss(task_id, selected | {candidate_id}))
                if value < best_loss:
                    best_id, best_loss = candidate_id, value
            if best_id is None:
                break
            selected = selected | {best_id}
            current = best_loss
        group = tuple(sorted(selected))
        task_groups[task_id] = group
        if group:
            gain = float(task_loss(task_id, frozenset())) - current
            benefits[group] = benefits.get(group, 0.0) + weight * gain
    selected: frozenset[str] = frozenset()
    chosen_groups: list[tuple[str, ...]] = []
    while True:
        feasible = [
            group for group, benefit in benefits.items()
            if benefit > 0 and group not in chosen_groups
            and (set(group) - selected)
            and len(selected | set(group)) <= budget
        ]
        if not feasible:
            break
        group = min(feasible, key=lambda item: (-benefits[item], item))
        selected |= frozenset(group)
        chosen_groups.append(group)
    return StatAdvisorStyleResult(
        selected, tuple(chosen_groups), task_groups, benefits
    )
