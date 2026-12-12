from itertools import combinations, product
from unittest import TestCase

from halm import (
    Assignment,
    Assumption,
    Coverage,
    Limits,
    ModelError,
    Observation,
    Problem,
    Sheaf,
)
from halm.finite import Relation

JOBS = ("job_1", "job_2")
SITES = ("A", "B")
PAIRS = tuple(product(SITES, repeat=2))


def schedule(a, b):
    # The table is structural. Each policy or capacity can be relaxed separately.
    model = Sheaf.from_relations(
        dict.fromkeys(JOBS, SITES), [Relation("plan", JOBS, PAIRS)]
    )
    rules = [
        Assumption("together", "plan", (("A", "A"), ("B", "B")), sources=["policy"])
    ]
    coverage = []
    for site, count in zip(SITES, (a, b), strict=True):
        source = f"slots:{site}"
        coverage.append(Coverage("plan", source, "open" if count is None else "closed"))
        if count is not None:
            rules.append(
                Assumption(
                    f"capacity-{site}",
                    "plan",
                    (row for row in PAIRS if row.count(site) <= count),
                    sources=[source],
                )
            )
    return Problem(model, assumptions=rules, evidence=coverage)


class EvidenceTests(TestCase):
    def test_scheduling_cases(self):
        for a, b, feasibility, multiplicity in (
            (1, 1, "infeasible", "zero"),
            (2, 1, "feasible", "one"),
            (2, 2, "feasible", "multiple"),
            (1, None, "undetermined", "undetermined"),
        ):
            with self.subTest(a=a, b=b):
                problem = schedule(a, b)
                result = problem.solve(project=JOBS)
                self.assertEqual(result.feasibility, feasibility)
                self.assertEqual(result.multiplicity, multiplicity)
                self.assertEqual(result.computation, "complete")
                self.assertEqual(result.evidence, "open" if b is None else "closed")
                self.assertEqual(
                    result.forced,
                    dict.fromkeys(JOBS, "A") if multiplicity == "one" else {},
                )
                explanation = result.explain()
                self.assertEqual(explanation.witnesses, result.witnesses)
                self.assertTrue(all(problem.verify(w) for w in result.witnesses))
                if b is None:
                    self.assertEqual(
                        explanation.gaps, (Coverage("plan", "slots:B", "open"),)
                    )
                    self.assertFalse(explanation.conflicts)
                    self.assertFalse(result.witnesses)
                    self.assertEqual(result.nodes, 0)
                else:
                    self.assertFalse(explanation.gaps)
                    self.assertEqual(
                        explanation.sources, ("policy", "slots:A", "slots:B")
                    )
                self.assertEqual(problem.replay(result.to_json()), result)

    def test_gaps_apply_to_whole_connected_component_only(self):
        model = Sheaf.from_cells(
            {"reading": [1], "unit": ["kg"], "independent": [7]},
            {("reading", "unit"): {1: "kg"}},
        )
        gaps = [
            Coverage("reading", "balance", "open"),
            Coverage("unit", "manual", "incomparable", "different units"),
        ]
        result = Problem(model, evidence=reversed(gaps)).solve(
            project=["unit", "independent"]
        )
        self.assertEqual(result.evidence, "incomparable")
        self.assertEqual(result.explain().gaps, tuple(gaps))
        self.assertEqual(result.feasibility, "undetermined")
        self.assertFalse(result.witnesses)
        self.assertFalse(result.forced)
        independent, affected = result.components
        self.assertEqual(independent.evidence, "closed")
        self.assertEqual(independent.forced, {"independent": 7})
        self.assertEqual(affected.evidence, "incomparable")
        self.assertFalse(affected.forced)

    def test_missing_source_cannot_prove_shortage(self):
        model = Sheaf.from_cells({"absent": [], "empty": []}, {})
        problem = Problem(model, evidence=[Coverage("absent", "report", "open")])
        result = problem.solve()
        self.assertEqual(result.feasibility, "infeasible")
        self.assertEqual(result.components[0].feasibility, "undetermined")
        self.assertEqual(result.components[1].feasibility, "infeasible")
        (conflict,) = result.explain().conflicts
        self.assertEqual(conflict.cells, ("empty",))
        self.assertEqual(conflict.assumptions, ())
        self.assertTrue(conflict.minimal)

    def test_pins_are_fixed_and_mismatches_retain_citations(self):
        model = Sheaf.from_cells(
            {"a": [1, 2], "b": [1, 2]},
            {("a", "b"): {1: 1, 2: 2}},
            sources={("a", 1): ["table"]},
        )
        observed = Assignment(
            [Observation("a", 1, ["probe"]), Observation("b", 2, ["user"])]
        )
        problem = Problem(model, observed, assumptions=[Assumption("extra", "b", [1])])
        diagnosis = problem.solve().explain()
        self.assertEqual(diagnosis.conflicts[0].assumptions, ())
        self.assertEqual(diagnosis.mismatches, model.check(observed).mismatches)
        self.assertEqual(diagnosis.sources, ("probe", "table", "user"))
        self.assertEqual(problem.observed, observed)

    def test_assumptions_are_copied_and_checked_by_verify(self):
        model = Sheaf.from_cells({"x": [1, 2]}, {}, sources={("x", 2): ["row"]})
        allowed = [2, 2]
        rules = [Assumption("pick", "x", allowed)]
        coverage = [Coverage("x", "table", "closed")]
        problem = Problem(model, assumptions=rules, evidence=coverage)
        rules.clear()
        coverage.clear()
        allowed.clear()
        result = problem.solve()
        self.assertEqual(result.forced, {"x": 2})
        self.assertEqual(result.explain().sources, ("row", "table"))
        self.assertFalse(problem.verify(model.section(Assignment({"x": 1}))))
        self.assertTrue(problem.verify(result.witnesses[0]))

    def test_bad_evidence_and_rules(self):
        model = Sheaf.from_cells({"x": [1]}, {})
        for args in (
            ("x", "", "open"),
            ("x", "r", "unknown"),
            ("x", "r", "incomparable"),
            ("x", "r", "incomparable", " "),
        ):
            with self.assertRaises(ModelError):
                Coverage(*args)
        for items in (
            [Coverage("x", "s", "closed"), Coverage("x", "s", "open")],
            [Coverage("unknown", "s", "open")],
            ["bad"],
        ):
            with self.assertRaises(ModelError):
                Problem(model, evidence=items)
        for rules in (
            [Assumption("a", "x", [1])] * 2,
            [Assumption("a", "x", [2])],
            [Assumption("a", "y", [])],
            ["bad"],
        ):
            with self.assertRaises(ModelError):
                Problem(model, assumptions=rules)
        for allowed in ("wrong", [True], [(1.0,)]):
            with self.assertRaises(ModelError):
                Assumption("a", "x", allowed)


