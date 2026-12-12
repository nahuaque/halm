import json
from dataclasses import replace
from fractions import Fraction
from itertools import combinations, product
from unittest import TestCase

from halm import (
    AllocatedSection,
    AllocationRelation,
    Assignment,
    Assumption,
    Coverage,
    Limits,
    ModelError,
    Problem,
    Sheaf,
)
from halm.finite import Relation
from halm.flow import Allocation

JOBS = ("first", "second")
SITES = ("A", "B")
ARCS = tuple(product(JOBS, SITES))
PAIRS = tuple(product(SITES, repeat=2))
SAME = (("A", "A"), ("B", "B"))


def scheduling(a, b, *, together=True):
    model = Sheaf.from_relations(
        dict.fromkeys(JOBS, SITES), [Relation("plan", JOBS, PAIRS)]
    )
    policy = Assumption("together", "plan", SAME, sources=["rule"])
    slots = Allocation(dict.fromkeys(JOBS, 1), {"A": a, "B": b}, ARCS, unit="slot")
    return Problem(
        model,
        assumptions=[policy] if together else [],
        allocation=AllocationRelation(slots, when={arc: arc for arc in ARCS}),
    )


class CompositionTests(TestCase):
    def test_scheduling_against_an_explicit_capacity_table(self):
        for a, b in product(range(3), repeat=2):
            for together in (False, True):
                with self.subTest(a=a, b=b, together=together):
                    problem = scheduling(a, b, together=together)
                    result = problem.solve(project=JOBS)
                    rows = [p for p in PAIRS if p.count("A") <= a and p.count("B") <= b]
                    explicit = Sheaf.from_relations(
                        dict.fromkeys(JOBS, SITES),
                        [
                            Relation("locations", JOBS, SAME if together else PAIRS),
                            Relation("availability", JOBS, rows),
                        ],
                    )
                    oracle = Problem(explicit).solve(project=JOBS)
                    self.assertEqual(result.feasibility, oracle.feasibility)
                    self.assertEqual(result.multiplicity, oracle.multiplicity)
                    self.assertEqual(result.forced, oracle.forced)
                    for w in result.witnesses:
                        self.assertIsInstance(w, AllocatedSection)
                        self.assertTrue(problem.verify(w))
                        self.assertTrue(
                            problem.allocation.bind(w.values).verify(w.allocation)
                        )
                        self.assertIn(w.values["plan"], rows)
                        self.assertEqual(sum(w.allocation.values()), 2)
                    for failure in result.explain().cuts:
                        self.assertTrue(problem.allocation.verify_cut(failure))

    def test_joint_shortages_and_relaxation(self):
        problem = scheduling(1, 1)
        result = problem.solve(project=JOBS)
        self.assertEqual(result.feasibility, "infeasible")
        explanation = result.explain()
        (conflict,) = explanation.conflicts
        self.assertTrue(conflict.minimal)
        self.assertEqual(conflict.assumptions, problem.assumptions)
        self.assertGreater(explanation.flow_calls, 0)
        self.assertEqual(
            [tuple(c.choices.values()) for c in explanation.cuts], list(SAME)
        )
        for failure in explanation.cuts:
            self.assertEqual(failure.cut.shortfall, 1)
            forged = replace(failure, choices={"first": "A", "second": "B"})
            self.assertFalse(problem.allocation.verify_cut(forged))
        relaxed = replace(problem, assumptions=()).solve(project=JOBS)
        self.assertEqual(
            {tuple(row.values()) for row in relaxed.answers}, {("A", "B"), ("B", "A")}
        )
        self.assertEqual(relaxed.multiplicity, "multiple")
        limited = result.explain(limits=Limits(flow_calls=0))
        self.assertEqual(limited.computation, "limited")
        self.assertIsNone(limited.conflicts[0].minimal)
        self.assertEqual(limited.conflicts[0].assumptions, problem.assumptions)

    def test_two_independent_rules_compete_for_the_same_resource(self):
        # Each pair can choose A in isolation, but four jobs cannot share three slots.
        pairs = ("left", "right")
        jobs = ("l1", "l2", "r1", "r2")
        model = Sheaf.from_cells(dict.fromkeys(pairs, SITES), {})
        slots = Allocation(
            dict.fromkeys(jobs, 1), {"A": 3, "B": 1}, product(jobs, SITES), unit="slot"
        )
        when = {
            (job, site): ("left" if job.startswith("l") else "right", site)
            for job, site in slots.eligible
        }
        result = Problem(model, allocation=AllocationRelation(slots, when=when)).solve()
        self.assertEqual(len(result.components), 1)
        self.assertEqual(result.feasibility, "infeasible")
        balanced = replace(slots, capacities={"A": 2, "B": 2})
        problem = Problem(model, allocation=AllocationRelation(balanced, when=when))
        result = problem.solve()
        self.assertEqual(
            {tuple(w.values[c] for c in pairs) for w in result.witnesses},
            {("A", "B"), ("B", "A")},
        )
        self.assertTrue(all(problem.verify(w) for w in result.witnesses))

    def test_a_partial_cut_prunes_all_remaining_choices(self):
        jobs = tuple(f"job-{i}" for i in range(32))
        model = Sheaf.from_cells(dict.fromkeys(jobs, SITES), {})
        slots = Allocation(
            dict.fromkeys(jobs, 1),
            {"A": 15, "B": 16},
            product(jobs, SITES),
            unit="slot",
        )
        relation = AllocationRelation(slots, when={arc: arc for arc in slots.eligible})
        result = Problem(model, allocation=relation).solve(
            limits=Limits(nodes=1, flow_calls=1)
        )
        self.assertEqual(result.computation, "complete")
        self.assertEqual(result.feasibility, "infeasible")
        (failure,) = result.explain().cuts
        self.assertEqual(failure.choices, {})
        self.assertEqual(failure.cut.shortfall, 1)
        self.assertTrue(relation.verify_cut(failure))

    def test_many_jobs_share_one_pool_without_enumerating_allocations(self):
        jobs = tuple(f"job-{i:03d}" for i in range(100))
        model = Sheaf.from_cells(dict.fromkeys(jobs, SITES), {})
        slots = Allocation(
            dict.fromkeys(jobs, 1),
            {"A": 50, "B": 50},
            product(jobs, SITES),
            unit="slot",
        )
        relation = AllocationRelation(slots, when={arc: arc for arc in slots.eligible})
        problem = Problem(model, allocation=relation)
        result = problem.solve(limits=Limits(flow_calls=200, flow_searches=20_000))
        self.assertEqual(result.computation, "complete")
        self.assertEqual(result.multiplicity, "multiple")
        self.assertFalse(result.forced)
        first, second = result.witnesses
        self.assertTrue(all(first.values[c] != second.values[c] for c in jobs))
        self.assertTrue(all(problem.verify(w) for w in result.witnesses))

    def test_an_optimistic_split_cannot_be_a_complete_witness(self):
        # A two-unit job can split in the relaxed graph. The selected site
        # must take both units in every complete binding.
        model = Sheaf.from_cells({"site": SITES}, {})
        base = Allocation(
            {"job": 2}, {"A": 1, "B": 1}, [("job", s) for s in SITES], unit="slot"
        )
        relation = AllocationRelation(
            base, when={a: ("site", a[1]) for a in base.eligible}
        )
        self.assertEqual(base.solve().feasibility, "feasible")
        problem = Problem(model, allocation=relation)
        self.assertEqual(problem.solve().feasibility, "infeasible")
        self.assertFalse(problem.verify(model.section(Assignment({"site": "A"}))))
        with self.assertRaises(ModelError):
            AllocatedSection(
                model, Assignment({"site": "A"}), relation, base.solve().witness
            )

    def test_unguarded_demands_consume_capacity_and_positive_pins_force_choices(self):
        model = Sheaf.from_cells({"site": SITES}, {})
        base = Allocation(
            {"job": 1, "reserved": 1},
            {"A": 1, "B": 1},
            [("job", "A"), ("job", "B"), ("reserved", "A")],
            unit="slot",
        )
        when = {("job", s): ("site", s) for s in SITES}
        problem = Problem(model, allocation=AllocationRelation(base, when=when))
        self.assertEqual(problem.solve().forced, {"site": "B"})
        pinned = replace(base, capacities={"A": 2, "B": 1}, fixed={("job", "A"): 1})
        problem = Problem(model, allocation=AllocationRelation(pinned, when=when))
        self.assertEqual(problem.solve().forced, {"site": "A"})
        self.assertEqual(
            replace(problem, observed=Assignment({"site": "B"})).solve().multiplicity,
            "zero",
        )
        with self.assertRaises(ModelError):
            problem.allocation.bind({"site": "B"})

    def test_projection_and_rational_flow_ambiguity_are_separate(self):
        model = Sheaf.from_cells({"site": SITES, "unused": (0, 1)}, {})
        third = Fraction(1, 3)
        base = Allocation(
            {"job": third},
            {"x": third, "y": third},
            [("job", "x"), ("job", "y")],
            unit="hour",
            mode="rational",
        )
        relation = AllocationRelation(
            base, when={a: ("site", "A") for a in base.eligible}
        )
        self.assertEqual(relation.bind({"site": "A"}).solve().multiplicity, "multiple")
        problem = Problem(model, allocation=relation)
        result = problem.solve(project=["site"])
        self.assertEqual(result.multiplicity, "one")
        self.assertEqual(result.forced, {"site": "A"})
        self.assertEqual(sum(result.witnesses[0].allocation.values()), third)
        full = problem.solve()
        self.assertEqual(full.multiplicity, "multiple")
        self.assertTrue(all(problem.verify(w) for w in full.witnesses))
        self.assertEqual(problem.replay(result.to_json()), result)

    def test_missing_and_incomparable_evidence_stay_local(self):
        problem = scheduling(1, None)
        result = problem.solve()
        self.assertEqual(result.evidence, "open")
        self.assertEqual(result.feasibility, "undetermined")
        self.assertEqual(result.explain().missing, ("B",))
        self.assertEqual(result.flow_calls, 0)
        self.assertFalse(result.explain().cuts)
        self.assertFalse(result.forced)
        self.assertEqual(problem.replay(result.to_json()), result)
        gap = Coverage("B", "roster", "incomparable", "next period")
        base = Allocation(
            {"a": 1, "b": 1},
            {"A": 1, "B": 1},
            [("a", "A"), ("b", "B")],
            unit="slot",
            evidence=[gap, Coverage("A", "current", "closed")],
        )
        model = Sheaf.from_cells({"a": SITES, "b": SITES}, {})
        problem = Problem(
            model,
            allocation=AllocationRelation(base, when={a: a for a in base.eligible}),
        )
        result = problem.solve()
        self.assertEqual(result.evidence, "incomparable")
        self.assertEqual(result.explain().gaps, (gap,))
        self.assertEqual(result.explain().sources, ("current",))
        self.assertEqual(result.components[0].forced, {"a": "A"})
        self.assertFalse(result.witnesses)

    def test_join_component_allocations_for_each_retained_alternative(self):
        model = Sheaf.from_cells({"one": SITES, "two": SITES}, {})
        base = Allocation(
            {"a": 1, "b": 1, "always": 1},
            {"x": 1, "y": 1, "z": 1, "w": 1, "free": 1},
            [("a", "x"), ("a", "y"), ("b", "z"), ("b", "w"), ("always", "free")],
            unit="slot",
        )
        relation = AllocationRelation(
            base,
            when={
                ("a", "x"): ("one", "A"),
                ("a", "y"): ("one", "B"),
                ("b", "z"): ("two", "A"),
                ("b", "w"): ("two", "B"),
            },
        )
        problem = Problem(model, allocation=relation)
        limits = Limits(examples=3)
        result = problem.solve(limits=limits)
        self.assertEqual(len(result.components), 3)
        self.assertEqual(len(result.witnesses), 3)
        for w in result.witnesses:
            self.assertTrue(problem.verify(w))
            self.assertEqual(w.allocation["always", "free"], 1)
        self.assertEqual(problem.replay(result.to_json(), limits=limits), result)
        self.assertEqual(
            result.flow_calls, sum(c.flow_calls for c in result.components)
        )
        self.assertEqual(
            result.flow_searches, sum(c.flow_searches for c in result.components)
        )

    def test_invalid_conditions_and_copied_inputs(self):
        problem = scheduling(2, 2)
        base = problem.allocation.base
        for condition in (("bad", "A"), ("first", "other"), ("first", True), "first"):
            with self.assertRaises(ModelError):
                Problem(
                    problem.model,
                    allocation=AllocationRelation(base, when={ARCS[0]: condition}),
                )
        with self.assertRaises(ModelError):
            AllocationRelation(base, when={("second", "outside"): ("first", "A")})
        with self.assertRaises(ModelError):
            problem.allocation.bind({"first": "A"})
        when = dict(problem.allocation.when)
        relation = AllocationRelation(base, when=when)
        when.clear()
        self.assertEqual(relation, problem.allocation)
        with self.assertRaises(TypeError):
            relation.when[ARCS[0]] = ("second", "A")
        with self.assertRaises(TypeError):
            problem.solve().witnesses[0].allocation[ARCS[0]] = 0


