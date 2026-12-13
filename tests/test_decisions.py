from collections import Counter
from fractions import Fraction
from itertools import product
from unittest import TestCase

from examples.broadcast import broadcast
from halm import (
    DecisionRanking,
    DecisionScore,
    Limits,
    ModelError,
    Problem,
    Question,
    Relation,
    Sheaf,
)


class DecisionTests(TestCase):
    def test_balanced_calendar_split_can_leave_feasibility_undecided(self):
        p = broadcast()
        bounds = {"loft": (0, 2), "main": (2, 3, 4)}
        result = p.completions(quantities=bounds, project=["studio"])
        self.assertEqual(result.if_feasible, {"studio": "main"})
        self.assertFalse(result.invariant)
        q = Question("three hours?", "main", outcomes={2: "no", 3: "yes", 4: "yes"})
        other = Question("loft?", "loft")
        calendars = Problem(result.evidence_model).solve(project=result.fields)
        self.assertEqual(calendars.rank_questions([q, other]).best[0].question, other)
        rank = result.rank_for_decision([other, q])
        self.assertIsInstance(rank, DecisionRanking)
        self.assertEqual(rank.status, "complete")
        first, second = rank.scores
        self.assertIsInstance(first, DecisionScore)
        self.assertEqual(rank.best, (first,))
        self.assertEqual(first.question, q)
        self.assertEqual(first.counts, {"no": 2, "yes": 4})
        self.assertEqual(
            first.possibilities, {"no": {"infeasible"}, "yes": {"feasible"}}
        )
        self.assertEqual(second.counts, {0: 3, 2: 3})
        self.assertEqual(
            second.possibilities, {key: {"feasible", "infeasible"} for key in (0, 2)}
        )
        self.assertFalse(result.rank_questions([other]).best)
        self.assertEqual(result.rank_questions([q, other]), rank)
        # Re-run each branch with the corresponding evidence restriction.
        for outcome, hours in (("no", (2,)), ("yes", (3, 4))):
            branch = p.completions(quantities={**bounds, "main": hours})
            self.assertEqual(len(branch.completions), first.counts[outcome])
            self.assertEqual(
                branch.rank_questions([]).possibilities, first.possibilities[outcome]
            )

    def test_changing_decision_changes_recommendation(self):
        # Rain decides whether the flight runs. Wind selects a runway.
        model = Sheaf.from_relations(
            {"rain": [0, 1], "wind": range(3), "runway": ["E", "W", "S"]},
            [
                Relation(
                    "safe",
                    ("rain", "wind", "runway"),
                    [(0, i, r) for i, r in enumerate("EWS")],
                )
            ],
        )
        result = Problem(model).completions(
            {"rain": [0, 1], "wind": range(3)}, project=["runway"]
        )
        rain, wind = Question("rain", "rain"), Question("wind", "wind")
        questions = [rain, wind]
        self.assertEqual(result.rank_questions(questions).best[0].question, rain)
        runway = result.rank_questions(questions, target=Question("which", "runway"))
        self.assertEqual(runway.possibilities, {"E", "W", "S", None})
        self.assertEqual(runway.best[0].question, wind)
        self.assertEqual(runway.best[0].possibilities[0], {"E", None})
        self.assertEqual([s.worst_case for s in runway.scores], [2, 3])
        with self.assertRaises(TypeError):
            runway.best[0].possibilities[0] = set()

    def test_no_hidden_weighting_and_no_recommendation_if_decision_stays_ambiguous(
        self,
    ):
        model = Sheaf.from_cells({"x": [1, 2], "y": [0, 1, 2], "z": range(10)}, {})
        r = Problem(model).completions(
            {"x": [1, 2]}, project=["y"], limits=Limits(examples=1)
        )
        q = Question("check", "x")
        target = Question("positive?", "y", outcomes={0: "no", 1: "yes", 2: "yes"})
        self.assertEqual(r.rank_questions([q]).status, "settled")
        ranking = r.rank_questions([q], target=target)
        self.assertFalse(ranking.best)
        self.assertEqual(ranking.possibilities, {"no", "yes"})
        self.assertEqual(ranking.scores[0].counts, {1: 1, 2: 1})
        self.assertEqual(ranking.scores[0].worst_case, 2)

    def test_correlated_evidence_preserves_tied_minima_and_cost_order(self):
        result = broadcast().completions(
            quantities={key: [0, 3] for key in ("main", "loft")},
            relations=[Relation("switch", ("main", "loft"), [(0, 3), (3, 0)])],
            project=["studio"],
        )
        target = Question("location", "studio")
        a = Question("a", "loft", cost=Fraction(1, 2))
        b = Question("b", ("main", "loft"), cost=Fraction(1, 2))
        c = Question("c", "main", cost=1)
        questions = [c, b, a]
        self.assertEqual(result.rank_questions(questions).status, "settled")
        rank = result.rank_questions(questions, target=target)
        self.assertEqual([s.question for s in rank.best], [a, b])
        self.assertEqual(
            rank.best[1].possibilities, {(0, 3): {"loft"}, (3, 0): {"main"}}
        )
        self.assertEqual(rank.scores[-1].question, c)
        self.assertEqual(
            result.rank_questions(reversed(questions), target=target), rank
        )

    def test_invalid_queries_and_cancellation(self):
        result = broadcast().completions(
            quantities={"main": [2, 4], "loft": [0, 2]}, project=["studio"]
        )
        q = Question("hours", "main")
        for queries in (
            [q, q],
            ["hours"],
            [Question("where", "studio")],
            [Question("absent", "main", outcomes={2: 0})],
        ):
            with self.assertRaises(ModelError):
                result.rank_questions(queries)
        for target in (q, "studio", Question("missing", "studio", outcomes={})):
            with self.assertRaises(ModelError):
                result.rank_questions([q], target=target)
        for stop in range(12):
            polls = iter([False] * stop + [True])
            ranking = result.rank_questions(
                [q, Question("loft", "loft")], cancelled=polls.__next__
            )
            self.assertEqual(ranking.status, "cancelled")
            self.assertFalse(ranking.scores or ranking.best or ranking.possibilities)

    def test_against_all_binary_decision_tables_and_four_evidence_constraints(self):
        # Direct set operations on truth tables, independent of the sheaf search.
        states = list(product(range(2), repeat=2))
        rows = list(product(range(2), repeat=3))
        questions = [Question("x", "x"), Question("y", "y")]
        target = Question("value", "z")
        for mask in range(256):
            allowed = {row for i, row in enumerate(rows) if mask & (1 << i)}
            problem = Problem(
                Sheaf.from_relations(
                    dict.fromkeys("xyz", range(2)),
                    [Relation("rule", ("x", "y", "z"), allowed)],
                )
            )
            for evidence in (states, states[:3], states[::3], states[1:3]):
                answers = {
                    (x, y): {z for a, b, z in allowed if (a, b) == (x, y)}
                    for x, y in evidence
                }
                result = problem.completions(
                    dict.fromkeys("xy", range(2)),
                    relations=[Relation("observations", ("x", "y"), evidence)],
                    project=["z"],
                    limits=Limits(examples=1),
                )
                actual = {
                    (c.evidence["x"], c.evidence["y"]): {a["z"] for a in c.answers}
                    for c in result.completions
                }
                self.assertEqual(actual, answers)
                common = set.intersection(*answers.values())
                union = set.union(*answers.values())
                feasible = sum(map(bool, answers.values()))
                self.assertEqual(
                    result.feasibility,
                    "all"
                    if feasible == len(evidence)
                    else "some"
                    if feasible
                    else "none",
                )
                self.assertEqual({a["z"] for a in result.common_answers}, common)
                fixed = {"z": next(iter(union))} if len(union) == 1 else {}
                self.assertEqual(result.if_feasible, fixed)
                self.assertEqual(
                    result.invariant, fixed if feasible == len(evidence) else {}
                )
                for decision in (None, target):
                    if decision is None:
                        choices = {
                            k: {"feasible" if v else "infeasible"}
                            for k, v in answers.items()
                        }
                    else:
                        choices = {k: v or {None} for k, v in answers.items()}
                    possible = set.union(*choices.values())
                    rank = result.rank_questions(questions, target=decision)
                    self.assertEqual(rank.possibilities, possible)
                    if len(possible) == 1:
                        self.assertEqual(rank.status, "settled")
                        self.assertFalse(rank.best)
                        continue
                    costs = {}
                    self.assertEqual(len(rank.scores), 2)
                    for score in rank.scores:
                        i = questions.index(score.question)
                        expected = {
                            v: set.union(*(s for k, s in choices.items() if k[i] == v))
                            for v in range(2)
                        }
                        self.assertEqual(score.possibilities, expected)
                        self.assertEqual(score.counts, Counter(k[i] for k in choices))
                        costs[score.question.name] = max(map(len, expected.values()))
                    best = min(costs.values())
                    self.assertEqual(
                        [s.question.name for s in rank.best],
                        sorted(
                            k
                            for k, v in costs.items()
                            if v == best and v < len(possible)
                        ),
                    )
