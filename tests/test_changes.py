from dataclasses import FrozenInstanceError, replace
from fractions import Fraction
from hashlib import sha256
from itertools import product
from unittest import TestCase
from unittest.mock import patch

from examples.corrections import invoice
from halm import (
    AllocationRelation,
    AnalysisDiff,
    Assignment,
    Assumption,
    ComponentChange,
    Coverage,
    Limits,
    ModelError,
    Observation,
    Problem,
    Relation,
    Sheaf,
)
from halm.flow import Allocation


def readings(left, right=1):
    model = Sheaf.from_cells({"left": [1, 2], "right": [1, 2]}, {})
    return Problem(model, Assignment({"left": left, "right": right}))


def pairs(join=False, reverse=False, source="row-1"):
    rows = [(0, 0), (1, 1)]
    if reverse:
        rows.reverse()
    rules = [Relation("pair", ("b", "c"), rows, sources={(0, 0): [source]})]
    if join:
        rules.append(Relation("link", ("a", "b"), rows))
    model = Sheaf.from_relations(dict.fromkeys("abcd", (0, 1)), rules)
    return Problem(model, Assignment({"a": 0, "c": 1}))


def pools(*, capacity=1, joined=False, fixed=None, evidence=(), when=None):
    arcs = [("a", "A"), ("b", "B")]
    if joined:
        arcs.append(("a", "B"))
    allocation = Allocation(
        {"a": 1, "b": 1},
        {"A": capacity, "B": 1},
        arcs,
        unit="hour",
        mode="rational",
        fixed=fixed,
        evidence=evidence,
    )
    # The cell and allocation namespaces deliberately overlap.
    return Problem(
        Sheaf.from_cells({"a": [0, 1], "b": [0, 1]}, {}),
        allocation=AllocationRelation(allocation, when=when or {}),
    )


