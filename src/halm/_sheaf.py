"""Finite stalks and path-independent restriction maps."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from ._assignment import Assignment, CheckResult, Section, _validate, check
from ._base import Base, Cover, ModelError
from .finite import Relation, Value, _check_value, _sources
from .metric import Metric, MetricReport, _distance, _measure

# Input tables can have narrower keys, e.g. dict[int, str]. Validate
# each key before copying it into the public, uniformly typed lookup.
type _InputTables = Mapping[Cover, Mapping[Any, Value]]


class PathConflict(ModelError):
    """Two paths from one cell send the same input to different images."""

    def __init__(
        self,
        input_value: Value,
        paths: tuple[tuple[str, ...], tuple[str, ...]],
        images: tuple[Value, Value],
    ) -> None:
        self.input_value = input_value
        self.paths = paths
        self.images = images
        super().__init__(
            f"Restrictions disagree on {input_value!r}: "
            f"{' -> '.join(paths[0])} gives {images[0]!r}, "
            f"{' -> '.join(paths[1])} gives {images[1]!r}"
        )


def _stalk(cell: str, values: Iterable[Value]) -> tuple[Value, ...]:
    if isinstance(values, (str, bytes)):
        raise ModelError(f"Pass a collection of values for stalk {cell!r}")
    distinct: set[Value] = set()
    for value in values:
        _check_value(value)
        if value in distinct:
            raise ModelError(f"Duplicate value {value!r} in stalk {cell!r}")
        distinct.add(value)
    return tuple(sorted(distinct, key=repr))


def _table(
    edge: Cover,
    table: Mapping[Any, Value],
    domain: tuple[Value, ...],
    codomain: frozenset[Value],
) -> Mapping[Value, Value]:
    if not isinstance(table, Mapping):
        raise ModelError(f"Expected a lookup table for {edge!r}")
    values: dict[Value, Value] = {}
    for value, image in table.items():
        _check_value(value)
        _check_value(image)
        if image not in codomain:
            raise ModelError(
                f"Image {image!r} at {value!r} outside target stalk of {edge!r}"
            )
        values[value] = image
    for value in domain:
        if value not in values:
            raise ModelError(f"Missing image of {value!r} for {edge!r}")
    if len(values) != len(domain):
        raise ModelError(f"Input outside source stalk of {edge!r}")
    return MappingProxyType({value: values[value] for value in domain})


def _path(parents: dict[str, str], cell: str) -> tuple[str, ...]:
    path = [cell]
    while cell in parents:
        cell = parents[cell]
        path.append(cell)
    return tuple(reversed(path))


@dataclass(frozen=True, slots=True)
class Sheaf:
    """An immutable finite sheaf with one total map per cover of its base."""

    base: Base
    stalks: Mapping[str, tuple[Value, ...]]
    restrictions: Mapping[Cover, Mapping[Value, Value]]
    sources: Mapping[tuple[str, Value], tuple[str, ...]]

    def __init__(
        self,
        base: Base,
        stalks: Mapping[str, Iterable[Value]],
        restrictions: _InputTables,
        *,
        sources: Mapping[tuple[str, Any], Iterable[str]] | None = None,
    ) -> None:
        if set(stalks) != set(base.cells):
            raise ModelError("Supply exactly one stalk per cell")
        if set(restrictions) != set(base.covers):
            raise ModelError("Supply exactly one restriction per cover")
        domains = {cell: _stalk(cell, stalks[cell]) for cell in base.cells}
        members = {cell: frozenset(values) for cell, values in domains.items()}
        tables = {
            (p, q): _table((p, q), restrictions[p, q], domains[p], members[q])
            for p, q in base.covers
        }
        citations: dict[tuple[str, Value], tuple[str, ...]] = {}
        if sources is not None:
            for key, refs in sources.items():
                if type(key) is not tuple or len(key) != 2:
                    raise ModelError("Expected (cell, value) citation keys")
                cell, value = key
                base._require_cell(cell)
                _check_value(value)
                if value not in members[cell]:
                    raise ModelError(f"Cited value {value!r} outside stalk {cell!r}")
                if ids := _sources(refs):
                    citations[cell, value] = ids
        object.__setattr__(self, "base", base)
        object.__setattr__(self, "stalks", MappingProxyType(domains))
        object.__setattr__(self, "restrictions", MappingProxyType(tables))
        object.__setattr__(self, "sources", MappingProxyType(citations))
        self._validate_compositions()

    @classmethod
    def from_cells(
        cls,
        stalks: Mapping[str, Iterable[Value]],
        restrictions: _InputTables,
        *,
        sources: Mapping[tuple[str, Any], Iterable[str]] | None = None,
    ) -> "Sheaf":
        """Infer the base from the stalk IDs and the cover table keys."""
        return cls(Base(stalks, restrictions), stalks, restrictions, sources=sources)

    @classmethod
    def from_relations(
        cls, domains: Mapping[str, Iterable[Value]], relations: Iterable[Relation]
    ) -> "Sheaf":
        """Compile allowed rows into stalks and coordinate projections."""
        stalks = dict(domains)
        tables = {}
        sources = {}
        for relation in relations:
            if not isinstance(relation, Relation):
                raise ModelError("Expected a finite Relation")
            name = relation.name
            if name in stalks:
                raise ModelError(f"Duplicate cell ID {name!r}")
            stalks[name] = relation.rows
            for i, field in enumerate(relation.fields):
                if field not in domains:
                    raise ModelError(f"Unknown field {field!r} in relation {name!r}")
                tables[name, field] = {row: row[i] for row in relation.rows}
            for row, refs in relation.sources.items():
                sources[name, row] = refs
        return cls.from_cells(stalks, tables, sources=sources)

    def check(self, assignment: Assignment) -> CheckResult:
        """Compare observations without attempting to complete the assignment."""
        return check(self, assignment)

    def measure(
        self,
        observed: Assignment,
        metrics: Metric | Mapping[str, Metric],
        *,
        estimates: Assignment | None = None,
    ) -> MetricReport:
        """Measure local disagreement between observations in each target stalk."""
        return _measure(self, observed, metrics, estimates)

    def section(self, assignment: Assignment) -> Section:
        """Require a compatible observation at every cell in this model."""
        return Section(self, assignment)

    def consistency_radius(
        self, assignment: Assignment, metric: Metric
    ) -> float | None:
        """Maximum restriction error over all comparable cells, in the metric unit.

        A missing value leaves the radius unknown. Multiple values at one
        cell cannot define a single assignment for this calculation.
        """
        _validate(self, assignment)
        if not isinstance(metric, Metric):
            raise ModelError("Supply one common metric for the consistency radius")
        values = {o.cell: o.value for o in assignment.observations}
        if len(values) != len(assignment.observations):
            raise ModelError("Consistency radius requires one value per cell")
        if len(values) != len(self.base.cells):
            return None
        radius = 0.0
        for start, reading in values.items():
            images = {start: reading}
            for parent, target in self.base._steps(start):
                if target in images:
                    continue
                image = self.restrictions[parent, target][images[parent]]
                images[target] = image
                radius = max(radius, _distance((image, values[target]), target, metric))
        return radius

    def _validate_compositions(self) -> None:
        # Any two distinct paths first diverge at a branching cell. For each
        # input there, store one image and predecessor per reachable cell.
        for start in self.base.cells:
            if len(self.base.successors(start)) < 2 or not self.stalks[start]:
                continue
            steps = tuple(self.base._steps(start))
            for value in self.stalks[start]:
                images = {start: value}
                parents: dict[str, str] = {}
                for p, q in steps:
                    image = self.restrictions[p, q][images[p]]
                    if q not in images:
                        images[q] = image
                        parents[q] = p
                    elif image != images[q]:
                        raise PathConflict(
                            value,
                            (_path(parents, q), _path(parents, p) + (q,)),
                            (images[q], image),
                        )

    def restrict(self, source: str, target: str, value: Value) -> Value:
        """Map a value along the order, including the implicit identity map."""
        self.base._require_cell(source)
        self.base._require_cell(target)
        _check_value(value)
        if (source, target) in self.restrictions:
            try:
                return self.restrictions[source, target][value]
            except KeyError:
                raise ModelError(f"Value {value!r} outside stalk {source!r}") from None
        if value not in self.stalks[source]:
            raise ModelError(f"Value {value!r} outside stalk {source!r}")
        if source == target:
            return value
        images = {source: value}
        for p, q in self.base._steps(source):
            images[q] = self.restrictions[p, q][images[p]]
            if q == target:
                return images[q]
        raise ModelError(f"No restriction from {source!r} to {target!r}")
