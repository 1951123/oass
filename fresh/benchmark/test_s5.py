from __future__ import annotations

import importlib.util
import itertools
import sys
from pathlib import Path

import numpy as np

import selection as module
from graphs import iter_maximal_matchings
from oracle import build_group_tables,exact_dfs_extreme,full_permutation_extreme,update_outer_greedy_min
from forced import candidate_value,cross_score
MAX_FORCED_DEPTH=12


class Tiny:
    dataset = "tiny"
    ids = ["a", "b", "c", "d"]
    index = {cid: i for i, cid in enumerate(ids)}
    endpoints = {"a": ("u", "v"), "b": ("v", "w"),
                 "c": ("w", "x"), "d": ("z", "q")}
    endpoint_indices = [(0, 1), (1, 2), (2, 3), (4, 5)]
    eligible = np.array([[1, 1, 1, 1], [1, 1, 0, 1], [0, 1, 1, 1]], dtype=bool)
    truth = np.ones(3, dtype=np.int64)

    def __init__(self, tied: bool = False):
        self.tied = tied

    def loss_vector(self, rows, matching):
        if self.tied:
            return np.zeros(len(rows), dtype=np.float64)
        costs = {(): (9, 8, 7), (0, 2, 3): (1, 7, 4),
                 (1, 3): (7, 1, 6), (0, 3): (2, 5, 2),
                 (1, 2, 3): (6, 2, 1)}
        key = tuple(sorted(matching))
        return np.asarray([costs.get(key, (5, 5, 5))[int(i)] for i in rows], dtype=np.float64)


def check_both(data: Tiny, selected=(0, 1, 2, 3)):
    ids = [data.ids[i] for i in selected]
    scorer = module.Stage2Scorer(data, iter_maximal_matchings)
    perm = module.full_permutation_extrema(data, scorer, ids)
    orientation = module.orientation_extrema(data, tuple(selected), scorer.fixed(tuple(selected)))
    groups, conflicts = build_group_tables(data, tuple(selected))
    our_perm = {direction: full_permutation_extreme(data, tuple(selected), groups, conflicts, direction)
                for direction in ("min", "max")}
    assert perm["minimum_sum"] == orientation["minimum_sum"]
    assert perm["maximum_sum"] == orientation["maximum_sum"]
    for direction in ("min", "max"):
        plain = exact_dfs_extreme(data, tuple(selected), groups, conflicts, direction, False)
        bounded = exact_dfs_extreme(data, tuple(selected), groups, conflicts, direction, True)
        expected_value = perm["minimum_sum" if direction == "min" else "maximum_sum"]
        expected_witness = perm["minimum_order_ids" if direction == "min" else "maximum_order_ids"]
        assert our_perm[direction]["objective_sum"] == plain["objective_sum"] == bounded["objective_sum"] == expected_value
        assert our_perm[direction]["witness_ids"] == plain["witness_ids"] == bounded["witness_ids"] == expected_witness


def test_chain_and_disjoint_edge_extrema_match_full_permutations():
    check_both(Tiny())


def test_equal_scores_keep_lexicographically_smallest_witness():
    check_both(Tiny(tied=True))


def test_zero_conflict_graph_has_one_orientation_and_factorial_permutations():
    data = Tiny(tied=True)
    # The singleton candidate d has no conflict; selecting only it has one
    # orientation but one permutation, while empty conflict pairs are tested
    # directly through the returned orientation count.
    groups, conflicts = build_group_tables(data, (3,))
    out = exact_dfs_extreme(data, (3,), groups, conflicts, "min", True)
    assert out["conflict_pair_count"] == 0
    assert out["orientation_count"] == 1
    assert out["leaves_scored"] == 1


def test_global_max_risk_is_still_minimized_by_outer_greedy():
    # The inner Global-Max returns each set's worst shared-order risk. The
    # outer selector still chooses the smaller risk and requires improvement.
    risk, winner = float("inf"), None
    risk, winner = update_outer_greedy_min(risk, winner, 4, 12.0)
    risk, winner = update_outer_greedy_min(risk, winner, 2, 8.0)
    risk, winner = update_outer_greedy_min(risk, winner, 9, 10.0)
    assert (risk, winner) == (8.0, 2)
    risk, winner = update_outer_greedy_min(8.0, None, 5, 8.0)
    assert (risk, winner) == (8.0, None)


