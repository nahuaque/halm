"""Cross-check compressed histories against expansion and original-case replay."""

from dataclasses import replace
from fractions import Fraction
from functools import partial
from random import Random
from unittest import TestCase

from examples.cap_exceptions import expand, replay
from examples.exception_benchmark import catalogue, implicit, reference
from examples.implicit_exceptions import solve
from examples.observable import records
from examples.source_budgets import MODES, choose, frontier, receipts
from halm import ModelError
from halm.adaptive import Check, Overruns, Reply, audit_policy
from halm.flow import Allocation


def fixture(seed):
    """Overlapping eligibility, informative misses, shared replies and ties."""
    rng = Random(seed)
    model = Allocation(
        {"a": 1, "b": 1},
        dict.fromkeys("xyz", 1),
        [("a", "x"), ("a", "y"), ("b", "y"), ("b", "z")],
        unit="item",
    )
    checks = []
    rows = {"east": {}, "west": {}}
    changes = {s: {} for s in rows}
    for name in "ABCD":
        replies = []
        for label in (*rows, "both"):
            units = rng.choice([(), ("x",), ("y",), ("z",), ("x", "z")])
            replies.append(
                Reply(label, units, cases=None if label == "both" else [label])
            )
        checks.append(Check(name, replies, cost=rng.randint(1, 4)))
        for s, row in rows.items():
            row[name] = Fraction(rng.randrange(5), 2)
            changes[s][name] = Fraction(rng.randrange(4), 2)
    return (model, checks, Overruns(1 + seed % 3, rows)), changes


