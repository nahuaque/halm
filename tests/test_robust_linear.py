"""Check the optional robust fits against direct equations and known extrema."""

from dataclasses import replace
from importlib.util import find_spec
from math import hypot, sqrt
from unittest import SkipTest, TestCase
from unittest.mock import patch

if find_spec("residopt") is None:
    raise SkipTest("Install halm[robust] to test shared calibration errors")

import cvxpy as cp
import numpy as np
from numpy.testing import assert_allclose
from residopt import CompiledModel, RobustSolveError

from examples.linear import sensor_graph
from examples.robust_linear import DRIFT, READINGS, refit_bound
from halm import ModelError
from halm.linear import LinearSheaf
from halm.robust import Assessment, FitComparison, compare_fits


def direct_sensor_norm(errors):
    """Bound the entire squared norm with one PSD matrix, without a Residopt atom."""
    x, y = cp.Variable(), cp.Variable()
    residual = cp.vstack([x - 2, y - 3, x + y - 6])
    bound, multiplier = cp.Variable((1, 1)), cp.Variable(nonneg=True)
    matrix = cp.bmat(
        [
            [multiplier * np.eye(2), np.zeros((2, 1)), -errors.T],
            [np.zeros((1, 2)), bound - multiplier, residual.T],
            [-errors, residual, np.eye(3)],
        ]
    )
    problem = cp.Problem(cp.Minimize(bound), [matrix >> 0])
    value = problem.solve(solver="CLARABEL")
    if problem.status != cp.OPTIMAL:
        raise RuntimeError(problem.status)
    return sqrt(value)


