"""Stress old decisions and compare replanning against unexpanded fixed worlds."""

from dataclasses import replace
from fractions import Fraction
from itertools import product
from math import inf
from unittest import TestCase

from examples.cap_exceptions import (
    expand,
    paired,
    penalty,
    replay,
    survey,
    zero_boundary,
)
from examples.implicit_exceptions import solve
from examples.source_budgets import MODES, Offer, choose, frontier, receipts
from halm import ModelError
from halm.adaptive import audit_policy, plan_allocation
from tests.test_overruns import menu_prices


class ExceptionTests(TestCase):
    def test_receipt_miss_has_no_price_until_covered(self):
        example = receipts()
        revised = {"east": {"invoice": Fraction(1, 10)}}
        for mode in ("shared", "adaptive", "exact"):
            old = choose(frontier(*example, mode), 3)
            self.assertEqual(old.cost, 5)
            args = (*example, old, revised, 1)
            gap = replay(*args, mode=mode)
            self.assertIsNone(gap.cost)
            self.assertTrue(gap.needs_evidence)
            self.assertEqual((gap.case, gap.breaches), ("east", 1))
            self.assertEqual(
                gap.path, (("invoice", "found", Fraction(11, 10)), ("A", "miss", 0))
            )
            recovered = replay(*args, mode=mode, recover=True)
            self.assertEqual(recovered.cost, Fraction(61, 10))
            self.assertEqual(recovered.path, (*gap.path, ("B", "found", 2)))
            self.assertEqual(
                replay(*args, mode=mode, guard=True).cost, Fraction(51, 10)
            )
        for mode in MODES:
            for delta in (0, Fraction(1, 1000), Fraction(1, 2), 1):
                changes = {"east": {"invoice": delta}}
                plans = frontier(*expand(*example, changes, 1), mode)
                self.assertIsNone(choose(plans, 2))
                best = choose(plans, 3)
                expected = 6 if mode in ("hidden", "flag") else 5 + delta
                self.assertEqual(best.cost, expected)
                self.assertEqual(
                    replay(*example, best, changes, 1, mode=mode).cost, expected
                )

    def test_unsupported_charge_can_arrive_after_all_evidence_is_in_hand(self):
        example = receipts()
        old = choose(frontier(*example, "shared"), 3)
        args = (*example, old, {"west": {"A": 1}}, 1)
        gap = replay(*args, mode="shared")
        self.assertIsNone(gap.cost)
        self.assertFalse(gap.needs_evidence)
        self.assertEqual(gap.path[-1], ("A", "found", 1))
        recovered = replay(*args, mode="shared", recover=True)
        # A newly late hit already verifies the last record. On a
        # three-check West path at most two of the three extras can be 1.
        self.assertEqual(recovered.cost, 5)

    def test_covered_policy_can_be_arbitrarily_expensive(self):
        for amount, delta in product((10, 100, 10**9), (Fraction(1, 10**6), 1)):
            example = penalty(amount)
            changes = {"east": {"invoice": delta}}
            old = choose(frontier(*example, "shared"), 3)
            self.assertEqual(old.cost, 6)
            args = (*example, old, changes, 1)
            fixed = replay(*args, mode="shared")
            self.assertEqual(fixed.cost, 3 + delta + amount)
            self.assertEqual(fixed, replay(*args, mode="shared", recover=True))
            self.assertEqual(replay(*args, mode="shared", guard=True).cost, 6 + delta)
            options = frontier(*expand(*example, changes, 1), "shared")
            self.assertEqual(choose(options, 3).cost, 6 + delta)
            self.assertEqual(choose(options, 2).cost, 7)

    def test_exact_and_banded_replanning_against_every_tick(self):
        example = receipts()
        model, checks, risk = example
        entries = [(s, c.name) for s in risk.by_case for c in checks]
        original = {mode: choose(frontier(*example, mode), 3) for mode in MODES}
        for mask in range(64):
            bumps = {s: {} for s in risk.by_case}
            for bit, (s, name) in enumerate(entries):
                if mask >> bit & 1:
                    bumps[s][name] = Fraction(1, 2)
            for mode in MODES:
                # The oracle filters actual charge vectors in the original
                # cases, without ever constructing extra hidden cases.
                fresh = expand(*example, bumps, 1)
                plans = frontier(*fresh, mode)
                implicit = solve(*example, bumps, 1, mode=mode, full=True)
                self.assertEqual(implicit.status, "optimal")
                self.assertCountEqual(implicit.offers, plans)
                prices = menu_prices(
                    model,
                    checks,
                    replace(risk, observable=mode == "exact"),
                    (),
                    bands={"flag": 1, "shared": 2, "adaptive": 2}.get(mode),
                    shared=mode == "shared",
                    increases=bumps,
                    budget=1,
                )
                for allowed, price in prices.items():
                    best = choose(implicit.offers, 3, available=allowed)
                    self.assertEqual(price, best.cost if best else inf)
                best = choose(plans, 3)
                compact = solve(*example, bumps, 1, mode=mode).best
                self.assertEqual(compact, best)
                for offer in (best, compact):
                    self.assertEqual(
                        replay(*example, offer, bumps, 1, mode=mode).cost, best.cost
                    )
                old = original[mode]
                self.assertEqual(
                    replay(*example, old, bumps, 0, mode=mode).cost, old.cost
                )
                fixed = replay(*example, old, bumps, 1, mode=mode, recover=True)
                self.assertLessEqual(best.cost, fixed.cost)
                guarded = replay(*example, old, bumps, 1, mode=mode, guard=True)
                self.assertLessEqual(
                    guarded.cost, old.cost + (Fraction(1, 2) if mode == "hidden" else 1)
                )
        self.assertEqual(survey(), (60, 56, 2, 36, 35))

    def test_separate_limits_and_invisible_exception_identity(self):
        example = receipts()
        changes = {"east": {"invoice": 1, "B": 1}}
        for budget, expected, count in [
            (0, 5, 2),
            (1, 6, 3),
            (2, 7, 2),
            (10**12, 7, 2),
        ]:
            model, checks, risk = expand(*example, changes, budget)
            self.assertEqual(len(risk.by_case), count)
            self.assertEqual(risk.limit, 2)
            self.assertEqual(
                [(c.name, [r.name for r in c.replies]) for c in checks],
                [(c.name, [r.name for r in c.replies]) for c in example[1]],
            )
            for mode in ("shared", "exact"):
                best = choose(frontier(model, checks, risk, mode), 3)
                self.assertEqual(best.cost, expected)
                result = replay(*example, best, changes, budget, mode=mode)
                self.assertEqual(result.cost, expected)
                self.assertLessEqual(result.breaches, budget)
        model, checks, risk = example
        for limit in (0, 1):
            smaller = model, checks, replace(risk, limit=limit)
            first = expand(*smaller, changes, 1)
            self.assertEqual(first, expand(*smaller, changes, 2))
            self.assertEqual(len(first[2].by_case), 2 + limit)
            for mode in MODES:
                best = choose(frontier(*first, mode), 3)
                result = replay(*smaller, best, changes, 2, mode=mode)
                self.assertEqual(result.cost, best.cost)
                self.assertLessEqual(sum(x > 0 for _, _, x in result.path), limit)

    def test_one_breach_can_cost_the_entire_positive_allowance(self):
        for g, delta in product((1, 2, 3), (1, Fraction(1, 3))):
            example, changes = paired(g, delta)
            nominal = g * (2 + (1 + g * delta) + delta)
            for budget in (0, 1):
                model, checks, risk = expand(*example, changes, budget)
                args = {
                    "cases": risk.by_case,
                    "overruns": replace(risk, observable=True),
                }
                plan = plan_allocation(model, checks, **args)
                self.assertEqual(plan.status, "optimal")
                self.assertEqual(plan.cost, nominal + budget * g * delta)
                self.assertEqual(
                    audit_policy(model, checks, plan.policy, **args).cost, plan.cost
                )
                offer = Offer(plan.cost, plan.retained, plan.policy)
                result = replay(*example, offer, changes, budget, mode="exact")
                self.assertEqual(result.cost, plan.cost)
                if budget == 0:
                    guard = replay(
                        *example, offer, changes, 1, mode="exact", guard=True
                    )
                    self.assertEqual(guard.cost, nominal + g * delta)
                else:
                    self.assertEqual(len(offer.retained), 2 * g)

    def test_one_more_band_can_be_necessary_when_zero_caps_grow(self):
        delta = Fraction(1, 100)
        changes = {"0": {"invoice": delta}}
        for k in range(1, 5):
            example = zero_boundary(k, 10)
            revised = expand(*example, changes, 1)
            nominal = 2 + k * 10
            for mode in ("shared", "adaptive"):
                old = choose(frontier(*example, mode, k=k), 3)
                self.assertEqual(old.cost, nominal)
                guarded = replay(*example, old, changes, 1, mode=mode, guard=True)
                self.assertEqual(guarded.cost, nominal + delta)
                self.assertEqual(
                    choose(frontier(*revised, mode, k=k), 3).cost, nominal + 10
                )
                self.assertEqual(
                    choose(frontier(*revised, mode, k=k + 1), 3).cost, nominal + delta
                )

    def test_verify_leaf_evidence_and_validate_exceptions(self):
        example = receipts()
        for changes, budget in [
            ({"other": {}}, 1),
            ({"east": {"ghost": 1}}, 1),
            ({"west": {"A": -1}}, 1),
            ({}, False),
            ({}, -1),
        ]:
            with self.assertRaises((ValueError, ModelError)):
                expand(*example, changes, budget)
        old = choose(frontier(*example, "shared"), 3)
        # A valid allocation for the whole model is invalid at the root.
        old.policy.witness = dict(example[0].solve().witness)
        with self.assertRaises(ValueError):
            replay(*example, old, {}, 0, mode="shared")