class ImplicitTests(TestCase):
    def compare(self, example, changes, budget, mode, *, k=2, verified=()):
        expanded = expand(*example, changes, budget)
        expected = frontier(*expanded, mode, k=k, verified=verified)
        options = {"mode": mode, "k": k, "verified": verified}
        best = solve(*example, changes, budget, **options)
        all_menus = solve(*example, changes, budget, full=True, **options)
        for result in (best, all_menus):
            self.assertEqual(result.status, "optimal" if expected else "impossible")
            self.assertEqual(result.best, choose(expected, len(example[1])))
        self.assertCountEqual(all_menus.offers, expected)
        self.assertEqual(len(best.offers), int(bool(expected)))
        for offer in (*best.offers, *all_menus.offers):
            review = replay(
                *example, offer, changes, budget, mode=mode, verified=verified
            )
            self.assertEqual(review.cost, offer.cost)
            self.assertLessEqual(review.breaches, budget)
            self.assertLessEqual(
                sum(x > 0 for _, _, x in review.path), example[2].limit
            )
            if mode in ("exact", "hidden"):
                model, checks, risk = expanded
                audit = audit_policy(
                    model,
                    checks,
                    offer.policy,
                    cases=risk.by_case,
                    overruns=replace(risk, observable=mode == "exact"),
                    verified=verified,
                )
                self.assertEqual(
                    (audit.status, audit.cost, audit.retained),
                    ("verified", offer.cost, offer.retained),
                )
            else:
                pending = [offer.policy]
                names, cuts = set(), set()
                while pending:
                    node = pending.pop()
                    if node.check is not None:
                        names.add(node.check)
                        cuts.add(node.cuts)
                        self.assertLess(len(node.cuts), 1 if mode == "flag" else k)
                        pending.extend(node.children.values())
                self.assertEqual(tuple(sorted(names)), offer.retained)
                if mode == "shared":
                    self.assertLessEqual(len(cuts), 1)

    def test_seeded_catalogues_against_all_expanded_menus(self):
        for seed in range(60):
            example, changes = fixture(seed)
            for mode in MODES:
                with self.subTest(seed=seed, mode=mode):
                    self.compare(
                        example,
                        changes,
                        1 + seed % 2,
                        mode,
                        k=1 + (seed // 3) % 3,
                        verified=("y",) if seed % 4 == 0 else (),
                    )

    def test_band_spanning_a_cap_preserves_both_future_allowances(self):
        model, checks, risk = records(first=1, fast=1)
        example = model, checks[:2], replace(risk, limit=2)
        changes = {"default": {"first": 1, "fast": 9}}
        # The two positive flags can cost 2 + 1 in extras if "first"
        # breaches, or 1 + 10 if "fast" breaches. Both cannot breach.
        for mode, peak in (("hidden", 5), ("flag", 2), ("exact", 1)):
            result = solve(*example, changes, 1, mode=mode)
            self.assertEqual(result.peak_entries, peak)
            self.assertEqual(result.best.cost, 13)
            review = replay(*example, result.best, changes, 1, mode=mode)
            self.assertEqual(review.cost, 13)
            self.assertEqual(
                {name: x for name, _, x in review.path}, {"fast": 10, "first": 1}
            )

    def test_zero_and_nonbinding_limits_and_root_witness(self):
        model, checks, risk = receipts()
        changes = {"east": {"invoice": 1, "B": Fraction(1, 3)}, "west": {"A": 1}}
        for limit, budget in ((0, 1), (2, 0), (1, 3), (10**12, 10**12)):
            for mode in MODES:
                example = model, checks, replace(risk, limit=limit)
                self.compare(example, changes, budget, mode)
        result = solve(*receipts(), changes, 1, verified=("a", "b"))
        self.assertEqual((result.best.cost, result.best.retained), (0, ()))
        self.assertTrue(model.verify(result.best.policy.witness))
        impossible = solve(model, [], Overruns(0, {"east": {}}), {}, 0)
        self.assertEqual((impossible.status, impossible.offers), ("impossible", ()))

    def test_complete_source_frontier_includes_costlier_small_menus(self):
        example = records()
        changes = {"default": {"first": 1, "fast": 2, "safe": 1}}
        for mode in MODES:
            self.compare(example, changes, 1, mode)
        result = solve(*example, changes, 1, full=True)
        self.assertGreater(len(result.offers), 1)
        self.assertLess(result.best.cost, choose(result.offers, 2).cost)

    def test_short_branch_can_reuse_a_costlier_source(self):
        model, _, _ = records()
        cases = ("east", "west", "north")

        def archive(name, support, price):
            return Check(
                name,
                [
                    Reply("hit", ["b"], cases=support),
                    Reply("miss", cases=set(cases) - set(support)),
                ],
                cost=price,
            )

        checks = [
            Check("route", [Reply(s, ["a"], cases=[s]) for s in cases], cost=1),
            archive("local", ["east"], 1),
            archive("shared", ["east", "west"], 3),
            archive("third", ["north"], 7),
        ]
        example = (
            model,
            checks,
            Overruns(2, {"east": {}, "west": {"route": 3}, "north": {}}),
        )
        changes = {"west": {"route": 1, "shared": 1}}
        # On the cheaper East branch a locally optimal continuation would
        # retain "local" too. West and North both set the worst price.
        for mode in MODES:
            answer = solve(*example, changes, 1, mode=mode)
            self.assertEqual(
                (answer.best.cost, answer.best.retained),
                (8, ("route", "shared", "third")),
            )
            self.assertEqual(answer.best.policy.check, "route")
            self.compare(example, changes, 1, mode)

    def test_limits_withhold_even_an_earlier_shared_grid_winner(self):
        example = receipts()
        changes = {"east": {"invoice": Fraction(1, 10), "B": Fraction(1, 10)}}
        for full in (True, False):
            run = partial(solve, *example, changes, 1, mode="shared", full=full)
            done = run()
            self.assertEqual(done.status, "optimal")
            self.assertEqual(run(max_work=done.work), done)
            for limit in (0, 1, done.work // 2, done.work - 1):
                stopped = run(max_work=limit)
                self.assertEqual(
                    (stopped.status, stopped.work, stopped.offers),
                    ("limited", limit, ()),
                )
            polls = iter([False] * (done.work // 2) + [True])
            stopped = run(cancelled=polls.__next__)
            self.assertEqual((stopped.status, stopped.best), ("cancelled", None))

    def test_validate_even_when_evidence_is_already_available(self):
        for changes, budget, options in [
            ({"no-such-case": {}}, 1, {}),
            ({"east": {"unknown": 1}}, 1, {}),
            ({"east": {"A": 1.1}}, 1, {}),
            ({}, -1, {}),
            ({}, True, {}),
            ({}, 1, {"mode": "other"}),
            ({}, 1, {"k": False}),
            ({}, 1, {"max_work": -1}),
        ]:
            with self.assertRaises((ValueError, ModelError)):
                solve(*receipts(), changes, budget, verified=("a", "b"), **options)

    def test_compression_with_the_same_and_different_search_engines(self):
        example, changes = catalogue(4)
        for mode in ("exact", "adaptive"):
            old = reference(example, changes, 2, mode)
            control = solve(*expand(*example, changes, 2), {}, 0, mode=mode)
            compact = implicit(example, changes, 2, mode)
            self.assertEqual(old.offer, compact.offer)
            self.assertEqual(control.best, compact.offer)
            self.assertEqual(compact.offer.cost, 15)
            self.assertEqual((old.rows, compact.rows), (90, 2))
            self.assertLess(compact.states, control.states)
            self.assertLess(compact.peak_entries, control.peak_entries)
            self.assertLess(compact.work, control.work)
            for offer in (old.offer, control.best, compact.offer):
                self.assertEqual(
                    replay(*example, offer, changes, 2, mode=mode).cost, 15
                )

    def test_large_declared_budget_on_a_shallow_tree(self):
        # Eager expansion would construct binomial(60, 30) rows even
        # though the planner only needs to open two checks on any path.
        model, _, _ = records()
        checks = [
            Check(f"{i:02}", [Reply("hit", ["a" if i < 30 else "b"])], cost=1)
            for i in range(60)
        ]
        risk = Overruns(30, {"case": {}})
        changes = {"case": {c.name: 1 for c in checks}}
        result = solve(model, checks, risk, changes, 30)
        self.assertEqual((result.best.cost, result.best.retained), (4, ("00", "30")))
        self.assertEqual(result.peak_entries, 1)
