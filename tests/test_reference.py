import unittest

from oass.reference import Task, risks

AB, BC, CD = ("a", "b"), ("b", "c"), ("c", "d")
ORDER = (AB, BC, CD)
OUTER, MIDDLE = frozenset([AB, CD]), frozenset([BC])


class ReferenceTests(unittest.TestCase):
    def test_incompatible_preferences(self):
        a = Task(frozenset(ORDER), {OUTER: 2, MIDDLE: 0})
        b = Task(frozenset(ORDER), {OUTER: 0, MIDDLE: 1})
        self.assertEqual(risks(ORDER, [a, b]), (0, 1, 2, 2, 3))
        self.assertEqual(risks((BC, AB, CD), [a, b]), (0, 1, 1, 2, 3))

    def test_ineligible_object_and_repeated_occurrences(self):
        task = Task(OUTER, {OUTER: 3})
        self.assertEqual(risks(ORDER, [task, task]), (6,) * 5)

    def test_empty_selection(self):
        task = Task(frozenset(ORDER), {frozenset(): 4})
        self.assertEqual(risks((), [task]), (4,) * 5)

    def test_duplicate_pair(self):
        with self.assertRaises(ValueError):
            risks((AB, AB[::-1]), [])

    def test_missing_loss(self):
        with self.assertRaises(KeyError):
            risks(ORDER, [Task(frozenset(ORDER), {OUTER: 2})])
