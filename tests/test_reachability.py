"""Compare joint reachability with explicit placements and pairwise distances."""

from collections import Counter
from dataclasses import replace
from fractions import Fraction
from itertools import product
from unittest import TestCase

from examples.tours import bookings, separate_checks
from halm import Coverage, ModelError
from halm.flow import Allocation, Reachability


def partition(vectors):
    """Merge blocks whenever a pair differs by a single transfer."""
    blocks = []
    for x in sorted(vectors):
        joined = {x}
        for block in blocks.copy():
            if any(
                sum(abs(a - b) for a, b in zip(x, y, strict=True)) == 2 for y in block
            ):
                joined.update(block)
                blocks.remove(block)
        blocks.append(joined)
    return tuple(sorted(tuple(sorted(block)) for block in blocks))


class ReachabilityTests(TestCase):
    def check_witnesses(self, model, result):
        self.assertIsInstance(result, Reachability)
        self.assertEqual(result.unit, model.unit)
        self.assertEqual(result.resources, tuple(sorted(model.capacities)))
        self.assertEqual(tuple(result.witnesses), tuple(sorted(result.witnesses)))
        for counts, flow in result.witnesses.items():
            self.assertTrue(model.verify(flow))
            self.assertEqual(set(flow), set(model.eligible))
            self.assertEqual(
                counts,
                tuple(
                    sum(v for (_, r), v in flow.items() if r == resource)
                    for resource in result.resources
                ),
            )

    def test_all_two_by_four_graphs_against_labelled_units(self):
        capacities = {"w": 1, "x": 2, "y": 2, "z": 1}
        groups = dict(zip("wxyz", "ABAB", strict=True))
        edges = list(product("ab", capacities))
        for mask in product((False, True), repeat=len(edges)):
            arcs = [e for e, on in zip(edges, mask, strict=True) if on]
            model = Allocation({"a": 2, "b": 1}, capacities, arcs, unit="seat")
            # Assign the two a units and the b unit independently, then merge
            # placements that give the same total at every resource.
            choices = [[r for d, r in arcs if d == name] for name in "aab"]
            expected = [set() for _ in range(4)]
            for placement in product(*choices):
                loads = Counter(placement)
                if all(loads[r] <= cap for r, cap in capacities.items()):
                    expected[loads["w"] + loads["y"]].add(
                        tuple(loads[r] for r in capacities)
                    )
            for count, vectors in enumerate(expected):
                with self.subTest(arcs=arcs, count=count):
                    result = model.reachability(groups, {"A": count, "B": 3 - count})
                    self.assertEqual(result.computation, "complete")
                    self.assertEqual(set(result.witnesses), vectors)
                    self.assertEqual(result.components, partition(vectors))
                    self.assertEqual(
                        result.connectivity,
                        ("infeasible", "connected", "disconnected")[
                            min(len(result.components), 2)
                        ],
                    )
                    self.check_witnesses(model, result)

    def test_separate_subtotals_miss_an_isolated_distribution(self):
        model, groups, totals = bookings()
        for result in separate_checks(model, groups, totals).values():
            self.assertEqual(result.connectivity, "connected")
        joint = model.reachability(groups, totals)
        self.assertEqual(joint.connectivity, "disconnected")
        self.assertEqual(
            joint.components,
            (
                ((0, 1, 2, 0, 1, 2),),
                ((1, 0, 1, 1, 2, 1), (1, 0, 2, 1, 1, 1), (1, 1, 1, 0, 2, 1)),
            ),
        )
        self.check_witnesses(model, joint)
        self.assertEqual(
            joint,
            replace(model, eligible=reversed(model.eligible)).reachability(
                dict(reversed(groups.items())), dict(reversed(totals.items()))
            ),
        )

    def test_distinct_flows_can_give_one_distribution(self):
        model = Allocation(
            {"a": 1, "b": 1}, {"x": 1, "y": 1}, product("ab", "xy"), unit="seat"
        )
        self.assertEqual(model.solve().multiplicity, "multiple")
        result = model.reachability({"x": "all", "y": "all"}, {"all": 2})
        self.assertEqual(result.components, (((1, 1),),))
        self.assertEqual(result.connectivity, "connected")
        self.check_witnesses(model, result)
        with self.assertRaises(TypeError):
            result.witnesses[1, 1]["a", "x"] = 42
        with self.assertRaises(TypeError):
            result.witnesses[1, 1] = {}

    def test_one_transfer_can_require_rerouting_both_demands(self):
        model = Allocation(
            {"a": 1, "b": 1},
            dict.fromkeys("xyz", 1),
            [("a", "x"), ("a", "y"), ("b", "y"), ("b", "z")],
            unit="seat",
        )
        result = model.reachability({"x": "A", "y": "B", "z": "A"}, {"A": 1, "B": 1})
        self.assertEqual(result.components, (((0, 1, 1), (1, 1, 0)),))
        first, second = result.witnesses.values()
        self.assertTrue(all(first[a] != second[a] for a in model.eligible))
        self.check_witnesses(model, result)

    def test_commitments_count_in_subtotals_and_close_their_arcs(self):
        model = Allocation(
            {"a": 2, "b": 1},
            dict.fromkeys("xyz", 3),
            product("ab", "xyz"),
            unit="seat",
            fixed={("a", "x"): 1, ("b", "x"): 0},
        )
        groups = {"x": "A", "y": "A", "z": "B"}
        result = model.reachability(groups, {"A": Fraction(2), "B": 1})
        self.assertEqual(result.components, (((1, 1, 1),),))
        self.check_witnesses(model, result)
        for totals in ({"A": 0, "B": 3}, {"A": 1, "B": 1}, {"A": 2, "B": 2}):
            self.assertEqual(
                model.reachability(groups, totals).connectivity, "infeasible"
            )

    def test_empty_zero_and_unused_resources(self):
        empty = Allocation({}, {}, [], unit="seat").reachability({}, {})
        self.assertEqual(empty.components, (((),),))
        self.assertEqual(empty.witnesses, {(): {}})
        model = Allocation({"a": 0}, {"x": None}, [], unit="seat")
        result = model.reachability({"x": "A"}, {"A": 0})
        self.assertEqual(result.components, (((0,),),))
        self.check_witnesses(model, result)
        blocked = replace(model, demands={"a": 1})
        self.assertEqual(
            blocked.reachability({"x": "A"}, {"A": 1}).connectivity, "infeasible"
        )

    def test_joint_query_withholds_results_for_incomplete_evidence(self):
        model, groups, totals = bookings()
        gap = Coverage("a", "roster", "open")
        mismatch = Coverage("09", "calendar", "incomparable", "different week")
        for changed in (
            replace(model, demands={**model.demands, "b": None}),
            replace(model, capacities={**model.capacities, "11": None}),
            replace(model, evidence=[gap]),
            replace(model, evidence=[gap, mismatch]),
        ):
            result = changed.reachability(groups, totals)
            self.assertEqual(result.evidence, changed.solve().evidence)
            self.assertEqual(result.connectivity, "undetermined")
            self.assertEqual(result.searches, 0)
            self.assertFalse(result.components)
            self.assertFalse(result.witnesses)

    def test_budget_and_cancellation_withhold_the_entire_partition(self):
        model, groups, totals = bookings()
        calls = 0

        def poll():
            nonlocal calls
            calls += 1
            return False

        full = model.reachability(groups, totals, cancelled=poll)
        self.assertGreater(full.searches, 0)
        exact = model.reachability(groups, totals, max_searches=full.searches)
        self.assertEqual(exact, replace(full, max_searches=full.searches))
        # Interrupt even the last poll, after all flow witnesses have been found.
        last = calls
        calls = 0
        interrupted = model.reachability(
            groups, totals, cancelled=lambda: poll() or calls == last
        )
        self.assertEqual(interrupted.computation, "cancelled")
        self.assertEqual(interrupted.searches, full.searches)
        limited = model.reachability(groups, totals, max_searches=full.searches - 1)
        self.assertEqual(limited.computation, "limited")
        self.assertEqual(limited.searches, limited.max_searches)
        for result in (interrupted, limited):
            self.assertEqual(result.connectivity, "undetermined")
            self.assertFalse(result.components)
            self.assertFalse(result.witnesses)

    def test_large_bounds_are_lazy(self):
        n = 10**30
        model = Allocation(
            {"a": n}, {"x": n, "y": n}, [("a", "x"), ("a", "y")], unit="seat"
        )
        groups, totals = {"x": "A", "y": "A"}, {"A": n}
        result = model.reachability(groups, totals, max_searches=2)
        self.assertEqual(result.computation, "limited")
        self.assertFalse(result.witnesses)
        tight = replace(model, capacities={"x": n, "y": 1})
        self.assertEqual(
            tight.reachability(groups, totals).components, (((n - 1, 1), (n, 0)),)
        )

    def test_malformed_partitions_and_totals(self):
        model = Allocation({"a": 1}, {"x": 1}, [("a", "x")], unit="seat")
        groups, totals = {"x": "A"}, {"A": 1}
        for invalid in ({}, {"x": "A", "y": "A"}, {"x": " "}, {"x": 1}):
            with self.assertRaises(ModelError):
                model.reachability(invalid, totals)
        for bad in (
            {},
            {"B": 1},
            {"A": 1, "B": 0},
            *({"A": x} for x in (True, 1.0, -1, None, Fraction(1, 2))),
        ):
            with self.assertRaises(ModelError):
                model.reachability(groups, bad)
        for limit in (True, -1, 1.0):
            with self.assertRaises(ModelError):
                model.reachability(groups, totals, max_searches=limit)
        with self.assertRaises(ModelError):
            replace(model, mode="rational").reachability(groups, totals)
