"""Check the lower-bound construction separately from the planner's flow search."""

from functools import cache
from itertools import combinations
from math import comb
from unittest import TestCase

from examples.retention import family
from halm.adaptive import Check, Reply, plan_allocation
from halm.flow import Allocation


def within(model, checks, limit):
    # All checks in the construction are independent. Each ID is eligible
    # for exactly one demand. Keep the remaining checks explicitly and try
    # every affordable next choice, including orders outside the proposed tree.
    names = {name: 1 << i for i, name in enumerate(model.capacities)}
    single = sum(names[r] for d, r in model.eligible if model.demands[d] == 1)
    tokens = sum(names[r] for d, r in model.eligible if model.demands[d] == 2)
    assert single + tokens == sum(names.values())
    prices = [c.cost for c in checks]
    replies = [
        tuple(sum(names[r] for r in reply.resources) for reply in c.replies)
        for c in checks
    ]

    @cache
    def can(remaining, verified, credit):
        if verified & single == single and (verified & tokens).bit_count() >= 2:
            return True
        for i, price in enumerate(prices):
            if price > credit or not (remaining >> i & 1):
                continue
            if all(
                can(remaining ^ (1 << i), verified | r, credit - price)
                for r in replies[i]
            ):
                return True
        return False

    answer = can((1 << len(checks)) - 1, 0, limit)
    can.cache_clear()
    return answer


class RetentionTests(TestCase):
    def test_one_unit_bound_is_attained(self):
        for k, d in ((1, 3), (2, 2), (2, 3), (3, 2), (3, 3), (4, 2)):
            units = [str(i) for i in range(k + d - 1)]
            model = Allocation(
                {"goal": k},
                dict.fromkeys(units, 1),
                [("goal", x) for x in units],
                unit="piece",
            )
            checks = [
                Check("/".join(s), [Reply(x, [x]) for x in s], cost=1)
                for s in combinations(units, d)
            ]
            plan = plan_allocation(model, checks)
            with self.subTest(demand=k, replies=d):
                self.assertEqual((plan.status, plan.cost), ("optimal", k))
                self.assertEqual(len(plan.retained), comb(k + d - 1, d))

    def test_every_check_is_essential_even_with_replanning(self):
        model, checks = family(1)
        plan = plan_allocation(model, checks)
        self.assertEqual(
            (plan.status, plan.cost, len(plan.retained)), ("optimal", 11, 13)
        )
        self.assertTrue(within(model, checks, 11))
        self.assertFalse(within(model, checks, 10))
        for removed in checks:
            with self.subTest(removed=removed.name):
                reduced = tuple(c for c in checks if c != removed)
                self.assertFalse(within(model, reduced, 11))

    def test_every_single_removal_with_two_bits(self):
        model, checks = family(2)
        self.assertEqual(len(checks), 42)
        self.assertTrue(within(model, checks, 19))
        self.assertFalse(within(model, checks, 18))
        for removed in checks:
            with self.subTest(removed=removed.name):
                reduced = tuple(c for c in checks if c != removed)
                self.assertFalse(within(model, reduced, 19))
