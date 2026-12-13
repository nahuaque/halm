"""Sparse operators and numerical fits against independent dense references."""

from dataclasses import FrozenInstanceError
from importlib.util import find_spec
from math import sqrt
from unittest import SkipTest, TestCase
from unittest.mock import patch

from halm import Metric, ModelError

if find_spec("numpy") is None or find_spec("scipy") is None:
    raise SkipTest("Install halm[linear] to run the numerical tests")

import numpy as np
from numpy.testing import assert_allclose, assert_array_equal
from scipy import sparse

from examples.linear import sensor_graph
from halm.linear import Edge, LinearSheaf


def path(length=3, dimension=1):
    names = [f"v{i}" for i in range(length)]
    links = {f"e{i}": (names[i], names[i + 1]) for i in range(length - 1)}
    return LinearSheaf.constant(names, links, dimension=dimension)


class OperatorTests(TestCase):
    def test_first_cohomology_of_paths_cycles_and_empty_graphs(self):
        self.assertEqual(path(5).first_cohomology().basis.shape, (4, 0))
        self.assertEqual(LinearSheaf({}, []).first_cohomology().dimension, 0)
        graph = LinearSheaf.constant(
            ["a", "b", "c"], {"1": ("a", "b"), "2": ("b", "c"), "3": ("c", "a")}
        )
        space = graph.first_cohomology()
        self.assertEqual(space.dimension, 1)
        assert_allclose(space.basis @ space.basis.T, np.full((3, 3), 1 / 3))
        self.assertLess(space.residual_norm, 1e-14)
        self.assertFalse(space.basis.flags.writeable)
        with self.assertRaises(ModelError):
            graph.first_cohomology(max_dimension=2)

    def test_rectangular_and_rank_deficient_edge_spaces(self):
        graph = LinearSheaf(
            {"v": 1}, [Edge("loop", "v", "v", [[0], [0], [0]], [[1], [2], [3]])]
        )
        space = graph.first_cohomology()
        self.assertEqual(space.dimension, 2)
        assert_allclose(graph.coboundary().T @ space.basis, 0, atol=1e-14)
        assert_allclose(space.basis.T @ space.basis, np.eye(2), atol=1e-14)
        self.assertEqual(graph.first_cohomology(atol=4).dimension, 3)
        with self.assertRaises(ModelError):
            graph.first_cohomology(rtol=-1)

    def test_constant_connected_graph_has_one_constant_direction(self):
        graph = LinearSheaf.constant(
            ["c", "a", "b"],
            {
                "ca": ("c", "a"),
                "ab": ("a", "b"),
                "bc": ("b", "c"),
            },
        )
        delta = graph.coboundary()
        self.assertIsInstance(delta, sparse.csr_array)
        self.assertIsInstance(graph.laplacian(), sparse.csr_array)
        assert_array_equal(delta.toarray(), [[-1, 1, 0], [0, -1, 1], [1, 0, -1]])
        assert_array_equal(
            graph.laplacian().toarray(), [[2, -1, -1], [-1, 2, -1], [-1, -1, 2]]
        )
        space = graph.section_space()
        self.assertEqual(space.dimension, 1)
        assert_allclose(space.basis @ space.basis.T, np.full((3, 3), 1 / 3))
        self.assertLess(space.residual_norm, 1e-14)
        with self.assertRaises(ValueError):
            space.basis[0, 0] = 4

    def test_wide_operator_includes_isolated_vertices_and_unobserved_coordinates(self):
        graph = LinearSheaf(
            {"b": 1, "a": 2, "c": 1},
            [
                Edge("e", "a", "b", [[1, 0]], [[1]]),
            ],
        )
        self.assertEqual(graph.vertex_slices["a"], slice(0, 2))
        space = graph.section_space()
        self.assertEqual(space.dimension, 3)
        assert_allclose(space.basis.T @ space.basis, np.eye(3), atol=1e-14)
        assert_allclose(graph.coboundary() @ space.basis, 0, atol=1e-14)
        self.assertEqual(path(5, dimension=3).section_space().dimension, 3)

    def test_rectangular_maps_reverse_one_block_and_preserve_the_fit(self):
        edges = [
            Edge("z", "v", "w", sparse.csr_matrix([[2.0, -1.0]]), [[3]]),
            Edge("a", "u", "v", [[1], [2]], np.eye(2)),
        ]
        dims = {"w": 1, "v": 2, "u": 1}
        forward = LinearSheaf(dims, edges)
        reverse = LinearSheaf(dims, [edges[1].reversed(), edges[0]])
        expected = np.array([[-1, 1, 0, 0], [-2, 0, 1, 0], [0, -2, 1, 3]])
        self.assertEqual(forward.edge_slices["a"], slice(0, 2))
        self.assertEqual(reverse.endpoints["a"], ("v", "u"))
        assert_array_equal(forward.coboundary().toarray(), expected)
        assert_array_equal(reverse.coboundary().toarray(), expected * [[-1], [-1], [1]])
        for graph in (forward, reverse):
            assert_array_equal(graph.laplacian().toarray(), expected.T @ expected)
        first = forward.least_squares({"u": 1, "w": 2})
        second = reverse.least_squares({"u": 1, "w": 2})
        assert_allclose(first.values["v"], second.values["v"])
        assert_allclose(first.residuals["a"], -np.array(second.residuals["a"]))
        assert_allclose(first.residuals["z"], second.residuals["z"])
        self.assertAlmostEqual(first.residual_norm, second.residual_norm)

    def test_loops_and_parallel_edges_accumulate_and_cancel(self):
        graph = LinearSheaf(
            {"a": 1, "b": 1},
            [
                Edge("one", "a", "b", [[1]], [[2]]),
                Edge("two", "a", "b", [[2]], [[1]]),
                Edge("same", "b", "b", [[2]], [[2]]),
                Edge("loop", "b", "b", [[3]], [[1]]),
            ],
        )
        assert_array_equal(
            graph.coboundary().toarray(), [[0, -2], [-1, 2], [0, 0], [-2, 1]]
        )
        self.assertEqual(graph.coboundary().nnz, 5)
        self.assertEqual(graph.section_space().dimension, 0)

    def test_rank_threshold_reports_approximation_residual(self):
        graph = LinearSheaf(
            {"v": 2},
            [
                Edge("test", "v", "v", np.zeros((2, 2)), np.diag([2.0, 1e-8])),
            ],
        )
        exact = graph.section_space(rtol=1e-12)
        coarse = graph.section_space(rtol=1e-7)
        self.assertEqual(exact.dimension, 0)
        self.assertEqual(coarse.dimension, 1)
        self.assertEqual(coarse.threshold, 2e-7)
        self.assertEqual(coarse.residual_norm, 1e-8)
        self.assertEqual(graph.section_space(atol=2.0, rtol=0).dimension, 2)

    def test_graph_owns_its_coefficients(self):
        dense = np.array([[1.0]])
        other = sparse.coo_array([[2.0]])
        graph = LinearSheaf({"a": 1, "b": 1}, [Edge("e", "a", "b", dense, other)])
        dense[:] = 0
        other.data[:] = 0
        graph.coboundary().data[:] = 0
        graph.laplacian().data[:] = 0
        assert_array_equal(graph.coboundary().toarray(), [[-1, 2]])
        with self.assertRaises(TypeError):
            graph.vertex_slices["a"] = slice(2)
        with self.assertRaises(FrozenInstanceError):
            graph.endpoints = {}


