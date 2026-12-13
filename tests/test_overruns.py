"""Robust policies against explicit worlds, with and without observed charges."""

from dataclasses import replace
from fractions import Fraction
from functools import cache
from itertools import combinations, permutations, product
from math import inf, lcm
from random import Random
from unittest import TestCase

from examples import charge_bands, observable, source_budgets
from examples.overruns import SITES, archives, compare, survey, threshold_family
from halm import ModelError
from halm.adaptive import Check, Overruns, Policy, Reply, audit_policy, plan_allocation
from halm.flow import Allocation


def menu_prices(
    model,
    checks,
    delays,
    verified,
    *,
    bands=None,
    shared=False,
    increases=None,
    budget=0,
):
    """Try every subcatalogue, order and permitted tick partition in fixed worlds."""
    demands = [d for d, n in model.demands.items() for _ in range(n)]
    matches = [
        frozenset(units)
        for units in permutations(model.capacities, len(demands))
        if all(edge in model.eligible for edge in zip(demands, units, strict=True))
    ]
    # On small observable instances try every tick, including intermediate
    # charges below the maximum. Use a common grid across all hidden cases.
    increases = increases or {}
    scale = lcm(
        *(d.denominator for row in delays.by_case.values() for d in row.values()),
        *(d.denominator for row in increases.values() for d in row.values()),
        *(c.cost.denominator for c in checks),
    )
    bases = {c.name: int(c.cost * scale) for c in checks}
    worlds = []
    maxima = [0] * len(checks)
    for case, nominal in delays.by_case.items():
        extras = dict(nominal)
        for name, value in increases.get(case, {}).items():
            extras[name] = nominal.get(name, 0) + value
        for i, c in enumerate(checks):
            maxima[i] = max(maxima[i], int(extras.get(c.name, 0) * scale))
        possible = [
            [r for r in c.replies if r.cases is None or case in r.cases] for c in checks
        ]
        for size in range(min(delays.limit, len(extras)) + 1):
            for late in combinations(extras, size):
                amounts = []
                for name in late:
                    cap = int(extras[name] * scale)
                    amounts.append(
                        range(1, cap + 1)
                        if delays.observable or bands or increases
                        else [cap]
                    )
                for charges in product(*amounts):
                    paid = dict(zip(late, charges, strict=True))
                    if (
                        increases
                        and sum(
                            x > scale * nominal.get(name, 0) for name, x in paid.items()
                        )
                        > budget
                    ):
                        continue
                    prices = tuple(bases[c.name] + paid.get(c.name, 0) for c in checks)
                    worlds.extend((replies, prices) for replies in product(*possible))

    def partitions(maximum):
        if bands is None:
            return (None,)
        ticks = range(1, maximum)
        return tuple(combinations(ticks, min(bands - 1, len(ticks))))

    choices = [partitions(cap) for cap in maxima]
    grids = partitions(max(maxima, default=0)) if shared else (None,)

    @cache
    def outcomes(i, cuts):
        groups = {}
        for w, (replies, costs) in enumerate(worlds):
            signal = costs[i] if delays.observable else None
            if cuts is not None:
                extra = costs[i] - bases[checks[i].name]
                signal = sum(extra > cut for cut in (0, *cuts))
            groups.setdefault((replies[i], signal), set()).add(w)
        return groups

    @cache
    def search(active, available, opened, known, fixed):
        if any(match <= known for match in matches):
            # Charge the entire path in one fixed world, including the prefix.
            return max(sum(worlds[w][1][i] for i in opened) for w in active)
        prices = []
        for i in available:
            for cuts in choices[i] if fixed is None else (fixed,):
                prices.append(
                    max(
                        search(
                            remaining,
                            available - {i},
                            opened | {i},
                            known | reply.resources,
                            fixed,
                        )
                        for (reply, _), group in outcomes(i, cuts).items()
                        if (remaining := active & group)
                    )
                )
        return min(prices, default=inf)

    prices = {}
    for n in range(len(checks) + 1):
        for subset in combinations(range(len(checks)), n):
            names = tuple(sorted(checks[i].name for i in subset))
            cost = min(
                search(
                    frozenset(range(len(worlds))),
                    frozenset(subset),
                    frozenset(),
                    frozenset(verified),
                    fixed,
                )
                for fixed in grids
            )
            prices[names] = inf if cost == inf else Fraction(cost, scale)
    search.cache_clear()
    outcomes.cache_clear()
    return prices


