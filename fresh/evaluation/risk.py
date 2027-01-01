from typing import Any
import math
from model import lex_first_linear_extension
def extension_count(k: int, precedence: list[tuple[int, int]]) -> int:
    pred = [0] * k
    for before, after in precedence: pred[after] |= 1 << before
    dp = [0] * (1 << k); dp[0] = 1
    for mask in range(1 << k):
        if not dp[mask]: continue
        for vertex in range(k):
            bit = 1 << vertex
            if not mask & bit and pred[vertex] & mask == pred[vertex]:
                dp[mask | bit] += dp[mask]
    return dp[-1]


def exact_order_stats(data: Any, scorer: Any, selected: tuple[int, ...], details: dict[str, Any]) -> dict[str, Any]:
    from graphs import conflict_pairs, representatives
    from graphs import greedy_matching
    edges = [data.endpoints[data.ids[i]] for i in selected]
    pairs = conflict_pairs(edges)
    weighted: list[tuple[float, int, list[str]]] = []
    minimum, maximum = math.inf, -math.inf
    minimum_order = maximum_order = None
    for representative in representatives(edges):
        rank = {candidate: position for position, candidate in enumerate(representative)}
        precedence = [(left, right) if rank[left] < rank[right] else (right, left) for left, right in pairs]
        weight = extension_count(len(selected), precedence)
        order = tuple(selected[i] for i in lex_first_linear_extension(len(selected),precedence))
        value, _ = scorer.score(selected, mode="priority", priority=order)
        order_ids = [data.ids[i] for i in order]
        weighted.append((value, weight, order_ids))
        if value < minimum or (value == minimum and (minimum_order is None or order_ids < minimum_order)):
            minimum, minimum_order = value, order_ids
        if value > maximum or (value == maximum and (maximum_order is None or order_ids < maximum_order)):
            maximum, maximum_order = value, order_ids
    total = sum(item[1] for item in weighted)
    expected = math.factorial(len(selected))
    if total != expected: raise AssertionError(f"orientation weights sum to {total}, not {expected}")
    mean = math.fsum(value * weight for value, weight, _ in weighted) / total
    ordered = sorted(weighted, key=lambda item: item[0])
    def weighted_quantile(q: float) -> float:
        target = math.ceil(q * total)
        cumulative = 0
        for value, weight, _ in ordered:
            cumulative += weight
            if cumulative >= target: return value
        raise AssertionError("weighted quantile fell through")
    return {"minimum_sum": minimum, "maximum_sum": maximum,
            "minimum_order_ids": minimum_order, "maximum_order_ids": maximum_order,
            "orientation_representatives": len(weighted), "linear_extension_weight_sum": total,
            "permutation_count": expected, "uniform_mean_sum": mean,
            "uniform_median_sum": weighted_quantile(.5), "uniform_p95_sum": weighted_quantile(.95),
            "uniform_sd_sum": math.sqrt(math.fsum(weight * (value - mean) ** 2 for value, weight, _ in weighted) / total),
            "conflict_pair_count": len(pairs)}

