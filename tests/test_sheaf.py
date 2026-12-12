from dataclasses import FrozenInstanceError
from itertools import product
from unittest import TestCase

from halm import Base, ModelError, PathConflict, Sheaf

DIAMOND = (("s", "l"), ("s", "r"), ("l", "t"), ("r", "t"))
BINARY = (0, 1)
IDENTITY = {0: 0, 1: 1}


class SheafTests(TestCase):
    def test_explicit_and_inferred_base_agree(self):
        stalks = {"raw": [("A", 10), ("B", 20)], "sensor": ["A", "B"], "zone": [0]}
        tables = {
            ("raw", "sensor"): {("A", 10): "A", ("B", 20): "B"},
            ("sensor", "zone"): {"A": 0, "B": 0},
        }
        model = Sheaf.from_cells(stalks, tables)
        self.assertEqual(model, Sheaf(Base(stalks, tables), stalks, tables))
        self.assertEqual(model.restrict("raw", "sensor", ("B", 20)), "B")
        self.assertEqual(model.restrict("raw", "zone", ("B", 20)), 0)
        self.assertEqual(model.restrict("raw", "raw", ("A", 10)), ("A", 10))

    def test_empty_stalk_is_valid(self):
        model = Sheaf.from_cells(
            {"empty": [], "target": [1]}, {("empty", "target"): {}}
        )
        self.assertEqual(model.stalks["empty"], ())
        self.assertEqual(Sheaf.from_cells({}, {}).base, Base([]))

    def test_defensive_copy_and_read_only_views(self):
        stalks = {"a": [1], "b": [2]}
        table = {1: 2}
        tables = {("a", "b"): table}
        model = Sheaf.from_cells(stalks, tables)
        table[1] = 9
        tables.clear()
        stalks["a"].append(3)
        stalks.clear()
        self.assertEqual(model.restrict("a", "b", 1), 2)
        self.assertEqual(model.stalks["a"], (1,))
        with self.assertRaises(TypeError):
            model.stalks["a"] = ()
        with self.assertRaises(TypeError):
            model.restrictions["a", "b"] = {}
        with self.assertRaises(TypeError):
            model.restrictions["a", "b"][1] = 9
        with self.assertRaises(FrozenInstanceError):
            model.base = Base([])

    def test_exact_stalk_and_map_coverage(self):
        base = Base(("a", "b"), [("a", "b")])
        stalks = {"a": [1], "b": [2]}
        tables = {("a", "b"): {1: 2}}
        for invalid in [{"a": [1]}, {**stalks, "c": [3]}]:
            with self.assertRaisesRegex(ModelError, "stalk"):
                Sheaf(base, invalid, tables)
        for invalid in [{}, {**tables, ("b", "a"): {2: 1}}]:
            with self.assertRaisesRegex(ModelError, "restriction"):
                Sheaf(base, stalks, invalid)

    def test_invalid_domains_and_tables(self):
        for values in [
            "abc",
            [1, 1],
            [True],
            [1.0],
            [None],
            [("a", (False,))],
            [["a"]],
        ]:
            with self.subTest(values=values), self.assertRaises(ModelError):
                Sheaf.from_cells({"a": values}, {})
        for table in [
            {},
            {1: 3},
            {1: 2, 0: 2},
            {True: 2},
            {1: 2.0},
            {1: []},
            lambda x: 2,
        ]:
            with self.subTest(table=table), self.assertRaises(ModelError):
                Sheaf.from_cells({"a": [1], "b": [2]}, {("a", "b"): table})

    def test_invalid_restrictions(self):
        model = Sheaf.from_cells({"a": [1], "b": [1], "c": [1]}, {("a", "b"): {1: 1}})
        for query in [
            ("a", "a", 0),
            ("a", "b", True),
            ("a", "b", 1.0),
            ("a", "b", 2),
            ("a", "c", 1),
            ("b", "a", 1),
            ("missing", "a", 1),
            ("a", "missing", 1),
        ]:
            with self.subTest(query=query), self.assertRaises(ModelError):
                model.restrict(*query)


class CompositionTests(TestCase):
    def test_every_binary_diamond_against_direct_composition(self):
        maps = [dict(zip(BINARY, outputs)) for outputs in product(BINARY, repeat=2)]
        stalks = dict.fromkeys(("s", "l", "r", "t"), BINARY)
        for sl, sr, lt, rt in product(maps, repeat=4):
            tables = dict(zip(DIAMOND, (sl, sr, lt, rt)))
            left = [lt[sl[x]] for x in BINARY]
            right = [rt[sr[x]] for x in BINARY]
            with self.subTest(tables=tables):
                if left == right:
                    model = Sheaf.from_cells(stalks, tables)
                    self.assertEqual(
                        [model.restrict("s", "t", x) for x in BINARY], left
                    )
                else:
                    with self.assertRaises(PathConflict) as caught:
                        Sheaf.from_cells(stalks, tables)
                    error = caught.exception
                    self.assertEqual(error.paths, (("s", "l", "t"), ("s", "r", "t")))
                    self.assertEqual(
                        error.images,
                        (left[error.input_value], right[error.input_value]),
                    )
                    self.assertNotEqual(*error.images)

    def test_unequal_paths_and_non_surjective_prefix(self):
        # The prefix only sees 0. The fork must still be checked at 1.
        tables = {
            ("root", "s"): {0: 0},
            **dict.fromkeys(DIAMOND[:-1], IDENTITY),
            ("r", "middle"): IDENTITY,
            ("middle", "t"): {0: 0, 1: 0},
        }
        stalks = dict.fromkeys(("s", "l", "r", "middle", "t"), BINARY)
        stalks["root"] = (0,)
        for edges in (tables, dict(reversed(tables.items()))):
            with self.assertRaises(PathConflict) as caught:
                Sheaf.from_cells(stalks, edges)
            error = caught.exception
            self.assertEqual(error.input_value, 1)
            self.assertEqual(error.paths, (("s", "l", "t"), ("s", "r", "middle", "t")))
            self.assertIn("s -> l -> t", str(error))
            self.assertIn("s -> r -> middle -> t", str(error))

    def test_many_parallel_paths(self):
        # There are 2**40 paths but only 160 cover maps.
        tables = {}
        for i in range(40):
            for side in ("left", "right"):
                tables[f"v{i}", f"{side}{i}"] = IDENTITY
                tables[f"{side}{i}", f"v{i + 1}"] = IDENTITY
        cells = {cell for edge in tables for cell in edge}
        model = Sheaf.from_cells(dict.fromkeys(cells, BINARY), tables)
        self.assertEqual(model.restrict("v0", "v40", 1), 1)
