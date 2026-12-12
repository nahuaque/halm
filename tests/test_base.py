from dataclasses import FrozenInstanceError
from unittest import TestCase

from halm import Base, ModelError


class BaseTests(TestCase):
    def test_cells_are_in_stable_topological_order(self):
        cells = ["bottom", "left", "right", "apex", "island"]
        covers = [
            ("bottom", "right"),
            ("bottom", "left"),
            ("right", "apex"),
            ("left", "apex"),
        ]
        base = Base(cells, covers)
        self.assertEqual(base, Base(reversed(cells), reversed(covers)))
        self.assertCountEqual(base.cells, cells)
        for lower, upper in base.covers:
            self.assertLess(base.cells.index(lower), base.cells.index(upper))
        self.assertEqual(base.successors("bottom"), ("left", "right"))
        self.assertEqual(base.successors("island"), ())

        cells.clear()
        covers.clear()
        self.assertEqual(len(base.cells), 5)
        self.assertEqual(len(base.covers), 4)
        with self.assertRaises(FrozenInstanceError):
            base.cells = ()

    def test_empty_base(self):
        self.assertEqual(Base([]).cells, ())
        with self.assertRaisesRegex(ModelError, "Unknown cell"):
            Base([]).successors("missing")

    def test_invalid_cells_and_covers(self):
        for cells, covers, message in [
            (["a", "a"], [], "Duplicate cell"),
            (["  "], [], "cell ID"),
            ([1], [], "cell ID"),
            ("ab", [], "collection"),
            (["a"], [("a", "b")], "Unknown endpoint"),
            (["a"], [("b", "a")], "Unknown endpoint"),
            (["a", "b"], [("a", "b"), ("a", "b")], "Duplicate cover"),
            (["a", "b"], ["ab"], "pair"),
            (["a"], [("a", "a")], "Cycle"),
            (["a", "b", "c"], [("b", "c"), ("c", "b")], "Cycle"),
            (["a", "b", "c"], [("a", "b"), ("b", "c"), ("a", "c")], "Transitive"),
        ]:
            with (
                self.subTest(cells=cells, covers=covers),
                self.assertRaisesRegex(ModelError, message),
            ):
                Base(cells, covers)
