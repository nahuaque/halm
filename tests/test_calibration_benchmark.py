"""Verify the comparison without relying on machine-specific timings."""

from importlib.util import find_spec
from itertools import product
from unittest import SkipTest, TestCase
from unittest.mock import patch

if find_spec("residopt") is None:
    raise SkipTest("The optional calibration benchmark requires Residopt")

import cvxpy as cp
import numpy as np

from examples import calibration_benchmark as bench


def endpoint_reference(seed, shift):
    """Write all four stations directly, without the coboundary or row slices."""
    rng = np.random.default_rng(seed)
    i = np.arange(4)
    x, y = 2 + np.sin(i / 5), 3 + np.cos(i / 7)
    total = x + y + rng.uniform(0.4, 1.2, 4) + shift * np.cos(i / 3)
    readings = np.column_stack([x, y, total])
    calibration = rng.normal(size=(4, 3)) / 4
    z = cp.Variable((4, 2))
    prediction = z @ np.array([[1, 0, 1], [0, 1, 1]])
    links = cp.sum_squares(0.4 * (z[1:] - z[:-1]))
    # Each endpoint sign applies to two adjacent stations at once.
    squares = []
    for signs in product((-1, 1), repeat=2):
        error = calibration * np.repeat(signs, 2)[:, None]
        squares.append(cp.sum_squares(prediction - readings - error))
    problem = cp.Problem(cp.Minimize(links + cp.maximum(*squares)))
    return problem.solve(solver="CLARABEL")


class CalibrationTests(TestCase):
    def test_all_methods_match_independent_joint_endpoint_enumeration(self):
        data = bench.chain(2, (1, 1), 17)
        shifts = [0, 0.02, -0.07]
        reference = [endpoint_reference(17, d) for d in shifts]
        # 4 vector readings, 3 neighbour links, 4 points and a pinned shift.
        self.assertEqual(data.A.shape, (4 * 3 + 3 * 2, 4 * 2 + 1))
        for method in bench.STANDARD + ("manual",):
            with self.subTest(method=method):
                result = bench.run(data, method, shifts)
                np.testing.assert_allclose(
                    result["scores"], reference, atol=3e-6, rtol=0
                )
                if method in ("cuts", "manual"):
                    self.assertGreater(result["cuts"], 0)
                else:
                    self.assertEqual(result["rounds"], len(shifts))

    def test_hybrid_compiles_small_group_and_separates_large_one(self):
        data = bench.chain(4, (2, 10), 6)
        model, _, _, _ = bench.build(data, "hybrid", None)
        self.assertEqual([a.atom_id for a in model.oracle_atoms], ["group1"])
        shifts = [0, 0.01]
        hybrid = bench.run(data, "hybrid", shifts)
        direct = bench.run(data, "socp", shifts)
        self.assertGreater(hybrid["cuts"], 0)
        np.testing.assert_allclose(
            hybrid["scores"], direct["scores"], atol=4e-6, rtol=0
        )

    def test_hybrid_uses_uncertainty_dimension_across_formulations(self):
        data = bench.chain(4, (2, 8, 9, 24), 6)
        model, _, _, _ = bench.build(data, "hybrid", None)
        self.assertEqual([a.atom_id for a in model.oracle_atoms], ["group2", "group3"])
        case = bench.CASES["mixed"]
        data = bench.chain(case.stations, case.widths, 100)
        model, _, _, _ = bench.build(data, "hybrid", None)
        self.assertEqual([a.atom_id for a in model.oracle_atoms], ["group3", "group7"])

    def test_singular_and_nearly_singular_maxima(self):
        B = np.diag([1.0, 2.0])
        for epsilon in (0, 1e-12):
            residual = np.array([1.0, epsilon])
            low, high, error = bench.bounds(B, np.linalg.eigh(B.T @ B), residual)
            # Maximize 4 - 3 u² + 2 u at u=1/3 when epsilon is zero.
            self.assertAlmostEqual(low, 4 + 1 / 3, delta=1e-9)
            self.assertAlmostEqual(high, low, delta=1e-9)
            self.assertLessEqual(np.linalg.norm(np.linalg.solve(B, error)), 1 + 1e-12)

    def test_understated_slack_and_wrong_update_are_rejected(self):
        data = bench.chain(1, (2,), 1)
        spectra = [np.linalg.eigh(B.T @ B) for _, B in data.groups]
        x = np.zeros(data.A.shape[1] + 1)
        with self.assertRaisesRegex(RuntimeError, "Unverified group"):
            bench.check(data, spectra, x, 0)
        with self.assertRaisesRegex(RuntimeError, "Invalid master"):
            bench.check(data, spectra, x, 1)

    def test_inconsistent_update_invalidates_the_benchmark(self):
        case = bench.Case(1, (1,), ("sdp", "socp"), fits=2)
        with (
            patch.object(
                bench, "run", side_effect=[{"scores": [1, 2]}, {"scores": [1, 3]}]
            ),
            self.assertRaisesRegex(RuntimeError, "disagreed"),
        ):
            bench.benchmark(case, seeds=1, repeat=1)