class DiagnosisTests(TestCase):
    def assert_minimal(self, model, conflict):
        self.assertIs(conflict.minimal, True)
        core = conflict.assumptions
        self.assertEqual(
            Problem(model, assumptions=core).solve().feasibility, "infeasible"
        )
        for rule in core:
            rest = [r for r in core if r != rule]
            relaxed = Problem(model, assumptions=rest)
            self.assertEqual(relaxed.solve().feasibility, "feasible")
            self.assertTrue(relaxed.verify(relaxed.solve().witnesses[0]))

    def test_each_of_the_three_scheduling_assumptions_is_necessary(self):
        problem = schedule(1, 1)
        result = problem.solve()
        diagnosis = result.explain()
        (conflict,) = diagnosis.conflicts
        self.assertEqual(conflict.assumptions, problem.assumptions)
        self.assertEqual(diagnosis.checks, 3)
        self.assert_minimal(problem.model, conflict)
        self.assertEqual(problem.solve(), result)

    def test_every_triple_of_subsets_of_a_three_value_stalk(self):
        values = (0, 1, 2)
        subsets = [s for n in range(4) for s in combinations(values, n)]
        model = Sheaf.from_cells({"x": values}, {})
        for domains in product(subsets, repeat=3):
            rules = [Assumption(str(i), "x", d) for i, d in enumerate(domains)]
            analysis = Problem(model, assumptions=reversed(rules)).solve()
            conflicts = analysis.explain().conflicts
            if set(values).intersection(*domains):
                self.assertFalse(conflicts)
            else:
                (conflict,) = conflicts
                self.assert_minimal(model, conflict)
                self.assertEqual(
                    Problem(model, assumptions=rules).solve().explain().conflicts,
                    conflicts,
                )

    def test_disconnected_conflicts_have_independent_proofs_and_shared_limits(self):
        model = Sheaf.from_cells({"x": [0, 1], "y": [0, 1]}, {})
        rules = [Assumption(f"{c}{v}", c, [v]) for c in ("x", "y") for v in (0, 1)]
        result = Problem(model, assumptions=rules).solve()
        full = result.explain()
        self.assertEqual(len(full.conflicts), 2)
        for conflict in full.conflicts:
            self.assert_minimal(model, conflict)
        partial = result.explain(limits=Limits(nodes=2))
        self.assertEqual(partial.computation, "limited")
        self.assertEqual(partial.nodes, 2)
        self.assertEqual(partial.checks, 2)
        self.assertTrue(partial.conflicts[0].minimal)
        self.assertIsNone(partial.conflicts[1].minimal)

    def test_interruption_preserves_last_proven_conflict(self):
        model = Sheaf.from_cells({"x": [0, 1]}, {})
        rules = [
            Assumption("a", "x", [0, 1]),
            Assumption("b", "x", [0]),
            Assumption("c", "x", [1]),
        ]
        problem = Problem(model, assumptions=rules)
        result = problem.solve()
        polls = iter([False, True])
        for diagnosis in (
            result.explain(limits=Limits(nodes=1)),
            result.explain(cancelled=lambda: next(polls)),
        ):
            (conflict,) = diagnosis.conflicts
            self.assertIsNone(conflict.minimal)
            self.assertEqual(conflict.assumptions, tuple(rules[1:]))
            self.assertEqual(diagnosis.checks, 1)
            self.assertEqual(
                Problem(model, assumptions=conflict.assumptions).solve().feasibility,
                "infeasible",
            )
        self.assertEqual(diagnosis.computation, "cancelled")
        self.assertFalse(problem.solve(limits=Limits(nodes=0)).explain().conflicts)
        self.assert_minimal(model, result.explain().conflicts[0])
