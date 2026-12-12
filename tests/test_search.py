from dataclasses import FrozenInstanceError
from itertools import combinations, product
from unittest import TestCase

from halm import Assignment, Limits, ModelError, Observation, Problem, Sheaf
from halm.finite import Relation

BITS = (0, 1)
PAIRS = tuple(product(BITS, repeat=2))


def triangle():
    return Sheaf.from_relations(
        dict.fromkeys("abc", BITS),
        [Relation(edge, tuple(edge), [(0, 1), (1, 0)]) for edge in ("ab", "bc", "ca")],
    )


def machines(count):
    # Independent machine choices in one connected component.
    names = [f"machine-{i}" for i in range(count)]
    return Sheaf.from_cells(
        {**dict.fromkeys(names, BITS), "site": ("A", "B")},
        {(name, "site"): {0: "A", 1: "A"} for name in names},
    )


class SearchTests(TestCase):
    def test_against_exhaustive_binary_joins(self):
        subsets = [s for n in range(5) for s in combinations(PAIRS, n)]
        for left, right in product(subsets, repeat=2):
            model = Sheaf.from_relations(
                {"x": BITS, "y": BITS},
                [
                    Relation("left", ("x", "y"), left),
                    Relation("right", ("y", "x"), right),
                ],
            )
            for pins in ({}, {"x": 1}):
                problem = Problem(model, observed=Assignment(pins))
                # Independent oracle over the complete assignments of the two fields.
                rows = [
                    {"x": x, "y": y, "left": (x, y), "right": (y, x)}
                    for x, y in PAIRS
                    if (x, y) in left and (y, x) in right and pins.get("x", x) == x
                ]
                for fields in ((), ("x",), ("y", "x"), model.base.cells):
                    with self.subTest(left=left, right=right, pins=pins, fields=fields):
                        expected = {tuple(row[c] for c in fields) for row in rows}
                        forced = {
                            c: rows[0][c]
                            for c in fields
                            if len({row[c] for row in rows}) == 1
                        }
                        result = problem.solve(project=fields)
                        self.assertEqual(result.computation, "complete")
                        self.assertEqual(
                            result.feasibility, "feasible" if rows else "infeasible"
                        )
                        self.assertEqual(
                            result.multiplicity,
                            ("zero", "one", "multiple")[min(2, len(expected))],
                        )
                        self.assertEqual(result.forced, forced)
                        answers = {tuple(answer.values()) for answer in result.answers}
                        self.assertLessEqual(answers, expected)
                        self.assertEqual(len(answers), min(2, len(expected)))
                        self.assertEqual(len(result.witnesses), len(answers))
                        for witness in result.witnesses:
                            self.assertIn(witness.values, rows)
                            self.assertTrue(problem.verify(witness))

    def test_two_color_triangle_requires_search(self):
        problem = Problem(triangle())
        partial = problem.solve(limits=Limits(nodes=1))
        self.assertEqual(partial.computation, "limited")
        self.assertEqual(partial.feasibility, "undetermined")
        result = problem.solve()
        self.assertEqual(result.computation, "complete")
        self.assertEqual(result.feasibility, "infeasible")
        self.assertEqual(result.multiplicity, "zero")
        self.assertEqual(result.witnesses, ())
        self.assertEqual(result.forced, {})

    def test_unique_projection_requires_excluding_a_globally_impossible_site(self):
        # Both sites survive propagation. The first branch (A) fails after a
        # second choice. Backtracking must restore all values before trying B.
        model = Sheaf.from_relations(
            {"x": BITS, "y": BITS, "site": ("A", "B")},
            [
                Relation("together", ("x", "y"), [(0, 0), (1, 1)]),
                Relation(
                    "location",
                    ("x", "y", "site"),
                    [(x, y, "B" if x == y else "A") for x, y in PAIRS],
                ),
            ],
        )
        problem = Problem(model, evidence="closed")
        result = problem.solve(project=["site"])
        self.assertEqual(result.multiplicity, "one")
        self.assertEqual(result.answers, ({"site": "B"},))
        self.assertEqual(result.forced, {"site": "B"})
        partial = problem.solve(project=["site"], limits=Limits(nodes=result.nodes - 1))
        self.assertEqual(partial.feasibility, "feasible")
        self.assertEqual(partial.multiplicity, "undetermined")
        self.assertEqual(partial.forced, {})
        full = problem.solve()
        self.assertEqual(full.multiplicity, "multiple")
        self.assertEqual(full.forced, {"site": "B"})
        self.assertEqual({w.values["x"] for w in full.witnesses}, set(BITS))

    def test_projection_skips_exponentially_many_hidden_completions(self):
        result = Problem(machines(1_100)).solve(
            project=["site"], limits=Limits(nodes=1_101)
        )
        self.assertEqual(result.computation, "complete")
        self.assertEqual(result.multiplicity, "one")
        self.assertEqual(result.forced, {"site": "A"})
        self.assertEqual(len(result.witnesses[0].values), 1_101)

    def test_backward_propagation_and_pinned_observation_sources(self):
        model = Sheaf.from_cells(
            {"reading": (1, 2), "cm": (5, 6), "mm": (50, 60)},
            {("reading", "cm"): {1: 5, 2: 6}, ("cm", "mm"): {5: 50, 6: 60}},
        )
        obs = Observation("mm", 60, sources=["probe:7"])
        problem = Problem(model, observed=Assignment([obs]))
        result = problem.solve(limits=Limits(nodes=1))
        self.assertEqual(result.forced, {"reading": 2, "cm": 6, "mm": 60})
        (witness,) = result.witnesses
        self.assertIn(obs, witness.assignment.observations)
        self.assertTrue(problem.verify(witness))
        self.assertFalse(Problem(model, Assignment({"cm": 5})).verify(witness))
        self.assertFalse(Problem(machines(1)).verify(witness))
        self.assertEqual(Problem(model).solve().multiplicity, "multiple")

    def test_contradictions_are_constraints_even_at_an_isolated_cell(self):
        model = Sheaf.from_cells({"x": BITS}, {})
        observed = Assignment([Observation("x", 1), Observation("x", 0)])
        self.assertEqual(Problem(model, observed).solve().feasibility, "infeasible")
        self.assertEqual(
            Problem(machines(2), Assignment({"site": "B"})).solve().multiplicity, "zero"
        )

    def test_components_do_not_form_a_cartesian_product(self):
        model = Sheaf.from_cells({str(n): BITS for n in range(80)}, {})
        result = Problem(model).solve(limits=Limits(nodes=240, examples=3))
        self.assertEqual(len(result.components), 80)
        self.assertEqual(result.computation, "complete")
        self.assertEqual(result.multiplicity, "multiple")
        self.assertEqual(result.nodes, sum(c.nodes for c in result.components))
        self.assertEqual(len({tuple(w.values.values()) for w in result.witnesses}), 3)
        self.assertTrue(all(Problem(model).verify(w) for w in result.witnesses))

    def test_infeasible_component_prevents_global_witness(self):
        problem = Problem(Sheaf.from_cells({"a": (), "b": BITS}, {}))
        result = problem.solve(project=("b",))
        self.assertEqual(result.feasibility, "infeasible")
        self.assertFalse(result.witnesses)
        self.assertEqual(result.components[1].multiplicity, "multiple")
        partial = problem.solve(limits=Limits(nodes=1))
        self.assertEqual(partial.feasibility, "infeasible")
        self.assertEqual(partial.computation, "limited")
        self.assertEqual(partial.components[1].feasibility, "undetermined")

    def test_empty_base_and_empty_projection(self):
        result = Problem(Sheaf.from_cells({}, {})).solve(limits=Limits(nodes=0))
        self.assertEqual(result.answers, ({},))
        self.assertEqual(result.multiplicity, "one")
        self.assertEqual(result.nodes, 0)
        feasible = Problem(machines(2)).solve(project=())
        self.assertEqual(feasible.multiplicity, "one")
        self.assertEqual(feasible.answers, ({},))
        self.assertEqual(Problem(triangle()).solve(project=()).multiplicity, "zero")

    def test_stable_choice_and_input_validation(self):
        problem = Problem(Sheaf.from_cells({"x": (1, "a"), "y": (1, 0)}, {}))
        reordered = Problem(Sheaf.from_cells({"y": BITS, "x": ("a", 1)}, {}))
        self.assertEqual(problem.solve(), reordered.solve())
        result = problem.solve(project=iter(("y", "x")))
        self.assertEqual(result.project, ("y", "x"))
        with self.assertRaises(TypeError):
            result.answers[0]["x"] = 2
        with self.assertRaises(TypeError):
            result.components[0].witnesses[0]["x"] = 2
        with self.assertRaises(FrozenInstanceError):
            result.nodes = 1
        for fields in ("x", ["xx"], ("x", "x")):
            with self.assertRaises(ModelError):
                problem.solve(project=fields)
        for pin in ({"x": 3}, {"unknown": 1}):
            with self.assertRaises(ModelError):
                Problem(problem.model, observed=Assignment(pin))
        with self.assertRaises(ModelError):
            Problem(problem.model, evidence="open")


