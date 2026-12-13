"""Local distances and tolerance checks on fixed evidence."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from itertools import combinations
from math import hypot, isfinite
from numbers import Real
from types import MappingProxyType
from typing import TYPE_CHECKING, Literal

from ._assignment import Assignment, Comparison, Projection
from ._base import ModelError, _check_id
from .finite import Value

if TYPE_CHECKING:
    from ._sheaf import Sheaf

__all__ = ["Disagreement", "Metric", "MetricReport", "ToleranceCheck"]


def _nonnegative(name: str, value: object) -> float:
    # Accept real scalars from numerical libraries without importing them.
    if isinstance(value, Real) and not isinstance(value, bool):
        try:
            number = float(value)
        except OverflowError:
            pass
        else:
            if isfinite(number) and (number > 0 or value == 0):
                return number
    raise ModelError(f"{name} must be a nonnegative finite number")


@dataclass(frozen=True, slots=True)
class Metric:
    """One unit and a positive distance per unit of tolerance."""

    unit: str
    scale: float = 1.0
    kind: Literal["euclidean", "discrete"] = "euclidean"

    def __post_init__(self) -> None:
        _check_id(self.unit)
        scale = _nonnegative("Scale", self.scale)
        if scale == 0:
            raise ModelError("Scale must be positive")
        if self.kind not in ("euclidean", "discrete"):
            raise ModelError("Expected a euclidean or discrete distance")
        object.__setattr__(self, "scale", scale)


@dataclass(frozen=True, slots=True)
class Disagreement:
    """One comparison in its own units, with the contributing cell IDs."""

    target: str
    metric: Metric
    distance: float | None
    inputs: tuple[str, ...]
    estimated_cells: tuple[str, ...] = ()
    projections: tuple[Projection, ...] = ()

    @property
    def scaled_distance(self) -> float | None:
        if self.distance is None:
            return None
        ratio = self.distance / self.metric.scale
        if not isfinite(ratio) or (ratio == 0 and self.distance != 0):
            raise ModelError(f"Scaled distance out of range at {self.target!r}")
        return ratio

    def within(self, tolerance: float) -> bool | None:
        """Use an inclusive threshold. None means insufficient evidence."""
        limit = _nonnegative("Tolerance", tolerance)
        distance = self.scaled_distance
        return None if distance is None else distance <= limit


@dataclass(frozen=True, slots=True)
class ToleranceCheck:
    """Observed comparisons at one tolerance, with original coverage gaps."""

    tolerance: float
    metric: Metric | None
    within: tuple[str, ...]
    outside: tuple[str, ...]
    unevaluated: tuple[str, ...]
    missing: tuple[str, ...]

    @property
    def status(self) -> Literal["within", "outside", "undetermined"]:
        if self.outside:
            return "outside"
        if self.missing or self.unevaluated or not self.within:
            return "undetermined"
        return "within"


@dataclass(frozen=True, slots=True)
class MetricReport:
    """Keep estimate-dependent comparisons out of observed summaries."""

    observed: Mapping[str, Disagreement]
    estimated: Mapping[str, Disagreement]
    missing: tuple[str, ...]

    def _common(self) -> Metric | None:
        metrics = {item.metric for item in self.observed.values()}
        if len(metrics) > 1:
            raise ModelError(
                "Aggregation requires the same unit, scale and distance kind"
            )
        return next(iter(metrics), None)

    def largest_observed(self) -> Disagreement | None:
        """Largest measured local distance, even when some inputs are missing."""
        self._common()
        largest = None
        maximum = -1.0
        for item in self.observed.values():
            if item.distance is not None and item.distance > maximum:
                largest, maximum = item, item.distance
        return largest

    def sweep(self, tolerances: Iterable[float]) -> tuple[ToleranceCheck, ...]:
        """Vary the tolerance in caller order without reprojecting or fitting."""
        metric = self._common()
        distances = {k: v.scaled_distance for k, v in self.observed.items()}
        unevaluated = tuple(k for k, d in distances.items() if d is None)
        measured = {k: d for k, d in distances.items() if d is not None}
        checks = []
        for value in tolerances:
            limit = _nonnegative("Tolerance", value)
            checks.append(
                ToleranceCheck(
                    limit,
                    metric,
                    tuple(k for k, d in measured.items() if d <= limit),
                    tuple(k for k, d in measured.items() if d > limit),
                    unevaluated,
                    self.missing,
                )
            )
        return tuple(checks)


def _metrics(
    targets: Iterable[str], metrics: Metric | Mapping[str, Metric]
) -> Mapping[str, Metric]:
    if isinstance(metrics, Metric):
        return dict.fromkeys(targets, metrics)
    if not isinstance(metrics, Mapping) or set(metrics) != set(targets):
        raise ModelError("Supply exactly one metric per comparison target")
    if not all(isinstance(metric, Metric) for metric in metrics.values()):
        raise ModelError("Expected a Metric for every target")
    return metrics


def _vector(value: Value, target: str) -> tuple[int, ...]:
    if isinstance(value, tuple):
        coordinates = tuple(x for x in value if isinstance(x, int))
        if len(coordinates) == len(value):
            return coordinates
    raise ModelError(f"Expected integers or equal-length integer vectors at {target!r}")


def _distance(values: tuple[Value, ...], target: str, metric: Metric) -> float:
    """Diameter of at least two values in a common stalk."""
    if metric.kind == "discrete":
        return float(any(v != values[0] for v in values))
    scalars = [v for v in values if isinstance(v, int)]
    if len(scalars) == len(values):
        # Subtract before conversion so large neighbouring integers stay distinct.
        return _nonnegative("Distance", max(scalars) - min(scalars))
    vectors = [_vector(v, target) for v in values]
    if len({len(v) for v in vectors}) != 1:
        raise ModelError(f"Unequal vector dimensions at {target!r}")
    try:
        diameter = max(
            hypot(*(x - y for x, y in zip(a, b, strict=True)))
            for a, b in combinations(vectors, 2)
        )
    except OverflowError as exc:
        raise ModelError("Vector distance out of range") from exc
    return _nonnegative("Distance", diameter)


def _local(
    comparison: Comparison, metric: Metric, estimates: tuple[str, ...] = ()
) -> Disagreement:
    values = tuple(p.value for p in comparison.projections)
    return Disagreement(
        comparison.target,
        metric,
        _distance(values, comparison.target, metric) if len(values) >= 2 else None,
        tuple(p.observation.cell for p in comparison.projections),
        estimates,
        comparison.projections,
    )


def _measure(
    model: Sheaf,
    observed: Assignment,
    metrics: Metric | Mapping[str, Metric],
    estimates: Assignment | None,
) -> MetricReport:
    checked = model.check(observed)
    specs = _metrics(checked.comparisons, metrics)
    actual = {k: _local(c, specs[k]) for k, c in checked.comparisons.items()}
    estimated = {}
    if estimates is not None:
        if not isinstance(estimates, Assignment):
            raise ModelError("Expected estimates as a separate Assignment")
        cells = {item.cell for item in estimates.observations}
        if len(cells) != len(estimates.observations) or not cells.issubset(
            checked.missing
        ):
            raise ModelError("Supply at most one estimate per missing cell")
        # A supplied intermediate cell changes which projections travel on.
        # Run the check separately so no estimated value can mask an observation.
        combined = Assignment((*observed.observations, *estimates.observations))
        for target, comparison in model.check(combined).comparisons.items():
            used = tuple(
                p.observation.cell
                for p in comparison.projections
                if p.observation.cell in cells
            )
            if used:
                estimated[target] = _local(comparison, specs[target], used)
    return MetricReport(
        MappingProxyType(actual), MappingProxyType(estimated), checked.missing
    )
