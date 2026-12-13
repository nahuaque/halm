"""Cited observations, local comparisons and complete sections."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Literal, cast

from ._base import Cover, ModelError, _check_id
from .finite import Value, _check_value, _sources

if TYPE_CHECKING:
    from ._sheaf import Sheaf


type _SortKey = tuple[int, int | str | tuple[_SortKey, ...]]


def _value_key(value: Value) -> _SortKey:
    if isinstance(value, int):
        return (0, value)
    if isinstance(value, str):
        return (1, value)
    return (2, tuple(_value_key(item) for item in value))


@dataclass(frozen=True, slots=True)
class Observation:
    """One value observed at a cell, optionally supported by source IDs."""

    cell: str
    value: Value
    sources: tuple[str, ...]

    def __init__(self, cell: str, value: Value, sources: Iterable[str] = ()) -> None:
        _check_id(cell)
        _check_value(value)
        object.__setattr__(self, "cell", cell)
        object.__setattr__(self, "value", value)
        object.__setattr__(self, "sources", _sources(sources))


@dataclass(frozen=True, slots=True)
class Assignment:
    """Partial observations. Equal claims share citations, conflicting claims coexist."""

    observations: tuple[Observation, ...]

    def __init__(
        self, values: Mapping[str, Value] | Iterable[Observation] = ()
    ) -> None:
        items: Iterable[Observation]
        if isinstance(values, Mapping):
            # An Iterable[Observation] could itself be a mapping. Observation
            # validates every key at runtime, including that ambiguous case.
            entries = cast(Mapping[str, Value], values)
            items = (Observation(cell, value) for cell, value in entries.items())
        else:
            items = values
        groups: dict[tuple[str, Value], set[str]] = defaultdict(set)
        for item in items:
            if not isinstance(item, Observation):
                raise ModelError("Expected a mapping or an iterable of observations")
            groups[item.cell, item.value].update(item.sources)
        observations = tuple(
            Observation(cell, value, groups[cell, value])
            for cell, value in sorted(
                groups, key=lambda pair: (pair[0], _value_key(pair[1]))
            )
        )
        object.__setattr__(self, "observations", observations)


@dataclass(frozen=True, slots=True)
class Projection:
    """An observation paired with its image at the comparison cell."""

    observation: Observation
    value: Value


@dataclass(frozen=True, slots=True)
class Comparison:
    """Compare direct and projected observations in one common stalk."""

    target: str
    projections: tuple[Projection, ...]

    @property
    def status(self) -> Literal["agree", "mismatch", "unevaluated"]:
        if len(self.projections) < 2:
            return "unevaluated"
        first = self.projections[0].value
        if any(p.value != first for p in self.projections):
            return "mismatch"
        return "agree"


@dataclass(frozen=True, slots=True)
class CheckResult:
    """Agreement of available observations and coverage of the original base."""

    comparisons: Mapping[str, Comparison]
    missing: tuple[str, ...]
    unevaluated_covers: tuple[Cover, ...]

    @property
    def mismatches(self) -> tuple[Comparison, ...]:
        return tuple(c for c in self.comparisons.values() if c.status == "mismatch")

    @property
    def is_section(self) -> bool:
        return not self.missing and not self.mismatches


def _validate(model: Sheaf, assignment: Assignment) -> None:
    """Validate individual observations without projecting or merging them."""
    if not isinstance(assignment, Assignment):
        raise ModelError("Expected an Assignment")
    for item in assignment.observations:
        model.base._require_cell(item.cell)
        if item.value not in model.stalks[item.cell]:
            raise ModelError(f"Value {item.value!r} outside stalk {item.cell!r}")


def check(model: Sheaf, assignment: Assignment) -> CheckResult:
    """Compare at shared targets without turning projections into observations."""
    _validate(model, assignment)
    direct: dict[str, dict[Observation, Value]] = defaultdict(dict)
    for item in assignment.observations:
        refs = model.sources.get((item.cell, item.value), ())
        if refs:
            item = Observation(item.cell, item.value, item.sources + refs)
        direct[item.cell][item] = item.value

    missing = tuple(cell for cell in model.base.cells if cell not in direct)
    skipped = tuple(
        (p, q) for p, q in model.base.covers if p not in direct or q not in direct
    )
    comparisons = {}
    # Use the original observation as the key. A commuting diamond can
    # deliver it twice, but a second path is not a second observation.
    pending: dict[str, dict[Observation, Value]] = defaultdict(dict)
    for cell in model.base.cells:
        local = direct.get(cell, {})
        # A target is still a comparison site if every input is missing.
        has_predecessors = cell in pending
        incoming = pending.pop(cell, {})
        if has_predecessors or len(local) > 1:
            incoming.update(local)
            projections = tuple(Projection(obs, val) for obs, val in incoming.items())
            comparisons[cell] = Comparison(cell, projections)

        # A supplied value is the next comparison boundary. Across missing
        # intermediates, carry the upstream evidence to the next observation.
        for child in model.base.successors(cell):
            table = model.restrictions[cell, child]
            target = pending[child]
            for obs, value in (local or incoming).items():
                target[obs] = table[value]

    return CheckResult(MappingProxyType(comparisons), missing, skipped)


@dataclass(frozen=True, slots=True)
class Section:
    """A complete assignment validated against a particular sheaf."""

    model: Sheaf = field(repr=False)
    assignment: Assignment = field(repr=False)
    values: Mapping[str, Value]

    def __init__(self, model: Sheaf, assignment: Assignment) -> None:
        result = model.check(assignment)
        if result.mismatches:
            targets = tuple(c.target for c in result.mismatches)
            raise ModelError(f"Conflicting observations at {targets!r}")
        if result.missing:
            raise ModelError(f"Missing observations at {result.missing!r}")
        values = {item.cell: item.value for item in assignment.observations}
        object.__setattr__(self, "model", model)
        object.__setattr__(self, "assignment", assignment)
        object.__setattr__(self, "values", MappingProxyType(values))
