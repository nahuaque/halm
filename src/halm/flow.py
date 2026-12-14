"""Exact allocation of demand across eligible resources in one declared unit."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from fractions import Fraction
from types import MappingProxyType
from typing import Literal

from ._base import ModelError, _check_id
from ._evidence import Coverage, _Status, _status
from ._network import Arc, Budget, Network, Quantity, Stopped, _Computation
from ._reachability import Reachability, _reachability

__all__ = [
    "Allocation",
    "Arc",
    "Cut",
    "FlowComponent",
    "FlowResult",
    "Quantity",
    "Reachability",
]

type _Mode = Literal["integer", "rational"]
type _Amounts = Mapping[str, Quantity | None]
type _Flow = Mapping[Arc, Quantity]
type _Feasibility = Literal["feasible", "infeasible", "undetermined"]
type _Multiplicity = Literal["zero", "one", "multiple", "undetermined"]


def _budget(max_searches: int, cancelled: Callable[[], bool] | None) -> Budget:
    if type(max_searches) is not int or max_searches < 0:
        raise ModelError("max_searches must be a nonnegative integer")
    return Budget(max_searches, cancelled)


def _quantity(value: Quantity, mode: _Mode) -> Quantity:
    if type(value) not in (int, Fraction) or value < 0:
        raise ModelError("Expected a nonnegative integer or Fraction")
    if mode == "integer":
        if value.denominator != 1:
            raise ModelError("Indivisible units require whole quantities")
        return int(value)
    return Fraction(value)


def _amounts(values: _Amounts, mode: _Mode) -> _Amounts:
    for key in values:
        _check_id(key)
    return MappingProxyType(
        {
            k: None if v is None else _quantity(v, mode)
            for k, v in sorted(values.items())
        }
    )


@dataclass(frozen=True, slots=True)
class Cut:
    """A deficient demand set and a partial allocation attaining the bound."""

    unit: str
    demands: tuple[str, ...]
    resources: tuple[str, ...]
    required: Quantity
    available: Quantity
    partial: _Flow

    @property
    def shortfall(self) -> Quantity:
        return self.required - self.available


@dataclass(frozen=True, slots=True)
class _Part:
    demands: tuple[str, ...]
    resources: tuple[str, ...]
    arcs: tuple[Arc, ...]
    missing: tuple[str, ...]
    coverage: tuple[Coverage, ...]

    @property
    def evidence(self) -> _Status:
        status = _status(self.coverage)
        return "open" if self.missing and status == "closed" else status


def _joint_evidence(parts: Iterable[_Part]) -> _Status:
    statuses = {part.evidence for part in parts}
    if "incomparable" in statuses:
        return "incomparable"
    return "open" if "open" in statuses else "closed"


@dataclass(frozen=True, slots=True)
class FlowComponent(_Part):
    """The decision for one connected group of demands and resources."""

    computation: _Computation
    searches: int
    witness: _Flow | None
    cut: Cut | None
    forced: _Flow
    multiplicity: _Multiplicity

    @property
    def feasibility(self) -> _Feasibility:
        if self.cut is not None:
            return "infeasible"
        return "feasible" if self.witness is not None else "undetermined"


@dataclass(frozen=True, slots=True)
class FlowResult:
    """Joint claims and independently checkable component results."""

    unit: str
    mode: _Mode
    components: tuple[FlowComponent, ...]
    computation: _Computation
    searches: int
    max_searches: int

    @property
    def evidence(self) -> _Status:
        return _joint_evidence(self.components)

    @property
    def cuts(self) -> tuple[Cut, ...]:
        return tuple(part.cut for part in self.components if part.cut is not None)

    @property
    def feasibility(self) -> _Feasibility:
        if self.cuts:
            return "infeasible"
        if all(part.witness is not None for part in self.components):
            return "feasible"
        return "undetermined"

    @property
    def multiplicity(self) -> _Multiplicity:
        if self.cuts:
            return "zero"
        if self.feasibility != "feasible":
            return "undetermined"
        if any(part.multiplicity == "multiple" for part in self.components):
            return "multiple"
        if all(part.multiplicity == "one" for part in self.components):
            return "one"
        return "undetermined"

    @property
    def witness(self) -> _Flow | None:
        amounts: dict[Arc, Quantity] = {}
        for part in self.components:
            if part.witness is None:
                return None
            amounts.update(part.witness)
        return MappingProxyType(amounts)

    @property
    def forced(self) -> _Flow:
        if self.feasibility != "feasible":
            return MappingProxyType({})
        return MappingProxyType(
            {a: v for p in self.components for a, v in p.forced.items()}
        )


@dataclass(frozen=True, slots=True)
class Allocation:
    """A bipartite graph. Each fixed arc carries exactly its declared quantity."""

    demands: _Amounts
    capacities: _Amounts
    eligible: tuple[Arc, ...]
    unit: str
    mode: _Mode
    fixed: _Flow
    evidence: tuple[Coverage, ...]
    _remaining: Mapping[str, Quantity] = field(init=False, repr=False, compare=False)
    _parts: tuple[_Part, ...] = field(init=False, repr=False, compare=False)

    def __init__(
        self,
        demands: _Amounts,
        capacities: _Amounts,
        eligible: Iterable[Arc],
        *,
        unit: str,
        mode: _Mode = "integer",
        fixed: _Flow | None = None,
        evidence: Iterable[Coverage] = (),
    ) -> None:
        _check_id(unit)
        if mode not in ("integer", "rational"):
            raise ModelError("Expected integer or rational mode")
        demands, capacities = _amounts(demands, mode), _amounts(capacities, mode)
        if demands.keys() & capacities.keys():
            raise ModelError("Demand and resource IDs must be disjoint")
        quantities = {**demands, **capacities}
        arcs = set()
        for edge in eligible:
            if type(edge) is not tuple or len(edge) != 2:
                raise ModelError("Expected a (demand, resource) pair")
            d, r = edge
            _check_id(d)
            _check_id(r)
            if d not in demands or r not in capacities:
                raise ModelError(f"Unknown endpoint in {edge!r}")
            if edge in arcs:
                raise ModelError(f"Duplicate eligible arc {edge!r}")
            arcs.add(edge)

        remaining = {k: v for k, v in quantities.items() if v is not None}
        pins = {}
        if fixed is not None:
            if not fixed.keys() <= arcs:
                raise ModelError("Fixed arcs must be eligible")
            for edge, amount in sorted(fixed.items()):
                pins[edge] = _quantity(amount, mode)
                for endpoint in edge:
                    if endpoint in remaining:
                        remaining[endpoint] -= pins[edge]
                        if remaining[endpoint] < 0:
                            raise ModelError(
                                f"Fixed amounts exceed quantity at {endpoint!r}"
                            )

        records = {}
        for item in evidence:
            if not isinstance(item, Coverage) or item.cell not in quantities:
                raise ModelError("Expected coverage of a demand or resource")
            key = (item.cell, item.source)
            if key in records:
                raise ModelError(f"Duplicate evidence for {key!r}")
            records[key] = item
        object.__setattr__(self, "unit", unit)
        object.__setattr__(self, "mode", mode)
        object.__setattr__(self, "demands", demands)
        object.__setattr__(self, "capacities", capacities)
        object.__setattr__(self, "eligible", tuple(sorted(arcs)))
        object.__setattr__(self, "fixed", MappingProxyType(pins))
        object.__setattr__(self, "evidence", tuple(records[k] for k in sorted(records)))
        object.__setattr__(self, "_remaining", MappingProxyType(remaining))
        object.__setattr__(self, "_parts", tuple(self._partition()))

    def _partition(self) -> Iterator[_Part]:
        neighbors: dict[str, list[str]] = {
            k: [] for k in (*self.demands, *self.capacities)
        }
        for d, r in self.eligible:
            neighbors[d].append(r)
            neighbors[r].append(d)
        records: dict[str, list[Coverage]] = {}
        for item in self.evidence:
            records.setdefault(item.cell, []).append(item)
        seen = set()
        for start in self.demands:
            if start in seen:
                continue
            group = {start}
            stack = [start]
            while stack:
                for target in neighbors[stack.pop()]:
                    if target not in group:
                        group.add(target)
                        stack.append(target)
            seen.update(group)
            cells = sorted(group)
            demands = tuple(c for c in cells if c in self.demands)
            resources = tuple(c for c in cells if c in self.capacities)
            yield _Part(
                demands,
                resources,
                tuple((d, r) for d in demands for r in neighbors[d]),
                tuple(c for c in cells if c not in self._remaining),
                tuple(item for c in cells for item in records.get(c, ())),
            )

    def solve(
        self, *, max_searches: int = 10_000, cancelled: Callable[[], bool] | None = None
    ) -> FlowResult:
        """Decide feasibility and test which eligible quantities can vary."""
        work = _budget(max_searches, cancelled)
        components = tuple(self._solve(part, work) for part in self._parts)
        return FlowResult(
            self.unit, self.mode, components, work.status, work.searches, max_searches
        )

    def reachability(
        self,
        groups: Mapping[str, str],
        totals: Mapping[str, Quantity],
        *,
        max_searches: int = 10_000,
        cancelled: Callable[[], bool] | None = None,
    ) -> Reachability:
        """Group feasible resource counts by reachability under one-unit transfers.

        Assign each resource to one group and give each group an exact total.
        For small integer models only. All candidate distributions share the
        residual search budget. Incomplete results withhold the partition.
        """
        if self.mode != "integer":
            raise ModelError("Unit transfers require integer mode")
        if groups.keys() != self.capacities.keys():
            raise ModelError("Assign exactly one group to each resource")
        for group in groups.values():
            _check_id(group)
        if set(groups.values()) != totals.keys():
            raise ModelError("Provide exactly one total per group")
        counts = {g: int(_quantity(v, "integer")) for g, v in totals.items()}
        return _reachability(
            self,
            dict(groups),
            counts,
            _joint_evidence(self._parts),
            _budget(max_searches, cancelled),
        )

    def _solve(
        self, part: _Part, work: Budget, *, classify: bool = True
    ) -> FlowComponent:
        start = work.searches
        witness = None
        cut = None
        forced: dict[Arc, Quantity] = {}
        multiplicity: _Multiplicity = "undetermined"
        try:
            if part.evidence == "closed":
                work.poll()
                demands = {d: self._remaining[d] for d in part.demands}
                capacities = {r: self._remaining[r] for r in part.resources}
                free = tuple(a for a in part.arcs if a not in self.fixed)
                network = Network(demands, capacities, free, work)
                blocked = network.fill()
                amounts = MappingProxyType(
                    {
                        a: self.fixed[a] if a in self.fixed else network.quantity(a)
                        for a in part.arcs
                    }
                )
                if blocked is not None:
                    left = tuple(d for d in part.demands if d in blocked)
                    right = tuple(r for r in part.resources if r in blocked)
                    cut = Cut(
                        self.unit,
                        left,
                        right,
                        sum(demands[d] for d in left),
                        sum(capacities[r] for r in right),
                        amounts,
                    )
                    if not self._valid_cut(part, cut):
                        raise RuntimeError("Invalid allocation cut")
                    multiplicity = "zero"
                else:
                    if not self._valid(part, amounts, complete=True):
                        raise RuntimeError("Invalid allocation witness")
                    witness = amounts
                    if classify:
                        for arc in part.arcs:
                            if arc not in self.fixed and network.variable(arc):
                                multiplicity = "multiple"
                            else:
                                forced[arc] = amounts[arc]
                        if multiplicity != "multiple":
                            multiplicity = "one"
        except Stopped:
            forced.clear()
        return FlowComponent(
            demands=part.demands,
            resources=part.resources,
            arcs=part.arcs,
            missing=part.missing,
            coverage=part.coverage,
            computation=work.status if part.evidence == "closed" else "complete",
            searches=work.searches - start,
            witness=witness,
            cut=cut,
            forced=MappingProxyType(forced),
            multiplicity=multiplicity,
        )

    def verify(self, witness: _Flow) -> bool:
        """Check eligibility, commitments, conservation and capacity without searching."""
        if not isinstance(witness, Mapping) or not witness.keys() <= set(self.eligible):
            return False
        return all(
            part.evidence == "closed" and self._valid(part, witness, complete=True)
            for part in self._parts
        )

    def _valid(self, part: _Part, amounts: _Flow, *, complete: bool) -> bool:
        totals: dict[str, Quantity] = dict.fromkeys((*part.demands, *part.resources), 0)
        for arc in part.arcs:
            try:
                value = _quantity(amounts.get(arc, 0), self.mode)
            except ModelError:
                return False
            if arc in self.fixed and value != self.fixed[arc]:
                return False
            d, r = arc
            totals[d] += value
            totals[r] += value
        for d in part.demands:
            demand = self.demands[d]
            if (
                demand is None
                or totals[d] > demand
                or (complete and totals[d] != demand)
            ):
                return False
        for r in part.resources:
            capacity = self.capacities[r]
            if capacity is None or totals[r] > capacity:
                return False
        return True

    def verify_cut(self, cut: Cut) -> bool:
        """Check the shortage bound and an allocation attaining it, without a new solve."""
        if not isinstance(cut, Cut) or cut.unit != self.unit:
            return False
        if (
            not isinstance(cut.demands, tuple)
            or not cut.demands
            or any(type(d) is not str for d in cut.demands)
        ):
            return False
        part = next((p for p in self._parts if cut.demands[0] in p.demands), None)
        return (
            part is not None
            and part.evidence == "closed"
            and self._valid_cut(part, cut)
        )

    def _valid_cut(self, part: _Part, cut: Cut) -> bool:
        if not isinstance(cut.partial, Mapping) or not cut.partial.keys() <= set(
            part.arcs
        ):
            return False
        if not self._valid(part, cut.partial, complete=False):
            return False
        try:
            required = _quantity(cut.required, self.mode)
            available = _quantity(cut.available, self.mode)
        except ModelError:
            return False
        left = set(cut.demands)
        if not left or tuple(sorted(left.intersection(part.demands))) != cut.demands:
            return False
        right = {r for d, r in part.arcs if d in left and (d, r) not in self.fixed}
        if tuple(sorted(right)) != cut.resources:
            return False
        if required != sum(self._remaining[d] for d in left):
            return False
        if available != sum(self._remaining[r] for r in right):
            return False
        # The neighborhood bounds supply from above. The partial flow must
        # account for every other unit in the component, proving tightness.
        unfilled = sum(self._remaining[d] for d in part.demands) - sum(
            cut.partial.get(a, 0) for a in part.arcs if a not in self.fixed
        )
        return required - available == unfilled > 0
