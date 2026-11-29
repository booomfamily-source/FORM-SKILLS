import itertools
import json
import unittest
from pathlib import Path
from xml.etree import ElementTree

from shape_search import solve, svg

ROOT = Path(__file__).resolve().parent


class ShapeSearchTests(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads((ROOT / "examples/lamp-section-search.json").read_text())

    def test_pareto_matches_direct_filter_of_every_grid_point(self):
        feasible = [
            (height, recess)
            for height, recess in itertools.product(range(280, 331), range(4, 13))
            if (recess - 1) * 568 >= (height - 240) * 64
        ]
        expected = {
            (h, d)
            for h, d in feasible
            if not any(h2 >= h and d2 <= d and (h2, d2) != (h, d) for h2, d2 in feasible)
        }
        result = solve(self.spec)
        self.assertEqual(result["grid_points"], 459)
        self.assertEqual({(r["diffuser_height_mm"], r["recess_mm"]) for r in result["pareto"]}, expected)
        self.assertEqual(len(expected), 7)

    def test_infeasible(self):
        self.spec["recess_bounds_mm"] = [4, 5]
        self.assertEqual(solve(self.spec)["status"], "NO_FEASIBLE_ON_GRID")

    def test_invalid_observer(self):
        self.spec["eyes_distance_height_mm"] = [[32, 240]]
        with self.assertRaises(ValueError):
            solve(self.spec)

    def test_svg_matches_saved_example(self):
        result = solve(self.spec)
        expected = json.loads((ROOT / "examples/lamp-section-search-result.json").read_text())
        self.assertEqual(result, expected)
        drawing = svg(self.spec, result["pareto"])
        ElementTree.fromstring(drawing)
        self.assertEqual(drawing, (ROOT / "examples/lamp-section-search.svg").read_text())


if __name__ == "__main__":
    unittest.main()