class FitTests(TestCase):
    def test_sensor_example_separates_measurements_from_the_estimate(self):
        network = sensor_graph()
        self.assertEqual(network.section_space().dimension, 2)
        fit = network.least_squares({"horizontal": 2, "vertical": 3, "total": 6})
        self.assertNotIn("point", fit.anchors)
        assert_allclose(fit.values["point"], [7 / 3, 10 / 3])
        assert_allclose(fit.residuals["sum"], [-1 / 3])
        self.assertAlmostEqual(fit.residual_norm, 1 / sqrt(3))

    def test_extreme_uniform_scales_preserve_solution_and_original_units(self):
        for scale in (1e-200, 1e200):
            with self.subTest(scale=scale):
                fit = path(2).least_squares({"v0": scale})
                self.assertEqual(fit.status, "converged")
                self.assertAlmostEqual(fit.values["v1"][0] / scale, 1)
                self.assertEqual(fit.residual_norm, 0)
                graph = LinearSheaf(
                    {"a": 1, "b": 1}, [Edge("ab", "a", "b", [[scale]], [[2 * scale]])]
                )
                expected = graph.coboundary().toarray()
                fit = graph.least_squares({"a": 4})
                self.assertAlmostEqual(fit.values["b"][0], 2)
                if scale < 1:
                    tiny = graph.least_squares({"a": scale})
                    self.assertAlmostEqual(tiny.values["b"][0] / scale, 0.5)
                assert_array_equal(graph.coboundary().toarray(), expected)

    def test_conflicting_anchors_stay_fixed_and_residuals_remain_visible(self):
        anchors = {"v0": 2, "v2": [8]}
        fit = path().least_squares(anchors, atol=1e-11, btol=1e-12)
        anchors["v2"][0] = 99
        self.assertEqual(fit.anchors, {"v0": (2.0,), "v2": (8.0,)})
        self.assertEqual(fit.status, "converged")
        self.assertEqual((fit.atol, fit.btol), (1e-11, 1e-12))
        self.assertAlmostEqual(fit.values["v1"][0], 5.0)
        assert_allclose(list(fit.residuals.values()), [[3.0], [3.0]])
        self.assertAlmostEqual(fit.residual_norm, sqrt(18))
        self.assertLess(fit.normal_residual_norm, 1e-12)
        with self.assertRaises(TypeError):
            fit.values["v1"] = (7.0,)

    def test_vector_interpolation_and_free_directions(self):
        graph = path(dimension=2)
        fit = graph.least_squares({"v0": [0, 1], "v2": [4, -3]})
        assert_allclose(fit.values["v1"], [2, -1])
        graph = LinearSheaf(
            {"a": 1, "b": 2, "c": 1}, [Edge("ab", "a", "b", [[2]], [[1, 0]])]
        )
        fit = graph.least_squares({"a": 5})
        assert_allclose(fit.values["b"], [10, 0])
        self.assertEqual(fit.values["c"], (0.0,))
        self.assertEqual(tuple(fit.anchors), ("a",))

    def test_empty_zero_dimensional_and_fully_fixed_problems(self):
        empty = LinearSheaf({}, [])
        self.assertEqual(empty.section_space().basis.shape, (0, 0))
        self.assertEqual(empty.least_squares({}).values, {})
        graph = LinearSheaf(
            {"v": 2, "z": 0}, [Edge("e", "z", "v", np.empty((0, 0)), np.empty((0, 2)))]
        )
        self.assertEqual(graph.section_space().dimension, 2)
        fit = graph.least_squares({})
        self.assertEqual(fit.values, {"v": (0.0, 0.0), "z": ()})
        self.assertEqual(fit.residuals, {"e": ()})
        fixed = path(2).least_squares({"v0": 2, "v1": 3})
        self.assertEqual(fixed.status, "converged")
        self.assertEqual(fixed.iterations, 0)
        self.assertEqual(fixed.residual_norm, 1.0)
        self.assertEqual(fixed.normal_residual_norm, 0.0)

    def test_iteration_and_condition_limits_cannot_claim_convergence(self):
        graph = path(7)
        capped = graph.least_squares({"v0": 1}, maxiter=1)
        self.assertEqual((capped.iterations, capped.maxiter), (1, 1))
        self.assertEqual(capped.status, "iteration_limit")
        self.assertGreater(capped.normal_residual_norm, 0.1)
        conditioned = graph.least_squares({"v0": 1}, conlim=1.01)
        self.assertEqual(conditioned.status, "condition_limit")
        self.assertEqual(conditioned.conlim, 1.01)

    def test_against_independently_assembled_dense_least_squares(self):
        rng = np.random.default_rng(42)
        for size in (1, 2, 4):
            for height in (1, 2, 4):
                with self.subTest(size=size, height=height):
                    edges = []
                    full = np.zeros((3 * height, 2 + size))
                    for i, (u, v, left, right) in enumerate(
                        (
                            ("a", "b", slice(0, 1), slice(1, -1)),
                            ("b", "c", slice(1, -1), slice(-1, None)),
                            ("a", "c", slice(0, 1), slice(-1, None)),
                        )
                    ):
                        rows = slice(i * height, (i + 1) * height)
                        tail = rng.normal(size=full[rows, left].shape)
                        head = rng.normal(size=full[rows, right].shape)
                        full[rows, left], full[rows, right] = -tail, head
                        edges.append(Edge(str(i), u, v, tail, head))
                    graph = LinearSheaf({"a": 1, "b": size, "c": 1}, edges)
                    assert_allclose(graph.coboundary().toarray(), full)
                    assert_allclose(
                        graph.laplacian().toarray(), full.T @ full, atol=1e-13
                    )
                    expected = np.linalg.lstsq(
                        full[:, 1:-1], full[:, -1] - 2 * full[:, 0], rcond=None
                    )[0]
                    fit = graph.least_squares({"a": 2, "c": -1}, atol=1e-13, btol=1e-13)
                    self.assertEqual(fit.status, "converged")
                    assert_allclose(fit.values["b"], expected, atol=1e-10, rtol=1e-10)
                    residual = full @ np.r_[2.0, expected, -1.0]
                    assert_allclose(
                        np.concatenate(list(fit.residuals.values())),
                        residual,
                        atol=1e-10,
                    )
                    self.assertAlmostEqual(fit.residual_norm, np.linalg.norm(residual))
                    self.assertLess(fit.normal_residual_norm, 1e-10)

    def test_large_sparse_fit_never_materializes_dense_operators(self):
        n = 2048
        identity = sparse.eye(n, format="csr")
        with patch.object(sparse.csr_array, "toarray", side_effect=AssertionError):
            graph = LinearSheaf(
                {"u": n, "v": n}, [Edge("e", "u", "v", identity, identity)]
            )
            self.assertEqual(graph.coboundary().nnz, 2 * n)
            self.assertEqual(graph.laplacian().nnz, 4 * n)
            with self.assertRaisesRegex(ModelError, "max_dimension"):
                graph.section_space()
            fit = graph.least_squares({"u": np.ones(n)})
            self.assertEqual(fit.status, "converged")
            assert_allclose(fit.values["v"], 1.0)


