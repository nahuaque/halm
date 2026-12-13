from itertools import product
from unittest import TestCase

from examples.workshop import workshop
from halm import Limits, ModelError, Problem, Relation, Sheaf


def hard_case():
    # Eight binary decisions share a fixed label with the triangle but
    # have no influence on it. Extra constant covers win degree ties.
    free = [f"a{i}" for i in range(8)]
    bits = (0, 1)
    graph = Sheaf.from_relations(
        dict.fromkeys([*free, "x", "y", "z"], bits),
        [Relation(e, tuple(e), [(0, 1), (1, 0)]) for e in ("xy", "yz", "zx")],
    )
    labels = dict.fromkeys(["label", "t", "u", "v"], (0,))
    covers = {(c, k): {0: 0, 1: 0} for c in free for k in labels}
    covers["x", "label"] = {0: 0, 1: 0}
    return Problem(
        Sheaf.from_cells(dict(graph.stalks) | labels, dict(graph.restrictions) | covers)
    )


class BackjumpTests(TestCase):
    def test_skip_irrelevant_decisions_and_keep_replay_separate(self):
        problem = hard_case()
        original = problem.solve()
        fast = problem.solve(backend="backjump", reuse=original)
        self.assertEqual(original.feasibility, "infeasible")
        self.assertEqual(fast.feasibility, original.feasibility)
        self.assertLess(fast.nodes * 10, original.nodes)
        self.assertEqual(fast.reused_indices, ())
        self.assertEqual(
            problem.solve(backend="backjump", reuse=fast).reused_indices, (0,)
        )
        self.assertEqual(
            original.compare(fast).incomparable_reasons, ("configuration",)
        )
        self.assertEqual(problem.replay(fast.to_json()).to_json(), fast.to_json())
        with self.assertRaises(ModelError):
            problem.solve(backend="missing")
        for cutoff in range(fast.nodes):
            result = problem.solve(backend="backjump", limits=Limits(nodes=cutoff))
            self.assertEqual(result.computation, "limited")
            self.assertEqual(problem.replay(result.to_json()), result)

    def test_all_small_colour_graphs(self):
        vertices = "abcd"
        edges = ("ab", "ac", "ad", "bc", "bd", "cd")
        for mask in product((False, True), repeat=len(edges)):
            active = [e for e, on in zip(edges, mask, strict=True) if on]
            for colors in (range(2), range(3)):
                pairs = [(a, b) for a, b in product(colors, repeat=2) if a != b]
                model = Sheaf.from_relations(
                    dict.fromkeys(vertices, colors),
                    [Relation(e, tuple(e), pairs) for e in active],
                )
                problem = Problem(model)
                expected = problem.solve(project=tuple(vertices))
                fast = problem.solve(project=tuple(vertices), backend="backjump")
                self.assertEqual(
                    (fast.feasibility, fast.multiplicity, fast.forced),
                    (expected.feasibility, expected.multiplicity, expected.forced),
                )
                self.assertTrue(all(problem.verify(w) for w in fast.witnesses))

    def test_mixed_flow_witnesses_and_cancellation(self):
        for count, seats in product((8, 12, 22), (10, 15)):
            baseline = workshop(count, seats, annex=True)
            problem = baseline.problem
            fast = problem.solve(backend="backjump")
            self.assertEqual(
                (fast.feasibility, fast.forced), (baseline.feasibility, baseline.forced)
            )
            self.assertEqual(problem.replay(fast.to_json()), fast)
            self.assertTrue(all(problem.verify(w) for w in fast.witnesses))
            polls = iter([False] * 3)
            stopped = problem.solve(
                backend="backjump", cancelled=lambda polls=polls: next(polls, True)
            )
            self.assertEqual(problem.replay(stopped.to_json()), stopped)
