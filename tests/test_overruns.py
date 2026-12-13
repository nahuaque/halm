"""Robust policies against explicit hidden cases, delays, replies and check orders."""

from dataclasses import replace
from fractions import Fraction
from functools import cache
from itertools import combinations, permutations, product
from math import inf
from random import Random
from unittest import TestCase

from examples.overruns import SITES, archives, compare, survey, threshold_family
from halm import ModelError
from halm.adaptive import Check, Overruns, Policy, Reply, audit_policy, plan_allocation
from halm.flow import Allocation


def direct(model, checks, delays, verified):
    """Try every subcatalogue. Only a reply, never a price, partitions worlds."""
    demands = [d for d, n in model.demands.items() for _ in range(n)]
    matches = [
        frozenset(units)
        for units in permutations(model.capacities, len(demands))
        if all(edge in model.eligible for edge in zip(demands, units, strict=True))
    ]
    worlds = []
    for case, extras in delays.by_case.items():
        possible = [
            [r for r in c.replies if r.cases is None or case in r.cases] for c in checks
        ]
        for size in range(min(delays.limit, len(extras)) + 1):
            for late in combinations(extras, size):
                prices = tuple(
                    c.cost + (extras[c.name] if c.name in late else 0) for c in checks
                )
                worlds.extend((replies, prices) for replies in product(*possible))

    @cache
    def search(active, available, opened, known):
        if any(match <= known for match in matches):
            # Charge the entire path in one fixed world, including the prefix.
            return max(sum(worlds[w][1][i] for i in opened) for w in active)
        prices = []
        for i in available:
            groups = {}
            for w in active:
                groups.setdefault(worlds[w][0][i], set()).add(w)
            prices.append(
                max(
                    search(
                        frozenset(group),
                        available - {i},
                        opened | {i},
                        known | reply.resources,
                    )
                    for reply, group in groups.items()
                )
            )
        return min(prices, default=inf)

    best = min(
        (
            search(
                frozenset(range(len(worlds))),
                frozenset(subset),
                frozenset(),
                frozenset(verified),
            ),
            n,
            tuple(sorted(checks[i].name for i in subset)),
        )
        for n in range(len(checks) + 1)
        for subset in combinations(range(len(checks)), n)
    )
    search.cache_clear()
    return best


def fixed(name, cost, *resources):
    return Check(name, [Reply("seen", resources)], cost=cost)