class ComposedSearchTests(TestCase):
    def test_small_compositions_match_all_finite_tuples(self):
        subsets = [s for n in range(5) for s in combinations(PAIRS, n)]
        for a, b in product(range(3), repeat=2):
            base = scheduling(a, b, together=False)
            for rows in subsets:
                problem = replace(
                    base, assumptions=[Assumption("allowed", "plan", rows)]
                )
                feasible = [
                    row for row in rows if row.count("A") <= a and row.count("B") <= b
                ]
                for project in ((), JOBS, JOBS[:1]):
                    answers = {row[: len(project)] for row in feasible}
                    result = problem.solve(project=project)
                    self.assertEqual(result.computation, "complete")
                    self.assertEqual(
                        result.multiplicity,
                        ("zero", "one", "multiple")[min(2, len(answers))],
                    )
                    self.assertEqual(
                        result.forced,
                        {
                            c: feasible[0][i]
                            for i, c in enumerate(project)
                            if len({r[i] for r in feasible}) == 1
                        },
                    )
                    self.assertTrue(
                        all(
                            w.values["plan"] in feasible and problem.verify(w)
                            for w in result.witnesses
                        )
                    )

    def test_flow_limits_and_cancelled_traversals_replay(self):
        problem = scheduling(2, 2)
        full = problem.solve()
        for limits in (Limits(flow_calls=0), Limits(flow_searches=1)):
            result = problem.solve(limits=limits)
            self.assertEqual(result.feasibility, "undetermined")
            self.assertFalse(result.explain().cuts)
            self.assertEqual(result.computation, "limited")
            self.assertEqual(problem.replay(result.to_json()), result)
        short = problem.solve(limits=Limits(flow_calls=full.flow_calls - 1))
        self.assertEqual(short.feasibility, "feasible")
        self.assertEqual(short.multiplicity, "undetermined")
        self.assertFalse(short.forced)
        self.assertEqual(problem.replay(short.to_json()), short)
        for i in range(200):
            polls = iter([False] * i + [True])
            result = problem.solve(cancelled=polls.__next__)
            self.assertEqual(problem.replay(result.to_json()), result)
            if result.computation == "complete":
                break
            self.assertEqual(result.computation, "cancelled")
            self.assertEqual(result.cancel_after, i)
        else:
            self.fail("Search did not finish")
        for kwargs in ({"flow_calls": True}, {"flow_searches": -1}):
            with self.assertRaises(ModelError):
                Limits(**kwargs)

    def test_composed_records_reject_changed_links_evidence_and_witnesses(self):
        problem = scheduling(2, 1)
        result = problem.solve()
        record = result.to_json()
        self.assertEqual(problem.replay(record), result)
        changed = scheduling(2, 2)
        self.assertNotEqual(
            changed.solve().digests["evidence"], result.digests["evidence"]
        )
        self.assertEqual(changed.solve().digests["model"], result.digests["model"])
        conditions = dict(problem.allocation.when)
        conditions[ARCS[0]] = ("second", "A")
        other = replace(
            problem,
            allocation=AllocationRelation(problem.allocation.base, when=conditions),
        )
        self.assertNotEqual(other.solve().digests["model"], result.digests["model"])
        for mismatch in (changed, other, replace(problem, allocation=None)):
            with self.assertRaises(ModelError):
                mismatch.replay(record)
        data = json.loads(record)
        data["result"]["allocations"][0][0][1] = [99, 1]
        with self.assertRaises(ModelError):
            problem.replay(json.dumps(data))
        data = json.loads(record)
        data["result"]["components"][0]["cuts"][0]["available"] = [99, 1]
        with self.assertRaises(ModelError):
            problem.replay(json.dumps(data))
        with self.assertRaises(ModelError):
            problem.replay(record, limits=Limits(flow_calls=1))