class MetricTests(TestCase):
    def test_scales_and_sweeps_accept_numpy_real_scalars(self):
        readings = {"v0": 0.0, "v1": 4.0}
        report = path(2).measure(readings, Metric("m", scale=np.float32(2)))
        checks = report.sweep(np.arange(3))
        self.assertEqual([c.status for c in checks], ["outside", "outside", "within"])
        with self.assertRaises(ModelError):
            report.sweep([np.bool_(True)])

    def test_fit_diagnostics_never_create_observations(self):
        graph = sensor_graph()
        fit = graph.least_squares({"horizontal": 2, "vertical": 3, "total": 6})
        self.assertEqual(set(fit.estimates), {"point"})
        with self.assertRaises(TypeError):
            fit.estimates["point"] = (0, 0)
        report = graph.measure(fit.anchors, Metric("m"), estimates=fit.estimates)
        self.assertEqual(report.missing, ("point",))
        self.assertIsNone(report.largest_observed())
        self.assertEqual(report.sweep([1])[0].status, "undetermined")
        for edge, item in report.observed.items():
            self.assertIsNone(item.distance)
            self.assertNotIn("point", item.inputs)
            projected = report.estimated[edge]
            self.assertEqual(projected.estimated_cells, ("point",))
            self.assertAlmostEqual(projected.distance, abs(fit.residuals[edge][0]))

    def test_vector_norm_and_orientation_invariance_without_dense_conversion(self):
        edge = Edge("link", "u", "v", [[1], [2]], np.eye(2))
        readings = {"u": 1.5, "v": [4.5, 7]}
        with patch.object(sparse.csr_array, "toarray", side_effect=AssertionError):
            for orientation in (edge, edge.reversed()):
                graph = LinearSheaf({"u": 1, "v": 2}, [orientation])
                report = graph.measure(readings, Metric("m", scale=2))
                self.assertEqual(report.largest_observed().distance, 5)
                self.assertEqual(report.largest_observed().scaled_distance, 2.5)
                self.assertEqual(
                    [c.status for c in report.sweep([0, 2.49, 2.5, 3])],
                    ["outside", "outside", "within", "within"],
                )

    def test_edge_metrics_and_partial_coordinates(self):
        graph = path(4)
        metric = Metric("mm", scale=2)
        readings = {"v0": 0.0, "v1": 1.0}
        report = graph.measure(readings, metric, estimates={"v2": 100.0})
        self.assertEqual(report.largest_observed().distance, 1)
        self.assertEqual(report.estimated["e1"].distance, 99)
        self.assertIsNone(report.estimated["e2"].distance)
        self.assertEqual(report.sweep([1])[0].unevaluated, ("e1", "e2"))
        specs = {"e0": metric, "e1": Metric("cm"), "e2": metric}
        mixed = graph.measure(readings, specs)
        with self.assertRaises(ModelError):
            mixed.sweep([1])
        with self.assertRaises(ModelError):
            mixed.largest_observed()
        with self.assertRaises(ModelError):
            graph.measure(readings, metric, estimates=readings)
        with self.assertRaises(ModelError):
            graph.measure({"v0": np.nan}, metric)
        with self.assertRaises(ModelError):
            graph.measure(readings, metric, estimates={"v3": [0, 1]})

    def test_discrete_edges_and_loop_estimates(self):
        graph = LinearSheaf({"v": 1}, [Edge("loop", "v", "v", [[1]], [[2]])])
        metric = Metric("mismatch", kind="discrete")
        item = graph.measure({}, metric, estimates={"v": 2}).estimated["loop"]
        self.assertEqual(item.estimated_cells, ("v",))
        self.assertEqual(item.distance, 1)
        self.assertEqual(graph.measure({"v": 0}, metric).observed["loop"].distance, 0)


