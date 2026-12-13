"""Finite controls for allocation eligibility, demands and capacities."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any

from ._assignment import Assignment, Section
from ._base import ModelError, _check_id
from ._sheaf import Sheaf
from .finite import Value, _check_value
from .flow import Allocation, Arc, Cut, Quantity, _quantity

type _Amounts = Mapping[Arc, Quantity]
type _Choices = Mapping[str, Value]
type _Conditions = Mapping[Arc, tuple[str, Value]]
type _Quantities = Mapping[str, tuple[str, Mapping[Any, Quantity]]]


def _quantity_tables(base: Allocation, quantities: _Quantities) -> _Quantities:
    if not isinstance(quantities, Mapping):
        raise ModelError("Expected a mapping of endpoint quantity tables")
    tables = {}
    for key, rule in quantities.items():
        _check_id(key)
        if key not in base.demands and key not in base.capacities:
            raise ModelError(f"Unknown allocation endpoint {key!r}")
        if base.demands.get(key) is not None or base.capacities.get(key) is not None:
            raise ModelError(
                f"Set the base amount for controlled endpoint {key!r} to None"
            )
        if (
            type(rule) is not tuple
            or len(rule) != 2
            or not isinstance(rule[1], Mapping)
        ):
            raise ModelError("Expected a (cell, quantity table) pair")
        cell, table = rule
        _check_id(cell)
        for value in table:
            _check_value(value)
        amounts = {v: _quantity(table[v], base.mode) for v in sorted(table, key=repr)}
        tables[key] = (cell, MappingProxyType(amounts))
    return MappingProxyType(dict(sorted(tables.items())))


@dataclass(frozen=True, slots=True)
class BoundCut:
    """A shortage for one specific binding of the controlling cells."""

    choices: _Choices
    cut: Cut


@dataclass(frozen=True, slots=True)
class AllocationRelation:
    """Finite choices enable arcs and select exact endpoint quantities."""

    base: Allocation
    when: _Conditions
    quantities: _Quantities
    controls: tuple[str, ...] = field(init=False)
    _optimistic: Mapping[str, Quantity] = field(init=False, repr=False, compare=False)
    _excluded: Mapping[str, frozenset[Value]] = field(
        init=False, repr=False, compare=False
    )

    def __init__(
        self,
        base: Allocation,
        *,
        when: _Conditions = MappingProxyType({}),
        quantities: _Quantities = MappingProxyType({}),
    ) -> None:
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
        quantities = _quantity_tables(base, quantities)
        committed: dict[str, Quantity] = dict.fromkeys(quantities, 0)
        for arc, amount in base.fixed.items():
            for key in arc:
                if key in committed:
                    committed[key] += amount
        optimistic = {}
        excluded: dict[str, set[Value]] = {}
        for key, (cell, table) in quantities.items():
            cells.add(cell)
            # Every completion must honor all fixed arcs. A value that
            # falls short at any endpoint cannot be chosen anywhere.
            required = committed[key]
            if required:
                excluded.setdefault(cell, set()).update(
                    v for v, q in table.items() if q < required
                )
            extreme = min if key in base.demands else max
            optimistic[key] = extreme(
                (q for q in table.values() if q >= required), default=required
            )
        object.__setattr__(self, "base", base)
        object.__setattr__(self, "when", MappingProxyType(dict(sorted(when.items()))))
        object.__setattr__(self, "quantities", quantities)
        object.__setattr__(self, "_optimistic", MappingProxyType(optimistic))
        object.__setattr__(
            self,
            "_excluded",
            MappingProxyType({k: frozenset(v) for k, v in excluded.items()}),
        )
        object.__setattr__(self, "controls", tuple(sorted(cells)))

    def _validate(self, model: Sheaf) -> None:
        for cell, value in self.when.values():
            model.base._require_cell(cell)
            if value not in model.stalks[cell]:
                raise ModelError(f"Value {value!r} outside controlling stalk {cell!r}")
        for key, (cell, table) in self.quantities.items():
            model.base._require_cell(cell)
            if table.keys() != set(model.stalks[cell]):
                raise ModelError(
                    f"Quantity table for {key!r} must cover exactly stalk {cell!r}"
                )

    @property
    def missing(self) -> tuple[str, ...]:
        """Relevant endpoints with neither a known amount nor a quantity table."""
        return tuple(
            key
            for part in self.base._parts
            for key in part.missing
            if key not in self.quantities
        )

    def _pin(self, domains: dict[str, tuple[Value, ...]]) -> None:
        for arc, (cell, value) in self.when.items():
            if self.base.fixed.get(arc, 0):
                domains[cell] = (value,) if value in domains[cell] else ()
        for cell, excluded in self._excluded.items():
            domains[cell] = tuple(v for v in domains[cell] if v not in excluded)

    def _blocks(self) -> Iterator[AllocationRelation]:
        """Split only where the original eligibility graph shares no capacity."""
        base = self.base
        if len(base._parts) == 1 and (
            not self.quantities
            or self.quantities.keys()
            <= base.demands.keys() | set(base._parts[0].resources)
        ):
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
                group,
                when={a: self.when[a] for a in part.arcs if a in self.when},
                quantities={
                    k: self.quantities[k]
                    for k in (*part.demands, *part.resources)
                    if k in self.quantities
                },
            )

    def bind(self, choices: _Choices) -> Allocation:
        """Resolve all quantities and fix disabled arcs to zero."""
        for cell in self.controls:
            if cell not in choices:
                raise ModelError(f"Missing choice for {cell!r}")
        return self._relax(choices)

    def _amount(self, key: str, choices: _Choices) -> Quantity:
        cell, table = self.quantities[key]
        if cell not in choices:
            return self._optimistic[key]
        if choices[cell] not in table:
            raise ModelError(f"Unknown quantity choice for {cell!r}")
        return table[choices[cell]]

    def _relax(self, choices: _Choices) -> Allocation:
        """Unbound cells allow all arcs, minimum demand and maximum supply."""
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
        if not self.quantities and fixed == base.fixed:
            return base
        demands, capacities = dict(base.demands), dict(base.capacities)
        for key in self.quantities:
            target = demands if key in demands else capacities
            target[key] = self._amount(key, choices)
        return replace(base, demands=demands, capacities=capacities, fixed=fixed)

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
        """Recheck a previously valid flow against the current binding."""
        if self.quantities:
            totals: dict[str, Quantity] = dict.fromkeys(self.quantities, 0)
            for arc, amount in amounts.items():
                for key in arc:
                    if key in totals:
                        totals[key] += amount
            for key, total in totals.items():
                limit = self._amount(key, choices)
                if total > limit or (key in self.base.demands and total != limit):
                    return False
        return all(
            cell not in choices or choices[cell] == required or not amounts.get(arc, 0)
            for arc, (cell, required) in self.when.items()
        )

    def _accepts(self, values: _Choices, amounts: _Amounts) -> bool:
        if self.quantities:
            try:
                return self.bind(values).verify(amounts)
            except ModelError:
                return False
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
