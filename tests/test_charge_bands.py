"""Cross-check coarse charge feedback by fixed worlds and closed-form families."""

from dataclasses import replace
from fractions import Fraction
from itertools import combinations, product
from math import ceil, inf
from unittest import TestCase

from examples.charge_bands import factor, grid_factor, layered, plan, routing
from examples.observable import menu_family, records
from halm.adaptive import Check, Overruns, Reply, plan_allocation
from tests.test_overruns import check_frontier


def brute_factor(q, k, n):
    previous = Fraction(1)
    for _ in range(q):
        scores = []
        for count in range(min(n, k)):
            for cuts in combinations(range(1, n), count):
                blocks = zip((0, *cuts), (*cuts, n), strict=True)
                scores.append(
                    max((hi + previous * (n - lo - 1)) / n for lo, hi in blocks)
                )
        previous = max(previous, min(scores))
    return previous


class ChargeBandTests(TestCase):
    def replay(self, model, checks, risk, k, *, shared=False):
        """Price each case separately. Test all reachable branch endpoints."""
        cost, menu, root = plan(model, checks, risk, k, shared=shared)
        catalogue = {c.name: c for c in checks}
        used = set()
        reached = set()
        supplied = set()

        def walk(node, caps, case, left, seen, known):
            if node.check is None:
                available = {u: int(u in known) for u in model.capacities}
                self.assertTrue(
                    replace(model, capacities=available).verify(node.witness)
                )
                return 0
            self.assertNotIn(node.check, seen)
            used.add(node.check)
            self.assertLess(len(node.cuts), k)
            self.assertEqual(tuple(sorted(set(node.cuts))), node.cuts)
            if shared:
                self.assertEqual(node.cuts, root.cuts)
            check = catalogue[node.check]
            supplied.update((id(node), key) for key in node.children)
            cap = caps.get(check.name, 0) if left else 0
            extras = {0, cap, *(t for t in node.cuts if t < cap)}
            costs = []
            for reply in check.replies:
                if reply.cases is not None and case not in reply.cases:
                    continue
                for extra in extras:
                    band = sum(extra > t for t in (0, *node.cuts))
                    reached.add((id(node), (reply.name, band)))
                    child = node.follow(reply.name, extra)
                    self.assertIs(child, node.children[reply.name, band])
                    suffix = walk(
                        child,
                        caps,
                        case,
                        left - (extra > 0),
                        seen | {node.check},
                        known | reply.resources,
                    )
                    costs.append(check.cost + extra + suffix)
            return max(costs)

        worst = max(
            walk(root, caps, case, risk.limit, set(), set())
            for case, caps in risk.by_case.items()
        )
        self.assertEqual(supplied, reached)
        self.assertEqual((cost, menu), (worst, tuple(sorted(used))))
        return cost, menu, root

    def test_flag_matches_the_two_record_survey(self):
        wins = 0
        for a, b, f in product(range(1, 7), range(1, 7), range(2, 8)):
            model, checks, risk = records(a, b, f)
            cost, names, _ = self.replay(model, checks, risk, 1)
            exact = plan_allocation(
                model, checks, overruns=replace(risk, observable=True)
            )
            self.assertEqual((cost, names), (exact.cost, exact.retained))
            wins += cost < min(2 + max(a, b), 1 + a + f)
        self.assertEqual(wins, 55)

    def test_same_case_must_pay_the_whole_path(self):
        model, checks, _ = records()
        risk = Overruns(2, {"e": {"first": 2, "fast": 1}, "w": {"first": 1, "fast": 2}})
        self.assertEqual(self.replay(model, checks[:2], risk, 1)[0], 5)
        self.assertEqual(self.replay(model, checks, replace(risk, limit=0), 2)[0], 2)
        self.assertEqual(plan(model, checks, risk, 1, verified=["a", "b"])[:2], (0, ()))
        self.assertEqual(
            plan(model, checks[:1], Overruns(1, {"e": {}}), 1), (inf, (), None)
        )
        with self.assertRaises(ValueError):
            plan(model, checks, risk, 0)

    def test_adaptive_cuts_can_improve_on_every_shared_cut(self):
        example = routing()
        for shared, expected in ((True, (8, 4)), (False, (7, 6))):
            cost, menu, tree = self.replay(*example, 2, shared=shared)
            self.assertEqual((cost, len(menu)), expected)
            self.assertEqual(
                (cost, len(menu), menu),
                check_frontier(self, *example, (), bands=2, shared=shared),
            )
            if not shared:
                self.assertEqual(tree.check, "route")
                self.assertEqual(tree.follow("near", 0).cuts, (1,))
                self.assertEqual(tree.follow("far", 0).cuts, (3,))
        self.assertEqual(self.replay(*example, 3, shared=True)[0], 7)

    def test_all_tick_thresholds_with_overlapping_replies(self):
        model, _, _ = records()
        checks = [
            Check(
                "first",
                [Reply("seen", ["a"]), Reply("both", ["a", "b"], cases=["0"])],
                cost=1,
            ),
            Check("safe", [Reply("seen", ["b"])], cost=3),
            Check("fast", [Reply("seen", ["b"])], cost=1),
        ]
        for caps, limit in product(product(range(3), repeat=3), (1, 2)):
            rows = {
                str(i): {"first": Fraction(2 * i + 1, 2), "fast": cap}
                for i, cap in enumerate(caps)
            }
            risk = Overruns(limit, rows)
            for shared in (False, True):
                cost, menu, _ = self.replay(model, checks, risk, 2, shared=shared)
                self.assertEqual(
                    (cost, len(menu), menu),
                    check_frontier(
                        self, model, checks, risk, (), bands=2, shared=shared
                    ),
                )

    def test_two_step_price_and_minimum_menu(self):
        for n in range(2, 10):
            for k in range(1, n + 2):
                width = ceil(n / k)
                expected = n + 1 + width, 1 if k == 1 else 1 + ceil((n + 1) / width)
                for shared in (False, True):
                    cost, menu, _ = self.replay(*menu_family(n), k, shared=shared)
                    self.assertEqual((cost, len(menu)), expected)

    def test_integer_recurrence_against_every_small_partition(self):
        for q, k, n in product(range(4), range(1, 6), range(1, 9)):
            value = grid_factor(q, k, n)
            self.assertEqual(value, brute_factor(q, k, n))
            self.assertLessEqual(value, factor(q, k))
        self.assertEqual(factor(2, 2), Fraction(19, 10))
        self.assertEqual(factor(3, 2), Fraction(651, 290))
        self.assertEqual(grid_factor(2, 2, 10_000), Fraction(189_979_001, 10**8))

    def test_layered_recurrence_all_orders_and_repeated_levels(self):
        for q, n in [(1, 5), (2, 2), (2, 3), (2, 4), (2, 5), (3, 2), (3, 3)]:
            model, checks, risk = layered(q, n)
            exact = plan_allocation(
                model,
                checks,
                cases=risk.by_case,
                overruns=replace(risk, observable=True),
            )
            self.assertEqual(exact.cost, q + 1 + n**q)
            for k in (1, 2, 3):
                cost, _, _ = self.replay(model, checks, risk, k)
                self.assertEqual(cost, q + 1 + n**q * grid_factor(q, k, n))
                self.assertLessEqual(cost, factor(q, k) * exact.cost)
        for n, expected in [(2, 8), (3, 17), (4, 28)]:
            self.assertEqual(self.replay(*layered(2, n), 2, shared=True)[0], expected)
