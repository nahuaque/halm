from dataclasses import FrozenInstanceError
from itertools import pairwise, product
from math import inf, nan
from unittest import TestCase

from examples.metric import relay
from halm import Assignment, Metric, ModelError, Observation, Sheaf


class MetricTests(TestCase):
    def test_radius_uses_direct_target_and_all_transitive_restrictions(self):
        readings = Assignment({"a": 0, "b": 5, "c": 10})
        identity = {0: 0, 5: 5, 10: 10}
        metric = Metric("mm", scale=2)
        for edges, diameter, radius in (
            (("ab", "cb"), 10, 5),
            (("ab", "bc"), 5, 10),
        ):
            model = Sheaf.from_cells(
                dict.fromkeys("abc", identity), {tuple(e): identity for e in edges}
            )
            self.assertEqual(
                model.measure(readings, metric).largest_observed().distance, diameter
            )
            self.assertEqual(model.consistency_radius(readings, metric), radius)
            self.assertEqual(
                model.consistency_radius(readings, Metric("value", kind="discrete")), 1
            )
            for values in product(identity, repeat=3):
                sample = Assignment(dict(zip("abc", values, strict=True)))
                self.assertEqual(
                    model.consistency_radius(sample, metric) == 0,
                    model.check(sample).is_section,
                )

    def test_radius_requires_unambiguous_assignment(self):
        model = Sheaf.from_cells({"x": [1, 2]}, {})
        self.assertIsNone(model.consistency_radius(Assignment(), Metric("m")))
        self.assertEqual(model.consistency_radius(Assignment({"x": 1}), Metric("m")), 0)
        with self.assertRaises(ModelError):
            model.consistency_radius(
                Assignment([Observation("x", 1), Observation("x", 2)]), Metric("m")
            )

    def test_units_after_projection_preserve_citations_and_missing_target(self):
        model = Sheaf.from_cells(
            {"cm": [2], "mm": [30], "level": [20, 30]},
            {("cm", "level"): {2: 20}, ("mm", "level"): {30: 30}},
            sources={("cm", 2): ["calibration"]},
        )
        inputs = Assignment(
            [
                Observation("cm", 2, ["a"]),
                Observation("mm", 30, ["b"]),
            ]
        )
        metric = Metric("mm", scale=2)
        report = model.measure(inputs, {"level": metric})
        item = report.observed["level"]
        self.assertEqual(item.metric, metric)
        self.assertEqual((item.distance, item.scaled_distance), (10, 5))
        self.assertIs(report.largest_observed(), item)
        self.assertEqual(item.inputs, ("cm", "mm"))
        self.assertEqual(
            item.projections, model.check(inputs).comparisons["level"].projections
        )
        self.assertEqual(item.projections[0].observation.sources, ("a", "calibration"))
        self.assertFalse(item.within(4.99))
        self.assertTrue(item.within(5))
        tight, inclusive = report.sweep([4.99, 5])
        self.assertEqual(tight.outside, ("level",))
        self.assertEqual(tight.status, "outside")
        self.assertEqual(inclusive.within, ("level",))
        self.assertEqual(inclusive.missing, ("level",))
        self.assertEqual(inclusive.status, "undetermined")

    def test_estimated_relay_never_masks_an_observed_difference(self):
        model = relay()
        observed = Assignment({"probe": 100, "display": 108})
        metric = Metric("mm", scale=2)
        original = model.measure(observed, metric)
        report = model.measure(observed, metric, estimates=Assignment({"relay": 104}))
        self.assertEqual(report.observed, original.observed)
        self.assertEqual(report.missing, ("relay",))
        self.assertIsNone(report.observed["relay"].within(0))
        self.assertEqual(report.largest_observed().distance, 8)
        self.assertEqual(report.observed["display"].inputs, ("probe", "display"))
        self.assertEqual(report.estimated["display"].inputs, ("relay", "display"))
        self.assertEqual(set(report.estimated), {"relay", "display"})
        for item in report.estimated.values():
            self.assertEqual(item.estimated_cells, ("relay",))
            self.assertEqual(item.distance, 4)
        checks = report.sweep([0, 2, 4])
        self.assertEqual(checks, original.sweep([0, 2, 4]))
        self.assertEqual(
            [c.status for c in checks], ["outside", "outside", "undetermined"]
        )
        self.assertTrue(all(c.unevaluated == ("relay",) for c in checks))

        new = Assignment({"probe": 100, "relay": 104, "display": 108})
        updated = model.measure(new, metric)
        self.assertEqual(updated.sweep([2])[0].status, "within")
        self.assertFalse(updated.estimated)
        self.assertFalse(model.check(new).is_section)
        self.assertEqual(original.sweep([2])[0].status, "outside")

    def test_diamond_paths_are_one_claim_and_no_data_is_not_zero(self):
        identity = {0: 0}
        model = Sheaf.from_cells(
            dict.fromkeys("abcd", (0,)),
            {
                edge: identity
                for edge in (("a", "b"), ("a", "c"), ("b", "d"), ("c", "d"))
            },
        )
        report = model.measure(Assignment({"a": 0}), Metric("m"))
        self.assertEqual(report.observed["d"].inputs, ("a",))
        self.assertTrue(all(item.distance is None for item in report.observed.values()))
        self.assertIsNone(report.largest_observed())
        self.assertEqual(report.sweep([1])[0].status, "undetermined")
        full = model.measure(Assignment(dict.fromkeys("abcd", 0)), Metric("m"))
        self.assertEqual(full.largest_observed().distance, 0)
        self.assertEqual(full.sweep([0])[0].status, "within")
        empty = Sheaf.from_cells({}, {}).measure(Assignment(), Metric("mm"))
        self.assertIsNone(empty.largest_observed())
        self.assertEqual(empty.sweep([0])[0].status, "undetermined")

    def test_vector_diameter_checks_pairs_beyond_the_first_observation(self):
        points = ((0, 0), (3, 4), (-3, -4))
        model = Sheaf.from_cells(
            {"a": [0], "b": [0], "c": [0], "target": points},
            {(k, "target"): {0: p} for k, p in zip("abc", points, strict=True)},
        )
        item = model.measure(
            Assignment(dict.fromkeys("abc", 0)), Metric("m", scale=0.5)
        ).observed["target"]
        self.assertEqual(item.distance, 10)
        self.assertEqual(item.scaled_distance, 20)

    def test_discrete_mismatches_on_one_cell_preserve_all_distinct_claims(self):
        values = (("bin", 1), ("bin", "1"))
        model = Sheaf.from_cells({"label": values}, {})
        seen = Assignment(
            [
                Observation("label", values[0], ["one"]),
                Observation("label", values[0], ["duplicate"]),
                Observation("label", values[1], ["two"]),
            ]
        )
        item = model.measure(seen, Metric("mismatch", kind="discrete")).observed[
            "label"
        ]
        self.assertEqual(item.distance, 1)
        self.assertEqual(len(item.projections), 2)
        self.assertFalse(item.within(0))
        with self.assertRaises(ModelError):
            model.measure(seen, Metric("mm"))

    def test_large_integer_neighbours_are_distinguishable(self):
        base = 10**80
        model = Sheaf.from_cells({"x": [base, base + 1]}, {})
        claims = Assignment([Observation("x", base), Observation("x", base + 1)])
        self.assertEqual(
            model.measure(claims, Metric("step")).observed["x"].distance, 1
        )

    def test_mixed_metrics_allow_local_decisions_only(self):
        for other in (Metric("cm"), Metric("mm", 2), Metric("mm", kind="discrete")):
            with self.subTest(metric=other):
                specs = {"relay": Metric("mm"), "display": other}
                report = relay().measure(
                    Assignment({"probe": 100, "relay": 104, "display": 108}), specs
                )
                self.assertEqual(report.observed["display"].metric, other)
                self.assertTrue(report.observed["display"].within(4))
                self.assertFalse(report.observed["relay"].within(2))
                with self.assertRaises(ModelError):
                    report.largest_observed()
                with self.assertRaises(ModelError):
                    report.sweep([0, 1])

    def test_exhaustive_monotonic_sweeps_on_a_fixed_assignment(self):
        model = relay()
        for a, b, c in product((100, 104, 108), repeat=3):
            values = Assignment({"probe": a, "relay": b, "display": c})
            report = model.measure(values, Metric("mm", scale=2))
            expected = {"relay": abs(b - a), "display": abs(c - b)}
            self.assertEqual(report.largest_observed().distance, max(expected.values()))
            checks = report.sweep(iter((0, 1.99, 2, 2.01, 4)))
            for check in checks:
                outside = {k for k, d in expected.items() if d > 2 * check.tolerance}
                self.assertEqual(set(check.outside), outside)
                self.assertEqual(set(check.within), expected.keys() - outside)
                self.assertEqual(check.status, "outside" if outside else "within")
            for low, high in pairwise(checks):
                self.assertLessEqual(set(low.within), set(high.within))
                self.assertGreaterEqual(set(low.outside), set(high.outside))
            self.assertEqual(
                report.sweep([4, 0, 4]), (checks[-1], checks[0], checks[-1])
            )

    def test_inputs_copied_and_outputs_read_only(self):
        specs = dict.fromkeys(("relay", "display"), Metric("mm"))
        report = relay().measure(Assignment({"probe": 100}), specs)
        specs.clear()
        self.assertEqual(report.observed["relay"].metric.unit, "mm")
        with self.assertRaises(TypeError):
            report.observed["relay"] = report.observed["display"]
        with self.assertRaises(TypeError):
            report.estimated["display"] = report.observed["relay"]
        with self.assertRaises(FrozenInstanceError):
            report.observed["relay"].metric.scale = 2
        with self.assertRaises(FrozenInstanceError):
            report.sweep([1])[0].tolerance = 4

    def test_invalid_metrics_estimates_and_tolerances(self):
        model = relay()
        observed = Assignment({"probe": 100})
        for bad in (
            None,
            {},
            {"relay": Metric("mm")},
            {"relay": Metric("mm"), "display": 1},
            dict.fromkeys(["display", "relay", "extra"], Metric("mm")),
        ):
            with self.assertRaises(ModelError):
                model.measure(observed, bad)
        for bad in (
            {"relay": 104},
            Assignment({"probe": 100}),
            Assignment({"unknown": 104}),
            Assignment({"relay": 999}),
            Assignment([Observation("relay", 100), Observation("relay", 104)]),
        ):
            with self.assertRaises(ModelError):
                model.measure(observed, Metric("mm"), estimates=bad)
        with self.assertRaises(ModelError):
            Metric("mm", scale=0)
        with self.assertRaises(ModelError):
            Metric(" ")
        with self.assertRaises(ModelError):
            Metric("mm", kind="unsupported")
        report = model.measure(observed, Metric("mm"))
        for bad in (-1, True, inf, nan, "1", 10**500):
            with self.assertRaises(ModelError):
                Metric("mm", scale=bad)
            with self.assertRaises(ModelError):
                report.sweep([bad])
            with self.assertRaises(ModelError):
                report.observed["display"].within(bad)

    def test_incompatible_coordinates_and_out_of_range_scales(self):
        for a, b in (((1, 2), (4,)), (1, (2,)), ("one", 2)):
            model = Sheaf.from_cells({"a": (a, b)}, {})
            claims = Assignment([Observation("a", a), Observation("a", b)])
            with self.assertRaises(ModelError):
                model.measure(claims, Metric("m"))
        report = relay().measure(
            Assignment({"probe": 100, "display": 108}), Metric("mm", scale=1e-320)
        )
        with self.assertRaises(ModelError):
            report.sweep([1])
