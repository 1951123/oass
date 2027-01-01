import unittest
from matplotlib.colors import to_rgba
from fresh.evaluation.figures import COLORS, METHODS


class FreshFigureTests(unittest.TestCase):
    def test_palette_renders_all_methods(self):
        self.assertEqual(len(COLORS), len(METHODS))
        for color in COLORS:
            rgba = to_rgba(color)
            self.assertEqual(rgba[3], 1)


if __name__ == '__main__':
    unittest.main()
