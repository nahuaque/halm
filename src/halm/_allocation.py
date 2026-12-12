"""Declarative links between finite choices and eligible allocation arcs."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from ._assignment import Assignment, Section
from ._base import ModelError, _check_id
from ._sheaf import Sheaf
from .finite import Value, _check_value
from .flow import Allocation, Arc, Cut, Quantity

type _Amounts = Mapping[Arc, Quantity]
type _Choices = Mapping[str, Value]
type _Conditions = Mapping[Arc, tuple[str, Value]]


@dataclass(frozen=True, slots=True)
class BoundCut:
    """A shortage for one specific binding of the controlling cells."""

    choices: _Choices
    cut: Cut


@dataclass(frozen=True, slots=True)
class AllocationRelation:
    """An arc is available when its controlling cell equals the specified value."""

    base: Allocation
    when: _Conditions
    controls: tuple[str, ...] = field(init=False)

    def __init__(self, base: Allocation, *, when: _Conditions) -> None:
        if not isinstance(base, Allocation) or not isinstance(when, Mapping):
            raise ModelError("Expected an Allocation and a mapping of arc conditions")
        if not when.keys() <= set(base.eligible):
            raise ModelError("Conditions must refer to eligible arcs")
        cells = set()
        for condition in when.values():
            if type(condition) is not tuple or len(condition) != 2:
                raise ModelError("Expected a (cell, value) condition")
            cell, value = condition
            _check_id(cell)
            _check_value(value)
            cells.add(cell)
        object.__setattr__(self, "base", base)
        object.__setattr__(self, "when", MappingProxyType(dict(sorted(when.items()))))
        object.__setattr__(self, "controls", tuple(sorted(cells)))

    def _validate(self, model: Sheaf) -> None:
        for cell, value in self.when.values():
            model.base._require_cell(cell)
            if value not in model.stalks[cell]:
                raise ModelError(f"Value {value!r} outside controlling stalk {cell!r}")

    def _blocks(self) -> Iterator[AllocationRelation]:
        """Split only where the original eligibility graph shares no capacity."""
        base = self.base
        if len(base._parts) == 1:
            yield self
            return
        for part in base._parts:
            group = Allocation(
                {d: base.demands[d] for d in part.demands},
                {r: base.capacities[r] for r in part.resources},
                part.arcs,
                unit=base.unit,
                mode=base.mode,
                fixed={a: base.fixed[a] for a in part.arcs if a in base.fixed},
                evidence=part.coverage,
            )
            yield AllocationRelation(
                group, when={a: self.when[a] for a in part.arcs if a in self.when}
            )

    def bind(self, choices: _Choices) -> Allocation:
        """Fix disabled arcs to zero, retaining all obligations and evidence."""
        for cell in self.controls:
            if cell not in choices:
                raise ModelError(f"Missing choice for {cell!r}")
        return self._relax(choices)

    def _relax(self, choices: _Choices) -> Allocation:
        """Unbound cells retain all arcs. Only failure prunes a partial assignment."""
        for cell in self.controls:
            if cell in choices:
                _check_value(choices[cell])
        base = self.base
        fixed = dict(base.fixed)
        for arc, (cell, value) in self.when.items():
            if cell in choices and choices[cell] != value:
                if fixed.get(arc, 0):
                    raise ModelError(f"Choice contradicts fixed arc {arc!r}")
                fixed[arc] = 0
        if fixed == base.fixed:
            return base
        return Allocation(
            base.demands,
            base.capacities,
            base.eligible,
            unit=base.unit,
            mode=base.mode,
            fixed=fixed,
            evidence=base.evidence,
        )

    def verify_cut(self, failure: BoundCut) -> bool:
        """Check the conditional shortage against its original capacity group."""
        if not isinstance(failure, BoundCut) or not isinstance(failure.cut, Cut):
            return False
        if not isinstance(failure.choices, Mapping) or not failure.cut.demands:
            return False
        for block in self._blocks():
            if failure.cut.demands[0] not in block.base.demands:
                continue
            if not set(failure.choices).issubset(block.controls):
                return False
            try:
                return block._relax(failure.choices).verify_cut(failure.cut)
            except ModelError:
                return False
        return False

    def _matches(self, choices: _Choices, amounts: _Amounts) -> bool:
        """A previous flow survives if every used arc is still enabled."""
        return all(
            cell not in choices or choices[cell] == required or not amounts.get(arc, 0)
            for arc, (cell, required) in self.when.items()
        )

    def _accepts(self, values: _Choices, amounts: _Amounts) -> bool:
        return self.base.verify(amounts) and self._matches(values, amounts)


@dataclass(frozen=True, slots=True)
class AllocatedSection(Section):
    """A complete finite section with one verified joint allocation."""

    allocation: _Amounts

    def __init__(
        self,
        model: Sheaf,
        assignment: Assignment,
        relation: AllocationRelation,
        allocation: _Amounts,
    ) -> None:
        Section.__init__(self, model, assignment)
        relation._validate(model)
        amounts = MappingProxyType(dict(allocation))
        if not relation._accepts(self.values, amounts):
            raise ModelError("Allocation does not satisfy this section")
        object.__setattr__(self, "allocation", amounts)