def direct(model, checks, delays, verified):
    prices = menu_prices(model, checks, delays, verified)
    return min((cost, len(menu), menu) for menu, cost in prices.items())


def check_frontier(test, model, checks, delays, verified, *, bands=None, shared=False):
    """Compare every undominated set of names, including tied alternatives."""
    prices = menu_prices(model, checks, delays, verified, bands=bands, shared=shared)
    if bands is None:
        mode = "exact" if delays.observable else "hidden"
    elif bands == 1:
        mode = "flag"
    else:
        mode = "shared" if shared else "adaptive"
    offers = source_budgets.frontier(
        model, checks, delays, mode, verified=verified, k=bands or 2
    )
    expected = {
        menu: cost
        for menu, cost in prices.items()
        if cost < inf
        and all(prices[menu[:i] + menu[i + 1 :]] > cost for i in range(len(menu)))
    }
    test.assertEqual({o.retained: o.cost for o in offers}, expected)
    test.assertEqual(len(offers), len(expected))
    return min((cost, len(menu), menu) for menu, cost in prices.items())


def fixed(name, cost, *resources):
    return Check(name, [Reply("seen", resources)], cost=cost)


class OverrunTests(TestCase):
    def compare_flag(self, model, checks, risk, exact, verified=()):
        cost, _, menu = check_frontier(self, model, checks, risk, verified, bands=1)
        flag = charge_bands.plan(model, checks, risk, 1, verified=verified)
        self.assertEqual(flag[:2], (cost, menu))
        # With two cases, two positive bands always recover exact feedback.
        pair = charge_bands.plan(model, checks, risk, 2, verified=verified)
        self.assertEqual(
            pair[:2], (exact.cost if exact.policy else inf, exact.retained)
        )
        return cost

    def compare(self, model, checks, delays, verified=()):
        kwargs = {"cases": delays.by_case, "overruns": delays, "verified": verified}
        plan = plan_allocation(model, reversed(checks), **kwargs)
        cost, _, menu = check_frontier(self, model, checks, delays, verified)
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
            self.assertEqual(len(audit.extras), len(audit.path))
            self.assertLessEqual(len(audit.delayed), delays.limit)
            node = plan.policy
            for (check, reply), extra in zip(audit.path, audit.extras, strict=True):
                self.assertEqual(node.check, check)
                self.assertLessEqual(extra, delays.by_case[audit.case].get(check, 0))
                self.assertEqual(extra > 0, check in audit.delayed)
                node = node.follow(reply, extra=extra if delays.observable else 0)
            self.assertTrue(model.verify(node.witness))
            self.assertEqual(set(plan.omitted), {c.name for c in checks} - set(menu))
        return plan

    def test_all_two_by_two_graphs_with_correlated_availability_and_prices(self):
        edges = tuple(product("ab", "xy"))
        results = [(), ("x",), ("y",), ("x", "y")]
        feasible = gains = 0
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
            for visible in (False, True):
                with self.subTest(
                    mask=mask, east=east, west=west, limit=limit, observable=visible
                ):
                    result = self.compare(
                        model, checks, replace(risk, observable=visible)
                    )
                    if visible:
                        flag = self.compare_flag(model, checks, risk, result)
                        feasible += flag < inf
                        gains += flag < inf and result.cost < flag
        self.assertEqual((feasible, gains), (224, 0))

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
        feasible = gains = 0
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
            verified = ["y"] if seed % 3 == 0 else []
            risk = Overruns(1 + seed % 2, extras)
            if seed == 55:
                # The sole improvement over the flag survives fixing the
                # identities of the sources as well as their number.
                for mode, price in zip(
                    source_budgets.MODES, (17, 17, 16, 16, 16), strict=True
                ):
                    options = source_budgets.frontier(model, checks, risk, mode)
                    best = source_budgets.choose(options, 3, available=["A", "B", "C"])
                    self.assertEqual(
                        (best.cost, best.retained), (price, ("A", "B", "C"))
                    )
            for visible in (False, True):
                with self.subTest(seed=seed, observable=visible):
                    result = self.compare(
                        model, checks, replace(risk, observable=visible), verified
                    )
                    if visible:
                        flag = self.compare_flag(model, checks, risk, result, verified)
                        feasible += flag < inf
                        gains += flag < inf and result.cost < flag
        self.assertEqual((feasible, gains), (43, 1))

    def test_hidden_prices_do_not_reveal_where_to_go_next(self):
        model = Allocation(
            {"d": 2}, {"x": 1, "y": 1}, [("d", "x"), ("d", "y")], unit="item"
        )
        checks = [fixed("x", 1, "x"), fixed("a", 1, "y"), fixed("b", 1, "y")]
        risk = Overruns(2, {"e": {"x": 1, "a": 6}, "w": {"b": 8}})
        plan = self.compare(model, checks, risk)
        self.assertEqual((plan.cost, plan.retained), (9, ("a", "x")))

    def test_spent_allowance_changes_the_best_source(self):
        model, checks, hidden = observable.records()
        observed = replace(hidden, observable=True)
        reply_only = self.compare(model, checks, hidden)
        self.assertEqual((reply_only.cost, reply_only.retained), (7, ("fast", "first")))
        plan = self.compare(model, checks, observed)
        self.assertEqual((plan.cost, plan.retained), (5, ("fast", "first", "safe")))
        self.assertEqual(plan.policy.check, "first")
        self.assertEqual(plan.policy.follow("seen").check, "safe")
        late = plan.policy.follow("seen", extra=3)
        self.assertEqual(late.check, "fast")
        self.assertEqual(late.overrun_branches, {})
        self.assertIs(late, plan.policy.follow("seen", extra=Fraction(1, 100)))
        self.assertEqual(observable.survey(), (216, 55, 55))
        self.assertEqual(observable.archive_survey(), (324, 0, 0))

        free = replace(observed, limit=0)
        self.assertEqual(
            plan_allocation(model, checks, overruns=free),
            plan_allocation(model, checks),
        )
        self.assertEqual(self.compare(model, checks, observed, ["a", "b"]).cost, 0)
        unlimited = replace(observed, limit=10**12)
        self.assertEqual(self.compare(model, checks, unlimited).cost, 8)

    def test_partial_charge_can_still_come_from_the_more_expensive_case(self):
        model, checks, _ = observable.records(safe=6)
        checks[1] = Check(
            "west",
            [Reply("seen", ["b"], cases=["w"]), Reply("absent", cases=["e"])],
            cost=4,
        )
        low, high = Fraction(1, 2), Fraction(5, 2)
        risk = Overruns(1, {"e": {"first": low}, "w": {"first": high}}, observable=True)
        self.assertEqual(
            self.compare(model, checks, replace(risk, observable=False)).cost, 7 + high
        )
        plan = self.compare(model, checks, risk)
        self.assertEqual(plan.cost, 7 + low)
        root = plan.policy
        self.assertEqual(root.check, "first")
        self.assertEqual(set(root.overrun_branches), {("seen", low), ("seen", high)})
        for extra in (0, low / 2, low):
            self.assertEqual(root.follow("seen", extra=extra).check, "safe")
        for extra in (low + Fraction(1, 100), high):
            west = root.follow("seen", extra=extra)
            self.assertEqual((west.check, set(west.branches)), ("west", {"seen"}))
        audit = audit_policy(model, checks, root, cases=risk.by_case, overruns=risk)
        self.assertEqual(
            (audit.case, audit.extras, audit.delayed), ("e", (low, 0), ("first",))
        )
        # A west-only continuation leaves the east miss uncovered in the lower interval.
        bad = replace(root, overrun_branches=dict.fromkeys(root.overrun_branches, west))
        with self.assertRaises(ModelError):
            audit_policy(model, checks, bad, cases=risk.by_case, overruns=risk)

    def test_bound_and_menu_for_multiple_delays(self):
        for depth in range(2, 6):
            for limit in range(1, depth + 2):
                model, checks, risk = observable.bound_family(depth, limit, 100)
                reports = observable.compare(model, checks, risk)
                nominal, hidden, observed = (plan for plan, _ in reports.values())
                factor = min(limit + 1, depth)
                self.assertEqual((nominal.cost, nominal.retained), (1, ("backup",)))
                self.assertEqual(
                    (hidden.cost, hidden.omitted), (depth + 100 * factor, ("backup",))
                )
                self.assertEqual((observed.cost, observed.omitted), (depth + 100, ()))
                self.assertLess(hidden.cost, factor * observed.cost)
        model, checks, risk = observable.bound_family(3, 2, 2)
        self.compare(model, checks, risk)
        self.compare(model, checks, replace(risk, observable=True))

    def test_two_steps_can_need_every_charge_interval(self):
        for n in (2, 3, 8, 24):
            reports = observable.compare(*observable.menu_family(n))
            nominal, hidden, observed = (plan for plan, _ in reports.values())
            self.assertEqual((nominal.cost, len(nominal.retained)), (2, 2))
            self.assertEqual((hidden.cost, hidden.retained), (2 * n + 1, ("bundle",)))
            self.assertEqual((observed.cost, observed.omitted), (n + 2, ("bundle",)))
            self.assertEqual(observed.policy.check, "first")
            for i in range(n + 1):
                node = observed.policy.follow("seen", extra=i)
                self.assertEqual(node.check, f"source-{i}")
                self.assertEqual(node.overrun_branches, {})
                self.assertIsNone(node.follow("seen").check)
        model, checks, risk = observable.menu_family(2)
        self.compare(model, checks, risk)
        self.compare(model, checks, replace(risk, observable=True))

    def test_reject_invalid_observations_and_overrun_trees(self):
        model, checks, hidden = observable.records()
        for value in (1, None, "yes", 0.0):
            with self.assertRaises(ModelError):
                replace(hidden, observable=value)
        risk = replace(hidden, observable=True)
        root = self.compare(model, checks, risk).policy
        late = root.follow("seen", extra=3)
        leaf = late.follow("seen")
        for extra in (True, -1, 0.5, 4):
            with self.assertRaises(ModelError):
                root.follow("seen", extra=extra)
        with self.assertRaises(ModelError):
            root.follow("missing")
        with self.assertRaises(ModelError):
            late.follow("seen", extra=1)
        with self.assertRaises(TypeError):
            root.overrun_branches["seen", 3] = root
        for branches in (
            None,
            {},
            {("seen", 3.0): late},
            {("seen", 3): leaf},
            {("seen", 3): root},
            {("seen", 3): replace(late, overrun_branches={("seen", 5): leaf})},
            {
                ("seen", 3): replace(
                    late,
                    branches={
                        "seen": replace(leaf, overrun_branches={("bad", 1): leaf})
                    },
                )
            },
            {("seen", 3): late, ("seen", 1): late},
        ):
            with self.assertRaises(ModelError):
                audit_policy(
                    model,
                    checks,
                    replace(root, overrun_branches=branches),
                    overruns=risk,
                )
        with self.assertRaises(ModelError):
            audit_policy(model, checks, root, overruns=hidden)
        with self.assertRaises(ModelError):
            audit_policy(
                model, checks, plan_allocation(model, checks).policy, overruns=risk
            )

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
        for observable_costs in (False, True):
            self.check_limits(model, checks, replace(risk, observable=observable_costs))

    def check_limits(self, model, checks, risk):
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
                    self.assertEqual(partial.extras, ())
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
