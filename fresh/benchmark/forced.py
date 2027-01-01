"""the source study forced-depth round/cross-score implementation, independent of old inputs."""
from __future__ import annotations
import hashlib,json,math,os,signal,time
from pathlib import Path
from typing import Any
from oracle import build_group_tables,exact_dfs_extreme,score_order
ROUND_LIMIT_SECONDS=120.0
FLOAT_ATOL=1e-9

class RoundTimeout(TimeoutError):
    pass


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def _alarm(_signum, _frame):
    raise RoundTimeout("per-round 120-second limit")


def candidate_value(data: Any, trial: tuple[int, ...], track: str, local_scorer: Any) -> tuple[float, dict[str, Any]]:
    if track in {"local_min", "local_max"}:
        details = local_scorer.fixed(trial)
        value = float(details["f_min" if track == "local_min" else "f_max"])
        local_scorer.keep()
        return value, {"groups": details["graph_count"],
                       "conflict_pair_count": details["conflict_pair_count"]}
    groups, conflicts = build_group_tables(data, trial)
    direction = "min" if track.startswith("global_min") else "max"
    bounded = track.endswith("group_bound")
    result = exact_dfs_extreme(data, trial, groups, conflicts, direction, bounded)
    return float(result["objective_sum"]), result


def forced_round(data: Any, track: str, prefix: tuple[int, ...], depth: int,
                 absolute_deadline: float, local_scorer: Any) -> dict[str, Any]:
    started = time.perf_counter()
    wall_started = time.time()
    limit = min(ROUND_LIMIT_SECONDS, max(0.001, absolute_deadline - time.monotonic()))
    scores: list[dict[str, Any]] = []
    winner: int | None = None
    winner_value = math.inf
    previous_handler = signal.signal(signal.SIGALRM, _alarm)
    signal.setitimer(signal.ITIMER_REAL, limit)
    status = "complete"
    stop_reason = None
    try:
        chosen = set(prefix)
        for candidate in sorted(range(len(data.ids)), key=lambda i: data.ids[i]):
            if candidate in chosen:
                continue
            trial = tuple(sorted((*prefix, candidate), key=lambda i: data.ids[i]))
            value, diagnostics = candidate_value(data, trial, track, local_scorer)
            scores.append({"candidate_id": data.ids[candidate], "objective_sum": value,
                           "diagnostics": diagnostics})
            # Stable lexical candidate order means strict comparison keeps the
            # lexicographically first candidate on exact ties.
            if value < winner_value:
                winner_value, winner = value, candidate
    except RoundTimeout:
        status = "timeout"
        stop_reason = "per_round_timeout_120s"
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)
    elapsed = time.perf_counter() - started
    if status == "complete" and winner is None:
        raise AssertionError("forced-depth round had no candidate")
    selected = prefix if status == "timeout" else tuple(sorted((*prefix, winner), key=lambda i: data.ids[i]))
    insertion = None if status == "timeout" else [data.ids[i] for i in (*prefix, winner)]
    return {"dataset": data.dataset, "track": track, "depth": depth,
            "status": status, "stop_reason": stop_reason, "started_unix": wall_started,
            "round_limit_seconds": ROUND_LIMIT_SECONDS, "actual_round_seconds": elapsed,
            "candidate_count_expected": len(data.ids) - len(prefix),
            "candidate_count_completed": len(scores), "candidate_scores": scores,
            "winner_id": None if winner is None or status == "timeout" else data.ids[winner],
            "winner_objective_sum": None if winner is None or status == "timeout" else winner_value,
            "selected_ids_after": [data.ids[i] for i in selected],
            "insertion_order_after": insertion}


