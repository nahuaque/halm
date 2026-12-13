"""Lossless, data-only snapshots of the same inputs that replay checks."""

import json
from fractions import Fraction
from typing import Any

from ._allocation import AllocationRelation
from ._assignment import Assignment, Observation
from ._base import ModelError
from ._evidence import Assumption, Coverage
from ._replay import _canonical, _unique, problem_inputs
from ._search import Problem
from ._sheaf import Sheaf
from .finite import Value
from .flow import Allocation

_FORMAT = "halm.problem/1"


def encode_problem(problem: Problem) -> str:
    model, evidence = problem_inputs(problem)
    return _canonical({"format": _FORMAT, "model": model, "evidence": evidence})


def value(item: object) -> Value:
    if isinstance(item, (str, int)) and not isinstance(item, bool):
        return item
    if isinstance(item, list):
        return tuple(value(v) for v in item)
    raise ModelError("Expected a finite value in JSON")


def _amount(item: object) -> Fraction:
    if (
        not isinstance(item, list)
        or len(item) != 2
        or any(type(n) is not int for n in item)
        or item[1] <= 0
    ):
        raise ModelError("Expected an exact numerator and positive denominator")
    return Fraction(item[0], item[1])


def _allocation(model: dict[str, Any], inputs: dict[str, Any]) -> AllocationRelation:
    def amounts(key: str) -> dict[str, Fraction | None]:
        return {k: None if q is None else _amount(q) for k, q in inputs[key].items()}

    base = Allocation(
        amounts("demands"),
        amounts("capacities"),
        [(d, r) for d, r in model["eligible"]],
        unit=model["unit"],
        mode=model["mode"],
        fixed={(d, r): _amount(q) for (d, r), q in inputs["fixed"]},
        evidence=[Coverage(**entry) for entry in inputs["coverage"]],
    )
    return AllocationRelation(
        base,
        when={(d, r): (cell, value(v)) for (d, r), (cell, v) in model["when"]},
        quantities={
            key: (cell, {value(v): _amount(q) for v, q in inputs["quantities"][key]})
            for key, (cell, _) in model.get("quantity_controls", {}).items()
        },
    )


def decode_problem(record: str) -> Problem:
    try:
        data = json.loads(record, object_pairs_hook=_unique)
        if data["format"] != _FORMAT:
            raise ModelError("Unsupported problem format")
        model, inputs = data["model"], data["evidence"]
        sheaf = Sheaf.from_cells(
            {k: [value(v) for v in domain] for k, domain in model["stalks"].items()},
            {
                (a, b): {value(v): value(w) for v, w in table}
                for (a, b), table in model["maps"]
            },
            sources={(cell, value(v)): refs for (cell, v), refs in inputs["sources"]},
        )
        observations = Assignment(
            Observation(item["cell"], value(item["value"]), item["sources"])
            for item in inputs["observed"]
        )
        assumptions = [
            Assumption(
                rule["name"],
                rule["cell"],
                [value(v) for v in rule["allowed"]],
                sources=rule["sources"],
            )
            for rule in inputs["assumptions"]
        ]
        allocation = (
            _allocation(model["allocation"], inputs["allocation"])
            if "allocation" in model
            else None
        )
        result = Problem(
            sheaf,
            observations,
            [Coverage(**c) for c in inputs["coverage"]],
            assumptions=assumptions,
            allocation=allocation,
        )
        # Detect duplicate pair keys, ignored fields and lossy coercions, even
        # where Python would equate a boolean with an integer.
        if encode_problem(result) != _canonical(data):
            raise ModelError("Noncanonical or inconsistent problem snapshot")
        return result
    except ModelError:
        raise
    except (
        AttributeError,
        KeyError,
        TypeError,
        ValueError,
        RecursionError,
        OverflowError,
    ) as exc:
        raise ModelError("Invalid problem snapshot") from exc
