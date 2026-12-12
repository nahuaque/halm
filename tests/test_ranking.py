from collections import Counter
from dataclasses import FrozenInstanceError, replace
from fractions import Fraction
from itertools import product
from unittest import TestCase

from halm import (
    AllocationRelation,
    Assignment,
    Assumption,
    Coverage,
    Limits,
    ModelError,
    Problem,
    Question,
    QuestionScore,
    Ranking,
    Relation,
    Sheaf,
)
from halm.flow import Allocation


def choices():
    return Problem(Sheaf.from_cells({"x": range(4)}, {}))


def split(name, groups, cost=1):
    return Question(name, "x", outcomes=dict(enumerate(groups)), cost=cost)


def names(scores):
    return [s.question.name for s in scores]


class RankingTests(TestCase):
    def assert_suppressed(self, ranking, status):
        self.assertEqual(ranking.status, status)
        self.assertIsNone(ranking.answer_count)
        self.assertEqual(ranking.scores, ())
        self.assertEqual(ranking.best, ())

    def test_minimize_the_largest_group_then_cost_and_preserve_ties(self):
        before = choices().solve(limits=Limits(examples=1))
        self.assertEqual(len(before.answers), 1)
        record = before.to_json()
        questions = [
            split("three", "AAAB"),
            split("expensive", "ABAB", cost=Fraction(3, 2)),
            split("cheap", "ABBB", cost=0),
            split("parity", "ABAB"),
            split("half", "AABB"),
        ]
        ranking = before.rank_questions(questions)
        self.assertIsInstance(ranking, Ranking)
        self.assertEqual(ranking.analysis_version, before.version)
        self.assertEqual(ranking.status, "complete")
        self.assertEqual(ranking.answer_count, 4)
        self.assertEqual(
            names(ranking.scores), ["half", "parity", "expensive", "cheap", "three"]
        )
        self.assertEqual(names(ranking.best), ["half", "parity"])
        self.assertIsInstance(ranking.best[0], QuestionScore)
        self.assertEqual(ranking.best[0].counts, {"A": 2, "B": 2})
        self.assertEqual(ranking.scores[-1].counts, {"A": 3, "B": 1})
        self.assertEqual([s.worst_case for s in ranking.scores], [2, 2, 2, 3, 3])
        self.assertEqual(before.to_json(), record)
        restored = before.problem.replay(record)
        self.assertEqual(restored.rank_questions(reversed(questions)), ranking)

    def test_multiple_hidden_witnesses_contribute_only_once(self):
        rows = [(0, i) for i in range(128)] + [(1, 0)]
        model = Sheaf.from_relations(
            {"x": (0, 1), "hidden": range(128)},
            [Relation("pair", ("x", "hidden"), rows)],
        )
        analysis = Problem(model).solve(project=["x"])
        result = analysis.rank_questions(
            [Question("read", "x")], limits=Limits(nodes=4), max_answers=2
        )
        self.assertEqual(result.best[0].counts, {0: 1, 1: 1})
        self.assertEqual(result.nodes, 4)
        with self.assertRaises(ModelError):
            analysis.rank_questions([Question("ambiguous", "hidden")])

    def test_joint_questions_span_groups_and_include_forced_values(self):
        model = Sheaf.from_cells({"x": [0, 1, 2], "y": [0, 1], "z": [4, 5]}, {})
        problem = Problem(
            model,
            Assignment({"z": 4}),
            assumptions=[Assumption("valid", "x", [0, 1])],
        )
        analysis = problem.solve(project=["z", "x", "y"])
        joint = Question(
            "same",
            ["y", "x"],
            outcomes={
                (0, 0): "same",
                (1, 1): "same",
                (0, 1): "different",
                (1, 0): "different",
            },
        )
        ranking = analysis.rank_questions(
            [joint, Question("pair", ("y", "z"))], max_answers=4
        )
        self.assertEqual(ranking.answer_count, 4)
        self.assertEqual(names(ranking.best), ["pair", "same"])
        self.assertEqual(ranking.best[0].counts, {(0, 4): 2, (1, 4): 2})
        self.assertEqual(ranking.best[1].counts, {"same": 2, "different": 2})
        self.assert_suppressed(
            analysis.rank_questions([joint], max_answers=3), "answer_limit"
        )
        constant = analysis.rank_questions([Question("fixed", "z")])
        self.assertEqual(constant.scores[0].counts, {4: 4})
        self.assertFalse(constant.best)

    def test_product_lower_bound_can_rule_out_ranking_without_search(self):
        model = Sheaf.from_cells({str(i): (0, 1) for i in range(50)}, {})
        ranking = Problem(model).solve().rank_questions([Question("read", "0")])
        self.assert_suppressed(ranking, "answer_limit")
        self.assertEqual(ranking.nodes, 0)

    def test_typed_values_and_immutable_inputs_and_outputs(self):
        values = (1, "1", ("row", 1))
        analysis = Problem(Sheaf.from_cells({"x": values}, {})).solve()
        table = {v: v for v in values}
        question = Question("check", ["x"], outcomes=table)
        table.clear()
        ranking = analysis.rank_questions([question])
        self.assertEqual(ranking.best[0].counts, {v: 1 for v in values})
        with self.assertRaises(TypeError):
            question.outcomes["1"] = "changed"
        with self.assertRaises(TypeError):
            ranking.best[0].counts[1] = 4
        with self.assertRaises(FrozenInstanceError):
            ranking.status = "limited"

    def test_no_recommendation_for_a_decided_projection(self):
        problem = choices()
        unique = problem.solve(project=())
        resolved = unique.rank_questions([])
        self.assertEqual((resolved.status, resolved.answer_count), ("unique", 1))
        self.assertEqual(resolved.nodes, 0)
        self.assertFalse(resolved.best)
        conflict = replace(
            problem, assumptions=[Assumption("nothing", "x", [])]
        ).solve()
        impossible = conflict.rank_questions([Question("read", "x")])
        self.assertEqual(
            (impossible.status, impossible.answer_count), ("infeasible", 0)
        )
        self.assertFalse(impossible.scores)
        self.assertTrue(conflict.explain().conflicts)

    def test_incomplete_original_solve_or_evidence_never_ranks(self):
        problem = choices()
        questions = [Question("read", "x")]
        for gap in (
            Coverage("x", "sensor", "open"),
            Coverage("x", "sensor", "incomparable", "different clock"),
        ):
            missing = replace(problem, evidence=[gap]).solve()
            self.assert_suppressed(missing.rank_questions(questions), gap.status)
            self.assertEqual(missing.explain().gaps, (gap,))
        partial = problem.solve(limits=Limits(nodes=2))
        self.assertEqual(partial.feasibility, "feasible")
        self.assert_suppressed(
            partial.rank_questions(questions, limits=Limits()), "limited"
        )
        cancelled = problem.solve(cancelled=lambda: True)
        self.assert_suppressed(cancelled.rank_questions(questions), "cancelled")

    def test_limits_apply_to_enumeration_separately_and_up_to_exhaustion(self):
        analysis = choices().solve()
        questions = [Question("read", "x")]
        complete = analysis.rank_questions(questions, max_answers=4)
        self.assertEqual(complete.answer_count, 4)
        for limit in range(1, 4):
            self.assert_suppressed(
                analysis.rank_questions(questions, max_answers=limit), "answer_limit"
            )
        for limit in range(complete.nodes + 1):
            actual = analysis.rank_questions(questions, limits=Limits(nodes=limit))
            self.assertEqual(actual.nodes, limit)
            if limit < complete.nodes:
                self.assert_suppressed(actual, "limited")
            else:
                self.assertEqual(actual.best, complete.best)

    def test_cancellation_including_the_last_partition_discards_partial_scores(self):
        analysis = choices().solve()
        q = Question("read", "x")
        complete = analysis.rank_questions([q])
        for stop in range(complete.nodes + complete.answer_count):
            polls = iter([False] * stop + [True])
            self.assert_suppressed(
                analysis.rank_questions([q], cancelled=polls.__next__), "cancelled"
            )
        self.assertEqual(analysis.rank_questions([q]), complete)

    def test_conditional_capacity_and_flow_budgets(self):
        # Only (1, 1) asks both jobs to use the same scarce resource.
        slots = Allocation(
            {"j1": 1, "j2": 1},
            {"A": 1, "B": 2},
            product(("j1", "j2"), ("A", "B")),
            unit="slot",
        )
        gates = {
            (job, site): (field, int(site == "A"))
            for job, field in (("j1", "x"), ("j2", "y"))
            for site in ("A", "B")
        }
        model = Sheaf.from_cells(dict.fromkeys("xy", (0, 1)), {})
        result = Problem(
            model, allocation=AllocationRelation(slots, when=gates)
        ).solve()
        q = Question("pair", ("x", "y"))
        full = result.rank_questions([q])
        self.assertEqual(full.best[0].counts, {(0, 0): 1, (0, 1): 1, (1, 0): 1})
        for budget in ("flow_calls", "flow_searches"):
            for n in range(getattr(full, budget)):
                limited = result.rank_questions([q], limits=Limits(**{budget: n}))
                self.assert_suppressed(limited, "limited")
        # Work after the third valid answer must still rule out the fourth.
        limited = result.rank_questions([q], limits=Limits(nodes=full.nodes - 1))
        self.assert_suppressed(limited, "limited")

    def test_distinct_flows_do_not_multiply_finite_answers(self):
        slots = Allocation(
            {"j": 1}, {"A": 1, "B": 1}, [("j", "A"), ("j", "B")], unit="slot"
        )
        problem = Problem(
            Sheaf.from_cells({"x": [0, 1]}, {}),
            allocation=AllocationRelation(slots, when={("j", "A"): ("x", 1)}),
        )
        ranking = problem.solve().rank_questions([Question("read", "x")])
        self.assertEqual(ranking.best[0].counts, {0: 1, 1: 1})

    def test_against_exhaustive_joins_with_a_hidden_field(self):
        domain = (0, 1)
        pairs = tuple(product(domain, repeat=2))
        tables = [
            [p for i, p in enumerate(pairs) if mask & (1 << i)] for mask in range(16)
        ]
        q = Question("read", ("z", "x"))
        for left, right in product(tables, repeat=2):
            expected = {
                (z, x)
                for x, y, z in product(domain, repeat=3)
                if (x, y) in left and (y, z) in right
            }
            model = Sheaf.from_relations(
                dict.fromkeys("xyz", domain),
                [
                    Relation("left", ("x", "y"), left),
                    Relation("right", ("y", "z"), right),
                ],
            )
            analysis = Problem(model).solve(project=["x", "z"])
            ranking = analysis.rank_questions([q])
            self.assertEqual(ranking.answer_count, len(expected))
            if len(expected) > 1:
                self.assertEqual(ranking.scores[0].counts, Counter(expected))
                self.assert_suppressed(
                    analysis.rank_questions([q], limits=Limits(revisions=0)), "limited"
                )
            else:
                self.assertFalse(ranking.best)

    def test_invalid_questions_and_unverified_analyses(self):
        for args in (("", "x"), ("q", ""), ("q", ()), ("q", ["x", "x"])):
            with self.assertRaises(ModelError):
                Question(*args)
        for cost in (-1, True, 0.1, Fraction(-1, 3)):
            with self.assertRaises(ModelError):
                Question("q", "x", cost=cost)
        for outcomes in ({0: True}, {True: 0}, {0: None}, []):
            with self.assertRaises(ModelError):
                Question("q", "x", outcomes=outcomes)
        with self.assertRaises(ModelError):
            Question("xy", ("x", "y"), outcomes={1: "wrong arity"})
        analysis = choices().solve()
        q = Question("x", "x")
        for questions in ([q, q], ["x"], [Question("missing", "x", outcomes={0: 1})]):
            with self.assertRaises(ModelError):
                analysis.rank_questions(questions)
        for bound in (False, 0, -1, 1.5):
            with self.assertRaises(ModelError):
                analysis.rank_questions([q], max_answers=bound)
        with self.assertRaises(ModelError):
            replace(analysis, forced={"x": 1}).rank_questions([q])
