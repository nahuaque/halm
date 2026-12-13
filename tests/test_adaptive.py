from dataclasses import FrozenInstanceError
from fractions import Fraction
from functools import cache
from itertools import combinations, combinations_with_replacement, permutations, product
from math import inf
from unittest import TestCase

from halm import Coverage, ModelError
from halm.adaptive import Check, Reply, plan_allocation
from halm.flow import Allocation


def direct(model, checks, cases, verified):
    """Enumerate reply vectors, every subcatalogue, and all inspection orders."""
    worlds = frozenset(
        row
        for case in cases
        for row in product(
            *[
                [r for r in check.replies if r.cases is None or case in r.cases]
                for check in checks
            ]
        )
    )
    demands = [d for d, n in model.demands.items() for _ in range(n)]
    matches = [
        frozenset(units)
        for units in permutations(model.capacities, len(demands))
        if all(edge in model.eligible for edge in zip(demands, units, strict=True))
    ]

    @cache
    def cost(active, available, known):
        if any(match <= known for match in matches):
            return 0
        values = []
        for i in available:
            successors = [
                cost(
                    frozenset(w for w in active if w[i] == reply),
                    available - {i},
                    known | reply.resources,
                )
                for reply in {w[i] for w in active}
            ]
            values.append(checks[i].cost + max(successors))
        return min(values, default=inf)

    best = min(
        (
            cost(worlds, frozenset(subset), frozenset(verified)),
            n,
            tuple(sorted(checks[i].name for i in subset)),
        )
        for n in range(len(checks) + 1)
        for subset in combinations(range(len(checks)), n)
    )
    cost.cache_clear()
    return best


def fixed(name, cost, *resources):
    return Check(name, [Reply("seen", resources)], cost=cost)


def index(cases):
    return Check("index", [Reply(k, cases=[k]) for k in cases], cost=1)


