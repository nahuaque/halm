import json
from fractions import Fraction
from unittest import TestCase

from halm import (
    AllocationRelation,
    Assignment,
    Assumption,
    Coverage,
    ModelError,
    Observation,
    Problem,
    Relation,
    Sheaf,
)
from halm.flow import Allocation


def composed():
    choices = (1, "1", ("é", (2,)))
    rows = [(v,) for v in choices]
    model = Sheaf.from_relations(
        {"x": choices},
        [Relation("row", ("x",), rows, sources={rows[0]: ["catalogue"]})],
    )
    base = Allocation(
        {"d": None},
        {"r": Fraction(3, 2)},
        [("d", "r")],
        unit="hour",
        mode="rational",
        fixed={("d", "r"): Fraction(1, 2)},
        evidence=[Coverage("r", "shift", "closed")],
    )
    link = AllocationRelation(
        base,
        when={("d", "r"): ("x", choices[2])},
        quantities={"d": ("row", {row: Fraction(1, 2) for row in rows})},
    )
    return Problem(
        model,
        Assignment([Observation("x", choices[2], ["record"])]),
        [Coverage("x", "meter", "closed")],
        assumptions=[Assumption("limit", "row", rows, sources=["policy"])],
        allocation=link,
    )


class SerializationTests(TestCase):
    def test_round_trip_all_inputs_and_replay(self):
        for problem in (
            composed(),
            Problem(Sheaf.from_cells({}, {})),
            Problem(
                Sheaf.from_cells({"x": [1, 2]}, {}),
                Assignment([Observation("x", 1), Observation("x", 2)]),
                [Coverage("x", "survey", "open")],
            ),
            Problem(
                Sheaf.from_cells({}, {}),
                allocation=AllocationRelation(
                    Allocation({"a": 1}, {"x": None}, [("a", "x")], unit="seat")
                ),
            ),
        ):
            record = problem.to_json()
            restored = Problem.from_json(json.dumps(json.loads(record), indent=4))
            self.assertEqual(restored, problem)
            self.assertEqual(restored.to_json(), record)
            decision = problem.solve()
            self.assertEqual(restored.replay(decision.to_json()), decision)

    def test_reject_ambiguous_or_malformed_records(self):
        raw = composed().to_json()
        for bad in (
            "null",
            "[]",
            raw[:-1],
            '{"model": {},' + raw[1:],
            composed().solve().to_json(),
        ):
            with self.assertRaises(ModelError):
                Problem.from_json(bad)
        for path, replacement in (
            (("format",), "halm.problem/2"),
            (("evidence", "allocation", "capacities", "r"), [3, 0]),
            (("model", "maps", 0, 1, 0, 1), True),
            (("model", "allocation", "demands"), []),
            (("evidence", "observed", 0, "value"), None),
            (("evidence", "assumptions", 0, "allowed"), ["unknown"]),
            (("model", "stalks", "x"), {}),
        ):
            data = json.loads(raw)
            target = data
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = replacement
            with self.subTest(path=path), self.assertRaises(ModelError):
                Problem.from_json(json.dumps(data))
