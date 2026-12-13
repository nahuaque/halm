"""Small independent oracles for the finite and allocation solvers."""

from importlib.util import find_spec
from itertools import product
from unittest import SkipTest, TestCase

if find_spec("hypothesis") is None:
    raise SkipTest("Install the dev group to run generated comparisons")

from hypothesis import given, settings
from hypothesis import strategies as st

from halm import Assignment, Assumption, Problem, Relation, Sheaf
from halm.flow import Allocation

BITS = (0, 1)
PAIRS = tuple(product(BITS, repeat=2))


def subset(items):
    return st.lists(st.sampled_from(items), unique=True)


def classification(rows, fields):
    distinct = {tuple(row[k] for k in fields) for row in rows}
    return (
        "feasible" if rows else "infeasible",
        ("zero", "one", "multiple")[min(2, len(distinct))],
        {k: rows[0][k] for k in fields if len({r[k] for r in rows}) == 1},
    )


class SolverProperties(TestCase):
    @settings(max_examples=200, deadline=None)
    @given(st.data())
    def test_finite(self, data):
        fields = tuple("abcd")
        edges = data.draw(subset(("ab", "bc", "ca")))
        tables = {e: data.draw(subset(PAIRS)) for e in edges}
        model = Sheaf.from_relations(
            dict.fromkeys(fields, BITS),
            [Relation(e, tuple(e), rows) for e, rows in tables.items()],
        )
        pins = data.draw(
            st.dictionaries(st.sampled_from(fields), st.sampled_from(BITS))
        )
        rules = [
            Assumption(
                str(i),
                cell,
                data.draw(subset(model.stalks[cell])) if model.stalks[cell] else (),
            )
            for i, cell in enumerate(
                data.draw(st.lists(st.sampled_from(model.base.cells), max_size=6))
            )
        ]
        project = data.draw(subset(model.base.cells))
        problem = Problem(model, Assignment(pins), assumptions=rules)
        result = problem.solve(project=project)

        def enumerate_rows(cells, active):
            # Ignore all restrictions and pins belonging to other components.
            local = [c for c in fields if c in cells]
            for values in product(BITS, repeat=len(local)):
                row = dict(zip(local, values, strict=True))
                if any(row[c] != pins[c] for c in local if c in pins):
                    continue
                row.update({e: (row[e[0]], row[e[1]]) for e in edges if e in cells})
                if any(row[e] not in tables[e] for e in edges if e in cells):
                    continue
                if all(row[r.cell] in r.allowed for r in active):
                    yield row

        expected = list(enumerate_rows(model.base.cells, rules))
        jumped = problem.solve(project=project, backend="backjump")
        self.assertEqual(
            (jumped.feasibility, jumped.multiplicity, jumped.forced),
            classification(expected, project),
        )
        self.assertEqual(problem.replay(jumped.to_json()), jumped)
        for witness in jumped.witnesses:
            self.assertIn(witness.values, expected)
            self.assertTrue(problem.verify(witness))
        self.assertEqual(
            (result.feasibility, result.multiplicity, result.forced),
            classification(expected, project),
        )
        self.assertEqual(bool(result.witnesses), bool(expected))
        for witness in result.witnesses:
            self.assertTrue(problem.verify(witness))
            self.assertIn(witness.values, expected)
        restored = Problem.from_json(problem.to_json())
        self.assertEqual(restored.replay(result.to_json()), result)
        explanation = result.explain()
        self.assertEqual(
            {c.cells for c in explanation.conflicts},
            {p.cells for p in result.components if p.feasibility == "infeasible"},
        )
        for conflict in explanation.conflicts:
            core = conflict.assumptions
            self.assertTrue(conflict.minimal)
            self.assertFalse(list(enumerate_rows(conflict.cells, core)))
            for i in range(len(core)):
                self.assertTrue(
                    list(enumerate_rows(conflict.cells, core[:i] + core[i + 1 :]))
                )

    @settings(max_examples=200, deadline=None)
    @given(st.data())
    def test_integer_flow(self, data):
        demands = {d: data.draw(st.integers(0, 3)) for d in "abc"}
        capacities = {r: data.draw(st.integers(0, 4)) for r in "xy"}
        arcs = data.draw(subset(tuple(product(demands, capacities))))
        left = demands | capacities
        fixed = {}
        for d, r in arcs:
            if data.draw(st.booleans()):
                q = data.draw(st.integers(0, min(left[d], left[r])))
                fixed[d, r] = q
                left[d] -= q
                left[r] -= q
        problem = Allocation(demands, capacities, arcs, fixed=fixed, unit="unit")
        choices = [
            [fixed[a]] if a in fixed else range(min(left[a[0]], left[a[1]]) + 1)
            for a in arcs
        ]
        expected = []
        for amounts in product(*choices):
            row = dict(zip(arcs, amounts, strict=True))
            if all(
                sum(q for (d, _), q in row.items() if d == k) == v
                for k, v in demands.items()
            ) and all(
                sum(q for (_, r), q in row.items() if r == k) <= v
                for k, v in capacities.items()
            ):
                expected.append(row)
        result = problem.solve()
        self.assertEqual(
            (result.feasibility, result.multiplicity, result.forced),
            classification(expected, arcs),
        )
        if expected:
            self.assertIn(result.witness, expected)
            self.assertTrue(problem.verify(result.witness))
        else:
            self.assertTrue(result.cuts)
            for cut in result.cuts:
                self.assertTrue(problem.verify_cut(cut))