class RobustLinearTests(TestCase):
    def test_shared_and_doubled_drift_against_direct_solve_and_circle(self):
        angles = np.linspace(0, 2 * np.pi, 100_000, endpoint=False)
        circle = np.array([np.cos(angles), np.sin(angles)])
        for scale in (1, 2):
            errors = scale * np.array([[0.6, 0], [0.1, 0.2], [0, 0.1]])
            reference = direct_sensor_norm(errors)
            drift = {k: scale * np.asarray(v) for k, v in DRIFT.items()}
            if scale == 1:
                self.assertAlmostEqual(reference, refit_bound(drift), delta=1e-6)
            else:
                self.assertGreater(reference, refit_bound(drift) + 0.05)
            for cuts in (False, True):
                with self.subTest(scale=scale, cuts=cuts):
                    result = compare_fits(sensor_graph(), READINGS, drift, cuts=cuts)
                    ls, robust = result.least_squares, result.robust
                    self.assertTrue(result.report.robust_feasible)
                    self.assertEqual(result.report.cuts_added > 0, cuts)
                    self.assertAlmostEqual(robust.upper_norm, reference, delta=2e-6)
                    self.assertLess(robust.upper_norm, ls.scenario_norm)
                    self.assertGreater(robust.nominal_norm, ls.nominal_norm)
                    self.assertEqual(
                        result.anchors, {k: (v,) for k, v in READINGS.items()}
                    )
                    for fit in (ls, robust):
                        x, y = fit.estimates["point"]
                        residual = np.array([x - 2, y - 3, x + y - 6])
                        self.assertAlmostEqual(fit.nominal_norm, hypot(*residual))
                        grid = np.linalg.norm(
                            residual[:, None] - errors @ circle, axis=0
                        )
                        self.assertAlmostEqual(fit.upper_norm, grid.max(), delta=1e-6)
                        self.assertLessEqual(hypot(*fit.disturbance), 1 + 1e-12)
                        offsets = errors @ fit.disturbance
                        assert_allclose(
                            [
                                fit.scenario_anchors[k][0]
                                for k in ("horizontal", "vertical", "total")
                            ],
                            [2, 3, 6] + offsets,
                        )
                        assert_allclose(
                            [fit.edge_distances[k] for k in ("x", "y", "sum")],
                            np.abs(residual - offsets),
                        )
                        self.assertAlmostEqual(
                            fit.scenario_norm, fit.upper_norm, delta=1e-6
                        )

    def test_zero_and_sum_preserving_errors_do_not_move_the_optimum(self):
        for drift in ({"horizontal": [[0]]}, {**DRIFT, "total": [[0.7, 0.2]]}):
            result = compare_fits(sensor_graph(), READINGS, drift)
            for fit in (result.least_squares, result.robust):
                assert_allclose(fit.estimates["point"], [7 / 3, 10 / 3], atol=1e-5)
                self.assertAlmostEqual(fit.nominal_norm, sqrt(1 / 3))
                self.assertAlmostEqual(
                    fit.upper_norm, result.least_squares.upper_norm, delta=1e-6
                )

    def test_spectral_fit_and_read_only_scenarios(self):
        graph = LinearSheaf.constant(["a", "b"], {"ab": ("a", "b")}, dimension=4)
        readings = {"a": np.array([3.0, -2.0, 7.0, 5.0])}
        drift = np.diag([3.0, 2.0, 1.0, 1.0])
        result = compare_fits(graph, readings, {"a": drift})
        # The smallest ball containing this ellipsoid is centred on the
        # original reading. Its radius is the longest semi-axis.
        readings["a"][:] = 0
        drift[:] = 0
        self.assertIsInstance(result, FitComparison)
        self.assertEqual(result.anchors["a"], (3, -2, 7, 5))
        self.assertAlmostEqual(result.report.objective, 9.0, delta=1e-6)
        self.assertEqual(result.report.cuts_added, 0)
        for fit in (result.least_squares, result.robust):
            self.assertIsInstance(fit, Assessment)
            assert_allclose(fit.estimates["b"], result.anchors["a"], atol=1e-5)
            self.assertAlmostEqual(fit.upper_norm, 3.0, delta=1e-6)
            self.assertAlmostEqual(fit.scenario_norm, 3.0, delta=1e-6)
            for mapping in (
                result.anchors,
                fit.estimates,
                fit.scenario_anchors,
                fit.edge_distances,
            ):
                with self.assertRaises(TypeError):
                    mapping["extra"] = 0

    def test_vector_anchors_two_free_vertices_and_an_observed_edge(self):
        graph = LinearSheaf.constant(
            ["e", "c", "b", "d", "a"],
            {"ab": ("b", "a"), "bc": ("b", "c"), "cd": ("c", "d"), "de": ("d", "e")},
            dimension=2,
        )
        anchors = {"e": [6, 6], "a": [0, 1], "d": [6, 4]}
        result = compare_fits(graph, anchors, {"a": [[1], [0]]})
        # At u=-1 the best fit interpolates from (-1, 1) to (6, 4).
        # That same fit incurs less error at the other endpoint u=+1.
        fit = result.robust
        assert_allclose(fit.estimates["b"], [4 / 3, 2], atol=1e-5)
        assert_allclose(fit.estimates["c"], [11 / 3, 3], atol=1e-5)
        self.assertAlmostEqual(fit.edge_distances["de"], 2)
        self.assertAlmostEqual(fit.upper_norm, sqrt(70 / 3), delta=1e-6)
        self.assertEqual(result.anchors["a"], (0, 1))
        assert_allclose(fit.scenario_anchors["a"], [-1, 1], atol=1e-6)

    def test_stopped_cut_loop_does_not_return_a_fit(self):
        with self.assertRaises(RobustSolveError) as caught:
            compare_fits(sensor_graph(), READINGS, DRIFT, cuts=True, max_rounds=1)
        self.assertEqual(caught.exception.report.status, "iteration_limit")
        self.assertFalse(caught.exception.report.robust_feasible)

    def test_unverified_inaccurate_or_understated_results_are_withheld(self):
        solve = CompiledModel.solve
        for change in (
            {"status": "iteration_limit"},
            {"master_status": cp.OPTIMAL_INACCURATE},
            {"objective": 0.0},
            {"objective": float("nan")},
        ):

            def altered(model, change=change, **kwargs):
                value = solve(model, **kwargs)
                model.solve_report = replace(model.solve_report, **change)
                return value

            with (
                self.subTest(change=change),
                patch.object(CompiledModel, "solve", altered),
                self.assertRaises(RuntimeError),
            ):
                compare_fits(sensor_graph(), READINGS, DRIFT)

    def test_reject_invalid_options_and_empty_fits(self):
        for kwargs in (
            {"cuts": 1},
            {"max_rounds": 0},
            {"max_rounds": True},
            {"max_rounds": 1.5},
        ):
            with self.assertRaises(ModelError):
                compare_fits(sensor_graph(), READINGS, DRIFT, **kwargs)
        with self.assertRaises(ModelError):
            compare_fits(sensor_graph(), {**READINGS, "point": [2, 3]}, DRIFT)
        with self.assertRaises(ModelError):
            compare_fits(LinearSheaf.constant(["a", "b"], {}), {"a": 1}, {"a": [[1]]})

    def test_reject_invalid_calibration_blocks(self):
        for drift in (
            None,
            [],
            {},
            {"point": [[1], [0]]},
            {"unknown": [[1]]},
            {"total": [[0], [0]]},
            {"total": [[0], [0, 1]]},
            {"total": [[]]},
            {"total": [[np.nan]]},
            {"total": [[1j]]},
            {"total": [[1]], "vertical": [[1, 0]]},
        ):
            with self.subTest(drift=drift), self.assertRaises(ModelError):
                compare_fits(sensor_graph(), READINGS, drift)
