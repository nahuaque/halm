from dataclasses import FrozenInstanceError, replace
from fractions import Fraction
from itertools import combinations, product
from unittest import TestCase

from examples.inspections import checks, exhibition
from halm import (
    AllocatedSection,
    AllocationRelation,
    Assignment,
    Assumption,
    Coverage,
    Inspection,
    InspectionPlan,
    InspectionReport,
    Limits,
    ModelError,
    Problem,
    Relation,
    Sheaf,
)
from halm.flow import Allocation


def names(report):
    return [tuple(item.name for item in p.inspections) for p in report.plans]


def powerset(values):
    for size in range(len(values) + 1):
        yield from combinations(values, size)


def studio(capacities):
    jobs, sites = ("voice", "music"), ("left", "right")
    table = Relation("rooms", jobs, product(sites, repeat=2))
    model = Sheaf.from_relations(dict.fromkeys(jobs, sites), [table])
    rules = [Assumption("together", "rooms", [(s, s) for s in sites])]
    slots = Allocation(
        dict.fromkeys(jobs, 1),
        dict(zip(sites, capacities, strict=True)),
        product(jobs, sites),
        unit="hour",
    )
    return Problem(
        model,
        assumptions=rules,
        allocation=AllocationRelation(slots, when={arc: arc for arc in slots.eligible}),
    )


