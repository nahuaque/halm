"""Compare fixed estimates under one shared calibration error with halm[robust]."""

from math import isclose, sqrt

import numpy as np
from residopt import QuadraticEllipsoidAtom

from examples.linear import sensor_graph
from halm.robust import _drift_coefficients, compare_fits


def drift_atom(name, A, c, B, count=1, index=0):
    """Build a group constraint for the network benchmark."""
    return QuadraticEllipsoidAtom(name, **_drift_coefficients(A, c, B, count, index))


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
