from collections import Counter
from dataclasses import replace
from fractions import Fraction
from itertools import product
from unittest import TestCase

from examples.print_run import print_run
from halm import (
    AllocatedSection,
    AllocationRelation,
    Assignment,
    Assumption,
    Coverage,
    Inspection,
    Limits,
    ModelError,
    Problem,
    Question,
    Relation,
    Sheaf,
)
from halm.flow import Allocation


def machine(load, supply):
    graph = Allocation({"run": None}, {"power": None}, [("run", "power")], unit="W")
    relation = AllocationRelation(
        graph, quantities={"run": ("mode", load), "power": ("mode", supply)}
    )
    return Problem(Sheaf.from_cells({"mode": load.keys()}, {}), allocation=relation)


class QuantityTests(TestCase):
    def test_shared_conversion_and_conditional_stock_with_hidden_carton(self):
        p = print_run()
        report = p.completions(project=["copies", "paper"])
        (row,) = report.completions
        self.assertEqual(
            {(a["copies"], a["paper"]) for a in row.answers},
            {(80, "gloss"), (120, "gloss"), (80, "recycled")},
        )
        result = p.solve(project=report.project, limits=Limits(examples=1))
        self.assertEqual(result.evidence, "closed")
        self.assertEqual(result.explain().missing, ())
        self.assertEqual(len(result.witnesses), 1)
        rank = result.rank_questions([Question("count", "copies")])
        self.assertEqual(rank.answer_count, 3)
        self.assertEqual(rank.best[0].counts, {80: 2, 120: 1})
        order = replace(p, observed=Assignment({"copies": 120}))
        confirmed = order.solve()
        self.assertEqual(
            confirmed.forced, {"copies": 120, "paper": "gloss", "carton": "large"}
        )
        (witness,) = confirmed.witnesses
        self.assertTrue(p.verify(witness))
        self.assertEqual(witness.allocation["map", "gloss"], 60)
        self.assertEqual(witness.allocation["ticket", "gloss"], 60)
        for change in ({"copies": 80}, {"paper": "recycled"}, {"carton": "regular"}):
            other = p.model.section(Assignment({**witness.values, **change}))
            with self.assertRaises(ModelError):
                AllocatedSection(
                    p.model, other.assignment, p.allocation, witness.allocation
                )

    def test_optimistic_bound_can_prune_or_require_further_choices(self):
        blocked = machine({0: 4, 1: 7}, {0: 1, 1: 3})
        root = blocked.solve(limits=Limits(nodes=1))
        self.assertEqual(root.feasibility, "infeasible")
        self.assertEqual(root.flow_calls, 1)
        (cut,) = root.explain().cuts
        self.assertEqual(cut.choices, {})
        self.assertEqual(cut.cut.shortfall, 1)
        self.assertTrue(blocked.allocation.verify_cut(cut))

        # Min demand and max supply fit together only in the relaxation.
        coupled = machine({0: 2, 1: 4}, {0: 1, 1: 3})
        result = coupled.solve()
        self.assertEqual(result.feasibility, "infeasible")
        self.assertEqual(result.nodes, 3)
        failures = result.explain().cuts
        self.assertEqual([f.choices["mode"] for f in failures], [0, 1])
        for failure in failures:
            self.assertTrue(coupled.allocation.verify_cut(failure))
            for bad in (
                {},
                {"mode": 2},
                {"mode": True},
                {"mode": 1 - failure.choices["mode"]},
            ):
                self.assertFalse(
                    coupled.allocation.verify_cut(replace(failure, choices=bad))
                )
        partial = coupled.solve(limits=Limits(nodes=1))
        self.assertEqual(partial.feasibility, "undetermined")
        self.assertFalse(partial.witnesses or partial.explain().cuts)

    def test_reuse_requires_the_right_demand_and_enough_capacity(self):
        p = machine({0: 1, 1: 2, 2: 1, 3: 0}, {0: 3, 1: 2, 2: 0, 3: 0})
        r = p.completions(project=["mode"], limits=Limits(examples=4))
        (row,) = r.completions
        self.assertEqual([a["mode"] for a in row.answers], [0, 1, 3])
        self.assertEqual(
            [w.allocation["run", "power"] for w in row.witnesses], [1, 2, 0]
        )
        self.assertTrue(all(p.verify(w) for w in row.witnesses))
        # Capacity can decrease without invalidating the cached flow.
        spare = machine({0: 1, 1: 1}, {0: 1, 1: 5})
        result = spare.solve(limits=Limits(flow_calls=1))
        self.assertEqual(result.multiplicity, "multiple")
        self.assertEqual(result.flow_calls, 1)

    def test_relation_rows_can_drive_rational_conversions(self):
        pairs = (("long", 1), ("short", 2))
        model = Sheaf.from_relations(
            {"task": ("short", "long"), "count": (1, 2)},
            [Relation("batch", ("task", "count"), pairs)],
        )
        pool = Allocation(
            {"hours": None},
            {"a": 1, "b": Fraction(1, 2)},
            [("hours", "a"), ("hours", "b")],
            unit="h",
            mode="rational",
        )
        rates = {pairs[0]: Fraction(3, 2), pairs[1]: 2}
        link = AllocationRelation(pool, quantities={"hours": ("batch", rates)})
        p = Problem(model, allocation=link)
        result = p.solve(project=["task"])
        self.assertEqual(result.forced, {"task": "long"})
        (witness,) = result.witnesses
        self.assertEqual(witness.allocation["hours", "b"], Fraction(1, 2))
        self.assertTrue(link.bind(witness.values).verify(witness.allocation))
        self.assertEqual(p.replay(result.to_json()), result)
        self.assertTrue(link.verify_cut(result.explain().cuts[0]))

    def test_fixed_commitments_restrict_both_ends(self):
        pool = Allocation(
            {"show": None},
            {"a": None, "b": 1},
            [("show", "a"), ("show", "b")],
            unit="h",
            fixed={("show", "a"): 1, ("show", "b"): 1},
        )
        link = AllocationRelation(
            pool,
            quantities={
                "show": ("hours", {1: 1, 2: 2}),
                "a": ("shift", {"off": 0, "on": 1}),
            },
        )
        model = Sheaf.from_cells({"hours": (1, 2), "shift": ("off", "on")}, {})
        p = Problem(model, allocation=link)
        result = p.solve()
        self.assertEqual(result.forced, {"hours": 2, "shift": "on"})
        self.assertTrue(p.verify(result.witnesses[0]))
        for bad in ({"hours": 1, "shift": "on"}, {"hours": 2, "shift": "off"}):
            with self.assertRaises(ModelError):
                link.bind(bad)
            pinned = replace(p, observed=Assignment(bad)).solve()
            self.assertEqual(pinned.feasibility, "infeasible")
            self.assertEqual(pinned.flow_calls, 0)

    def test_gaps_and_bounded_evidence_keep_the_original_links(self):
        base = Allocation({"job": None}, {"room": None}, [("job", "room")], unit="h")
        link = AllocationRelation(base, quantities={"job": ("length", {1: 1, 2: 2})})
        p = Problem(Sheaf.from_cells({"length": (1, 2)}, {}), allocation=link)
        self.assertEqual(p.solve().explain().missing, ("room",))
        self.assertEqual(p.completions().status, "open")
        with self.assertRaises(ModelError):
            p.completions(quantities={"job": [1], "room": [2]})
        report = p.completions(quantities={"room": [1, 2]}, project=["length"])
        self.assertEqual(report.feasibility, "all")
        self.assertEqual(report.common_answers, ({"length": 1},))
        self.assertEqual([len(c.answers) for c in report.completions], [1, 2])
        for row in report.completions:
            self.assertEqual(row.problem.allocation.quantities, link.quantities)
            self.assertTrue(all(row.problem.verify(w) for w in row.witnesses))
        for status in ("open", "incomparable"):
            evidence = [Coverage("job", "spec", status, "unconfirmed")]
            pool = replace(base, capacities={"room": 3}, evidence=evidence)
            pending = replace(p, allocation=replace(link, base=pool))
            self.assertEqual(pending.solve().evidence, status)
            self.assertEqual(pending.solve().explain().gaps, tuple(evidence))
            self.assertEqual(pending.completions().status, status)

    def test_controls_join_pools_without_duplicating_or_leaking_capacity(self):
        pool = Allocation(
            {"a": None, "b": None},
            {"r": 1, "s": 1},
            [("a", "r"), ("b", "s")],
            unit="slot",
        )
        link = AllocationRelation(
            pool, quantities={"a": ("mode", {0: 1, 1: 2}), "b": ("mode", {0: 2, 1: 1})}
        )
        p = Problem(Sheaf.from_cells({"mode": (0, 1)}, {}), allocation=link)
        result = p.solve()
        self.assertEqual(len(result.components), 1)
        self.assertEqual(result.feasibility, "infeasible")
        self.assertEqual(len(result.explain().cuts), 2)
        for failure in result.explain().cuts:
            self.assertTrue(link.verify_cut(failure))
        # One pool is now missing its supply. Its shared choice stays open too.
        partial = replace(pool, capacities={"r": 1, "s": None})
        self.assertEqual(
            replace(p, allocation=replace(link, base=partial)).solve().evidence, "open"
        )

    def test_component_reuse_and_typed_replay_inputs(self):
        pool = Allocation(
            {"a": None, "b": None},
            {"r": 1, "s": 1},
            [("a", "r"), ("b", "s")],
            unit="slot",
        )
        rules = {"a": ("x", {1: 1, "1": 2}), "b": ("y", {1: 1, "1": 2})}
        link = AllocationRelation(pool, quantities=rules)
        model = Sheaf.from_cells(dict.fromkeys("xy", (1, "1")), {})
        p = Problem(model, allocation=link)
        before = p.solve()
        record = before.to_json()
        self.assertEqual(before.forced, {"x": 1, "y": 1})
        reordered = replace(
            link, quantities={"b": rules["b"], "a": ("x", {"1": 2, 1: 1})}
        )
        self.assertEqual(replace(p, allocation=reordered).solve().to_json(), record)
        changed = replace(link, quantities={**rules, "a": ("x", {1: 2, "1": 1})})
        new = replace(p, allocation=changed)
        after = new.solve(reuse=before)
        self.assertEqual(after.to_json(), new.solve().to_json())
        self.assertEqual(
            [after.components[i].cells for i in after.reused_indices], [("y",)]
        )
        diff = before.compare(after)
        self.assertEqual(diff.changed_inputs, ("evidence",))
        self.assertEqual(diff.forced_changes, {"x": (1, "1")})
        with self.assertRaises(ModelError):
            new.replay(record)
        moved = replace(link, quantities={**rules, "a": ("y", rules["a"][1])})
        joined = replace(p, allocation=moved)
        self.assertIn("model", before.compare(joined.solve()).incomparable_reasons)
        self.assertFalse(joined.solve(reuse=before).reused_indices)
        with self.assertRaises(ModelError):
            joined.replay(record)

    def test_conflict_diagnosis_and_inspection_keep_quantities_fixed(self):
        p = machine({"small": 1, "large": 3}, {"small": 2, "large": 2})
        locked = replace(p, assumptions=[Assumption("rush", "mode", ["large"])])
        original = locked.solve()
        self.assertEqual(original.feasibility, "infeasible")
        self.assertEqual(
            original.explain().conflicts[0].assumptions, locked.assumptions
        )
        report = original.plan_inspections([Inspection("call", "rush", cost=1)])
        (plan,) = report.plans
        self.assertEqual(plan.witness.values, {"mode": "small"})
        self.assertTrue(p.verify(plan.witness))
        self.assertFalse(locked.verify(plan.witness))

    def test_validation_copies_tables_and_rejects_bad_bindings(self):
        base = Allocation({"j": None}, {"r": 2}, [("j", "r")], unit="h")
        table = {0: 1, 1: 2}
        rules = {"j": ("mode", table)}
        link = AllocationRelation(base, quantities=rules)
        rules.clear()
        table.clear()
        self.assertEqual(link.bind({"mode": 1}).demands["j"], 2)
        self.assertIsNone(base.demands["j"])
        with self.assertRaises(TypeError):
            link.quantities["j"][1][0] = 42
        with self.assertRaises(TypeError):
            link.quantities["j"] = ("new", {})
        for choices in ({}, {"mode": False}, {"mode": "missing"}):
            with self.assertRaises(ModelError):
                link.bind(choices)
        for invalid in (
            [],
            {"missing": ("x", {0: 1})},
            {"r": ("x", {0: 1})},
            {"j": "x"},
            {"j": ("x", [])},
            {"j": ("", {})},
            {"j": ("x", {False: 1})},
            *({"j": ("x", {0: q})} for q in (-1, True, 0.5, Fraction(1, 2), None)),
        ):
            with self.assertRaises(ModelError):
                AllocationRelation(base, quantities=invalid)
        for stalk in ({"other": (0, 1)}, {"mode": (0,)}, {"mode": (0, 1, 2)}):
            with self.assertRaises(ModelError):
                Problem(Sheaf.from_cells(stalk, {}), allocation=link)

    def test_replay_at_each_flow_limit_and_cancellation_checkpoint(self):
        problem = machine({0: 2, 1: 4}, {0: 1, 1: 5})
        full = problem.solve()
        for key in ("flow_calls", "flow_searches"):
            for n in range(getattr(full, key)):
                short = problem.solve(limits=Limits(**{key: n}))
                self.assertEqual(short.computation, "limited")
                self.assertFalse(short.forced)
                self.assertEqual(problem.replay(short.to_json()), short)
        polls = []
        problem.solve(cancelled=lambda: polls.append(1))
        for n in range(len(polls)):
            stop = iter([False] * n + [True])
            short = problem.solve(cancelled=stop.__next__)
            self.assertEqual(short.computation, "cancelled")
            self.assertEqual(problem.replay(short.to_json()), short)


