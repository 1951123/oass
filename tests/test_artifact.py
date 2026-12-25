import itertools
import math
import unittest

from oass.bounds import conflict_masks, exact_dfs_extreme
from oass.replay import (conflict_pairs, extension_count, greedy_matching,
                         maximal_matchings, representatives)
from oass.study import check_inputs, read, selections, timings


class ScoringTests(unittest.TestCase):
    def test_orientations_cover_permutations(self):
        edges = ["ab", "ac", "bc", "cd", "de"]
        pairs = conflict_pairs(edges)

        def directions(order):
            return tuple((i, j) if order.index(i) < order.index(j) else (j, i)
                         for i, j in pairs)

        orders = list(itertools.permutations(range(5)))
        signatures = [directions(p) for p in orders]
        reps = list(representatives(edges))
        self.assertEqual(len(reps), len(set(signatures)))
        for order in reps:
            key = directions(order)
            self.assertEqual(order, orders[signatures.index(key)])
            self.assertEqual(extension_count(5, key), signatures.count(key))

    def test_group_bounds_both_extremes_and_ties(self):
        edges = ["ab", "bc", "cd", "da"]
        ids = list("ABCD")
        groups = []
        for mask in range(16):
            table = {sum(1 << i for i in m): float(sum(m) % 3)
                     for m in maximal_matchings(mask, edges)}
            groups.append((mask, table))

        def score(order):
            return math.fsum(table[sum(1 << i for i in greedy_matching(order, mask, edges))]
                             for mask, table in groups)

        orders = list(itertools.permutations(range(4)))
        for direction, op in [("min", min), ("max", max)]:
            best = op(orders, key=score)
            for bounded in [True, False]:
                result = exact_dfs_extreme(ids, groups, conflict_masks(edges), direction, bounded)
                self.assertEqual(score(best), result["objective_sum"])
                self.assertEqual([ids[i] for i in best], result["witness_ids"])

    def test_inputs(self):
        check_inputs()
        selections({r["logical_arm_id"]: r for r in read("deployments")})
        self.assertEqual(len(timings()["tracks"]), 24)