def test_stage_c_forced_objective_values_and_cross_score_are_consistent():
    assert MAX_FORCED_DEPTH == 12
    data = Tiny()
    scorer = module.Stage2Scorer(data, iter_maximal_matchings)
    selected_ids = ["a", "b", "c"]
    selected = tuple(data.index[cid] for cid in selected_ids)
    local_min, _ = candidate_value(data, selected, "local_min", scorer)
    local_max, _ = candidate_value(data, selected, "local_max", scorer)
    global_min, _ = candidate_value(data, selected, "global_min_unpruned", scorer)
    global_max, _ = candidate_value(data, selected, "global_max_group_bound", scorer)
    assert local_min <= global_min <= global_max <= local_max
    manual_min = 0.0
    manual_max = 0.0
    for row in range(len(data.truth)):
        eligible_ids = [data.ids[i] for i in selected if data.eligible[row, i]]
        endpoints = {cid: data.endpoints[cid] for cid in eligible_ids}
        per_matching = []
        for matching_ids in iter_maximal_matchings(eligible_ids, endpoints):
            matching = tuple(sorted(data.index[cid] for cid in matching_ids))
            per_matching.append(float(data.loss_vector(np.asarray([row]), matching)[0]))
        manual_min += min(per_matching)
        manual_max += max(per_matching)
    assert local_min == manual_min
    assert local_max == manual_max
    result = cross_score(data, selected_ids, [{"track": "test", "depth": 3}], scorer)
    values = result["values"]
    assert values["F_min_sum"] <= values["G_min_sum"] <= values["Z_canonical_sum"]
    assert values["Z_canonical_sum"] <= values["G_max_sum"] <= values["F_max_sum"]
    assert result["inequalities_pass"]
    assert result["local_min_delivery_order_ids"] == result["global_min_witness_ids"]
    assert result["local_min_delivery_reorder_seconds"] == (
        result["group_table_build_seconds"] + result["global_min_exact_search_seconds"])
    assert all(result[key] >= 0 for key in (
        "local_objective_seconds", "group_table_build_seconds", "canonical_score_seconds",
        "global_min_exact_search_seconds", "global_max_exact_search_seconds"))


def test_paired_speedups_require_all_three_repeats_and_use_pair_ratios():
    from summarize import ratio
    assert ratio({1: 10, 2: 100}, {1: 2, 2: 2}) is None
    assert ratio({1: 1, 2: 20, 3: 300}, {1: 1, 2: 2, 3: 3}) == 10
    assert ratio({1: 1, 2: 2, 3: 3}, {1: 0, 2: 1, 3: 1}) is None


def test_timeout_retains_completed_candidates_and_never_commits_partial_winner(monkeypatch):
    import forced,time
    data=Tiny();calls=[]
    def fake(data,trial,track,scorer):
        calls.append(trial)
        if len(calls)==2:raise forced.RoundTimeout('synthetic')
        return 7.0,{}
    monkeypatch.setattr(forced,'candidate_value',fake)
    r=forced.forced_round(data,'global_min_unpruned',(),1,time.monotonic()+20,None)
    assert r['status']=='timeout' and r['candidate_count_completed']==1
    assert r['winner_id'] is None and r['selected_ids_after']==[]


def test_global_delivery_witness_is_retained_without_extra_solver_call():
    import selection
    r=selection.run_objective_method(Tiny(),'global_min')
    assert set(r['final_shared_witnesses']['minimum_order_ids'])==set(r['budgets'][8]['ids'])


def test_stage_b_each_objective_rotates_all_three_positions():
    from run import stage_b_schedule, ALGORITHMS
    for direction in ('global_min','global_max'):
        orders=[[a for d,a in stage_b_schedule(r) if d==direction] for r in (1,2,3)]
        for alg in ALGORITHMS:
            assert sorted(order.index(alg) for order in orders)==[0,1,2]
        assert all(len(stage_b_schedule(r,(direction,)))==3 for r in (1,2,3))


def test_cross_resume_retains_original_two_hour_and_total_deadlines(tmp_path):
    from run_c import cross_deadline
    p=tmp_path/'clock.json'
    assert cross_deadline(p,1000,now=2000)==9200
    assert cross_deadline(p,1000,now=9000)==9200
    p2=tmp_path/'late.json'
    assert cross_deadline(p2,1000,now=28000)==29800




def test_independent_summary_accepts_incomplete_pairs_and_rejects_ratio():
    import pytest
    from verify_summary import verify_b
    methods=('full_permutation','orientation_dfs','group_bound')
    records=[{'dataset':'tiny','direction':'global_min','method':m,'repeat':r,
              'selection_seconds':v,'verification':{'status':'PASS'}}
             for m,v in zip(methods,(6.,3.,1.)) for r in (1,2,3)]
    row={'dataset':'tiny','objective':'global_min','complete_repeats':3,
         **{m+'_median_seconds':v for m,v in zip(methods,(6.,3.,1.))},
         'perm_over_dfs':2.,'dfs_over_bound':3.,'perm_over_bound':6.}
    assert verify_b([row],records)[0]['status']=='COMPLETE'
    records.pop();row.update(complete_repeats=2,dfs_over_bound=None,perm_over_bound=None)
    assert verify_b([row],records)[0]['status']=='INCOMPLETE'
    row['perm_over_bound']=6.
    with pytest.raises(AssertionError):verify_b([row],records)
    row['perm_over_bound']=None;row['complete_repeats']=3
    with pytest.raises(AssertionError):verify_b([row],records)