def direct_fit(x, y, a, b, site, arcs):
    """Try every integer split. The first job must use its selected site."""
    for left in range(y + 1):
        used = {("p", site): x, ("q", "a"): left, ("q", "b"): y - left}
        if any(n and arc not in arcs for arc, n in used.items()):
            continue
        if (
            left + (x if site == "a" else 0) <= a
            and y - left + (x if site == "b" else 0) <= b
        ):
            return True
    return False


class ExhaustiveQuantityTests(TestCase):
    def test_all_two_by_two_graphs_with_variable_demands_and_supply(self):
        sites = ("a", "b")
        arcs = tuple(product(("p", "q"), sites))
        domains = {"x": range(3), "y": range(3), "site": sites, "swap": (0, 1)}
        model = Sheaf.from_cells(domains, {})
        sizes = {n: n for n in range(3)}
        for mask, a, b in product(range(16), range(3), range(3)):
            eligible = [arc for i, arc in enumerate(arcs) if mask & (1 << i)]
            base = Allocation(
                dict.fromkeys(("p", "q")), dict.fromkeys(sites), eligible, unit="h"
            )
            link = AllocationRelation(
                base,
                when={arc: ("site", arc[1]) for arc in eligible if arc[0] == "p"},
                quantities={
                    "p": ("x", sizes),
                    "q": ("y", sizes),
                    "a": ("swap", {0: a, 1: b}),
                    "b": ("swap", {0: b, 1: a}),
                },
            )
            problem = Problem(model, allocation=link)
            expected = {
                (x, y, site, swap)
                for x, y, site, swap in product(*domains.values())
                if direct_fit(x, y, b if swap else a, a if swap else b, site, eligible)
            }
            (row,) = problem.completions(project=tuple(domains)).completions
            self.assertEqual(
                {tuple(answer.values()) for answer in row.answers}, expected
            )
            # Multiple allocations and different supply states must not
            # multiply an answer on just the two demand fields.
            projected = {(x, y) for x, y, _, _ in expected}
            result = problem.solve(project=["x", "y"])
            self.assertTrue(all(problem.verify(w) for w in result.witnesses))
            for cut in result.explain().cuts:
                self.assertTrue(link.verify_cut(cut))
            self.assertEqual(
                result.forced,
                {
                    k: next(iter(projected))[i]
                    for i, k in enumerate(("x", "y"))
                    if len({answer[i] for answer in projected}) == 1
                },
            )
            rank = result.rank_questions([Question("demand", ("x", "y"))])
            self.assertEqual(rank.answer_count, len(projected))
            if len(projected) > 1:
                self.assertEqual(rank.scores[0].counts, Counter(projected))
