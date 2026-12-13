"""Whole evidence revisions for problems with identical structure."""

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from itertools import chain
from types import MappingProxyType

from ._assignment import Assignment
from ._base import ModelError, _check_id
from ._search import Problem
from .flow import Allocation


def _endpoint(base: Allocation, key: str) -> str:
    return f"demand:{key}" if key in base.demands else f"capacity:{key}"


def _records(problem: Problem) -> dict[str, list[object]]:
    """Include citations even if the corresponding values did not change."""
    records: dict[str, list[object]] = defaultdict(list)
    for (cell, value), sources in sorted(problem.model.sources.items(), key=repr):
        records[f"cell:{cell}"].append((value, sources))
    for obs in problem.observed.observations:
        records[f"cell:{obs.cell}"].append(obs)
    for item in problem.coverage:
        records[f"cell:{item.cell}"].append(item)
    for rule in problem.assumptions:
        records[f"assumption:{rule.name}"].append(rule)
    if link := problem.allocation:
        base = link.base
        for key, amount in chain(base.demands.items(), base.capacities.items()):
            records[_endpoint(base, key)].append((amount, link.quantities.get(key)))
        for item in base.evidence:
            records[_endpoint(base, item.cell)].append(item)
        for arc, quantity in base.fixed.items():
            records[f"fixed:{arc[0]}"].append((arc, quantity))
    return records


def revisions(
    before: Problem, after: Problem, groups: Mapping[str, str | Iterable[str]] | None
) -> Mapping[str, tuple[str, ...]]:
    left, right = _records(before), _records(after)
    changed = {k for k in left.keys() | right.keys() if left.get(k) != right.get(k)}
    result = {}
    if groups is not None:
        if not isinstance(groups, Mapping):
            raise ModelError("Expected a mapping of revision names to evidence keys")
        for name, keys in groups.items():
            _check_id(name)
            if isinstance(keys, str):
                keys = (keys,)
            if not isinstance(keys, Iterable):
                raise ModelError("Expected a collection of changed evidence keys")
            members = []
            for key in keys:
                _check_id(key)
                if key not in changed:
                    raise ModelError(
                        f"Unknown, unchanged or repeated evidence key {key!r}"
                    )
                changed.remove(key)
                members.append(key)
            if not members:
                raise ModelError("An evidence group cannot be empty")
            result[name] = tuple(sorted(members))
    for key in changed:
        if key in result:
            raise ModelError(f"Revision name hides an ungrouped change {key!r}")
        result[key] = (key,)
    return MappingProxyType(dict(sorted(result.items())))


def mix(before: Problem, after: Problem, selected: set[str]) -> Problem:
    """Replace all records under each selected key, including removals."""

    def take[T](old: Iterable[T], new: Iterable[T], key: Callable[[T], str]) -> list[T]:
        return [v for v in old if key(v) not in selected] + [
            v for v in new if key(v) in selected
        ]

    model = before.model
    if model.sources != after.model.sources:
        sources = take(
            model.sources.items(),
            after.model.sources.items(),
            lambda pair: f"cell:{pair[0][0]}",
        )
        model = replace(model, sources=dict(sources))

    link = before.allocation
    if link is not None:
        later = after.allocation
        assert later is not None
        a, b = link.base, later.base
        base = Allocation(
            {
                k: b.demands[k] if f"demand:{k}" in selected else v
                for k, v in a.demands.items()
            },
            {
                k: b.capacities[k] if f"capacity:{k}" in selected else v
                for k, v in a.capacities.items()
            },
            a.eligible,
            unit=a.unit,
            mode=a.mode,
            fixed=dict(
                take(
                    a.fixed.items(), b.fixed.items(), lambda pair: f"fixed:{pair[0][0]}"
                )
            ),
            evidence=take(a.evidence, b.evidence, lambda c: _endpoint(a, c.cell)),
        )
        quantities = {
            k: later.quantities[k] if _endpoint(a, k) in selected else table
            for k, table in link.quantities.items()
        }
        link = replace(link, base=base, quantities=quantities)

    return Problem(
        model,
        Assignment(
            take(
                before.observed.observations,
                after.observed.observations,
                lambda o: f"cell:{o.cell}",
            )
        ),
        take(before.coverage, after.coverage, lambda c: f"cell:{c.cell}"),
        assumptions=take(
            before.assumptions, after.assumptions, lambda r: f"assumption:{r.name}"
        ),
        allocation=link,
    )
