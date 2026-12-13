"""Linear sheaf fits under shared calibration errors. Install with `halm[robust]`."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import hypot, isclose, isfinite, sqrt
from types import MappingProxyType

from ._base import ModelError
from .metric import Metric

try:
    import cvxpy as cp  # pyright: ignore[reportMissingImports]
    import numpy as np
    import numpy.typing as npt
    import residopt  # pyright: ignore[reportMissingImports]
    from cvxpy.atoms.sum_squares import sum_squares  # pyright: ignore[reportMissingImports]
    from scipy import sparse

    from .linear import LinearSheaf, _array, _norm, _vectors
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy", "cvxpy", "residopt"):
        raise
    raise ModuleNotFoundError(
        "Install 'halm[robust]' on Python 3.13+ to use halm.robust", name=exc.name
    ) from exc

__all__ = ["Assessment", "FitComparison", "compare_fits"]

type _Vectors = Mapping[str, tuple[float, ...]]
type _Array = npt.NDArray[np.float64]
_TOL = 1e-6


@dataclass(frozen=True, slots=True)
class Assessment:
    """One fixed estimate, an adverse scenario and a numerical upper bound.

    The nominal norm uses the supplied anchors. The scenario and upper
    norms bracket the worst joint edge norm up to numerical precision.
    """

    estimates: _Vectors
    nominal_norm: float
    disturbance: tuple[float, ...]
    scenario_anchors: _Vectors
    edge_distances: Mapping[str, float]
    upper_norm: float

    @property
    def scenario_norm(self) -> float:
        """Euclidean norm of all edge distances under this one disturbance."""
        return hypot(*self.edge_distances.values())


@dataclass(frozen=True, slots=True)
class FitComparison:
    """Original anchors, both fixed fits and Residopt's verified solve report."""

    anchors: _Vectors
    least_squares: Assessment
    robust: Assessment
    report: residopt.SolveReport


def _calibration(
    slices: Mapping[str, slice],
    size: int,
    anchors: _Vectors,
    drift: Mapping[str, npt.ArrayLike],
) -> _Array:
    if not isinstance(drift, Mapping) or not drift.keys() <= anchors.keys():
        raise ModelError(
            "Supply calibration matrices for one or more anchored vertices"
        )
    matrix = None
    for name, value in drift.items():
        block = _array(value, name)
        if (
            block.ndim != 2
            or block.shape[0] != len(anchors[name])
            or not block.shape[1]
        ):
            raise ModelError(f"Invalid calibration matrix at {name!r}")
        if matrix is None:
            matrix = np.zeros((size, block.shape[1]))
        elif matrix.shape[1] != block.shape[1]:
            raise ModelError("Calibration matrices must share the same columns")
        matrix[slices[name]] = block
    if matrix is None:
        raise ModelError("Expected a calibration matrix")
    return matrix


def _drift_coefficients(
    A: sparse.csr_array,
    c: _Array,
    B: _Array,
    count: int = 1,
    index: int = 0,
) -> dict[str, _Array | float]:
    """Bound the increase in ‖A z + c + B u‖² by one of the trailing slacks."""
    size = A.shape[1] + count
    g = np.zeros(size)
    g[A.shape[1] + index] = 1
    return {
        "C": np.eye(B.shape[1]),
        "rho": 1.0,
        "H": 2 * B.T @ B,
        "S": np.column_stack((2 * B.T @ A, np.zeros((B.shape[1], count)))),
        "s0": 2 * B.T @ c,
        "r": np.zeros(size),
        "r0": 0.0,
        "g": g,
        "h": 0.0,
    }


