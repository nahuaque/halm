import json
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


def make_problem(reverse=False, citation="row-a"):
    rows = [(1, "1"), ("1", (1, "ä")), ((1, "ä"), 1)]
    sites = ["1", 1, (1, "ä")]
    citations = [(rows[0], [citation]), (rows[1], ["row-b"])]
    rules = [Assumption("allowed", "x", sites), Assumption("limit", "x", ["1", 1])]
    coverage = [
        Coverage("x", "inventory", "closed"),
        Coverage("pair", "pairs", "closed"),
    ]
    if reverse:
        for inputs in (rows, sites, citations, rules, coverage):
            inputs.reverse()
    model = Sheaf.from_relations(
        {"x": sites, "y": sites},
        [Relation("pair", ("x", "y"), rows, sources=dict(citations))],
    )
    return Problem(model, assumptions=rules, evidence=coverage)


class ReplayTests(TestCase):
    def test_producer_is_metadata_unless_strict(self):
        problem = make_problem()
        original = problem.solve()
        data = json.loads(original.to_json())
        data["version"] = "0.1.99"
        restored = problem.replay(json.dumps(data))
        self.assertEqual(json.loads(restored.to_json()), data)
        self.assertEqual(restored.digests, original.digests)
        self.assertTrue(restored.compare(original).comparable)
        self.assertNotEqual(restored.version, original.version)
        with self.assertRaisesRegex(ModelError, "version"):
            problem.replay(json.dumps(data), strict_version=True)
        data["result"]["nodes"] += 1
        with self.assertRaises(ModelError):
            problem.replay(json.dumps(data))

    def test_original_version_bound_digest_preserves_content_identity(self):
        problem = Problem(
            Sheaf.from_cells({"n": (10, 2)}, {}),
            Assignment([Observation("n", 2), Observation("n", 10)]),
        )
        current = problem.solve()
        data = json.loads(current.to_json())
        data["version"] = "0.1.0"
        data["digests"]["configuration"] = (
            "fe67aed1164fbecccd42d08bcde0f5fd02c5b6bf5bf154a997937338fd12ff59"
        )
        restored = problem.replay(json.dumps(data))
        self.assertEqual(
            restored.version,
            "6ad567f52bb097813ca8b340e38ae3d1d9c0c073ce01708a26ec0d2867e1c50a",
        )
        self.assertFalse(restored.compare(current).changed_inputs)
        data["limits"]["nodes"] -= 1
        with self.assertRaisesRegex(ModelError, "digests"):
            problem.replay(json.dumps(data))

    def test_reorder_inputs_preserves_record_and_nested_values(self):
        problem = make_problem()
        other = make_problem(reverse=True)
        result = problem.solve(project=["y", "pair"])
        record = result.to_json()
        self.assertEqual(other.solve(project=["y", "pair"]).to_json(), record)
        restored = other.replay(json.dumps(json.loads(record), indent=4))
        self.assertEqual(restored, result)
        self.assertEqual(restored.to_json(), record)
        self.assertEqual(restored.multiplicity, "multiple")
        self.assertEqual({w.values["y"] for w in restored.witnesses}, {"1", (1, "ä")})
        self.assertTrue(all(other.verify(w) for w in restored.witnesses))
        self.assertEqual(
            restored.explain().sources, ("inventory", "pairs", "row-a", "row-b")
        )

    def test_input_digests_are_separate(self):
        problem = make_problem()
        original = problem.solve(project=["x"])
        pinned = Assignment([Observation("x", 1, ["input"])])
        for changed, scope in (
            (make_problem(citation="changed").solve(project=["x"]), "evidence"),
            (Problem(problem.model, pinned).solve(project=["x"]), "evidence"),
            (
                Problem(problem.model, evidence=problem.coverage).solve(project=["x"]),
                "evidence",
            ),
            (
                Problem(problem.model, assumptions=problem.assumptions).solve(
                    project=["x"]
                ),
                "evidence",
            ),
            (problem.solve(project=["y"]), "query"),
            (problem.solve(project=["x"], limits=Limits(examples=1)), "configuration"),
        ):
            self.assertEqual(
                {k for k, v in original.digests.items() if changed.digests[k] != v},
                {scope},
            )
        with self.assertRaises(ModelError):
            make_problem(citation="changed").replay(original.to_json())
        base = Sheaf.from_cells({"x": [1, 2], "y": [1, 2]}, {("x", "y"): {1: 1, 2: 2}})
        other = Sheaf.from_cells({"x": [1, 2], "y": [1, 2]}, {("x", "y"): {1: 2, 2: 1}})
        first, second = Problem(base).solve(), Problem(other).solve()
        self.assertNotEqual(first.digests["model"], second.digests["model"])
        self.assertEqual(first.digests["evidence"], second.digests["evidence"])
        with self.assertRaises(ModelError):
            Problem(other).replay(first.to_json())

    def test_pins_and_citations_survive_replay(self):
        observation = Observation("x", "1", ["probe-1"])
        problem = Problem(make_problem().model, Assignment([observation]))
        result = problem.solve(project=["y"])
        replayed = problem.replay(result.to_json())
        self.assertEqual(replayed.forced, {"y": (1, "ä")})
        self.assertIn(observation, replayed.witnesses[0].assignment.observations)
        self.assertTrue(problem.verify(replayed.witnesses[0]))
        changed = Problem(problem.model, Assignment({"x": "1"}))
        with self.assertRaises(ModelError):
            changed.replay(result.to_json())

    def test_replay_at_every_cancellation_poll_and_budget_boundary(self):
        problem = make_problem()
        full = problem.solve()
        for cutoff in range(full.nodes + full.revisions):
            polls = iter([False] * cutoff + [True])
            result = problem.solve(cancelled=polls.__next__)
            self.assertEqual(result.computation, "cancelled")
            self.assertEqual(result.nodes + result.revisions, cutoff)
            self.assertEqual(problem.replay(result.to_json()), result)
        for nodes in range(full.nodes + 1):
            result = problem.solve(limits=Limits(nodes=nodes, examples=1))
            self.assertEqual(problem.replay(result.to_json()), result)
        for revisions in range(full.revisions + 1):
            result = problem.solve(limits=Limits(revisions=revisions))
            self.assertEqual(problem.replay(result.to_json()), result)

    def test_reject_altered_results_and_unsupported_records(self):
        problem = make_problem()
        record = problem.solve().to_json()
        for path, replacement in (
            (("format",), "unknown"),
            (("version",), None),
            (("version",), ""),
            (("backend",), "other"),
            (("project",), ["x"]),
            (("limits", "nodes"), 12),
            (("digests", "model"), ""),
            (("result", "feasibility"), "infeasible"),
            (("result", "nodes"), True),
            (("result", "witnesses", 0, "x"), "forged"),
            (("result", "components", 0, "multiplicity"), "one"),
            (("result", "components", 0, "witnesses", 0, "y"), ["bad"]),
        ):
            with self.subTest(path=path):
                data = json.loads(record)
                target = data
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = replacement
                with self.assertRaises(ModelError):
                    problem.replay(json.dumps(data))
        for bad in ("{}", "null", "[", record[:-1], '{"format":"extra",' + record[1:]):
            with self.assertRaises(ModelError):
                problem.replay(bad)

    def test_caller_controls_replay_work_ceiling(self):
        problem = make_problem()
        for limits in (
            Limits(nodes=10001),
            Limits(revisions=1000001),
            Limits(examples=3),
        ):
            original = problem.solve(limits=limits)
            with self.assertRaisesRegex(ModelError, "ceilings"):
                problem.replay(original.to_json())
            self.assertEqual(
                problem.replay(original.to_json(), limits=limits), original
            )