class LimitTests(TestCase):
    def test_one_witness_is_not_a_uniqueness_proof(self):
        problem = Problem(Sheaf.from_cells({"x": BITS}, {}))
        partial = problem.solve(limits=Limits(nodes=2))
        self.assertEqual(partial.feasibility, "feasible")
        self.assertEqual(partial.answers, ({"x": 0},))
        self.assertEqual(partial.multiplicity, "undetermined")
        self.assertEqual(partial.computation, "limited")
        self.assertEqual(partial.forced, {})
        self.assertEqual(partial.nodes, partial.limits.nodes)
        capped = problem.solve(limits=Limits(examples=1))
        self.assertEqual(capped.answers, partial.answers)
        self.assertEqual(capped.computation, "complete")
        self.assertEqual(capped.multiplicity, "multiple")
        self.assertEqual(capped.nodes, problem.solve().nodes)

    def test_ambiguity_survives_interrupted_forced_value_search(self):
        result = Problem(machines(2)).solve(limits=Limits(nodes=5))
        self.assertEqual(result.computation, "limited")
        self.assertEqual(result.multiplicity, "multiple")
        self.assertEqual(len(result.answers), 2)
        self.assertFalse(result.forced)

    def test_global_claims_require_all_components_to_have_witnesses(self):
        problem = Problem(Sheaf.from_cells({"a": (1,), "b": BITS}, {}))
        result = problem.solve(limits=Limits(nodes=1))
        self.assertEqual(result.feasibility, "undetermined")
        self.assertEqual(result.components[0].forced, {"a": 1})
        self.assertFalse(result.forced)
        self.assertFalse(result.witnesses)
        result = problem.solve(limits=Limits(nodes=3))
        self.assertEqual(result.feasibility, "feasible")
        self.assertEqual(result.forced, {"a": 1})
        self.assertEqual(result.multiplicity, "undetermined")

    def test_work_budget_and_cancellation_during_propagation(self):
        problem = Problem(triangle())
        for limits in (Limits(nodes=0), Limits(revisions=1)):
            result = problem.solve(limits=limits)
            self.assertEqual(result.computation, "limited")
            self.assertEqual(result.feasibility, "undetermined")
            self.assertLessEqual(result.nodes, limits.nodes)
            self.assertLessEqual(result.revisions, limits.revisions)
        polls = iter([False, False, True])
        result = problem.solve(cancelled=lambda: next(polls))
        self.assertEqual(result.computation, "cancelled")
        self.assertEqual(result.revisions, 1)
        self.assertEqual(result.feasibility, "undetermined")

    def test_cancellation_keeps_witness_and_stops_subsequent_work(self):
        problem = Problem(Sheaf.from_cells({"x": BITS, "y": BITS}, {}))
        polls = iter([False, False, True])
        result = problem.solve(cancelled=lambda: next(polls))
        self.assertEqual(result.computation, "cancelled")
        self.assertEqual(result.components[0].witnesses, ({"x": 0},))
        self.assertEqual(result.components[0].multiplicity, "undetermined")
        self.assertEqual(result.components[1].nodes, 0)
        self.assertEqual(problem.solve().computation, "complete")

    def test_invalid_limits(self):
        for kwargs in (
            {"nodes": -1},
            {"nodes": False},
            {"revisions": 1.5},
            {"examples": 0},
        ):
            with self.assertRaises(ModelError):
                Limits(**kwargs)