class ChangeTests(TestCase):
    def assert_fresh(self, previous, problem, **options):
        candidate = problem.solve(reuse=previous, **options)
        fresh = problem.solve(**options)
        self.assertEqual(candidate, fresh)
        self.assertEqual(candidate.to_json(), fresh.to_json())
        self.assertEqual(candidate.version, fresh.version)
        self.assertTrue(all(problem.verify(w) for w in candidate.witnesses))
        self.assertEqual(problem.replay(candidate.to_json()), fresh)
        return candidate

    def test_receipt_arrives_then_changes_one_of_a_hundred_pack_sizes(self):
        pending, fields = invoice(None)
        first = pending.solve(project=fields)
        counted, _ = invoice(18)
        second = self.assert_fresh(first, counted, project=fields)
        self.assertEqual(first.compare(second).incomparable_reasons, ("evidence",))
        corrected, _ = invoice(36)
        third = self.assert_fresh(second, corrected, project=fields)
        for result in (second, third):
            self.assertEqual(len(result.reused_indices), 99)
        diff = second.compare(third)
        self.assertTrue(diff.comparable)
        self.assertEqual(diff.forced_changes, {"pack-green": (6, 12)})
        self.assertEqual(len(diff.components), 1)

    def test_correct_one_reading_and_replay_both_versions(self):
        original = readings(1)
        old = original.solve()
        record = old.to_json()
        self.assertEqual(old.version, sha256(record.encode("ascii")).hexdigest())
        latest = readings(2)
        new = self.assert_fresh(old, latest)
        self.assertEqual(new.reused_indices, (1,))
        self.assertIs(new.components[1], old.components[1])
        self.assertIs(new.witnesses[0].model, latest.model)
        self.assertEqual(old.forced, {"left": 1, "right": 1})
        self.assertEqual(new.forced, {"left": 2, "right": 1})
        self.assertEqual(old.to_json(), record)
        restored = original.replay(record)
        self.assertEqual(restored.version, old.version)
        self.assertNotEqual(new.version, old.version)
        self.assertEqual(latest.solve(reuse=restored).reused_indices, (1,))
        with self.assertRaises(ModelError):
            latest.replay(record)

        diff = restored.compare(new)
        self.assertIsInstance(diff, AnalysisDiff)
        self.assertEqual(
            (diff.before_version, diff.after_version), (old.version, new.version)
        )
        self.assertTrue(diff.comparable)
        self.assertEqual(diff.changed_inputs, ("evidence",))
        self.assertEqual(diff.changed_claims, ("forced",))
        self.assertEqual(diff.forced_changes, {"left": (1, 2)})
        self.assertEqual(new.compare(old).forced_changes, {"left": (2, 1)})
        (change,) = diff.components
        self.assertIsInstance(change, ComponentChange)
        self.assertEqual(change.cells, ("left",))
        self.assertEqual(change.changed_inputs, ("evidence",))
        with self.assertRaises(TypeError):
            diff.forced_changes["left"] = (1, 1)
        with self.assertRaises(FrozenInstanceError):
            change.cells = ()

    def test_same_content_reuses_without_entering_search(self):
        old = pairs().solve()
        with patch("halm._search._solve_component", side_effect=AssertionError):
            new = pairs(reverse=True).solve(reuse=old)
        self.assertEqual(new.reused_indices, (0, 1, 2))
        self.assertEqual(old.version, new.version)
        self.assertEqual(old.compare(new).components, ())
        self.assertEqual(new.problem.replay(new.to_json()).reused_indices, ())

    def test_relations_join_and_split_without_losing_an_independent_group(self):
        project = tuple("abcd")
        separate = pairs().solve(project=project)
        self.assertEqual(separate.feasibility, "feasible")
        joined = self.assert_fresh(separate, pairs(join=True), project=project)
        self.assertEqual(joined.feasibility, "infeasible")
        self.assertEqual(
            joined.explain().conflicts,
            joined.problem.solve(project=project).explain().conflicts,
        )
        delta = separate.compare(joined)
        self.assertEqual(delta.changed_inputs, ("model",))
        self.assertEqual(delta.incomparable_reasons, ("model",))
        self.assertFalse(delta.comparable)
        self.assertEqual(
            {c.cells for c in delta.components if c.before is None},
            {("a", "b", "c", "link", "pair")},
        )
        self.assertEqual(
            {c.cells for c in delta.components if c.after is None},
            {("a",), ("b", "c", "pair")},
        )
        self.assertTrue(all(c.changed_inputs is None for c in delta.components))
        split = self.assert_fresh(joined, pairs(), project=project)
        self.assertEqual(split.version, separate.version)
        for analysis in (joined, split):
            self.assertEqual(
                [analysis.components[i].cells for i in analysis.reused_indices],
                [("d",)],
            )

    def test_same_cells_changed_restriction_or_stalk(self):
        def problem(table, domain=(0, 1)):
            model = Sheaf.from_cells(
                {"a": domain, "b": (0, 1), "c": (0, 1)}, {("a", "b"): table}
            )
            return Problem(model, Assignment({"a": 0}))

        old = problem({0: 0, 1: 1}).solve()
        for changed in (problem({0: 1, 1: 0}), problem({0: 0}, (0,))):
            new = self.assert_fresh(old, changed)
            self.assertEqual(new.reused_indices, (1,))
            (group,) = old.compare(new).components
            self.assertEqual(group.changed_inputs, ("model",))

    def test_provenance_matters_even_if_answers_agree(self):
        old = pairs().solve()
        for revised in (
            pairs(source="new-edition"),
            replace(
                pairs(),
                observed=Assignment(
                    [Observation("a", 0), Observation("c", 1, ["source"])]
                ),
            ),
            replace(
                pairs(), assumptions=[Assumption("pin", "c", [1], sources=["review"])]
            ),
            replace(pairs(), evidence=[Coverage("b", "sensor", "closed")]),
        ):
            new = self.assert_fresh(old, revised)
            diff = old.compare(new)
            self.assertEqual(diff.changed_inputs, ("evidence",))
            self.assertEqual(diff.changed_claims, ())
            self.assertNotEqual(old.version, new.version)
            self.assertEqual(len(new.reused_indices), 2)
            (group,) = diff.components
            self.assertEqual(group.cells, ("b", "c", "pair"))
            self.assertEqual(group.changed_inputs, ("evidence",))

    def test_local_changes_survive_an_unresolved_global_decision(self):
        for gap in (
            Coverage("right", "r", "open"),
            Coverage("right", "r", "incomparable", "different periods"),
        ):
            old = replace(readings(1), evidence=[gap]).solve()
            new = self.assert_fresh(old, replace(readings(2), evidence=[gap]))
            self.assertEqual(new.reused_indices, (1,))
            delta = old.compare(new)
            self.assertEqual(delta.incomparable_reasons, ("evidence",))
            self.assertEqual(delta.changed_claims, ())
            self.assertFalse(delta.forced_changes)
            (change,) = delta.components
            self.assertEqual(change.before.forced, {"left": 1})
            self.assertEqual(change.after.forced, {"left": 2})
            closed = self.assert_fresh(new, readings(2))
            self.assertEqual(closed.reused_indices, (0,))
            self.assertIn("evidence", new.compare(closed).changed_claims)

    def test_order_is_global_but_projection_membership_is_local(self):
        old = readings(1).solve()
        reordered = self.assert_fresh(old, readings(1), project=["right", "left"])
        self.assertEqual(reordered.reused_indices, (0, 1))
        self.assertEqual(list(reordered.answers[0]), ["right", "left"])
        self.assertEqual(old.compare(reordered).changed_inputs, ("query",))
        self.assertEqual(old.compare(reordered).components, ())
        narrowed = self.assert_fresh(old, readings(1), project=["right"])
        self.assertEqual(narrowed.reused_indices, (1,))
        diff = old.compare(narrowed)
        self.assertEqual(diff.incomparable_reasons, ("query",))
        self.assertEqual(diff.forced_changes, {"left": (1, None)})
        self.assertEqual(diff.components[0].changed_inputs, ("query",))
        both = self.assert_fresh(old, readings(2), project=())
        self.assertEqual(both.reused_indices, ())
        self.assertEqual(old.compare(both).changed_inputs, ("evidence", "query"))

    def test_configuration_changes_and_untrusted_inputs(self):
        previous = readings(1).solve()
        new = self.assert_fresh(previous, readings(1), limits=Limits(examples=1))
        self.assertFalse(new.reused_indices)
        self.assertEqual(previous.compare(new).incomparable_reasons, ("configuration",))
        forged = replace(previous, problem=readings(2))
        for bad in (forged, previous.to_json(), previous.components):
            with self.assertRaises(ModelError):
                readings(2).solve(reuse=bad)
        with self.assertRaises(ModelError):
            previous.compare("not an analysis")

    def test_standalone_pools_match_by_demand_and_exact_evidence(self):
        original = pools().solve()
        for changed in (
            pools(capacity=Fraction(1, 2)),
            pools(capacity=None),
            pools(fixed={("a", "A"): 0}),
            pools(evidence=[Coverage("A", "hours", "open")]),
        ):
            updated = self.assert_fresh(original, changed)
            self.assertEqual(updated.reused_indices, (0, 1, 3))
            delta = original.compare(updated)
            self.assertEqual(delta.changed_inputs, ("evidence",))
            (group,) = delta.components
            self.assertEqual((group.cells, group.demands), ((), ("a",)))
            self.assertEqual(group.changed_inputs, ("evidence",))
        merged = self.assert_fresh(original, pools(joined=True))
        self.assertEqual(merged.reused_indices, (0, 1))
        self.assertEqual(merged.compare(original).changed_inputs, ("model",))
        split = self.assert_fresh(merged, pools())
        self.assertEqual(split.reused_indices, (0, 1))

    def test_bound_pools_recheck_conditions_cuts_and_allocations(self):
        gates = {("a", "A"): ("a", 1), ("b", "B"): ("b", 1)}
        original = pools(when=gates).solve()
        self.assertEqual(original.forced, {"a": 1, "b": 1})
        switched = self.assert_fresh(
            original, pools(when={**gates, ("a", "A"): ("a", 0)})
        )
        self.assertEqual(switched.forced, {"a": 0, "b": 1})
        self.assertEqual(switched.reused_indices, (1,))
        self.assertEqual(original.compare(switched).changed_inputs, ("model",))
        short = self.assert_fresh(original, pools(when=gates, capacity=0))
        self.assertEqual(short.feasibility, "infeasible")
        self.assertTrue(short.explain().cuts)
        self.assertTrue(
            all(
                short.problem.allocation.verify_cut(cut) for cut in short.explain().cuts
            )
        )
        self.assertEqual(short.reused_indices, (1,))
        merged = self.assert_fresh(original, pools(when=gates, joined=True))
        self.assertEqual(merged.reused_indices, ())
        self.assertEqual(
            self.assert_fresh(merged, pools(when=gates)).reused_indices, ()
        )
        finite = self.assert_fresh(original, replace(original.problem, allocation=None))
        self.assertFalse(finite.reused_indices)
        self.assertIn("configuration", original.compare(finite).changed_inputs)

    def test_interrupted_component_cannot_be_reused_and_callbacks_poll_normally(self):
        problem = readings(1)
        full = problem.solve()

        def stop():
            return iter([False, True]).__next__

        stopped = problem.solve(reuse=full, cancelled=stop())
        self.assertEqual(stopped, problem.solve(cancelled=stop()))
        self.assertEqual(stopped.reused_indices, ())
        self.assertEqual(stopped.computation, "cancelled")
        self.assertEqual(full.compare(stopped).incomparable_reasons, ("computation",))
        self.assertNotEqual(stopped.version, full.version)
        self.assertEqual(stopped.digests, full.digests)
        recovered = self.assert_fresh(stopped, problem)
        self.assertEqual(recovered.reused_indices, (0,))
        self.assertEqual(recovered, full)

    def test_budget_boundaries_when_a_preceding_component_changes_cost(self):
        # The unchanged second pool may fit, partly fit, or never be reached.
        gates = {("a", "A"): ("a", 1), ("b", "B"): ("b", 1)}
        before = pools(when=gates, capacity=None)
        after = pools(when=gates)
        for name in ("nodes", "flow_calls", "flow_searches"):
            for count in range(getattr(after.solve(), name) + 1):
                with self.subTest(budget=name, count=count):
                    limits = Limits(**{name: count})
                    prior = before.solve(limits=limits)
                    current = self.assert_fresh(prior, after, limits=limits)
                    if current.computation == "limited":
                        self.assertNotIn(1, current.reused_indices)
                    self.assert_fresh(current, before, limits=limits)

    def test_local_changes_with_shared_revision_budget(self):
        model = Sheaf.from_cells(
            dict.fromkeys("abcd", (0, 1)),
            {("a", "b"): {0: 0, 1: 1}, ("c", "d"): {0: 0, 1: 1}},
        )
        for pin, count in product((False, True), range(9)):
            with self.subTest(pin=pin, count=count):
                limits = Limits(revisions=count)
                old = Problem(model, Assignment({"a": 1} if pin else {})).solve(
                    limits=limits
                )
                problem = Problem(model, Assignment({} if pin else {"a": 1}))
                self.assert_fresh(old, problem, limits=limits)
