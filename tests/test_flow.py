from dataclasses import FrozenInstanceError, replace
from fractions import Fraction
from itertools import combinations, product
from unittest import TestCase

from halm import Coverage, ModelError
from halm.flow import Allocation

ARCS = tuple(product(("a", "b"), ("x", "y")))


class AllocationTests(TestCase):
    def test_against_every_small_integer_graph(self):
        # Independent enumeration includes partial allocations, so even an
        # infeasible result has an independently computed maximum served amount.
        for size in range(len(ARCS) + 1):
            for arcs in combinations(ARCS, size):
                candidates = []
                for amounts in product(range(3), repeat=size):
                    flow = dict(zip(arcs, amounts, strict=True))
                    totals = [
                        sum(v for edge, v in flow.items() if k in edge) for k in "abxy"
                    ]
                    candidates.append((flow, totals, sum(amounts)))
                for limits in product(range(3), repeat=4):
                    a, b, x, y = limits
                    with self.subTest(arcs=arcs, limits=limits):
                        model = Allocation(
                            {"a": a, "b": b}, {"x": x, "y": y}, arcs, unit="piece"
                        )
                        result = model.solve()
                        self.assertEqual(result.computation, "complete")
                        fits = [
                            (f, n)
                            for f, t, n in candidates
                            if all(v <= k for v, k in zip(t, limits, strict=True))
                        ]
                        full = [f for f, n in fits if n == a + b]
                        self.assertEqual(
                            result.multiplicity,
                            ("zero", "one", "multiple")[min(2, len(full))],
                        )
                        if full:
                            self.assertEqual(result.feasibility, "feasible")
                            self.assertIn(result.witness, full)
                            self.assertTrue(model.verify(result.witness))
                            forced = {
                                e: full[0][e]
                                for e in arcs
                                if len({f[e] for f in full}) == 1
                            }
                            self.assertEqual(result.forced, forced)
                            self.assertFalse(result.cuts)
                        else:
                            self.assertEqual(result.feasibility, "infeasible")
                            self.assertIsNone(result.witness)
                            self.assertTrue(
                                all(model.verify_cut(c) for c in result.cuts)
                            )
                            self.assertEqual(
                                sum(c.shortfall for c in result.cuts),
                                a + b - max(n for _, n in fits),
                            )

    def test_reverse_path_repairs_an_early_choice(self):
        model = Allocation({"a": 1, "b": 1}, {"x": 1, "y": 1}, ARCS[:3], unit="seat")
        result = model.solve()
        self.assertEqual(result.witness, {("a", "x"): 0, ("a", "y"): 1, ("b", "x"): 1})
        self.assertEqual(result.forced, result.witness)
        self.assertEqual(result.multiplicity, "one")
        self.assertTrue(model.verify({("a", "y"): 1, ("b", "x"): 1}))

    def test_multi_unit_demand_splits_and_has_a_forced_part(self):
        model = Allocation(
            {"a": 3, "b": 1},
            {"x": 1, "y": 3, "z": 1},
            [*ARCS[:2], ("a", "z"), ("b", "y")],
            unit="seat",
        )
        result = model.solve()
        self.assertEqual(result.multiplicity, "multiple")
        self.assertEqual(result.forced, {("b", "y"): 1})
        self.assertTrue(model.verify(result.witness))
        self.assertTrue(all(type(v) is int for v in result.witness.values()))

    def test_rational_splits_and_exact_shortfalls(self):
        third = Fraction(1, 3)
        model = Allocation(
            {"a": 1}, {"x": third, "y": 2 * third}, ARCS[:2], unit="kg", mode="rational"
        )
        result = model.solve()
        self.assertEqual(result.forced, {("a", "x"): third, ("a", "y"): 2 * third})
        self.assertTrue(model.verify(result.witness))
        smaller = replace(model, capacities={"x": third, "y": Fraction(1, 2)})
        (cut,) = smaller.solve().cuts
        self.assertEqual(cut.shortfall, Fraction(1, 6))
        self.assertTrue(smaller.verify_cut(cut))
        self.assertFalse(model.verify_cut(cut))

    def test_exact_pins_consume_both_sides_and_cannot_be_increased(self):
        model = Allocation(
            {"a": 2, "b": 1}, {"x": 2, "y": 1}, ARCS, unit="unit", fixed={("a", "x"): 1}
        )
        result = model.solve()
        self.assertEqual(result.multiplicity, "one")
        self.assertEqual(
            result.forced, {("a", "x"): 1, ("a", "y"): 1, ("b", "x"): 1, ("b", "y"): 0}
        )
        self.assertFalse(model.verify({("a", "x"): 2, ("b", "y"): 1}))
        blocked = replace(model, fixed={("a", "x"): 0})
        (cut,) = blocked.solve().cuts
        self.assertEqual(cut.demands, ("a",))
        self.assertEqual(cut.resources, ("y",))
        self.assertEqual(cut.shortfall, 1)
        self.assertTrue(blocked.verify_cut(cut))

    def test_fractional_commitment_survives_a_shortage(self):
        fixed = {("a", "x"): Fraction(1, 3)}
        model = Allocation(
            {"a": 1, "b": Fraction(1, 2)},
            {"x": Fraction(1, 2), "y": Fraction(2, 3)},
            ARCS,
            unit="kg",
            mode="rational",
            fixed=fixed,
        )
        (cut,) = model.solve().cuts
        self.assertEqual(cut.partial["a", "x"], Fraction(1, 3))
        self.assertEqual(cut.required, Fraction(7, 6))
        self.assertEqual(cut.available, Fraction(5, 6))
        self.assertEqual(cut.shortfall, Fraction(1, 3))
        self.assertTrue(model.verify_cut(cut))
        expanded = replace(model, capacities={"x": 1, "y": 1})
        result = expanded.solve()
        self.assertEqual(result.multiplicity, "multiple")
        self.assertEqual(
            result.forced, {("a", "x"): Fraction(1, 3), ("a", "y"): Fraction(2, 3)}
        )
        self.assertTrue(expanded.verify(result.witness))

    def test_cut_uses_only_free_neighbors_after_commitments(self):
        model = Allocation(
            {"a": 2, "b": 2},
            {"x": 10, "y": 2},
            [*ARCS[:2], ("b", "y")],
            fixed={("a", "x"): 1, ("a", "y"): 1},
            unit="seat",
        )
        (cut,) = model.solve().cuts
        self.assertEqual(cut.demands, ("b",))
        self.assertEqual(cut.resources, ("y",))
        self.assertEqual((cut.required, cut.available, cut.shortfall), (2, 1, 1))
        self.assertTrue(model.verify_cut(cut))
        self.assertEqual(sum(cut.partial.values()), 3)
        # A true shortage still needs a matching partial flow to prove exactness.
        for changed in (
            {"partial": {**cut.partial, ("b", "y"): 0}},
            {"partial": {**cut.partial, ("a", "x"): 0}},
            {"partial": {**cut.partial, ("outside", "y"): 1}},
            {"partial": {**cut.partial, ("b", "y"): True}},
            {"unit": "hour"},
            {"demands": ("b", "b")},
            {"demands": ("a",)},
            {"resources": ()},
            {"resources": ("x", "y")},
            {"available": 0},
            {"required": 2.0},
            {"required": 5},
        ):
            with self.subTest(changed=changed):
                self.assertFalse(model.verify_cut(replace(cut, **changed)))

    def test_zero_disconnected_and_empty_cases(self):
        empty = Allocation({}, {"unused": None}, [], unit="seat").solve()
        self.assertEqual(empty.witness, {})
        self.assertEqual(empty.multiplicity, "one")
        model = Allocation(
            {"a": 0, "b": 1, "c": 2}, {"x": 0}, [("b", "x")], unit="seat"
        )
        result = model.solve()
        self.assertEqual(result.components[0].witness, {})
        self.assertEqual([c.resources for c in result.cuts], [("x",), ()])
        self.assertEqual([c.shortfall for c in result.cuts], [1, 2])
        self.assertTrue(all(model.verify_cut(c) for c in result.cuts))

    def test_missing_quantities_leave_independent_claims_intact(self):
        model = Allocation(
            {"a": 1, "b": 1, "c": None},
            {"x": 1, "y": None, "z": 1},
            [("a", "x"), ("a", "y"), ("b", "z")],
            unit="seat",
        )
        result = model.solve()
        self.assertEqual(result.evidence, "open")
        self.assertEqual(result.feasibility, "undetermined")
        self.assertIsNone(result.witness)
        self.assertFalse(result.forced)
        self.assertFalse(result.cuts)
        self.assertFalse(model.verify({("a", "x"): 1, ("b", "z"): 1}))
        first, second, third = result.components
        self.assertEqual(first.missing, ("y",))
        self.assertEqual(first.searches, 0)
        self.assertEqual(second.forced, {("b", "z"): 1})
        self.assertEqual(third.missing, ("c",))
        impossible = replace(model, capacities={"x": 1, "y": None, "z": 0})
        self.assertEqual(impossible.solve().feasibility, "infeasible")

    def test_coverage_can_withhold_a_shortage_or_a_forced_assignment(self):
        model = Allocation(
            {"a": 1, "b": 1}, {"x": 0, "y": 1}, [ARCS[0], ARCS[-1]], unit="seat"
        )
        (cut,) = model.solve().cuts
        gap = Coverage("a", "alternatives", "open")
        mismatch = Coverage(
            "y", "stock", "incomparable", "different measurement period"
        )
        pending = replace(model, evidence=[gap, mismatch])
        result = pending.solve()
        self.assertEqual(result.evidence, "incomparable")
        self.assertEqual(result.components[0].coverage, (gap,))
        self.assertEqual(result.components[0].evidence, "open")
        self.assertEqual(result.feasibility, "undetermined")
        self.assertFalse(result.cuts)
        self.assertFalse(pending.verify_cut(cut))
        self.assertEqual(result.searches, 0)

    def test_budgets_distinguish_feasibility_and_uniqueness(self):
        model = Allocation({"a": 1}, {"x": 1, "y": 1}, ARCS[:2], unit="seat")
        before = model.solve(max_searches=0)
        self.assertEqual(before.feasibility, "undetermined")
        self.assertFalse(before.cuts)
        partial = model.solve(max_searches=1)
        self.assertEqual(partial.computation, "limited")
        self.assertEqual(partial.multiplicity, "undetermined")
        self.assertTrue(model.verify(partial.witness))
        self.assertFalse(partial.forced)
        later = model.solve(max_searches=2)
        self.assertEqual(later.computation, "limited")
        self.assertEqual(later.multiplicity, "multiple")
        complete = model.solve()
        self.assertEqual(complete.computation, "complete")
        self.assertEqual(complete, model.solve(max_searches=10_000))

    def test_cancellation_inside_a_search_and_shared_budget(self):
        model = Allocation(
            {"a": 1, "b": 1}, {"x": 1, "y": 1}, [ARCS[0], ARCS[-1]], unit="seat"
        )
        polls = iter([False, False, True])
        result = model.solve(cancelled=polls.__next__)
        self.assertEqual(result.computation, "cancelled")
        self.assertEqual(result.feasibility, "undetermined")
        self.assertEqual(result.searches, 1)
        self.assertEqual(result.components[1].searches, 0)
        self.assertFalse(result.cuts)
        limited = model.solve(max_searches=2)
        self.assertEqual(limited.components[0].multiplicity, "one")
        self.assertEqual(limited.components[1].computation, "limited")
        self.assertEqual(limited.feasibility, "undetermined")

    def test_immutable_and_deterministic(self):
        demands = {"a": 1, "b": 1}
        fixed = {("b", "y"): 0}
        model = Allocation(
            demands, {"x": 1, "y": 1}, reversed(ARCS), unit="seat", fixed=fixed
        )
        result = model.solve()
        fixed.clear()
        demands.clear()
        self.assertEqual(model.solve(), result)
        self.assertEqual(
            Allocation(
                {"b": 1, "a": 1}, {"y": 1, "x": 1}, ARCS, unit="seat", fixed=model.fixed
            ).solve(),
            result,
        )
        with self.assertRaises(FrozenInstanceError):
            model.unit = "case"
        with self.assertRaises(TypeError):
            result.witness[ARCS[0]] = 0
        with self.assertRaises(TypeError):
            model.fixed[ARCS[0]] = 1

    def test_reject_invalid_models_and_witnesses(self):
        model = Allocation({"a": 1}, {"x": 1}, [ARCS[0]], unit="seat")
        for value in (True, 1.0, -1, Fraction(1, 2), "1"):
            with self.subTest(value=value):
                for invalid in (
                    {"demands": {"a": value}},
                    {"capacities": {"x": value}},
                    {"fixed": {ARCS[0]: value}},
                ):
                    with self.assertRaises(ModelError):
                        replace(model, **invalid)
                self.assertFalse(model.verify({ARCS[0]: value}))
        with self.assertRaises(ModelError):
            replace(model, mode="rational", demands={"a": 1.0})
        gap = Coverage("a", "report", "open")
        for changed in (
            {"unit": ""},
            {"mode": "float"},
            {"eligible": [("a", "unknown")]},
            {"eligible": [["a", "x"]]},
            {"eligible": [ARCS[0], ARCS[0]]},
            {"fixed": {ARCS[1]: 0}},
            {"fixed": {ARCS[0]: 2}},
            {"capacities": {"a": 1}},
            {"evidence": [gap, gap]},
            {"evidence": [Coverage("z", "report", "open")]},
        ):
            with self.assertRaises(ModelError):
                replace(model, **changed)
        for limit in (False, -1, 1.0):
            with self.assertRaises(ModelError):
                model.solve(max_searches=limit)
        for witness in ({}, {ARCS[0]: 2}, {ARCS[0]: 1, ARCS[1]: 0}):
            self.assertFalse(model.verify(witness))