class InspectionTests(TestCase):
    def assert_withheld(self, report, status):
        self.assertEqual(report.status, status)
        self.assertIsNone(report.cost)
        self.assertEqual(report.plans, ())

    def assert_plans(self, original, report):
        self.assertIsInstance(report, InspectionReport)
        self.assertEqual(report.status, "optimal")
        self.assertTrue(report.plans)
        for plan in report.plans:
            self.assertIsInstance(plan, InspectionPlan)
            self.assertEqual(plan.cost, report.cost)
            self.assertEqual(plan.cost, sum(i.cost for i in plan.inspections))
            selected = {k for item in plan.inspections for k in item.assumptions}
            self.assertEqual({r.name for r in plan.relaxed}, selected)
            residual = replace(
                original,
                assumptions=tuple(
                    r for r in original.assumptions if r.name not in selected
                ),
            )
            self.assertEqual(plan.problem, residual)
            self.assertTrue(residual.verify(plan.witness))
            self.assertFalse(original.verify(plan.witness))
            self.assertEqual(residual.solve(project=()).feasibility, "feasible")
            for conflict in report.conflicts:
                self.assertIs(conflict.minimal, True)
                self.assertTrue(
                    selected.intersection(r.name for r in conflict.assumptions)
                )

    def test_follow_second_conflict_and_replay_without_changing_original(self):
        p = exhibition()
        original = p.solve()
        before = original.to_json()
        (first,) = original.explain().conflicts
        self.assertEqual(
            [r.name for r in first.assumptions], ["indoors", "reservation"]
        )
        report = original.plan_inspections(checks(3))
        self.assert_plans(p, report)
        self.assertEqual(report.analysis_version, original.version)
        self.assertEqual(names(report), [("Read loan terms",)])
        self.assertEqual(report.cost, 3)
        self.assertEqual(
            [tuple(r.name for r in c.assumptions) for c in report.conflicts],
            [("indoors", "reservation"), ("ceiling", "door", "indoors")],
        )
        self.assertEqual((report.candidates, report.solves), (3, 2))
        (plan,) = report.plans
        self.assertEqual(plan.relaxed[0].sources, ("loan-terms",))
        self.assertEqual(plan.witness.values, {"room": "courtyard"})
        self.assertEqual(original.to_json(), before)
        self.assertEqual(p.replay(before).plan_inspections(reversed(checks(3))), report)
        self.assertEqual(
            original.plan_inspections(checks(3), max_candidates=3).plans, report.plans
        )
        self.assert_withheld(original.plan_inspections([checks(3)[-1]]), "uncovered")

    def test_ties_of_different_sizes_and_distinct_checks_of_the_same_rule(self):
        p = exhibition()
        a = p.solve(project=())
        items = [*checks(4), Inspection("Call lender", "indoors", cost=4)]
        report = a.plan_inspections(items, limits=Limits(examples=1))
        self.assert_plans(p, report)
        self.assertEqual(report.cost, 4)
        self.assertEqual(
            names(report),
            [
                ("Call lender",),
                ("Check calendar", "Measure ceiling"),
                ("Check calendar", "Measure door"),
                ("Read loan terms",),
            ],
        )
        for n in range(1, report.candidates):
            partial = a.plan_inspections(items, max_candidates=n)
            self.assert_withheld(partial, "candidate_limit")
            self.assertEqual(partial.candidates, n)
        self.assertEqual(
            a.plan_inspections(items, max_candidates=report.candidates).plans,
            report.plans,
        )

    def test_check_spanning_two_components_is_paid_once(self):
        model = Sheaf.from_cells(dict.fromkeys("xy", (0, 1)), {})
        rules = [Assumption(f"{k}{i}", k, [i]) for k in "xy" for i in (0, 1)]
        p = Problem(model, assumptions=rules)
        options = [Inspection(r.name, r.name, cost=1) for r in rules]
        report = p.solve().plan_inspections(
            [*options, Inspection("shared", ["x0", "y1"], cost=Fraction(3, 2))]
        )
        self.assert_plans(p, report)
        self.assertEqual(report.cost, Fraction(3, 2))
        self.assertEqual(names(report), [("shared",)])
        self.assertEqual(report.plans[0].witness.values, {"x": 1, "y": 0})
        self.assertEqual(len(report.conflicts), 2)
        self.assertLess(report.solves, report.candidates - 1)
        self.assertEqual(len(p.solve().plan_inspections(options).plans), 4)

    def test_only_conflicts_needed_to_certify_the_optimum_are_required(self):
        # Either indoor clearance can be reviewed along with the calendar.
        # A cheaper loan review can win before the second conflict is found.
        result = exhibition().solve()
        fast = result.plan_inspections(checks(1))
        self.assertEqual(len(fast.conflicts), 1)
        self.assertEqual(names(fast), [("Read loan terms",)])
        self.assertEqual(fast.candidates, 2)
        for report in (fast, result.plan_inspections(checks(4))):
            # Every set at or below the optimum either wins or misses a
            # conflict that the report actually identifies.
            covering = []
            for subset in powerset(report.inspections):
                if sum(item.cost for item in subset) > report.cost:
                    continue
                relaxed = {key for item in subset for key in item.assumptions}
                if all(
                    any(r.name in relaxed for r in c.assumptions)
                    for c in report.conflicts
                ):
                    covering.append(tuple(item.name for item in subset))
            self.assertEqual(sorted(covering), names(report))

    def test_fixed_pins_and_irrelevant_inspections(self):
        model = Sheaf.from_cells(dict.fromkeys("xy", (0, 1)), {})
        observed = Assignment({"x": 1})
        problem = Problem(
            model,
            observed,
            assumptions=[Assumption("rule", "x", [0]), Assumption("other", "y", [1])],
        )
        option = Inspection("check", "rule", cost=1)
        self.assert_withheld(problem.solve().plan_inspections([]), "uncovered")
        self.assert_withheld(
            problem.solve().plan_inspections([Inspection("other", "other", cost=1)]),
            "uncovered",
        )
        good = problem.solve().plan_inspections([option])
        self.assert_plans(problem, good)
        self.assertEqual(good.plans[0].witness.values, {"x": 1, "y": 1})
        self.assert_withheld(
            Problem(model, observed).solve().plan_inspections([]), "already_feasible"
        )

    def test_incomplete_original_evidence_unpriced_and_unverified_analyses(self):
        p = exhibition()
        self.assert_withheld(
            p.solve(limits=Limits(nodes=0)).plan_inspections(checks(3)), "limited"
        )
        self.assert_withheld(
            p.solve(cancelled=lambda: True).plan_inspections(checks(3)), "cancelled"
        )
        self.assert_withheld(
            p.solve().plan_inspections(
                [*checks(3), Inspection("other", "indoors", cost=None)]
            ),
            "unpriced",
        )
        for status in ("open", "incomparable"):
            evidence = [Coverage("room", "floor-plan", status, "incomplete")]
            self.assert_withheld(
                replace(p, evidence=evidence).solve().plan_inspections(checks(3)),
                status,
            )
        with self.assertRaises(ModelError):
            replace(p.solve(), feasibility="feasible").plan_inspections(checks(3))

    def test_flow_witness_and_fixed_shortage(self):
        option = Inspection("read policy", "together", cost=1)
        p = studio((1, 1))
        report = p.solve().plan_inspections([option])
        self.assert_plans(p, report)
        self.assertIsInstance(report.plans[0].witness, AllocatedSection)
        self.assertEqual(sum(report.plans[0].witness.allocation.values()), 2)
        fixed = studio((1, 0)).solve().plan_inspections([option])
        self.assert_withheld(fixed, "fixed_conflict")
        self.assertFalse(fixed.conflicts[0].assumptions)
        self.assert_withheld(
            studio((None, 1)).solve().plan_inspections([option]), "open"
        )

    def test_all_work_limits_and_cancellation_during_diagnosis_and_residual_checks(
        self,
    ):
        result = studio((1, 1)).solve()
        options = [Inspection(name, "together", cost=1) for name in ("a", "b")]
        polls = []
        complete = result.plan_inspections(options, cancelled=lambda: polls.append(1))
        self.assertEqual(len(complete.plans), 2)
        self.assertEqual((complete.checks, complete.solves), (1, 2))
        partial = result.plan_inspections(options, max_candidates=2)
        self.assertEqual(partial.solves, 1)
        self.assert_withheld(partial, "candidate_limit")
        for key in ("nodes", "revisions", "flow_calls", "flow_searches"):
            limit = getattr(complete, key)
            self.assertGreater(limit, 0)
            for n in range(limit):
                short = result.plan_inspections(options, limits=Limits(**{key: n}))
                self.assert_withheld(short, "limited")
                self.assertEqual(getattr(short, key), n)
            exact = result.plan_inspections(options, limits=Limits(**{key: limit}))
            self.assertEqual(exact.plans, complete.plans)
        for n in range(len(polls)):
            stop = iter([False] * n + [True])
            self.assert_withheld(
                result.plan_inspections(options, cancelled=stop.__next__), "cancelled"
            )

    def test_catalogue_validation_and_immutability(self):
        p = exhibition().solve()
        for bad in (0, -1, True, 0.5, Fraction(-1, 2), "1"):
            with self.assertRaises(ModelError):
                Inspection("check", "door", cost=bad)
        for rules in ("", [], ["door", "door"], ["door", False], None):
            with self.assertRaises(ModelError):
                Inspection("check", rules, cost=1)
        source = ["door", "ceiling"]
        item = Inspection("measure", source, cost=1)
        source.clear()
        self.assertEqual(item.assumptions, ("ceiling", "door"))
        with self.assertRaises(FrozenInstanceError):
            item.name = "other"
        for catalogue in ([item, item], [Inspection("bad", "absent", cost=2)], ["bad"]):
            with self.assertRaises(ModelError):
                p.plan_inspections(catalogue)
        for n in (False, 1.5, 0, -1):
            with self.assertRaises(ModelError):
                p.plan_inspections([item], max_candidates=n)
        with self.assertRaises(ModelError):
            p.plan_inspections([item], limits=1)

    def test_all_triples_of_restrictions_against_exhaustive_inspection_subsets(self):
        # The oracle tests each possible value against the remaining sets.
        # It never invokes Halm to check feasibility, costs or tie membership.
        values = (0, 1, 2)
        model = Sheaf.from_cells({"x": values}, {})
        for domains in product(tuple(powerset(values)), repeat=3):
            rules = [Assumption(k, "x", d) for k, d in zip("abc", domains, strict=True)]
            result = Problem(model, assumptions=rules).solve(project=())
            for prices in ((1, 1, 1, 2), (2, 1, 2, 1), (None, 2, 1, None)):
                options = [
                    Inspection(name, tuple(name), cost=price)
                    for name, price in zip(("a", "b", "c", "ac"), prices, strict=True)
                    if price is not None
                ]
                feasible = {}
                for subset in powerset(options):
                    selected = tuple(action.name for action in subset)
                    omit = set("".join(selected))
                    allowed = [
                        v for k, v in zip("abc", domains, strict=True) if k not in omit
                    ]
                    if any(all(x in d for d in allowed) for x in values):
                        feasible[selected] = sum(item.cost for item in subset)
                report = result.plan_inspections(options)
                if () in feasible:
                    self.assert_withheld(report, "already_feasible")
                elif not feasible:
                    self.assert_withheld(report, "uncovered")
                else:
                    minimum = min(feasible.values())
                    self.assertEqual(report.cost, minimum)
                    self.assertEqual(
                        names(report),
                        sorted(
                            tuple(sorted(s))
                            for s, c in feasible.items()
                            if c == minimum
                        ),
                    )
                    for plan in report.plans:
                        self.assertTrue(plan.problem.verify(plan.witness))
