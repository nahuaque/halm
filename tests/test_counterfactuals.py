from dataclasses import replace
from fractions import Fraction
from itertools import combinations, product
from unittest import TestCase

from examples.workshop import workshop
from halm import (
    AllocationRelation,
    Assignment,
    Assumption,
    ConflictIdentity,
    CounterfactualReport,
    Coverage,
    Limits,
    ModelError,
    Observation,
    Problem,
    Relation,
    RevisionEffect,
    Sheaf,
)
from halm.flow import Allocation


def subsets(items):
    return [s for n in range(len(items) + 1) for s in combinations(items, n)]


class CounterfactualTests(TestCase):
    def assert_withheld(self, result, status):
        self.assertEqual(result.status, status)
        self.assertEqual(result.rows, ())
        self.assertIsNone(result.answers)
        self.assertIsNone(result.feasibility)
        self.assertIsNone(result.conflicts)
        self.assertIsNone(result.appeared_conflicts)
        self.assertIsNone(result.resolved_conflicts)

    def test_joint_alternative_and_offsetting_revisions(self):
        before = workshop(12, 10)
        record = before.to_json()
        joint = before.problem.replay(record).counterfactuals(workshop(11, 11))
        self.assertIsInstance(joint, CounterfactualReport)
        self.assertEqual(joint.status, "complete")
        both = ("capacity:studio", "demand:class")
        self.assertEqual(joint.feasibility, RevisionEffect(True, (both,), both, ()))
        self.assertEqual(joint.answers, joint.feasibility)
        self.assertEqual(joint.rows[-1].answers, ({"room": "studio"},))

        either = before.counterfactuals(workshop(12, 12, annex=True))
        self.assertEqual(
            either.feasibility.minimal_sufficient,
            (("assumption:booking",), ("capacity:studio",)),
        )
        self.assertFalse(either.feasibility.necessary)
        self.assertEqual(
            either.answers.necessary, ("assumption:booking", "capacity:studio")
        )
        self.assertEqual(
            either.resolved_conflicts,
            (ConflictIdentity(("room",), ("class",), ("booking",)),),
        )
        self.assertEqual(either.appeared_conflicts, ())

        offset = before.counterfactuals(workshop(13, 12))
        self.assertFalse(offset.comparison.changed_claims)
        self.assertEqual(
            offset.feasibility, RevisionEffect(False, (), (), (("capacity:studio",),))
        )
        self.assertEqual([r.feasible for r in offset.rows], [False, True, False, False])
        self.assertEqual(before.to_json(), record)
        for report in (joint, either, offset):
            for row in report.rows:
                self.assertEqual(bool(row.conflicts), not row.feasible)
                self.assertEqual(bool(row.witnesses), row.feasible)
                for section in row.witnesses:
                    self.assertTrue(row.problem.verify(section))

    def test_all_three_input_boolean_tables_against_proper_subsets(self):
        inputs = tuple(product((0, 1), repeat=3))
        names = tuple("abc")
        groups = {c: f"cell:{c}" for c in names}
        for outputs in product((False, True), repeat=len(inputs)):
            allowed = [x for x, ok in zip(inputs, outputs, strict=True) if ok]
            model = Sheaf.from_relations(
                dict.fromkeys(names, (0, 1)), [Relation("ok", names, allowed)]
            )
            before, after = [
                Problem(model, Assignment(dict.fromkeys(names, v))).solve(project=())
                for v in (0, 1)
            ]
            report = before.counterfactuals(after, groups=groups, max_combinations=8)
            truth = {
                s: tuple(int(c in s) for c in names) in allowed for s in subsets(names)
            }
            self.assertEqual(
                [(r.changes, r.feasible) for r in report.rows], list(truth.items())
            )
            self.assertEqual(report.answers, report.feasibility)
            changed = truth[()] != truth[names]
            candidates = [s for s, ok in truth.items() if ok != truth[()]]
            minimal = tuple(
                s for s in candidates if not any(set(t) < set(s) for t in candidates)
            )
            necessary = tuple(c for c in names if all(c in s for s in candidates))
            expected = (
                RevisionEffect(True, minimal, necessary, ())
                if changed
                else RevisionEffect(False, (), (), minimal)
            )
            self.assertEqual(report.feasibility, expected, outputs)

    def test_complete_joint_projection_despite_identical_retained_examples(self):
        model = Sheaf.from_relations(
            dict.fromkeys("xyh", (0, 1)),
            [Relation("pair", ("x", "y"), product((0, 1), repeat=2))],
        )

        def decision(rows):
            problem = Problem(model, assumptions=[Assumption("allowed", "pair", rows)])
            return problem.solve(project=("x", "y"), limits=Limits(examples=1))

        before = decision([(0, 0), (1, 1)])
        after = decision([(0, 0), (0, 1), (1, 0)])
        self.assertEqual(before.answers, after.answers)
        self.assertFalse(before.compare(after).changed_claims)
        report = before.counterfactuals(after, max_answers=5)
        self.assertFalse(report.feasibility.changed)
        self.assertEqual(report.answers.necessary, ("assumption:allowed",))
        self.assertEqual([len(r.answers) for r in report.rows], [2, 3])
        self.assertEqual([len(r.witnesses) for r in report.rows], [1, 1])
        self.assert_withheld(
            before.counterfactuals(after, max_answers=4), "answer_limit"
        )

    def test_every_triple_of_restrictions_against_direct_intersections(self):
        values = (0, 1, 2)
        model = Sheaf.from_cells({"x": values}, {})
        for allowed in product(subsets(values), repeat=3):
            rules = [
                Assumption(name, "x", subset)
                for name, subset in zip("abc", allowed, strict=True)
            ]
            result = Problem(model, assumptions=rules).solve(project=())
            report = result.counterfactuals(result, max_combinations=1)
            self.assertEqual(len(report.rows), 1)
            blocked = [
                {r.name for r in group}
                for group in subsets(rules)
                if not set(values).intersection(*(r.allowed for r in group))
            ]
            expected = {
                tuple(sorted(s)) for s in blocked if not any(t < s for t in blocked)
            }
            self.assertEqual(
                {c.assumptions for c in report.rows[0].conflicts}, expected, allowed
            )

    def test_hidden_conflict_disappears_behind_unchanged_display_conflict(self):
        model = Sheaf.from_cells({"x": (0, 1), "y": (0, 1)}, {})
        rules = [
            Assumption("a", "x", [0]),
            Assumption("b", "x", [1]),
            Assumption("c", "x", [0]),
        ]
        before = Problem(model, assumptions=rules).solve()
        after = Problem(model, assumptions=rules[1:]).solve()
        self.assertEqual(before.explain().conflicts, after.explain().conflicts)
        report = before.counterfactuals(after)
        hidden = ConflictIdentity(("x",), (), ("a", "b"))
        self.assertEqual(report.resolved_conflicts, (hidden,))
        self.assertEqual(report.appeared_conflicts, ())
        self.assertFalse(report.answers.changed)
        self.assertEqual(report.conflicts.necessary, ("assumption:a",))
        self.assertEqual(after.counterfactuals(before).appeared_conflicts, (hidden,))

    def test_whole_cell_revisions_include_citations_additions_and_deletions(self):
        def version(source, extra):
            model = Sheaf.from_cells(
                dict.fromkeys("xy", (0, 1)), {}, sources={("x", 1): [source]}
            )
            return Problem(
                model,
                Assignment([Observation("x", 1, [source]), *extra]),
                [Coverage("x", source, "closed")],
                assumptions=[Assumption("rule", "x", [1], sources=[source])],
            ).solve(project=("x",))

        old = version("old", [Observation("y", 1), Observation("y", 0)])
        new = version("new", [])
        report = old.counterfactuals(
            new, groups={"reading": ["cell:x", "assumption:rule"]}
        )
        self.assertEqual(
            report.groups,
            {"reading": ("assumption:rule", "cell:x"), "cell:y": ("cell:y",)},
        )
        self.assertEqual(report.feasibility.necessary, ("cell:y",))
        self.assertEqual(report.rows[1].problem, version("old", []).problem)
        self.assertEqual(
            report.rows[2].problem,
            version("new", [Observation("y", 1), Observation("y", 0)]).problem,
        )
        self.assertEqual(report.resolved_conflicts, (ConflictIdentity(("y",), (), ()),))
        source = old.counterfactuals(
            version("new", [Observation("y", 1), Observation("y", 0)])
        )
        self.assertEqual(tuple(source.groups), ("assumption:rule", "cell:x"))
        self.assertEqual(source.conflicts, RevisionEffect(False, (), (), ()))
        self.assertFalse(source.answers.changed)
        with self.assertRaises(TypeError):
            source.groups["x"] = ()

    def test_citation_only_changes_are_distinct_even_with_identical_answers(self):
        def version(source):
            model = Sheaf.from_relations(
                {"x": (1,), "y": (1,)},
                [Relation("row", ("x",), [(1,)], sources={(1,): [source]})],
            )
            base = Allocation(
                {"x": 1},
                {"y": 1},
                [("x", "y")],
                unit="seat",
                evidence=[Coverage("x", source, "closed")],
            )
            return Problem(
                model,
                Assignment([Observation("x", 1, [source])]),
                [Coverage("y", source, "closed")],
                allocation=AllocationRelation(base),
            ).solve(project=("x",))

        before, after = version("old"), version("new")
        report = before.counterfactuals(after)
        keys = ("cell:row", "cell:x", "cell:y", "demand:x")
        self.assertEqual(tuple(report.groups), keys)
        self.assertEqual(len(report.rows), 16)
        self.assertEqual(report.answers, RevisionEffect(False, (), (), ()))
        for row in report.rows:
            p = row.problem
            sources = (
                p.model.sources["row", (1,)][0],
                p.observed.observations[0].sources[0],
                p.coverage[0].source,
                p.allocation.base.evidence[0].source,
            )
            self.assertEqual(
                sources, tuple("new" if k in row.changes else "old" for k in keys)
            )
        limit = report.revisions - 1
        self.assert_withheld(
            before.counterfactuals(after, limits=Limits(revisions=limit)), "limited"
        )

    def test_independent_pools_and_conditional_quantities_keep_exact_sources(self):
        def version(half, other):
            base = Allocation(
                {"a": 1, "b": 1, "c": 1},
                {"A": None, "B": other, "C": 0},
                [("a", "A"), ("b", "B"), ("c", "C")],
                unit="hour",
                mode="rational",
                evidence=[Coverage("A", f"time-{half}", "closed")],
            )
            link = AllocationRelation(
                base, quantities={"A": ("A", {0: half, 1: half * 2})}
            )
            return Problem(Sheaf.from_cells({"A": (0, 1)}, {}), allocation=link).solve()

        before = version(Fraction(1, 3), 1)
        after = version(Fraction(1, 2), 0)
        report = before.counterfactuals(after)
        self.assertEqual(
            report.resolved_conflicts, (ConflictIdentity(("A",), ("a",), ()),)
        )
        self.assertEqual(report.appeared_conflicts, (ConflictIdentity((), ("b",), ()),))
        self.assertEqual(report.rows[1].problem, version(Fraction(1, 2), 1).problem)
        self.assertEqual(report.rows[2].problem, version(Fraction(1, 3), 0).problem)
        self.assertTrue(
            all(ConflictIdentity((), ("c",), ()) in r.conflicts for r in report.rows)
        )
        self.assertTrue(report.flow_calls)

    def test_incompatible_commitments_can_be_grouped(self):
        def pinned(n):
            base = Allocation(
                {"a": 2}, {"b": n}, [("a", "b")], unit="seat", fixed={("a", "b"): n}
            )
            return Problem(
                Sheaf.from_cells({}, {}), allocation=AllocationRelation(base)
            ).solve()

        before, after = pinned(1), pinned(2)
        separate = before.counterfactuals(after)
        self.assert_withheld(separate, "invalid_combination")
        self.assertEqual(separate.invalid_combination, ("fixed:a",))
        joint = before.counterfactuals(
            after, groups={"contract": ("fixed:a", "capacity:b")}
        )
        self.assertEqual(joint.feasibility.necessary, ("contract",))

    def test_guards_before_search(self):
        model = Sheaf.from_cells({"x": (0, 1)}, {})
        problem = Problem(model)
        before = problem.solve()
        for reason, after in [
            (
                "evidence",
                Problem(model, evidence=[Coverage("x", "meter", "open")]).solve(),
            ),
            ("query", problem.solve(project=())),
            ("configuration", problem.solve(limits=Limits(examples=1))),
            ("model", Problem(Sheaf.from_cells({"x": (0,)}, {})).solve()),
            ("computation", problem.solve(cancelled=lambda: True)),
        ]:
            report = before.counterfactuals(after)
            self.assert_withheld(report, "incomparable")
            self.assertEqual(report.comparison.incomparable_reasons, (reason,))
            self.assertEqual(report.nodes, 0)
        for first, last in [
            (replace(before), before),
            (before, replace(before)),
            (before, None),
        ]:
            with self.assertRaises(ModelError):
                first.counterfactuals(last)

    def test_shared_budgets_and_cancellation_withhold_every_row(self):
        before, after = workshop(12, 10), workshop(11, 11)
        capped = before.counterfactuals(after, max_combinations=3)
        self.assert_withheld(capped, "combination_limit")
        self.assertEqual(capped.nodes, 0)
        complete = before.counterfactuals(after, max_combinations=4)
        for key in ("nodes", "flow_calls", "flow_searches"):
            limit = getattr(complete, key) - 1
            limited = before.counterfactuals(after, limits=Limits(**{key: limit}))
            self.assert_withheld(limited, "limited")
            self.assertEqual(getattr(limited, key), limit)
        calls = iter([False] * 5)
        self.assert_withheld(
            before.counterfactuals(after, cancelled=lambda: next(calls, True)),
            "cancelled",
        )
        # A stop during alternative conflict enumeration must also withhold the table.
        self.assert_withheld(
            before.counterfactuals(after, limits=Limits(nodes=2)), "limited"
        )

    def test_invalid_options(self):
        first, last = workshop(12, 10), workshop(11, 11)
        for opts in ({"max_combinations": 0}, {"max_answers": True}, {"limits": 1}):
            with self.assertRaises(ModelError):
                first.counterfactuals(last, **opts)
        for groups in (
            [],
            {"a": []},
            {"": "demand:class"},
            {"a": "assumption:booking"},
            {"a": "bogus"},
            {"a": "capacity:studio", "b": "capacity:studio"},
            {"demand:class": "capacity:studio"},
        ):
            with self.assertRaises(ModelError):
                first.counterfactuals(last, groups=groups)
