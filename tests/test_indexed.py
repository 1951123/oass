import math
import unittest

from oass.indexed import indexed_scores, subset_errors, task_scores
from oass.study import read


class IndexedTests(unittest.TestCase):
    def setUp(self):
        self.data = read("indexed")
        self.arms = {r["logical_arm_id"]: r for r in read("deployments")}
        self.methods = {r["method"] for r in self.arms.values() if r["budget"] == 8
                        and r["logical_arm_id"].endswith("|B8")}

    def scores(self):
        def arm(d, m, b):
            return self.arms[f"{d}|{m}|B{b}"]
        return indexed_scores(self.data, self.methods, arm)

    def test_complete_pairs(self):
        pairs, priority, switches = self.scores()
        self.assertEqual([len(pairs), len(priority), len(switches)], [64, 16, 68])
        self.assertEqual(sum(r["root_plan_rows_changed"] for r in switches), 0)
        self.assertEqual(sum(r["canonical_plan_changed"] for r in switches), 35063)
        for m, counts in [("global_min", [207, 32, 239]), ("joint_greedy", [147, 58, 205])]:
            rows = [r for r in priority if r["method"] == m and r["bitmap"] == "on"]
            self.assertEqual([sum(r[k] for r in rows) for k in ("lower", "higher", "plans_changed")], counts)

    def test_missing_and_duplicate(self):
        removed = self.data["primary"].pop()
        with self.assertRaises(AssertionError):
            self.scores()
        self.data["primary"].extend([removed, removed])
        with self.assertRaises(AssertionError):
            self.scores()

    def test_unmatched_set(self):
        self.data["priority"][0]["selected_set_id"] = "different"
        with self.assertRaises(AssertionError):
            self.scores()

    def test_parent_weights(self):
        # First parent has two perfect subsets. Second has one error of log(4).
        sample = [[[[1, 1], [0, 1]]], [[[1, 4]]], [[]]]
        self.assertAlmostEqual(subset_errors(sample, 1), math.log(2))

    def test_hybrid_vs_root(self):
        root, hybrid, subsets = task_scores(read("task-sample"))
        self.assertEqual([hybrid[k] for k in ("lower", "equal", "higher")], [174, 9679, 147])
        self.assertAlmostEqual(hybrid["top100_abs_share"], 0.9089057904)
        self.assertAlmostEqual(hybrid["saving_pct"], 0.316092439)
        self.assertLess(subsets["subset_male"], root["subset_male"])
        self.assertLess(root["subset_male"], hybrid["subset_male"])
