"""Price and replay policies at equal source budgets and on fixed catalogues."""

from dataclasses import replace
from fractions import Fraction
from itertools import combinations
from math import ceil, inf
from unittest import TestCase
from unittest.mock import patch

from examples.charge_bands import routing
from examples.observable import menu_family, records
from examples.source_budgets import (
    MODES,
    alternating,
    choose,
    frontier,
    receipts,
    routed_price,
    survey,
)
from halm.adaptive import audit_policy
from tests.test_overruns import menu_prices


class SourceBudgetTests(TestCase):
    def test_fixed_catalogues_and_standby_against_explicit_worlds(self):
        for model, checks, risk in (
            receipts(),
            alternating(2, 1),
            alternating(2, 2, routed=True),
            records(),
        ):
            names = [c.name for c in checks]
            for mode in MODES:
                offers = frontier(model, reversed(checks), risk, mode)
                delays = replace(risk, observable=mode == "exact")
                bands = {"flag": 1, "shared": 2, "adaptive": 2}.get(mode)
                prices = menu_prices(
                    model, checks, delays, (), bands=bands, shared=mode == "shared"
                )
                for allowed in prices:
                    for m in range(len(allowed) + 1):
                        for fees in ({}, {names[1]: Fraction(3, 2), names[2]: 2}):
                            expected = min(
                                (
                                    price + sum(fees.get(name, 0) for name in menu),
                                    len(menu),
                                    menu,
                                )
                                for menu, price in prices.items()
                                if len(menu) <= m and set(menu) <= set(allowed)
                            )
                            actual = choose(offers, m, available=allowed, standby=fees)
                            if expected[0] == inf:
                                self.assertIsNone(actual)
                            else:
                                self.assertEqual(
                                    (
                                        actual.total(fees),
                                        len(actual.retained),
                                        actual.retained,
                                    ),
                                    expected,
                                )
                if mode in ("hidden", "exact"):
                    for offer in offers:
                        audit = audit_policy(
                            model,
                            checks,
                            offer.policy,
                            cases=risk.by_case,
                            overruns=delays,
                        )
                        self.assertEqual(
                            (audit.status, audit.cost, audit.retained),
                            ("verified", offer.cost, offer.retained),
                        )

    def test_invoice_threshold_with_the_same_three_required_checks(self):
        model, checks, risk = receipts()
        for mode, price in zip(MODES, (6, 6, 5, 5, 5), strict=True):
            offers = frontier(model, checks, risk, mode)
            self.assertIsNone(choose(offers, 2))
            best = choose(offers, 3)
            self.assertEqual((best.cost, best.retained), (price, ("A", "B", "invoice")))
            if mode == "shared":
                root = best.policy
                self.assertEqual((root.check, root.cuts), ("invoice", (1,)))
                self.assertEqual(root.follow("found", Fraction(3, 2)).check, "A")
                low = root.follow("found", 1)
                self.assertEqual(low.check, "B")
                retry = low.follow("miss", 1)
                self.assertEqual(retry.check, "A")
                self.assertTrue(model.verify(retry.follow("found", 0).witness))

    def test_three_checks_can_need_arbitrarily_many_positive_bands(self):
        for r in range(1, 5):
            step = 100
            example = alternating(r, step)
            optimum = 3 + r * step
            for mode in MODES:
                for k in range(1, r + 2):
                    offers = frontier(*example, mode, k=k)
                    enough = mode == "exact" or (
                        mode in ("adaptive", "shared") and k > r
                    )
                    self.assertIsNone(choose(offers, 2))
                    self.assertEqual(
                        choose(offers, 3).cost, optimum if enough else optimum + step
                    )

    def test_two_step_joint_budget_and_precision_formula(self):
        for n in range(2, 7):
            for mode in MODES:
                for k in range(1, n + 2) if mode in ("adaptive", "shared") else (1,):
                    offers = frontier(*menu_family(n), mode, k=k)
                    bands = n if mode == "exact" else k
                    for budget in range(1, n + 4):
                        cost, size = 2 * n + 1, 1
                        if budget > 1:
                            width = max(ceil(n / bands), ceil((n + 1) / (budget - 1)))
                            if width < n:
                                cost = n + 1 + width
                                size = 1 + ceil((n + 1) / width)
                        best = choose(offers, budget)
                        self.assertEqual((best.cost, len(best.retained)), (cost, size))

    def test_binary_lookups_trade_off_with_positive_bands(self):
        for r in range(1, 6):
            for step in (1, 10):
                example = alternating(r, step, routed=True)
                optimum = 3 + r * step
                for k in range(1, r + 2):
                    options = frontier(*example, "adaptive", k=k)
                    for m in range(2, len(example[1]) + 1):
                        best = choose(options, m)
                        self.assertEqual(
                            best.cost if best else inf, routed_price(r, step, m, k)
                        )
                    if k == 2 or r <= 3:
                        shared = frontier(*example, "shared", k=k)
                        self.assertEqual(
                            choose(shared, len(example[1])).cost,
                            optimum if k > r else optimum + step,
                        )

        # With one adjustable cut, neither lookup alone buys any improvement.
        pair = alternating(4, 10, routed=True)
        offers = frontier(*pair, "adaptive", k=2)
        self.assertEqual([choose(offers, m).cost for m in (3, 4, 5)], [53, 53, 45])
        for fee, size in [(3, 5), (4, 3)]:
            fees = {"bit-0": fee, "bit-1": fee}
            self.assertEqual(len(choose(offers, 5, standby=fees).retained), size)
        self.assertEqual(routed_price(10**9, 100, 33, 2), 3 + 10**11 + 30)

    def test_fee_and_hard_budget_can_choose_different_menus(self):
        example = menu_family(8)
        exact = frontier(*example, "exact")
        self.assertEqual(
            [choose(exact, m).cost for m in range(1, 11)],
            [17, 17, 14, 12, 12, 11, 11, 11, 11, 10],
        )
        # No three-name optimum can be extended to a four-name optimum.
        self.assertEqual(
            {o.retained for o in exact if len(o.retained) == 3 and o.cost == 14},
            {("first", "source-0", "source-4"), ("first", "source-0", "source-5")},
        )
        self.assertEqual(
            [o.retained for o in exact if len(o.retained) == 4 and o.cost == 12],
            [("first", "source-0", "source-3", "source-6")],
        )
        for fee, size in [
            (0, 10),
            (Fraction(1, 4), 6),
            (Fraction(1, 2), 4),
            (Fraction(5, 3), 1),
        ]:
            fees = {c.name: fee for c in example[1]}
            self.assertEqual(len(choose(exact, 11, standby=fees).retained), size)

    def test_information_gain_can_require_an_entire_catalogue(self):
        example = routing()
        shared, adaptive = (frontier(*example, mode) for mode in ("shared", "adaptive"))
        for size in range(3, 7):
            self.assertEqual(choose(shared, size).cost, 10 if size == 3 else 8)
            self.assertEqual(
                choose(adaptive, size).cost, {3: 10, 4: 8, 5: 8, 6: 7}[size]
            )
        # Holding the entire catalogue fixed still allows a different policy.
        names = [c.name for c in example[1]]
        for allowed in combinations(names, 5):
            a, b = (choose(f, 5, available=allowed) for f in (shared, adaptive))
            self.assertEqual(a, b)

    def test_survey_at_each_source_budget(self):
        self.assertEqual(
            survey(),
            ({2: (216, 0, 0), 3: (216, 55, 55)}, {m: (324, 0, 0) for m in range(1, 6)}),
        )

    def test_zero_budget_infeasibility_and_incomplete_search(self):
        example = records()
        for mode in MODES:
            self.assertIsNone(choose(frontier(*example, mode), 0))
            free = frontier(*example, mode, verified=iter(["a", "b"]))
            self.assertEqual(choose(free, 0).retained, ())
            self.assertEqual(choose(free, 0).cost, 0)
        with patch("examples.source_budgets.plan_allocation") as solve:
            solve.return_value.status = "limited"
            with self.assertRaises(RuntimeError):
                frontier(*example, "hidden")
        with self.assertRaises(ValueError):
            frontier(*example, "unknown")
        with self.assertRaises(ValueError):
            choose((), -1)
        with self.assertRaises(ValueError):
            choose((), 3, standby={"first": -1})
