"""Fit one estimate before a shared calibration error is known. Requires Residopt."""

from collections.abc import Mapping
from dataclasses import dataclass
from math import hypot, isclose, sqrt

import cvxpy as cp
import numpy as np
from numpy.typing import ArrayLike
from residopt import QuadraticEllipsoidAtom, ResidualCompiler, SolveReport

from examples.linear import sensor_graph
from halm import Metric, ModelError
from halm.linear import LinearSheaf

type Vectors = Mapping[str, tuple[float, ...]]


@dataclass(frozen=True)
class Assessment:
    """One fixed estimate, a feasible adverse scenario and a numerical upper bound."""

    estimates: Vectors
    nominal_norm: float
    disturbance: tuple[float, ...]
    scenario_anchors: Vectors
    edge_distances: Mapping[str, float]
    upper_norm: float

    @property
    def scenario_norm(self) -> float:
        return hypot(*self.edge_distances.values())


@dataclass(frozen=True)
class Comparison:
    anchors: Vectors
    least_squares: Assessment
    robust: Assessment
    report: SolveReport


def _calibration(slices, size, anchors, drift):
    """Place all anchor blocks in the same disturbance coordinates."""
    if not drift or not drift.keys() <= anchors.keys():
        raise ModelError(
            "Supply calibration matrices for one or more anchored vertices"
        )
    matrix = None
    for name, value in drift.items():
        try:
            block = np.asarray(value)
        except (ValueError, TypeError) as exc:
            raise ModelError(f"Invalid calibration matrix at {name!r}") from exc
        if (
            block.ndim != 2
            or block.shape[0] != len(anchors[name])
            or not block.shape[1]
            or block.dtype.kind not in "iuf"
            or not np.isfinite(block).all()
        ):
            raise ModelError(f"Invalid calibration matrix at {name!r}")
        if matrix is None:
            matrix = np.zeros((size, block.shape[1]))
        elif matrix.shape[1] != block.shape[1]:
            raise ModelError("Calibration matrices must share the same columns")
        matrix[slices[name]] = block
    return matrix


def drift_atom(name, A, c, B, count=1, index=0):
    """Bound the increase in ‖A z + c + B u‖² by one of the trailing slacks."""
    size = A.shape[1] + count
    g = np.zeros(size)
    g[A.shape[1] + index] = 1
    return QuadraticEllipsoidAtom(
        name,
        C=np.eye(B.shape[1]),
        rho=1.0,
        H=2 * B.T @ B,
        S=np.column_stack((2 * B.T @ A, np.zeros((B.shape[1], count)))),
        s0=2 * B.T @ c,
        r=np.zeros(size),
        r0=0.0,
        g=g,
        h=0.0,
    )