class ValidationTests(TestCase):
    def test_invalid_graphs(self):
        e = Edge("ab", "a", "b", [[1]], [[1]])
        dims = {"a": 1, "b": 1}
        for vertices, edges in [
            (dims, [e, e]),
            ({"a": 1}, [e]),
            ({"a": 2, "b": 1}, [e]),
            ({"a": -1}, []),
            ({"a": True}, []),
            ({"a": 1.5}, []),
            ({"": 1}, []),
            (dims, [Edge("e", "a", "b", [[1], [2]], [[1]])]),
            (dims, [Edge("", "a", "b", [[1]], [[1]])]),
        ]:
            with self.assertRaises(ModelError):
                LinearSheaf(vertices, edges)
        with self.assertRaises(ModelError):
            LinearSheaf.constant(["x", "x"], {})
        with self.assertRaises(ModelError):
            LinearSheaf.constant(["x"], {"e": ("x",)})

    def test_invalid_coefficients_and_anchors(self):
        for value in (
            1,
            [1],
            [[1j]],
            [[np.inf]],
            [[np.nan]],
            [["1"]],
            [[True]],
            [[1], [1, 2]],
            sparse.coo_array([[1j]]),
            sparse.csr_matrix([[np.nan]]),
        ):
            with self.assertRaises(ModelError):
                LinearSheaf({"a": 1, "b": 1}, [Edge("ab", "a", "b", value, [[1]])])
        for anchors in (
            {"v0": complex(1)},
            {"v0": np.nan},
            {"v0": [1, 2]},
            {"v0": [[1]]},
            {"v0": True},
            {"unknown": 2},
        ):
            with self.assertRaises(ModelError):
                path().least_squares(anchors)

    def test_invalid_controls(self):
        graph = path()
        for bad in (-1, float("nan"), np.inf, "1", True):
            with self.assertRaises(ModelError):
                graph.section_space(rtol=bad)
            for name in ("conlim", "atol", "btol"):
                with self.assertRaises(ModelError):
                    graph.least_squares({}, **{name: bad})
        for bad in (0, -1, 1.5, True):
            with self.assertRaises(ModelError):
                graph.least_squares({}, maxiter=bad)
