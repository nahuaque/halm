"""Deterministic residual searches for a bipartite allocation."""

from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

type Arc = tuple[str, str]
type Quantity = int | Fraction
type _Node = str | int
type _Computation = Literal["complete", "limited", "cancelled"]

# Caller IDs are strings, so neither boundary can collide with an endpoint.
_SOURCE, _SINK = 0, 1


class Stopped(Exception):
    """No conclusion can be drawn from an interrupted reachability check."""


@dataclass(slots=True)
class Budget:
    limit: int
    cancelled: Callable[[], bool] | None
    searches: int = 0
    status: _Computation = "complete"

    def poll(self) -> None:
        if (
            self.status == "complete"
            and self.cancelled is not None
            and self.cancelled()
        ):
            self.status = "cancelled"
        if self.status != "complete":
            raise Stopped

    def start(self) -> None:
        self.poll()
        if self.searches == self.limit:
            self.status = "limited"
            raise Stopped
        self.searches += 1


class Network:
    """One connected component after exact commitments have been subtracted."""

    def __init__(
        self,
        demands: Mapping[str, Quantity],
        capacities: Mapping[str, Quantity],
        arcs: tuple[Arc, ...],
        budget: Budget,
    ) -> None:
        self.budget = budget
        self.residual: dict[_Node, dict[_Node, Quantity]] = {}
        total = sum(demands.values())
        for demand, amount in demands.items():
            self._add(_SOURCE, demand, amount)
        for demand, resource in arcs:
            self._add(demand, resource, total)
        for resource, amount in capacities.items():
            self._add(resource, _SINK, amount)

    def _add(self, left: _Node, right: _Node, amount: Quantity) -> None:
        self.residual.setdefault(left, {})[right] = amount
        self.residual.setdefault(right, {})[left] = 0

    def _search(
        self, start: _Node, end: _Node, *, skip_direct: bool = False
    ) -> dict[_Node, _Node]:
        """Return a shortest path's parents, or the whole reachable side of a cut."""
        self.budget.start()
        parents = {start: start}
        queue = deque([start])
        while queue:
            self.budget.poll()
            u = queue.popleft()
            for v, remaining in self.residual[u].items():
                if not remaining or v in parents:
                    continue
                if skip_direct and u == start and v == end:
                    continue
                parents[v] = u
                if v == end:
                    return parents
                queue.append(v)
        return parents

    def fill(self) -> set[_Node] | None:
        """Saturate every demand or return the source side of a minimum cut."""
        while any(self.residual[_SOURCE].values()):
            parents = self._search(_SOURCE, _SINK)
            if _SINK not in parents:
                return set(parents)
            path = []
            node: _Node = _SINK
            while node != _SOURCE:
                path.append((parents[node], node))
                node = parents[node]
            amount = min(self.residual[u][v] for u, v in path)
            for u, v in path:
                self.residual[u][v] -= amount
                self.residual[v][u] += amount
        return None

    def quantity(self, arc: Arc) -> Quantity:
        demand, resource = arc
        return self.residual[resource][demand]

    def variable(self, arc: Arc) -> bool:
        """Changing an arc requires a residual cycle with a genuine return path."""
        left, right = arc
        for u, v in ((left, right), (right, left)):
            if self.residual[u][v] and u in self._search(v, u, skip_direct=True):
                return True
        return False
