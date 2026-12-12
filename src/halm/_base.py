"""Finite partially ordered sets, given by their cover relations."""

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter
from heapq import heappop, heappush
from types import MappingProxyType

type Cover = tuple[str, str]


class ModelError(ValueError):
    """The supplied data cannot define the requested model or restriction."""


def _check_id(cell: str) -> None:
    if type(cell) is not str or not cell.strip():
        raise ModelError(f"Expected a nonempty string cell ID, got {cell!r}")


@dataclass(frozen=True, slots=True)
class Base:
    """A finite poset with deterministic topological cell order and strict covers."""

    cells: tuple[str, ...]
    covers: tuple[Cover, ...]
    _children: Mapping[str, tuple[str, ...]] = field(
        init=False, repr=False, compare=False
    )
    _rank: Mapping[str, int] = field(init=False, repr=False, compare=False)

    def __init__(self, cells: Iterable[str], covers: Iterable[Cover] = ()) -> None:
        if isinstance(cells, str):
            raise ModelError("Pass a collection of cell IDs")
        children: dict[str, set[str]] = {}
        for cell in cells:
            _check_id(cell)
            if cell in children:
                raise ModelError(f"Duplicate cell ID {cell!r}")
            children[cell] = set()

        for edge in covers:
            if type(edge) is not tuple or len(edge) != 2:
                raise ModelError(f"Expected a pair of cell IDs, got {edge!r}")
            source, target = edge
            for endpoint in edge:
                _check_id(endpoint)
                if endpoint not in children:
                    raise ModelError(f"Unknown endpoint {endpoint!r} in cover {edge!r}")
            if target in children[source]:
                raise ModelError(f"Duplicate cover {edge!r}")
            children[source].add(target)

        graph: TopologicalSorter[str] = TopologicalSorter()
        for cell in sorted(children):
            graph.add(cell)
            for target in sorted(children[cell]):
                graph.add(target, cell)
        try:
            order = tuple(graph.static_order())
        except CycleError as exc:
            raise ModelError(f"Cycle in base: {' -> '.join(exc.args[1])}") from exc

        outgoing = {cell: tuple(sorted(children[cell])) for cell in order}
        edges = tuple((cell, target) for cell in order for target in outgoing[cell])
        object.__setattr__(self, "cells", order)
        object.__setattr__(self, "covers", edges)
        object.__setattr__(self, "_children", MappingProxyType(outgoing))
        object.__setattr__(
            self, "_rank", MappingProxyType({cell: i for i, cell in enumerate(order)})
        )

        # A cover has no intermediate cell, even when its stalk is empty.
        for cell, direct in children.items():
            if len(direct) > 1:
                for parent, child in self._steps(cell):
                    if parent != cell and child in direct:
                        raise ModelError(
                            f"Transitive edge {(cell, child)!r} is not a cover"
                        )

    def _require_cell(self, cell: str) -> None:
        _check_id(cell)
        if cell not in self._children:
            raise ModelError(f"Unknown cell {cell!r}")

    def successors(self, cell: str) -> tuple[str, ...]:
        """Return the immediate successors of a cell."""
        self._require_cell(cell)
        return self._children[cell]

    def _steps(self, source: str) -> Iterator[Cover]:
        """Visit reachable covers once, with all predecessors processed first."""
        pending = [self._rank[source]]
        seen = {source}
        while pending:
            cell = self.cells[heappop(pending)]
            for target in self._children[cell]:
                yield cell, target
                if target not in seen:
                    seen.add(target)
                    heappush(pending, self._rank[target])
