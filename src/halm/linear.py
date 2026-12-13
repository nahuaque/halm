"""Sparse real linear sheaves on graphs. Install with `halm[linear]`."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from math import frexp, isfinite
from types import MappingProxyType
from typing import Any, Literal, Self

from ._base import ModelError, _check_id
from .metric import Disagreement, Metric, MetricReport, _metrics, _nonnegative

try:
    import numpy as np
    import numpy.typing as npt
    from scipy import linalg, sparse
    from scipy.sparse.linalg import lsmr
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    raise ModuleNotFoundError(
        "Install 'halm[linear]' to use halm.linear", name=exc.name
    ) from exc

__all__ = ["CohomologySpace", "Edge", "Fit", "LinearSheaf", "SectionSpace"]

type _Matrix = npt.ArrayLike | sparse.spmatrix | sparse.sparray
type _Array = npt.NDArray[np.float64]
type _Slices = Mapping[str, slice]
type _Vectors = Mapping[str, tuple[float, ...]]


@dataclass(frozen=True, slots=True, eq=False)
class Edge:
    """Input maps from tail and head into a common edge space."""

    name: str
    tail: str
    head: str
    tail_map: _Matrix
    head_map: _Matrix

    def reversed(self) -> Edge:
        """Reverse orientation, keeping each restriction at its vertex."""
        return Edge(self.name, self.head, self.tail, self.head_map, self.tail_map)


@dataclass(frozen=True, slots=True, eq=False)
class _Kernel:
    """Numerical kernel of a real sparse matrix."""

    basis: _Array
    atol: float
    rtol: float
    threshold: float
    residual_norm: float

    @property
    def dimension(self) -> int:
        return int(self.basis.shape[1])

    @classmethod
    def _compute(
        cls,
        operator: sparse.csr_array | sparse.csc_array,
        atol: float,
        rtol: float,
        max_dimension: int,
    ) -> Self:
        atol = _nonnegative("atol", atol)
        rtol = _nonnegative("rtol", rtol)
        m, n = operator.shape
        if max(m, n) > _dimension(max_dimension):
            raise ModelError("Dense basis exceeds max_dimension")
        # A wide operator needs all right singular vectors, including the
        # extra n - m directions that have no listed singular value.
        _, singular, vh = np.linalg.svd(operator.toarray(), full_matrices=m < n)
        threshold = max(atol, rtol * float(singular[0]) if singular.size else 0.0)
        if not isfinite(threshold) or not np.isfinite(singular).all():
            raise FloatingPointError("Nonfinite numerical rank calculation")
        rank = int(np.count_nonzero(singular > threshold))
        basis = vh[rank:].T.copy()
        basis.flags.writeable = False
        return cls(basis, atol, rtol, threshold, _norm(operator @ basis))


@dataclass(frozen=True, slots=True, eq=False)
class SectionSpace(_Kernel):
    """Numerical kernel with orthonormal basis columns in vertex order."""


@dataclass(frozen=True, slots=True, eq=False)
class CohomologySpace(_Kernel):
    """Harmonic representatives with orthonormal basis columns in edge order."""


@dataclass(frozen=True, slots=True)
class Fit:
    """Hard anchors, fitted vertex values and signed residuals in edge order."""

    anchors: _Vectors
    values: _Vectors
    residuals: _Vectors
    residual_norm: float
    normal_residual_norm: float
    atol: float
    btol: float
    conlim: float
    maxiter: int
    iterations: int
    stop_code: int

    @property
    def estimates(self) -> _Vectors:
        """Free coordinates from this iterate, excluding every supplied anchor."""
        return MappingProxyType(
            {v: x for v, x in self.values.items() if v not in self.anchors}
        )

    @property
    def status(self) -> Literal["converged", "condition_limit", "iteration_limit"]:
        """LSMR termination concerns optimality, not agreement on every edge."""
        if self.stop_code == 7:
            return "iteration_limit"
        if self.stop_code in (3, 6):
            return "condition_limit"
        return "converged"


def _dimension(value: int) -> int:
    if type(value) is not int or value < 0:
        raise ModelError("Expected a nonnegative integer dimension")
    return value


def _array(value: npt.ArrayLike, name: str) -> _Array:
    try:
        raw = np.asarray(value)
        if raw.dtype.kind in "iuf":
            result = np.asarray(raw, dtype=np.float64)
            if np.isfinite(result).all():
                return result
    except (ValueError, TypeError, OverflowError):
        pass
    raise ModelError(f"Expected finite real numbers at {name!r}")


def _block(value: _Matrix, name: str) -> sparse.coo_array:
    if isinstance(value, (sparse.spmatrix, sparse.sparray)):
        # SciPy's two sparse base classes only declare shape and dtype on
        # concrete formats in their type stubs. Normalize at this boundary.
        source: Any = value
        if source.ndim != 2 or source.dtype.kind not in "iuf":
            raise ModelError(f"Expected a real matrix at {name!r}")
        block: sparse.coo_array = sparse.coo_array(source, dtype=np.float64)
        if not np.isfinite(block.data).all():
            raise ModelError(f"Expected finite entries at {name!r}")
        return block
    dense = _array(value, name)
    if dense.ndim != 2:
        raise ModelError(f"Expected a matrix at {name!r}")
    return sparse.coo_array(dense)


def _norm(vector: _Array) -> float:
    result = float(linalg.norm(vector.ravel(), check_finite=False))
    if not isfinite(result):
        raise FloatingPointError("Nonfinite residual norm")
    return result


def _normalize(values: _Array) -> int:
    """Scale a private work buffer by a power of two before LSMR squares norms."""
    _, exponent = frexp(float(np.max(np.abs(values), initial=0.0)))
    with np.errstate(under="raise"):
        np.ldexp(values, -exponent, out=values)
    return exponent


def _vectors(slices: _Slices, vector: _Array) -> _Vectors:
    return MappingProxyType(
        {k: tuple(map(float, vector[s])) for k, s in slices.items()}
    )


@dataclass(frozen=True, slots=True, eq=False)
class LinearSheaf:
    """A graph of real vector spaces with two restriction matrices per edge."""

    vertex_slices: _Slices
    edge_slices: _Slices
    endpoints: Mapping[str, tuple[str, str]]
    _delta: sparse.csr_array = field(repr=False)

    def __init__(self, vertices: Mapping[str, int], edges: Iterable[Edge]) -> None:
        if not isinstance(vertices, Mapping):
            raise ModelError("Expected vertex dimensions by ID")
        for vertex in vertices:
            _check_id(vertex)
        columns = {}
        width = 0
        for vertex in sorted(vertices):
            size = _dimension(vertices[vertex])
            columns[vertex] = slice(width, width + size)
            width += size

        ordered = {}
        for edge in edges:
            if not isinstance(edge, Edge):
                raise ModelError("Expected an Edge")
            _check_id(edge.name)
            if edge.name in ordered:
                raise ModelError(f"Duplicate edge {edge.name!r}")
            ordered[edge.name] = edge

        rows = {}
        endpoints = {}
        height = 0
        data = []
        row_indices = []
        col_indices = []
        for name in sorted(ordered):
            edge = ordered[name]
            tail, head = _block(edge.tail_map, name), _block(edge.head_map, name)
            if tail.shape[0] != head.shape[0]:
                raise ModelError(f"Different edge dimensions at {name!r}")
            for vertex, block, sign in ((edge.tail, tail, -1), (edge.head, head, 1)):
                _check_id(vertex)
                if vertex not in columns:
                    raise ModelError(f"Unknown vertex {vertex!r} at edge {name!r}")
                if block.shape[1] != vertices[vertex]:
                    raise ModelError(
                        f"Wrong column count for {vertex!r} at edge {name!r}"
                    )
                data.append(sign * block.data)
                row_indices.append(block.row.astype(np.intp, copy=False) + height)
                col_indices.append(
                    block.col.astype(np.intp, copy=False) + columns[vertex].start
                )
            endpoints[name] = (edge.tail, edge.head)
            rows[name] = slice(height, height + tail.shape[0])
            height += tail.shape[0]

        shape = (height, width)
        if data:
            indices = (np.concatenate(row_indices), np.concatenate(col_indices))
            delta = sparse.csr_array((np.concatenate(data), indices), shape=shape)
            # A loop puts both maps in the same block.
            delta.sum_duplicates()
            delta.eliminate_zeros()
            if not np.isfinite(delta.data).all():
                raise ModelError("Nonfinite coboundary after combining matrix entries")
        else:
            delta = sparse.csr_array(shape, dtype=np.float64)
        object.__setattr__(self, "vertex_slices", MappingProxyType(columns))
        object.__setattr__(self, "edge_slices", MappingProxyType(rows))
        object.__setattr__(self, "endpoints", MappingProxyType(endpoints))
        object.__setattr__(self, "_delta", delta)

    @classmethod
    def constant(
        cls,
        vertices: Iterable[str],
        edges: Mapping[str, tuple[str, str]],
        *,
        dimension: int = 1,
    ) -> LinearSheaf:
        """Give every vertex and edge the same space and use identity maps."""
        if isinstance(vertices, str) or not isinstance(edges, Mapping):
            raise ModelError(
                "Supply vertex IDs and a mapping of edges to endpoint pairs"
            )
        sizes = {}
        for name in vertices:
            _check_id(name)
            if name in sizes:
                raise ModelError(f"Duplicate vertex {name!r}")
            sizes[name] = dimension
        identity = sparse.eye(_dimension(dimension), format="coo")
        links = []
        for name, pair in edges.items():
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise ModelError(f"Expected an endpoint pair at {name!r}")
            links.append(Edge(name, pair[0], pair[1], identity, identity))
        return cls(sizes, links)

    def coboundary(self) -> sparse.csr_array:
        """Return a fresh CSR array for head image minus tail image."""
        return self._delta.copy()

    def laplacian(self) -> sparse.csr_array:
        """Return the vertex Laplacian for standard inner products."""
        result: sparse.csr_array = (self._delta.T @ self._delta).tocsr()
        if not np.isfinite(result.data).all():
            raise FloatingPointError("Nonfinite Laplacian")
        return result

    def section_space(
        self, *, atol: float = 0.0, rtol: float = 1e-12, max_dimension: int = 1024
    ) -> SectionSpace:
        """Compute a dense SVD basis for small graphs, with a size check first."""
        return SectionSpace._compute(self._delta, atol, rtol, max_dimension)

    def first_cohomology(
        self, *, atol: float = 0.0, rtol: float = 1e-12, max_dimension: int = 1024
    ) -> CohomologySpace:
        """Return orthonormal edge representatives for H¹, the kernel of δᵀ."""
        return CohomologySpace._compute(self._delta.T, atol, rtol, max_dimension)

    def _coordinates(self, values: Mapping[str, npt.ArrayLike]) -> _Array:
        if not isinstance(values, Mapping):
            raise ModelError("Expected values by vertex ID")
        x = np.zeros(self._delta.shape[1], dtype=np.float64)
        for vertex, value in values.items():
            _check_id(vertex)
            if vertex not in self.vertex_slices:
                raise ModelError(f"Unknown vertex {vertex!r}")
            section = self.vertex_slices[vertex]
            vector = np.atleast_1d(_array(value, vertex))
            if vector.shape != x[section].shape:
                raise ModelError(f"Wrong vector dimension at {vertex!r}")
            x[section] = vector
        return x

    def measure(
        self,
        observed: Mapping[str, npt.ArrayLike],
        metrics: Metric | Mapping[str, Metric],
        *,
        estimates: Mapping[str, npt.ArrayLike] | None = None,
    ) -> MetricReport:
        """Measure edge discrepancies without solving for missing vertices."""
        specs = _metrics(self.edge_slices, metrics)
        if estimates is None:
            estimates = {}
        if not isinstance(observed, Mapping) or not isinstance(estimates, Mapping):
            raise ModelError("Expected observations and estimates by vertex ID")
        if observed.keys() & estimates.keys():
            raise ModelError("An estimate cannot replace an observed vertex")
        supplied = {**observed, **estimates}
        residual = self._delta @ self._coordinates(supplied)
        actual = {}
        estimated = {}
        for edge, endpoints in self.endpoints.items():
            metric = specs[edge]
            used = tuple(dict.fromkeys(v for v in endpoints if v in estimates))
            distance = None
            # Zero-filled coordinates are storage only. Both endpoints must
            # be supplied before an edge residual has a measurable distance.
            if all(v in supplied for v in endpoints):
                distance = _norm(residual[self.edge_slices[edge]])
                if metric.kind == "discrete":
                    distance = float(distance != 0)
            actual[edge] = Disagreement(
                edge,
                metric,
                None if used else distance,
                tuple(v for v in endpoints if v in observed),
            )
            if used:
                estimated[edge] = Disagreement(
                    edge,
                    metric,
                    distance,
                    tuple(v for v in endpoints if v in supplied),
                    used,
                )
        missing = tuple(v for v in self.vertex_slices if v not in observed)
        return MetricReport(
            MappingProxyType(actual), MappingProxyType(estimated), missing
        )

    def least_squares(
        self,
        anchors: Mapping[str, npt.ArrayLike],
        *,
        atol: float = 1e-10,
        btol: float = 1e-10,
        conlim: float = 1e8,
        maxiter: int = 1000,
    ) -> Fit:
        """Minimize the edge residual norm with the given vertices held fixed."""
        atol = _nonnegative("atol", atol)
        btol = _nonnegative("btol", btol)
        conlim = _nonnegative("conlim", conlim)
        if type(maxiter) is not int or maxiter < 1:
            raise ModelError("maxiter must be a positive integer")

        x = self._coordinates(anchors)
        free = np.ones(x.size, dtype=bool)
        for vertex in anchors:
            free[self.vertex_slices[vertex]] = False

        # Eliminate fixed columns. Solve the rectangular system directly.
        operator = self._delta[:, np.flatnonzero(free)]
        # Scale the anchor vector before multiplication so small coefficients
        # and small readings do not silently produce an all-zero right side.
        fixed = x.copy()
        anchor_exp = _normalize(fixed)
        rhs = -(self._delta @ fixed)
        if not np.isfinite(rhs).all():
            raise FloatingPointError("Nonfinite anchor image")
        # A[:, free] owns its coefficients. Scaling all entries together
        # preserves relative edge weights, including on inconsistent systems.
        matrix_exp = _normalize(operator.data)
        rhs_exp = anchor_exp + _normalize(rhs)
        solution, stop, iterations, *_ = lsmr(
            operator, rhs, atol=atol, btol=btol, conlim=conlim, maxiter=maxiter
        )
        with np.errstate(over="raise", under="raise"):
            x[free] = np.ldexp(solution, rhs_exp - matrix_exp)
        if not np.isfinite(x).all():
            raise FloatingPointError("Nonfinite least-squares solution")
        residual = self._delta @ x
        values = _vectors(self.vertex_slices, x)
        return Fit(
            MappingProxyType({v: values[v] for v in values if v in anchors}),
            values,
            _vectors(self.edge_slices, residual),
            _norm(residual),
            _norm((self._delta.T @ residual)[free]),
            atol,
            btol,
            conlim,
            maxiter,
            int(iterations),
            int(stop),
        )