def cross_score(data: Any, selected_ids: list[str], sources: list[dict[str, Any]],
                local_scorer: Any) -> dict[str, Any]:
    selected = tuple(sorted((data.index[cid] for cid in selected_ids), key=lambda i: data.ids[i]))
    started = time.perf_counter()
    local_started = time.perf_counter()
    local_details = local_scorer.fixed(selected)
    fmin, fmax = float(local_details["f_min"]), float(local_details["f_max"])
    local_scorer.keep()
    local_objective_seconds = time.perf_counter() - local_started
    tables_started = time.perf_counter()
    groups, conflicts = build_group_tables(data, selected)
    group_table_build_seconds = time.perf_counter() - tables_started
    canonical_started = time.perf_counter()
    canonical_order = tuple(range(len(selected)))
    zcanonical = score_order(canonical_order, groups, conflicts)
    canonical_score_seconds = time.perf_counter() - canonical_started
    gmin_started = time.perf_counter()
    gmin = exact_dfs_extreme(data, selected, groups, conflicts, "min", True)
    gmin_seconds = time.perf_counter() - gmin_started
    gmax_started = time.perf_counter()
    gmax = exact_dfs_extreme(data, selected, groups, conflicts, "max", True)
    gmax_seconds = time.perf_counter() - gmax_started
    values = {"F_min_sum": fmin, "G_min_sum": float(gmin["objective_sum"]),
              "Z_canonical_sum": zcanonical, "G_max_sum": float(gmax["objective_sum"]),
              "F_max_sum": fmax}
    if not (fmin <= values["G_min_sum"] + FLOAT_ATOL and
            values["G_min_sum"] <= zcanonical + FLOAT_ATOL and
            zcanonical <= values["G_max_sum"] + FLOAT_ATOL and
            values["G_max_sum"] <= fmax + FLOAT_ATOL):
        raise AssertionError(f"five-objective inequalities failed for {data.dataset}/{selected_ids}: {values}")
    expected_by_track = {"local_min": fmin, "global_min_unpruned": values["G_min_sum"],
        "global_min_group_bound": values["G_min_sum"], "global_max_unpruned": values["G_max_sum"],
        "global_max_group_bound": values["G_max_sum"], "local_max": fmax}
    replay_checks = []
    for source in sources:
        if source["track"] in expected_by_track and source.get("winner_objective_sum") is not None:
            expected = expected_by_track[source["track"]]
            observed = float(source["winner_objective_sum"])
            if observed != expected:
                raise AssertionError(f"selection/cross-score mismatch for {data.dataset}/{source['track']}: {observed} != {expected}")
            replay_checks.append({"track": source["track"], "recomputed_objective_matches": True})
    n = len(data.truth)
    orientation_counts = [source["winner_diagnostics"].get("orientation_count") for source in sources
                          if source["track"] in {"global_min_unpruned", "global_max_unpruned"}
                          and source["winner_diagnostics"].get("orientation_count") is not None]
    return {"dataset": data.dataset, "selected_ids": sorted(selected_ids),
            "selection_identity": json.dumps(sorted(selected_ids), separators=(",", ":")),
            "selection_set_sha256": hashlib.sha256(
                json.dumps(sorted(selected_ids), separators=(",", ":")).encode()).hexdigest(),
            "actual_k": len(selected), "sources": sources, "values": values,
            "means": {key.removesuffix("_sum") + "_mean": value / n
                      for key, value in values.items()},
            "global_min_witness_ids": gmin["witness_ids"],
            "global_max_witness_ids": gmax["witness_ids"],
            "orientation_count_from_completed_unpruned_search": orientation_counts,
            "global_min_group_bound_leaves_scored": gmin["leaves_scored"],
            "global_max_group_bound_leaves_scored": gmax["leaves_scored"],
            "global_min_nodes_pruned": gmin["nodes_pruned"],
            "global_max_nodes_pruned": gmax["nodes_pruned"],
            "group_count": len(groups), "conflict_pair_count": gmin["conflict_pair_count"],
            "local_objective_seconds": local_objective_seconds,
            "group_table_build_seconds": group_table_build_seconds,
            "canonical_score_seconds": canonical_score_seconds,
            "global_min_exact_search_seconds": gmin_seconds,
            "global_max_exact_search_seconds": gmax_seconds,
            # For a Local-Min selected set, deployment requires this exact
            # shared-minimum witness. Include its one-time group-table build.
            "local_min_delivery_reorder_seconds": group_table_build_seconds + gmin_seconds,
            "local_min_delivery_order_ids": gmin["witness_ids"],
            "selection_score_replay_checks": replay_checks,
            "cross_score_seconds": time.perf_counter() - started,
            "inequalities_absolute_tolerance": FLOAT_ATOL, "inequalities_pass": True}


