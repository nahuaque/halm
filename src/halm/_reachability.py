"""Exact single-unit reachability of resource counts under joint subtotals."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Literal

from ._evidence import _Status
from ._network import Arc, Budget, Network, Quantity, Stopped, _Computation

if TYPE_CHECKING:
    from .flow import Allocation

type _Counts = tuple[int, ...]
type _Flow = Mapping[Arc, Quantity]
type _Connectivity = Literal["connected", "disconnected", "infeasible", "undetermined"]


@dataclass(frozen=True, slots=True)
class Reachability:
    """Components of resource count vectors, with one full flow per vector.

    Coordinates follow `resources`. Vectors within each component and the
    components themselves are ordered lexicographically.
    """

    unit: str
    resources: tuple[str, ...]
    components: tuple[tuple[_Counts, ...], ...]
    witnesses: Mapping[_Counts, _Flow]
    evidence: _Status
    computation: _Computation
    searches: int
    max_searches: int

    @property
    def connectivity(self) -> _Connectivity:
        """A single feasible distribution is connected. An empty set is infeasible."""
        if self.evidence != "closed" or self.computation != "complete":
            return "undetermined"
        if not self.components:
            return "infeasible"
        return "connected" if len(self.components) == 1 else "disconnected"


def _candidates(
    bounds: dict[str, int], groups: Mapping[str, str], totals: Mapping[str, int]
) -> Iterator[dict[str, int]]:
    """Enumerate bounded splits in resource order, without expanding unit ranges."""
    resources = tuple(bounds)
    suffix = dict.fromkeys(totals, 0)
    later = {}
    for r in reversed(resources):
        g = groups[r]
        later[r] = suffix[g]
        suffix[g] += bounds[r]
    if any(not 0 <= t <= suffix[g] for g, t in totals.items()):
        return

    # Start each coordinate at the least value that leaves enough capacity
    # later in its group. Every prefix can be completed, even for interleaved
    # groups. Carry to the rightmost coordinate that can still increase.
    left = dict(totals)
    split: dict[str, int] = {}
    i = 0
    while True:
        while i < len(resources):
            r = resources[i]
            g = groups[r]
            split[r] = max(0, left[g] - later[r])
            left[g] -= split[r]
            i += 1
        yield split.copy()
        while i:
            i -= 1
            r = resources[i]
            g = groups[r]
            if left[g] and split[r] < bounds[r]:
                split[r] += 1
                left[g] -= 1
                i += 1
                break
            left[g] += split[r]
        else:
            return


def _distributions(
    model: "Allocation",
    groups: Mapping[str, str],
    totals: Mapping[str, int],
    work: Budget,
) -> Iterator[tuple[_Counts, _Flow]]:
    demands = {d: int(model._remaining[d]) for d in model.demands}
    free = tuple(a for a in model.eligible if a not in model.fixed)
    fixed = dict.fromkeys(model.capacities, 0)
    remaining = dict(totals)
    for (_, r), value in model.fixed.items():
        fixed[r] += int(value)
        remaining[groups[r]] -= int(value)
    if sum(remaining.values()) != sum(demands.values()):
        return

    bounds = dict.fromkeys(model.capacities, 0)
    for d, r in free:
        bounds[r] += demands[d]
    for r in bounds:
        bounds[r] = min(bounds[r], int(model._remaining.get(r, 0)))

    for split in _candidates(bounds, groups, remaining):
        work.poll()
        # The proposed resource limits sum to residual demand. A full flow
        # therefore realizes every limit exactly, including across components.
        network = Network(demands, split, free, work)
        if demands and network.fill() is not None:
            continue
        vector = tuple(fixed[r] + split[r] for r in model.capacities)
        witness = {
            a: model.fixed[a] if a in model.fixed else network.quantity(a)
            for a in model.eligible
        }
        yield vector, MappingProxyType(witness)


def _transfers(
    vector: _Counts, indices: Mapping[str, list[int]], work: Budget
) -> Iterator[_Counts]:
    """Propose one transfer within a group, allowing any internal rerouting."""
    counts = list(vector)
    for positions in indices.values():
        for i in positions:
            if not counts[i]:
                continue
            work.poll()
            counts[i] -= 1
            for j in positions:
                if i != j:
                    counts[j] += 1
                    yield tuple(counts)
                    counts[j] -= 1
            counts[i] += 1


def _components(
    witnesses: Mapping[_Counts, _Flow], groups: tuple[str, ...], work: Budget
) -> Iterator[tuple[_Counts, ...]]:
    """Visit feasible transfers without constructing the full adjacency matrix."""
    if not witnesses:
        return
    # Avoid proposing moves to or from resources with a forced count.
    first = next(iter(witnesses))
    indices: dict[str, list[int]] = {}
    for i, g in enumerate(groups):
        if any(x[i] != first[i] for x in witnesses):
            indices.setdefault(g, []).append(i)
    unseen = set(witnesses)
    for root in witnesses:
        if root not in unseen:
            continue
        unseen.remove(root)
        stack = [root]
        component = [root]
        while stack and unseen:
            for target in _transfers(stack.pop(), indices, work):
                if target in unseen:
                    unseen.remove(target)
                    component.append(target)
                    stack.append(target)
        yield tuple(sorted(component))


def _reachability(
    model: "Allocation",
    groups: Mapping[str, str],
    totals: Mapping[str, int],
    evidence: _Status,
    work: Budget,
) -> Reachability:
    resources = tuple(model.capacities)
    witnesses: dict[_Counts, _Flow] = {}
    components: tuple[tuple[_Counts, ...], ...] = ()
    if evidence == "closed":
        try:
            work.poll()
            witnesses = dict(_distributions(model, groups, totals, work))
            components = tuple(
                _components(witnesses, tuple(groups[r] for r in resources), work)
            )
        except Stopped:
            witnesses.clear()
    return Reachability(
        model.unit,
        resources,
        components,
        MappingProxyType(witnesses),
        evidence,
        work.status,
        work.searches,
        work.limit,
    )
