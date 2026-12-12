from itertools import combinations, product
from unittest import TestCase

from halm import Assignment, ModelError, Observation, Sheaf
from halm.finite import Relation

JOBS = ("job_1", "job_2")
SITES = ("A", "B")
SAME = (("A", "A"), ("B", "B"))
SPLIT = (("A", "B"), ("B", "A"))


def scheduling(slots):
    return Sheaf.from_relations(
        domains=dict.fromkeys(JOBS, SITES),
        relations=[
            Relation("together", JOBS, rows=SAME),
            Relation("slots", JOBS, rows=slots),
        ],
    )


class RelationTests(TestCase):
    def test_explicit_and_compiled_scheduling_models_agree(self):
        direct = Sheaf.from_cells(
            {"job_1": SITES, "job_2": SITES, "together": SAME, "slots": SPLIT},
            {
                ("together", "job_1"): {("A", "A"): "A", ("B", "B"): "B"},
                ("together", "job_2"): {("A", "A"): "A", ("B", "B"): "B"},
                ("slots", "job_1"): {("A", "B"): "A", ("B", "A"): "B"},
                ("slots", "job_2"): {("A", "B"): "B", ("B", "A"): "A"},
            },
        )
        compiled = scheduling(SPLIT)
        self.assertEqual(compiled, direct)
        # Compare all 81 partial and complete assignments, including no observations.
        cells = direct.base.cells
        for row in product(*[(None, *direct.stalks[cell]) for cell in cells]):
            observed = Assignment({c: v for c, v in zip(cells, row) if v is not None})
            self.assertEqual(compiled.check(observed), direct.check(observed))

    def test_complete_checks_against_a_natural_join(self):
        # All 16 x 16 pairs of binary relations. Reverse the second field
        # order so that joining by column position would give a wrong answer.
        subsets = [s for n in range(5) for s in combinations(SAME + SPLIT, n)]
        for left, right in product(subsets, repeat=2):
            model = Sheaf.from_relations(
                dict.fromkeys(JOBS, SITES),
                [Relation("left", JOBS, left), Relation("right", JOBS[::-1], right)],
            )
            actual = set()
            for a, b, x, y in product(left, right, SITES, SITES):
                assignment = Assignment({"left": a, "right": b, "job_1": x, "job_2": y})
                result = model.check(assignment)
                expected = {
                    field
                    for field, p, q, observed in zip(JOBS, a, b[::-1], (x, y))
                    if not p == q == observed
                }
                self.assertEqual({c.target for c in result.mismatches}, expected)
                self.assertEqual(result.is_section, a == b[::-1] == (x, y))
                if result.is_section:
                    actual.add(model.section(assignment).values["left"])
            self.assertEqual(actual, set(left).intersection(row[::-1] for row in right))

    def test_partial_agreement_does_not_decide_feasibility(self):
        model = scheduling(SPLIT)
        result = model.check(Assignment({"job_1": "A"}))
        self.assertEqual(set(result.missing), {"job_2", "slots", "together"})
        self.assertFalse(result.mismatches)
        self.assertFalse(result.is_section)
        self.assertEqual(result.unevaluated_covers, model.base.covers)
        result = model.check(Assignment({"together": ("A", "A"), "slots": ("A", "B")}))
        self.assertEqual(result.comparisons["job_1"].status, "agree")
        self.assertEqual(result.comparisons["job_2"].status, "mismatch")

    def test_duplicate_rows_and_citations(self):
        row = ("A", "B")
        rows = [row, row]
        fields = ["job_2", "job_1"]
        refs = ["r2", "r1", "r1"]
        relation = Relation("slots", fields, rows, sources={row: refs})
        fields.reverse()
        rows.clear()
        refs.clear()
        model = Sheaf.from_relations(dict.fromkeys(JOBS, SITES), [relation])
        self.assertEqual(model.stalks["slots"], (row,))
        self.assertEqual(model.restrict("slots", "job_1", row), "B")
        self.assertEqual(model.sources["slots", row], ("r1", "r2"))
        result = model.check(
            Assignment(
                [Observation("slots", row, "r3"), Observation("job_1", "A", "user")]
            )
        )
        (conflict,) = result.mismatches
        self.assertEqual(conflict.target, "job_1")
        self.assertEqual(
            conflict.projections[0].observation.sources, ("r1", "r2", "r3")
        )
        self.assertEqual(conflict.projections[1].observation.sources, ("user",))
        with self.assertRaises(TypeError):
            relation.sources[row] = ()
        with self.assertRaises(TypeError):
            model.sources["slots", row] = ()

    def test_nested_values_unused_fields_and_empty_relations(self):
        model = Sheaf.from_relations(
            {"pair": [(1, 2)], "free": ["x"]},
            [
                Relation("pair_rule", ["pair"], [((1, 2),)]),
                Relation("empty", ["pair"], []),
            ],
        )
        self.assertEqual(model.restrict("pair_rule", "pair", ((1, 2),)), (1, 2))
        self.assertEqual(model.stalks["free"], ("x",))
        self.assertEqual(model.stalks["empty"], ())
        self.assertIn("empty", model.check(Assignment()).missing)

    def test_invalid_relation_structure_and_references(self):
        for fields, rows in [
            ("xy", [(1, 2)]),
            (("x", "x"), [(1, 2)]),
            (("x", " "), [(1, 2)]),
            (("x", "y"), [(1,)]),
            (("x",), ["x"]),
            (("x",), [(1,), (True,)]),
            (("x",), [((1, False),)]),
        ]:
            with self.subTest(fields=fields, rows=rows), self.assertRaises(ModelError):
                Relation("r", fields, rows)
        for refs in [{(2,): ["bad"]}, {(True,): ["bad"]}, {(1,): [""]}]:
            with self.subTest(refs=refs), self.assertRaises(ModelError):
                Relation("r", ("x",), [(1,)], sources=refs)

    def test_invalid_compilation(self):
        valid = Relation("r", ("x",), [(1,)])
        for relations in [
            [valid, valid],
            [Relation("x", ("x",), [(1,)])],
            [Relation("r", ("y",), [])],
            [Relation("r", ("x",), [(2,)])],
            [valid, Relation("s", ("r",), [])],
        ]:
            with self.subTest(relations=relations), self.assertRaises(ModelError):
                Sheaf.from_relations({"x": [1]}, relations)