class OverrunTests(TestCase):
    def compare(self, model, checks, delays, verified=()):
        kwargs = {"cases": delays.by_case, "overruns": delays, "verified": verified}
        plan = plan_allocation(model, reversed(checks), **kwargs)
        cost, _, menu = direct(model, checks, delays, verified)
        if cost == inf:
            self.assertEqual(plan.status, "impossible")
            self.assertIsNone(plan.policy)
            self.assertIsNone(plan.cost)
            self.assertEqual((plan.retained, plan.omitted), ((), ()))
        else:
            self.assertEqual(
                (plan.status, plan.cost, plan.retained), ("optimal", cost, menu)
            )
            audit = audit_policy(model, checks, plan.policy, **kwargs)
            self.assertEqual(
                (audit.status, audit.cost, audit.retained), ("verified", cost, menu)
            )
            self.assertEqual(set(plan.omitted), {c.name for c in checks} - set(menu))
        return plan

    def test_all_two_by_two_graphs_with_correlated_availability_and_prices(self):
        edges = tuple(product("ab", "xy"))
        results = [(), ("x",), ("y",), ("x", "y")]
        for mask, east, west, limit in product(range(16), results, results, (1, 2)):
            model = Allocation(
                {"a": 1, "b": 1},
                {"x": 1, "y": 1},
                [e for i, e in enumerate(edges) if mask >> i & 1],
                unit="item",
            )
            checks = [
                Check(
                    "report",
                    [Reply("e", east, cases=["e"]), Reply("w", west, cases=["w"])],
                    cost=1,
                ),
                Check("sample", [Reply("x", ["x"]), Reply("y", ["y"])], cost=2),
                fixed("backup", 3, "x", "y"),
            ]
            risk = Overruns(
                limit,
                {
                    "e": {"report": 2, "sample": 1, "backup": 3},
                    "w": {"sample": 4, "backup": 2},
                },
            )
            with self.subTest(mask=mask, east=east, west=west, limit=limit):
                self.compare(model, checks, risk)

    def test_unobservable_case_and_shared_delay_budget(self):
        model = Allocation(
            {"d": 2}, {"x": 1, "y": 1}, [("d", "x"), ("d", "y")], unit="item"
        )
        checks = [fixed("x", 1, "x"), fixed("y", 1, "y")]
        # A case cannot switch between the two checks.
        risk = Overruns(2, {"e": {"x": 10}, "w": {"y": 10}})
        self.assertEqual(self.compare(model, checks, risk).cost, 12)
        # Individually each safe check wins 4 to 6. Together the risky pair
        # pays one overrun, so pricing every suffix in isolation loses.
        checks.extend([fixed("safe-x", 4, "x"), fixed("safe-y", 4, "y")])
        for limit, cost in ((0, 2), (1, 7), (2, 8), (10**12, 8)):
            risk = Overruns(limit, {"default": {"x": 5, "y": 5}})
            self.assertEqual(self.compare(model, checks, risk).cost, cost)
        risk = Overruns(1, {"default": {"x": 5, "y": 5}})
        self.assertEqual(self.compare(model, checks, risk, ["x"]).retained, ("safe-y",))
        self.assertEqual(self.compare(model, checks, risk, ["x", "y"]).cost, 0)

    def test_overlapping_replies_bundles_and_rational_costs(self):
        model = Allocation(
            {"a": 1, "b": 1},
            dict.fromkeys("xyz", 1),
            [("a", "x"), ("a", "y"), ("b", "y"), ("b", "z")],
            unit="item",
        )
        for seed in range(96):
            rng = Random(seed)
            checks = []
            extras = {"e": {}, "w": {}}
            for name in "ABCD":
                replies = []
                for label in ("e", "w", "both"):
                    units = rng.choice([(), ("x",), ("y",), ("z",), ("x", "z")])
                    replies.append(
                        Reply(label, units, cases=None if label == "both" else [label])
                    )
                checks.append(Check(name, replies, cost=rng.randint(1, 4)))
                for row in extras.values():
                    row[name] = Fraction(rng.randrange(9), 2)
            with self.subTest(seed=seed):
                self.compare(
                    model,
                    checks,
                    Overruns(1 + seed % 2, extras),
                    ["y"] if seed % 3 == 0 else [],
                )

    def test_hidden_prices_do_not_reveal_where_to_go_next(self):
        model = Allocation(
            {"d": 2}, {"x": 1, "y": 1}, [("d", "x"), ("d", "y")], unit="item"
        )
        checks = [fixed("x", 1, "x"), fixed("a", 1, "y"), fixed("b", 1, "y")]
        risk = Overruns(2, {"e": {"x": 1, "a": 6}, "w": {"b": 8}})
        plan = self.compare(model, checks, risk)
        self.assertEqual((plan.cost, plan.retained), (9, ("a", "x")))

    def test_three_kits_and_one_joint_check(self):
        kits = Allocation(
            {"class": 3},
            dict.fromkeys("rgb", 1),
            [("class", k) for k in "rgb"],
            unit="kit",
        )
        checks = [
            fixed("red", 4, "r"),
            fixed("blue", 2, "b"),
            fixed("green", 4, "g"),
            Check(
                "list", [Reply("front", ["r", "b"]), Reply("back", ["b", "g"])], cost=5
            ),
        ]
        prices = {"red": 1, "blue": 1, "green": 1, "list": Fraction(5, 2)}
        risk = Overruns(1, {"default": prices})
        plan = self.compare(kits, checks, risk)
        self.assertEqual((plan.cost, plan.omitted), (11, ("list",)))
        nominal = plan_allocation(kits, checks)
        self.assertEqual(
            nominal, plan_allocation(kits, checks, overruns=Overruns(0, risk.by_case))
        )
        audit = audit_policy(kits, checks, nominal.policy, overruns=risk)
        self.assertEqual((audit.cost, audit.delayed), (Fraction(23, 2), ("list",)))

    def test_archives_and_baselines(self):
        model, checks, risk = archives()
        plan = self.compare(model, checks, risk)
        self.assertEqual(plan.policy.check, "index")
        self.assertEqual(plan.retained, ("east", "index", "west"))
        for site in SITES:
            self.assertEqual(plan.policy.branches[site].check, site)
        reports = compare(model, checks, risk)
        self.assertEqual(reports["nominal"].cost, 8)
        self.assertEqual(reports["joint"].cost, 6)
        self.assertEqual(reports["inflated"].cost, Fraction(13, 2))
        self.assertEqual(
            survey(),
            (
                324,
                {
                    "nominal": 90,
                    "inflated": 31,
                    "unlinked": 21,
                    "fixed": 51,
                    "all": 21,
                    "all_with_best_ties": 17,
                },
            ),
        )

    def test_single_threshold_chooses_an_unnecessary_backup(self):
        for depth in range(2, 6):
            for limit in range(1, depth):
                model, checks, risk = threshold_family(depth, limit, 12)
                plan = plan_allocation(model, checks, cases=risk.by_case, overruns=risk)
                optimum = depth + 12 * limit
                self.assertEqual((plan.cost, plan.omitted), (optimum, ("backup",)))
                threshold = Fraction(12 * (depth - limit), depth)
                self.assertLess(optimum, checks[-1].cost)
                self.assertLess(checks[-1].cost, optimum + limit * threshold)

        model, checks, risk = threshold_family(4, 1, 12)
        # Between breakpoints the two mandatory paths give affine prices.
        # Reprice at the endpoints and their intersection by brute force.
        self.assertEqual(direct(model, checks, risk, ())[0], 16)
        for theta, expected in [(0, 52), (9, 25), (12, 28)]:
            shifted = Overruns(
                len(checks),
                {
                    case: {k: max(0, d - theta) for k, d in row.items()}
                    for case, row in risk.by_case.items()
                },
            )
            self.assertEqual(
                theta + direct(model, checks[:-1], shifted, ())[0], expected
            )
            self.assertEqual(
                theta + direct(model, checks, shifted, ())[0], min(expected, 24 + theta)
            )

    def test_audit_checks_every_branch_and_the_evidence_actually_seen(self):
        model, checks, risk = archives()
        args = {"cases": SITES, "overruns": risk}
        policy = plan_allocation(model, checks, **args).policy
        east = policy.branches["east"]
        leaf = east.branches["found"]
        self.assertTrue(model.verify(leaf.witness))
        for invalid in (
            leaf,  # valid allocation but no retrieval
            replace(policy, branches={"east": east}),
            replace(policy, branches={**policy.branches, "west": leaf}),
            replace(policy, branches={**policy.branches, "west": east}),
            replace(policy, branches={**policy.branches, "west": policy}),
            replace(policy, branches={**policy.branches, "other": east}),
            replace(policy, check="unknown"),
            replace(policy, witness=leaf.witness),
            Policy(None, {}, {}),
        ):
            with self.assertRaises(ModelError):
                audit_policy(model, checks, invalid, **args)
        audit = audit_policy(model, checks, policy, **args)
        self.assertEqual((audit.case, audit.delayed), ("east", ("east",)))
        self.assertEqual(audit.path, (("index", "east"), ("east", "found")))

    def test_work_and_cancellation_withhold_results(self):
        model, checks, risk = archives()
        args = {"cases": SITES, "overruns": risk}
        plan = plan_allocation(model, checks, **args)
        for func, inputs in [
            (plan_allocation, (model, checks)),
            (audit_policy, (model, checks, plan.policy)),
        ]:
            final = func(*inputs, **args)
            self.assertEqual(final, func(*inputs, **args, max_work=final.work))
            for limit in range(final.work):
                partial = func(*inputs, **args, max_work=limit)
                self.assertEqual((partial.status, partial.work), ("limited", limit))
                self.assertEqual((partial.cost, partial.retained), (None, ()))
                if func is audit_policy:
                    self.assertEqual(
                        (partial.case, partial.path, partial.delayed), (None, (), ())
                    )
                else:
                    self.assertEqual((partial.policy, partial.omitted), (None, ()))
            stopped = func(*inputs, **args, cancelled=lambda: True)
            self.assertEqual(
                (stopped.status, stopped.cost, stopped.retained),
                ("cancelled", None, ()),
            )

    def test_overrun_validation_and_immutable_inputs(self):
        for bad in (True, -1, 0.5, None):
            with self.assertRaises(ModelError):
                Overruns(bad, {"default": {}})
            with self.assertRaises(ModelError):
                Overruns(1, {"default": {"c": bad}})
        for table in ([], {}, {"": {}}, {"case": []}, {"case": {"": 0}}):
            with self.assertRaises(ModelError):
                Overruns(1, table)
        model, checks, _ = archives()
        for table in (
            {"other": {}},
            {"east": {}},
            {"east": {}, "west": {"unknown": 1}},
        ):
            with self.assertRaises(ModelError):
                plan_allocation(model, checks, cases=SITES, overruns=Overruns(0, table))
        row = {"index": Fraction(1, 3)}
        risk = Overruns(1, dict.fromkeys(SITES, row))
        row.clear()
        self.assertEqual(risk.by_case["east"]["index"], Fraction(1, 3))
        with self.assertRaises(TypeError):
            risk.by_case["east"]["index"] = 1
