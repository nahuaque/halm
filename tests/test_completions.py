from dataclasses import replace
from itertools import product
from unittest import TestCase

from examples.broadcast import broadcast
from halm import (
    AllocationRelation,
    Assignment,
    Assumption,
    CompletionAnalysis,
    Coverage,
    Limits,
    ModelError,
    Problem,
    Question,
    Relation,
    Sheaf,
)
from halm.flow import Allocation


def schedule(rows):
    model = Sheaf.from_relations(
        {"weather": [0, 1], "route": ["A", "B"], "pilot": [1, 2]},
        [Relation("allowed", ("weather", "route"), rows)],
    )
    return Problem(model, evidence=[Coverage("weather", "forecast", "open")])


class CompletionTests(TestCase):
    def assert_withheld(self, result, status):
        self.assertEqual(result.status, status)
        self.assertIsNone(result.feasibility)
        self.assertEqual(result.common_answers, ())
        self.assertEqual(result.if_feasible, {})
        self.assertEqual(result.invariant, {})
        self.assertEqual(result.completions, ())
        ranking = result.rank_questions([])
        self.assertEqual(ranking.status, status)
        self.assertFalse(ranking.possibilities)
        self.assertFalse(ranking.scores)
        self.assertFalse(ranking.best)

    def test_conditional_is_not_invariant_and_problem_stays_open(self):
        original = schedule([(0, "A")])
        before = original.solve()
        record = before.to_json()
        result = original.completions({"weather": [0, 1]}, project=["route"])
        self.assertIsInstance(result, CompletionAnalysis)
        self.assertEqual(result.status, "complete")
        self.assertEqual(result.feasibility, "some")
        self.assertEqual(result.if_feasible, {"route": "A"})
        self.assertEqual(result.invariant, {})
        self.assertFalse(result.common_answers)
        good, bad = result.completions
        self.assertEqual(good.evidence, {"weather": 0})
        self.assertTrue(good.problem.verify(good.witnesses[0]))
        self.assertEqual(good.problem.coverage[0].source, "forecast")
        self.assertEqual(bad.evidence, {"weather": 1})
        self.assertEqual(bad.problem.solve().feasibility, "infeasible")
        self.assertFalse(bad.answers or bad.witnesses)
        self.assertEqual(original.solve().to_json(), record)
        self.assertEqual(before.evidence, "open")
        self.assertEqual(before.rank_questions([]).status, "open")

    def test_every_completion_can_fit_without_a_common_choice(self):
        problem = schedule([(0, "A"), (1, "B")])
        result = problem.completions({"weather": [1, 0]}, project=["route"])
        self.assertEqual(result.feasibility, "all")
        self.assertFalse(result.common_answers or result.invariant)
        # One hidden pilot is enough for each projected answer.
        self.assertEqual([len(c.answers) for c in result.completions], [1, 1])
        only_fit = problem.completions({"weather": [0, 1]})
        self.assertEqual(only_fit.common_answers, ({},))

    def test_common_answer_need_not_be_forced(self):
        problem = schedule([(0, "A"), (1, "A"), (1, "B")])
        result = problem.completions(
            {"weather": [0, 1]}, project=["route"], limits=Limits(examples=1)
        )
        self.assertEqual(result.feasibility, "all")
        self.assertEqual(result.common_answers, ({"route": "A"},))
        self.assertFalse(result.invariant or result.if_feasible)
        self.assertEqual(len(result.completions[1].answers), 2)
        self.assertEqual(len(result.completions[1].witnesses), 1)

    def test_common_answer_requires_joint_support(self):
        # Both bits can take both values in either state. The pairs are disjoint.
        rows = [(x ^ y, x, y) for x, y in product(range(2), repeat=2)]
        problem = Problem(
            Sheaf.from_relations(
                {key: [0, 1] for key in "sxy"}, [Relation("xor", ("s", "x", "y"), rows)]
            )
        )
        result = problem.completions({"s": range(2)}, project=("x", "y"))
        self.assertEqual(result.feasibility, "all")
        self.assertFalse(result.common_answers)
        self.assertFalse(result.invariant)
        self.assertEqual(len(result.completions[0].answers), 2)

    def test_assumptions_observations_and_unrelated_components_are_preserved(self):
        model = Sheaf.from_cells({key: [0, 1] for key in "xyz"}, {})
        problem = Problem(
            model, Assignment({"z": 1}), assumptions=[Assumption("lock", "y", [0])]
        )
        result = problem.completions({"x": [0, 1]}, project=["z", "x", "y"])
        self.assertEqual(result.invariant, {"z": 1, "y": 0})
        for row in result.completions:
            self.assertTrue(problem.verify(row.witnesses[0]))
            self.assertEqual(row.answers[0]["x"], row.evidence["x"])

    def test_empty_support_is_different_from_no_fit_and_no_gaps(self):
        problem = schedule([])
        self.assert_withheld(problem.completions({"weather": []}), "empty")
        result = problem.completions({"weather": [0, 1]})
        self.assertEqual(result.feasibility, "none")
        self.assertEqual(len(result.completions), 2)
        self.assertFalse(
            result.if_feasible or result.invariant or result.common_answers
        )
        self.assertEqual(result.rank_questions([]).status, "settled")
        empty = Problem(Sheaf.from_cells({}, {})).completions()
        self.assertEqual(empty.feasibility, "all")
        self.assertEqual(empty.completions[0].evidence, {})
        self.assertEqual(empty.common_answers, ({},))

    def test_correlation_filters_evidence_before_deciding(self):
        problem = broadcast()
        # A total of four hours. Only the middle split fails.
        allowed = [(1, 3), (2, 2), (3, 1)]
        relation = Relation(
            "total", ("main", "loft"), allowed, sources={(2, 2): ["log"]}
        )
        result = problem.completions(
            quantities=dict.fromkeys(("main", "loft"), range(1, 4)),
            relations=[relation],
            project=["studio"],
            max_completions=3,
        )
        self.assertEqual(result.feasibility, "some")
        self.assertEqual(result.evidence_model.sources["total", (2, 2)], ("log",))
        self.assertEqual([c.feasible for c in result.completions], [True, False, True])
        for c in result.completions:
            self.assertEqual(c.problem.solve().feasibility == "feasible", c.feasible)
            for section in c.witnesses:
                self.assertTrue(c.problem.verify(section))
        self.assertEqual(problem.solve().evidence, "open")

    def test_bounded_demands_and_shared_capacity_with_fixed_amounts(self):
        pool = Allocation(
            {"a": None, "b": 1},
            {"desk": None},
            [("a", "desk"), ("b", "desk")],
            fixed={("b", "desk"): 1},
            unit="hour",
            mode="rational",
        )
        problem = Problem(
            Sheaf.from_cells({"day": [1, 2]}, {}),
            evidence=[Coverage("day", "calendar", "open")],
            allocation=AllocationRelation(pool, when={}),
        )
        report = problem.completions(
            {"day": [1, 2]},
            quantities={"a": [1, 2], "desk": [2, 3]},
            relations=[Relation("work", ("a", "day"), [(1, 1), (2, 2)])],
            project=["day"],
        )
        self.assertEqual(report.feasibility, "some")
        self.assertEqual(len(report.completions), 4)
        for c in report.completions:
            self.assertEqual(c.feasible, c.evidence["day"] + 1 <= c.evidence["desk"])
            if c.feasible:
                self.assertTrue(c.problem.verify(c.witnesses[0]))
                self.assertEqual(c.witnesses[0].allocation["b", "desk"], 1)

    def test_calendar_observations_can_give_the_same_net_capacity(self):
        # A booking can reserve the first hour of the main studio's window.
        problem = broadcast()
        hours = Relation(
            "available",
            ("window", "reserved", "main"),
            [(3, 0, 3), (3, 1, 2), (4, 0, 4), (4, 1, 3)],
        )
        report = problem.completions(
            quantities={"main": (2, 3, 4), "loft": (0,)},
            observables={"window": (3, 4), "reserved": (0, 1)},
            relations=[hours],
        )
        self.assertEqual(len(report.completions), 4)
        self.assertEqual(report.decision_searches, 3)
        self.assertEqual(sum(c.feasible for c in report.completions), 3)
        self.assertEqual(sum(c.evidence["main"] == 3 for c in report.completions), 2)
        self.assertNotIn("reserved", report.completions[0].problem.model.stalks)
        ranking = report.rank_questions(
            [
                Question("window", "window"),
                Question("reserved", "reserved"),
                Question("read both", ("window", "reserved")),
            ]
        )
        self.assertEqual([s.question.name for s in ranking.best], ["read both"])
        self.assertEqual(ranking.best[0].possibilities[3, 1], {"infeasible"})
        self.assert_withheld(
            problem.completions(observables={"window": (3, 4)}), "open"
        )

    def test_repeated_bindings_still_count_toward_answer_limit(self):
        problem = schedule([(0, "A"), (0, "B")])
        options = {
            "domains": {"weather": [0, 1]},
            "observables": {"source": ["one", "two"]},
            "project": ["route"],
        }
        full = problem.completions(**options, max_answers=4)
        self.assertEqual(full.decision_searches, 2)
        self.assertEqual(len(full.completions), 4)
        self.assertEqual(sum(c.feasible for c in full.completions), 2)
        self.assert_withheld(
            problem.completions(**options, max_answers=3), "answer_limit"
        )

    def test_missing_and_incomparable_always_withhold(self):
        self.assert_withheld(broadcast().completions(quantities={"main": [4]}), "open")
        self.assert_withheld(schedule([]).completions(), "open")
        m = Sheaf.from_cells({"x": [1]}, {})
        foreign = Coverage("x", "remote", "incomparable", "different scope")
        self.assert_withheld(
            Problem(m, evidence=[foreign]).completions({"x": [1]}), "incomparable"
        )
        pool = Allocation(
            {"d": 1}, {"x": None}, [("d", "x")], unit="h", evidence=[foreign]
        )
        p = Problem(m, allocation=AllocationRelation(pool, when={}))
        self.assert_withheld(p.completions(quantities={"x": [1]}), "incomparable")

    def test_exhaustion_and_limits_apply_across_all_completions(self):
        p = broadcast()
        kwargs = {
            "quantities": {"main": [2, 3, 4], "loft": [0, 3]},
            "relations": [Relation("days", ("main",), [(2,), (3,), (4,)])],
            "project": ["studio"],
        }
        full = p.completions(**kwargs, max_completions=6, max_answers=7)
        self.assertEqual(full.status, "complete")
        self.assertEqual(sum(len(c.answers) for c in full.completions), 7)
        self.assert_withheld(p.completions(**kwargs, max_answers=6), "answer_limit")
        self.assert_withheld(
            p.completions(**kwargs, max_completions=5), "completion_limit"
        )
        for counter in ("nodes", "revisions", "flow_calls", "flow_searches"):
            total = getattr(full, counter)
            self.assertGreater(total, 0)
            for n in range(total):
                limited = p.completions(**kwargs, limits=Limits(**{counter: n}))
                self.assert_withheld(limited, "limited")
                self.assertEqual(getattr(limited, counter), n)
            exact = p.completions(**kwargs, limits=Limits(**{counter: total}))
            self.assertEqual(exact.completions, full.completions)
        polls = []
        p.completions(**kwargs, cancelled=lambda: polls.append(False))
        for i in range(len(polls)):
            stop = iter([False] * i + [True])
            self.assert_withheld(
                p.completions(**kwargs, cancelled=stop.__next__), "cancelled"
            )

    def test_validation_copy_and_immutable_results(self):
        for key in ("max_completions", "max_answers"):
            for value in (True, 0, -1, 1.5):
                with self.assertRaises(ModelError):
                    broadcast().completions(**{key: value})
        for bad in (
            {"domains": {"missing": [1]}},
            {"domains": {"studio": [1]}},
            {"domains": {"studio": [True]}},
            {"quantities": {"main": [-1]}},
            {"quantities": {"main": ["2"]}},
            {"quantities": {"main": [False]}},
            {"quantities": {"show": [3]}},
            {"quantities": {"main": [2]}, "observables": {"main": [3]}},
            {"quantities": {"studio": [1]}, "domains": {"studio": ["main"]}},
            {"project": "studio"},
            {"project": ["studio"] * 2},
            {"project": ["unknown"]},
            {"relations": [Relation("unknown", ("main",), [(1,)])]},
            {"limits": None},
        ):
            with self.assertRaises(ModelError):
                broadcast().completions(**bad)
        values = [0, 1]
        r = schedule([(0, "A"), (1, "A")]).completions(
            {"weather": values}, project=["route"]
        )
        values.clear()
        self.assertEqual(r.invariant, {"route": "A"})
        with self.assertRaises(TypeError):
            r.invariant["route"] = "B"
        with self.assertRaises(TypeError):
            r.completions[0].evidence["weather"] = 1
        with self.assertRaises(TypeError):
            r.common_answers[0]["route"] = "B"
        with self.assertRaises(ModelError):
            replace(r, completions=()).rank_questions([Question("read", "weather")])