def compare_fits(
    graph: LinearSheaf,
    anchors: Mapping[str, ArrayLike],
    drift: Mapping[str, ArrayLike],
    *,
    cuts: bool = False,
    max_rounds: int = 100,
) -> Comparison:
    """Stress both fits with anchor errors drift[v] @ u for a single ||u|| <= 1."""
    fit = graph.least_squares(anchors)
    if fit.status != "converged":
        raise RuntimeError(f"Least squares stopped with {fit.status}")
    delta = graph.coboundary()
    slices = graph.vertex_slices
    fixed = np.zeros(delta.shape[1])
    free = np.ones(delta.shape[1], dtype=bool)
    for name, vector in fit.anchors.items():
        fixed[slices[name]] = vector
        free[slices[name]] = False
    if not free.any() or not delta.shape[0]:
        raise ModelError("This experiment needs free coordinates and edge residuals")
    calibration = _calibration(slices, fixed.size, fit.anchors, drift)

    # One joint residual A z + c + B u. Only the increment over the nominal
    # square needs an atom. Its linear term in u depends on the decision z.
    A = delta[:, np.flatnonzero(free)]
    c = delta @ fixed
    B = delta @ calibration
    x = cp.Variable(A.shape[1] + 1)
    z, t = x[:-1], x[-1]
    atom = drift_atom("shared-drift", A, c, B)
    compiler = ResidualCompiler(max_cone_score=0 if cuts else None)
    model = compiler.compile_problem(
        objective=cp.sum_squares(A @ z + c) + t,
        x=x,
        atoms=[atom],
        base_constraints=[t >= 0],
    )
    model.solve(solver="CLARABEL", robust_tolerance=1e-6, max_rounds=max_rounds)
    report = model.solve_report
    if not report.robust_feasible or report.master_status != cp.OPTIMAL:
        raise RuntimeError(
            f"Unverified or inaccurate solve ({report.status}, {report.master_status})"
        )

    def assess(point):
        # With t reset to zero the oracle bounds the full increment for
        # either estimate, independently of the optimizer's epigraph value.
        result = atom.oracle(np.r_[point, 0.0])
        nominal = float(np.linalg.norm(A @ point + c))
        values = fixed + calibration @ result.point
        values[free] = point
        vectors = {k: tuple(map(float, values[s])) for k, s in slices.items()}
        estimates = {k: vectors[k] for k in fit.estimates}
        scenario = {k: vectors[k] for k in fit.anchors}
        # Keep hypothetical readings out of Halm's observed distances.
        measured = graph.measure(
            {k: v for k, v in scenario.items() if k not in drift},
            Metric("unit"),
            estimates={**estimates, **{k: scenario[k] for k in drift}},
        )
        distances = {
            k: measured.estimated.get(k, edge).distance
            for k, edge in measured.observed.items()
        }
        assessment = Assessment(
            estimates,
            nominal,
            tuple(map(float, result.point)),
            scenario,
            distances,
            sqrt(nominal**2 + result.upper_bound),
        )
        if not isclose(
            assessment.scenario_norm**2, nominal**2 + result.residual, abs_tol=1e-8
        ):
            raise RuntimeError("Halm's edge distances disagree with the scenario")
        return assessment

    baseline = np.concatenate([fit.values[k] for k in slices if k not in fit.anchors])
    return Comparison(fit.anchors, assess(baseline), assess(z.value), report)


READINGS = {"horizontal": 2, "vertical": 3, "total": 6}
DRIFT = {"horizontal": [[0.6, 0]], "vertical": [[0.1, 0.2]], "total": [[0, 0.1]]}


def refit_bound(drift) -> float:
    """Worst residual if we could refit this sensor graph after seeing the drift."""
    gap = READINGS["total"] - READINGS["horizontal"] - READINGS["vertical"]
    change = np.asarray(drift["total"]) - drift["horizontal"] - drift["vertical"]
    return (abs(gap) + float(np.linalg.norm(change))) / sqrt(3)


def main() -> None:
    graph = sensor_graph()
    cases = {
        "none": {k: np.zeros_like(v) for k, v in DRIFT.items()},
        "sum preserved": {**DRIFT, "total": [[0.7, 0.2]]},
        "shared": DRIFT,
        "doubled": {k: 2 * np.asarray(v) for k, v in DRIFT.items()},
    }
    print("Readings", READINGS)
    print(
        "Drift           Fit                 Point    Nominal   Scenario      Upper      Refit"
    )
    for name, drift in cases.items():
        result = compare_fits(graph, READINGS, drift)
        for label, fit in (("LS", result.least_squares), ("robust", result.robust)):
            x, y = fit.estimates["point"]
            print(
                f"{name:15} {label:7} ({x:7.4f}, {y:7.4f})"
                f" {fit.nominal_norm:10.6f} {fit.scenario_norm:10.6f}"
                f" {fit.upper_norm:10.6f} {refit_bound(drift):10.6f}"
            )
        if name == "shared":
            fit = result.robust
            print(
                "  Adverse readings",
                {k: round(v[0], 5) for k, v in fit.scenario_anchors.items()},
            )
            print(
                "  Edge distances",
                {k: round(v, 5) for k, v in fit.edge_distances.items()},
            )
            other = compare_fits(graph, READINGS, drift, cuts=True)
            print(
                "  With scenario cuts",
                other.report.rounds,
                "rounds,",
                other.report.cuts_added,
                "cuts",
            )
            if not isclose(fit.upper_norm, other.robust.upper_norm, abs_tol=1e-5):
                raise RuntimeError("Robust strategies disagree")


if __name__ == "__main__":
    main()