class AdaptiveTests(TestCase):
    def compare(self, model, checks, cases=("only",), verified=()):
        price, _, menu = direct(model, checks, cases, verified)
        result = plan_allocation(
            model, reversed(checks), cases=cases, verified=verified
        )
        if price == inf:
            self.assertEqual(result.status, "impossible")
            self.withheld(result)
            return result
        self.assertEqual(
            (result.status, result.cost, result.retained), ("optimal", price, menu)
        )
        catalogue = {c.name: c for c in checks}
        self.assertEqual(result.omitted, tuple(sorted(catalogue.keys() - set(menu))))
        used = set()

        def walk(policy, surviving, known, opened):
            if policy.check is None:
                self.assertFalse(policy.branches)
                self.assertTrue(model.verify(policy.witness))
                self.assertTrue(all(r in known for d, r in policy.witness))
                return 0
            self.assertIsNone(policy.witness)
            self.assertNotIn(policy.check, opened)
            used.add(policy.check)
            check = catalogue[policy.check]
            reachable = {
                r.name: r
                for r in check.replies
                if r.cases is None or r.cases & surviving
            }
            self.assertEqual(reachable.keys(), policy.branches.keys())
            return check.cost + max(
                walk(
                    policy.branches[label],
                    surviving if r.cases is None else surviving & r.cases,
                    known | r.resources,
                    opened | {policy.check},
                )
                for label, r in reachable.items()
            )

        self.assertEqual(walk(result.policy, set(cases), set(verified), set()), price)
        self.assertEqual(set(menu), used)
        return result

    def withheld(self, result):
        self.assertIsNone(result.policy)
        self.assertIsNone(result.cost)
        self.assertEqual((result.retained, result.omitted), ((), ()))

    def test_all_two_by_two_graphs_with_independent_checks(self):
        edges = tuple(product("ab", "xy"))
        menus = [
            (Reply("x", ["x"]),),
            (Reply("y", ["y"]),),
            (Reply("both", ["x", "y"]),),
            (Reply("x", ["x"]), Reply("y", ["y"])),
            (Reply("x", ["x"]), Reply("empty")),
            (Reply("none"),),
        ]
        for graph in range(16):
            model = Allocation(
                dict.fromkeys("ab", 1),
                dict.fromkeys("xy", 1),
                [e for i, e in enumerate(edges) if graph >> i & 1],
                unit="seat",
            )
            for options in combinations_with_replacement(menus, 3):
                checks = [
                    Check(str(i), replies, cost=(2, 1, 3)[i])
                    for i, replies in enumerate(options)
                ]
                with self.subTest(graph=graph, checks=checks):
                    self.compare(model, checks)

    def test_correlated_joint_replies_and_overlapping_eligibility(self):
        cases = ("cold", "warm")
        model = Allocation(
            {"a": 1, "b": 1},
            dict.fromkeys("xyz", 1),
            [("a", "x"), ("a", "y"), ("b", "y"), ("b", "z")],
            unit="seat",
        )
        options = [(), ("x",), ("y",), ("z",), ("x", "z")]
        for cold, warm, known in product(options, options, [(), ("y",)]):
            checks = [
                index(cases),
                Check(
                    "local",
                    [
                        Reply("c", cold, cases=["cold"]),
                        Reply("w", warm, cases=["warm"]),
                    ],
                    cost=2,
                ),
                Check(
                    "shared",
                    [
                        Reply("either", ["x", "y"]),
                        Reply("both", ("x", "z"), cases=["warm"]),
                    ],
                    cost=3,
                ),
                fixed("backup", Fraction(7, 2), "z"),
            ]
            self.compare(model, checks, cases, known)

    def test_shared_check_can_be_costlier_on_the_short_branch(self):
        cases = ("a", "b", "c")
        model = Allocation({"job": 1}, {"x": 1}, [("job", "x")], unit="seat")

        def source(name, support, price):
            return Check(
                name,
                [
                    Reply("confirmed", ["x"], cases=support),
                    Reply("missing", cases=set(cases) - set(support)),
                ],
                cost=price,
            )

        checks = [
            index(cases),
            source("local", ["a"], 1),
            source("shared", ["a", "b"], 3),
            source("third", ["c"], 3),
        ]
        result = self.compare(model, checks, cases)
        self.assertEqual((result.cost, result.omitted), (4, ("local",)))
        self.assertEqual(result.policy.check, "index")
        self.assertEqual(result.policy.branches["a"].check, "shared")

    def test_one_source_can_confirm_several_units(self):
        model = Allocation(
            {"job": 3},
            dict.fromkeys("xyz", 1),
            [("job", r) for r in "xyz"],
            unit="seat",
        )
        checks = [
            fixed("x", 4, "x"),
            fixed("y", 2, "y"),
            fixed("z", 4, "z"),
            Check(
                "joint", [Reply("first", ["x", "y"]), Reply("last", ["y", "z"])], cost=5
            ),
        ]
        result = self.compare(model, checks)
        self.assertEqual((result.cost, result.omitted), (9, ("y",)))
        self.assertEqual(result.policy.branches["first"].check, "z")
        self.assertEqual(result.policy.branches["last"].check, "x")
        self.compare(model, [fixed("once", 1, "x", "y"), fixed("twice", 1, "y")])

    def test_forced_reuse_of_same_id_and_rematching(self):
        model = Allocation(
            {"a": 1, "b": 1},
            dict.fromkeys("xyz", 1),
            [("a", "x"), ("b", "x"), ("a", "y"), ("a", "z")],
            unit="seat",
        )
        # A second unit usable for a only can move x from a to b.
        checks = [fixed("cheap", 1, "y"), fixed("alternative", 2, "z")]
        self.assertEqual(self.compare(model, checks, verified=["x"]).cost, 1)
        self.compare(model, checks, verified=["y"])
        self.assertEqual(self.compare(model, checks, verified=["x", "y"]).cost, 0)
        self.compare(Allocation({}, {}, [], unit="seat"), [])

    def test_ties_freeze_inputs_and_keep_one_canonical_menu(self):
        model = Allocation({"a": 1}, {"x": 1}, [("a", "x")], unit="seat")
        units = ["x"]
        replies = [Reply("found", units)]
        checks = [
            Check("b", replies, cost=Fraction(1, 3)),
            fixed("a", Fraction(1, 3), "x"),
        ]
        units.clear()
        replies.clear()
        result = self.compare(model, checks)
        self.assertEqual(result.retained, ("a",))
        self.assertEqual(result.cost, Fraction(1, 3))
        self.assertEqual(result, plan_allocation(model, checks))
        with self.assertRaises(FrozenInstanceError):
            checks[0].cost = 8
        with self.assertRaises(TypeError):
            result.policy.branches["new"] = None
        with self.assertRaises(TypeError):
            result.policy.branches["seen"].witness["a", "x"] = 0

    def test_limits_never_publish_partial_decisions(self):
        model = Allocation({"a": 1}, {"x": 1}, [("a", "x")], unit="seat")
        checks = [fixed("first", 1, "x"), fixed("second", 2, "x")]
        final = plan_allocation(model, checks)
        self.assertEqual(final.status, "optimal")
        for limit in range(final.work):
            result = plan_allocation(model, checks, max_work=limit)
            self.assertEqual((result.status, result.work), ("limited", limit))
            self.withheld(result)
        self.assertEqual(final, plan_allocation(model, checks, max_work=final.work))
        polls = iter([False] * 5 + [True])
        result = plan_allocation(model, checks, cancelled=lambda: next(polls))
        self.assertEqual(result.status, "cancelled")
        self.withheld(result)

    def test_invalid_inputs(self):
        model = Allocation({"a": 1}, {"x": 1}, [("a", "x")], unit="seat")
        reply = Reply("yes", ["x"])
        valid = fixed("one", 1, "x")
        for invalid in [True, 0.5, -1, 0, None]:
            with self.assertRaises(ModelError):
                Check("c", [reply], cost=invalid)
        for bad in [
            lambda: Reply(""),
            lambda: Reply("x", "abc"),
            lambda: Reply("x", ["a", "a"]),
            lambda: Reply("x", cases=[]),
            lambda: Check("c", [], cost=2),
            lambda: Check("c", [reply, reply], cost=1),
            lambda: Check("c", [1], cost=1),
        ]:
            with self.assertRaises(ModelError):
                bad()
        for checks in [
            [valid, valid],
            [1],
            [fixed("bad", 2, "y")],
            [Check("bad", [Reply("a", cases=["other"])], cost=1)],
        ]:
            with self.assertRaises(ModelError):
                plan_allocation(model, checks)
        for args in [
            {"cases": []},
            {"verified": ["y"]},
            {"max_work": True},
            {"max_work": -1},
        ]:
            with self.assertRaises(ModelError):
                plan_allocation(model, [valid], **args)
        with self.assertRaises(ModelError):
            plan_allocation(
                model,
                [Check("bad", [Reply("a", cases=["a"])], cost=1)],
                cases=["a", "b"],
            )
        for bad in [
            Allocation({"a": None}, {"x": 1}, [], unit="seat"),
            Allocation({"a": 1}, {"x": 2}, [], unit="seat"),
            Allocation({"a": 1}, {"x": 1}, [], unit="seat", mode="rational"),
            Allocation(
                {"a": 1},
                {"x": 1},
                [],
                unit="seat",
                evidence=[Coverage("x", "record", "open")],
            ),
            Allocation(
                {"a": 1}, {"x": 1}, [("a", "x")], unit="seat", fixed={("a", "x"): 0}
            ),
        ]:
            with self.assertRaises(ModelError):
                plan_allocation(bad, [valid])