def compare_fits(
    graph: LinearSheaf,
    anchors: Mapping[str, npt.ArrayLike],
    drift: Mapping[str, npt.ArrayLike],
    *,
    cuts: bool = False,
    max_rounds: int = 100,
) -> FitComparison:
    """Compare ordinary and minimax estimates under one shared calibration error.

    Each drift block adds drift[v] @ u to an anchored vector, with the
    same unit-ball vector u everywhere. Omitted anchors stay fixed. Choose
    the estimates before observing u. The squared objective sums over all
    edges, including edges between two anchors.

    By default Residopt chooses the formulation. Set cuts=True to request
    scenario cuts. A stopped or unverified solve returns no comparison.
    """
    if not isinstance(graph, LinearSheaf):
        raise ModelError("Expected a linear sheaf")
    if type(cuts) is not bool or type(max_rounds) is not int or max_rounds < 1:
        raise ModelError(
            "Expected a boolean cuts flag and a positive integer max_rounds"
        )
    fit = graph.least_squares(anchors)
    if fit.status != "converged":
        raise RuntimeError(f"Least squares stopped with {fit.status}")
    delta = graph.coboundary()
    slices = graph.vertex_slices
    fixed = np.zeros(delta.shape[1])
    free = np.ones(fixed.size, dtype=bool)
    for name, vector in fit.anchors.items():
        fixed[slices[name]] = vector
        free[slices[name]] = False
    if not free.any() or not delta.shape[0]:
        raise ModelError("Robust fitting needs free coordinates and edge residuals")
    calibration = _calibration(slices, fixed.size, fit.anchors, drift)

    # Eliminate anchored coordinates. Only the increase over the nominal
    # square needs a robust constraint, with one slack for all edges.
    A = delta[:, np.flatnonzero(free)]
    c = delta @ fixed
    B = delta @ calibration
    atom = residopt.QuadraticEllipsoidAtom(
        "shared-drift", **_drift_coefficients(A, c, B)
    )
    x = cp.Variable(A.shape[1] + 1)
    z, t = x[:-1], x[-1]
    compiler = residopt.ResidualCompiler(max_cone_score=0 if cuts else None)
    model = compiler.compile_problem(
        objective=sum_squares(A @ z + c) + t,
        x=x,
        atoms=[atom],
        base_constraints=[t >= 0],
    )
    model.solve(solver="CLARABEL", robust_tolerance=_TOL, max_rounds=max_rounds)
    report = model.solve_report
    solution = z.value
    if (
        report is None
        or not report.robust_feasible
        or report.master_status != cp.OPTIMAL
        or report.objective is None
        or not isfinite(report.objective)
        or solution is None
    ):
        raise RuntimeError("Robust fit requires a verified optimal solve")

    def assess(point: _Array) -> Assessment:
        # Zero the slack to ask for the actual worst increase at this estimate.
        result = atom.oracle(np.r_[point, 0.0])
        nominal = _norm(A @ point + c)
        if _norm(result.point) > 1 + 1e-12:
            raise RuntimeError("Adverse calibration lies outside the unit ball")
        values = fixed + calibration @ result.point
        values[free] = point
        vectors = _vectors(slices, values)
        estimates = {k: v for k, v in vectors.items() if k not in fit.anchors}
        scenario = {k: vectors[k] for k in fit.anchors}
        # A hypothetical reading is never an observed vertex.
        measured = graph.measure(
            {k: v for k, v in scenario.items() if k not in drift},
            Metric("unit"),
            estimates={**estimates, **{k: scenario[k] for k in drift}},
        )
        distances = {}
        for key, edge in measured.observed.items():
            distance = measured.estimated.get(key, edge).distance
            if distance is None:
                raise RuntimeError("Missing edge in a complete calibration scenario")
            distances[key] = distance
        upper = nominal**2 + result.upper_bound
        if not isfinite(upper) or upper < 0:
            raise FloatingPointError("Invalid worst-case bound")
        assessment = Assessment(
            MappingProxyType(estimates),
            nominal,
            tuple(map(float, result.point)),
            MappingProxyType(scenario),
            MappingProxyType(distances),
            sqrt(upper),
        )
        if not isclose(
            assessment.scenario_norm**2, nominal**2 + result.residual, abs_tol=1e-8
        ):
            raise RuntimeError("Edge distances disagree with the adverse scenario")
        return assessment

    baseline = np.concatenate(list(fit.estimates.values()))
    robust = assess(solution)
    if robust.upper_norm**2 > report.objective + _TOL:
        raise RuntimeError("Recomputed worst cost exceeds the verified objective")
    return FitComparison(fit.anchors, assess(baseline), robust, report)
