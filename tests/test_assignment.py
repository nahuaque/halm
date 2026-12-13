from dataclasses import FrozenInstanceError
from unittest import TestCase

from halm import Assignment, ModelError, Observation, Section, Sheaf


class AssignmentTests(TestCase):
    def test_numeric_and_nested_values_have_natural_order_within_cells(self):
        values = [-1, 2, 10, "10", "2", (2,), (10,), ("2", (1,))]
        expected = [Observation(c, v) for c in ("a", "b") for v in values]
        self.assertEqual(Assignment(reversed(expected)).observations, tuple(expected))

    def setUp(self):
        self.model = Sheaf.from_cells(
            {"c": (0, 20), "f": (32, 68), "kelvin_100": (27315, 29315)},
            {
                ("c", "kelvin_100"): {0: 27315, 20: 29315},
                ("f", "kelvin_100"): {32: 27315, 68: 29315},
            },
        )

    def test_missing_is_distinct_from_zero_and_disagreement(self):
        empty = self.model.check(Assignment())
        self.assertEqual(empty.missing, self.model.base.cells)
        self.assertEqual(empty.comparisons["kelvin_100"].status, "unevaluated")
        one = self.model.check(Assignment({"c": 0}))
        self.assertNotIn("c", one.missing)
        self.assertEqual(one.comparisons["kelvin_100"].status, "unevaluated")
        self.assertEqual(one.mismatches, ())

        match = self.model.check(Assignment({"c": 0, "kelvin_100": 27315}))
        self.assertEqual(match.comparisons["kelvin_100"].status, "agree")
        self.assertEqual(match.unevaluated_covers, (("f", "kelvin_100"),))
        self.assertFalse(match.is_section)

    def test_shared_projection_preserves_both_readings_and_citations(self):
        observed = Assignment(
            [
                Observation("c", 0, ["probe:17"]),
                Observation("f", 68, ["probe:23"]),
            ]
        )
        result = self.model.check(observed)
        self.assertEqual(result.missing, ("kelvin_100",))
        self.assertEqual(result.unevaluated_covers, self.model.base.covers)
        (comparison,) = result.mismatches
        self.assertEqual(comparison.target, "kelvin_100")
        self.assertEqual(comparison.status, "mismatch")
        self.assertEqual(
            [(p.observation, p.value) for p in comparison.projections],
            [
                (Observation("c", 0, "probe:17"), 27315),
                (Observation("f", 68, "probe:23"), 29315),
            ],
        )
        self.assertFalse(result.is_section)
        with self.assertRaises(TypeError):
            result.comparisons["c"] = comparison

    def test_agreeing_projections_do_not_supply_missing_cells(self):
        readings = Assignment({"c": 20, "f": 68})
        result = self.model.check(readings)
        self.assertEqual(result.comparisons["kelvin_100"].status, "agree")
        self.assertFalse(result.is_section)
        with self.assertRaisesRegex(ModelError, "Missing.*kelvin_100"):
            self.model.section(readings)

    def test_section_checks_every_cover_and_keeps_model_and_evidence(self):
        observed = Assignment({"c": 20, "f": 68, "kelvin_100": 29315})
        self.assertTrue(self.model.check(observed).is_section)
        section = self.model.section(observed)
        self.assertIs(section.model, self.model)
        self.assertIs(section.assignment, observed)
        self.assertEqual(section.values, {"c": 20, "f": 68, "kelvin_100": 29315})
        with self.assertRaises(TypeError):
            section.values["c"] = 0

        wrong = Assignment({"c": 20, "f": 68, "kelvin_100": 27315})
        result = self.model.check(wrong)
        self.assertFalse(result.missing)
        self.assertFalse(result.is_section)
        with self.assertRaisesRegex(ModelError, "Conflicting.*kelvin_100"):
            Section(self.model, wrong)

    def test_repeated_claims_pool_citations_but_distinct_reports_survive(self):
        model = Sheaf.from_cells({"isolated": [1, 2]}, {})
        records = [
            Observation("isolated", 2, ["b"]),
            Observation("isolated", 1, ["a", "c"]),
            Observation("isolated", 1, ["a", "b"]),
        ]
        assignment = Assignment(records)
        self.assertEqual(assignment, Assignment(reversed(records)))
        self.assertEqual(
            assignment.observations,
            (
                Observation("isolated", 1, ("a", "b", "c")),
                Observation("isolated", 2, "b"),
            ),
        )
        result = model.check(assignment)
        self.assertEqual(result.mismatches[0].target, "isolated")
        with self.assertRaises(ModelError):
            model.section(assignment)
        self.assertTrue(model.check(Assignment(records[1:])).is_section)

    def test_across_gaps_one_observation_has_only_one_vote(self):
        model = Sheaf.from_cells(
            dict.fromkeys(("s", "l", "r", "t"), (0, 1)),
            {
                key: {0: 1, 1: 0}
                for key in (("s", "l"), ("s", "r"), ("l", "t"), ("r", "t"))
            },
        )
        result = model.check(Assignment({"s": 0}))
        self.assertEqual(len(result.comparisons["t"].projections), 1)
        self.assertEqual(result.comparisons["t"].status, "unevaluated")
        result = model.check(Assignment({"s": 0, "t": 1}))
        self.assertEqual(result.mismatches[0].target, "t")
        self.assertEqual(result.missing, ("l", "r"))
        self.assertEqual(result.mismatches[0].projections[0].value, 0)

    def test_disagreement_stays_at_the_observed_boundary(self):
        model = Sheaf.from_cells(
            dict.fromkeys(("x", "y", "z"), (0, 1)),
            {key: {0: 0, 1: 1} for key in (("x", "y"), ("y", "z"))},
        )
        result = model.check(Assignment({"x": 1, "y": 0, "z": 0}))
        self.assertEqual([c.target for c in result.mismatches], ["y"])
        self.assertEqual(result.comparisons["z"].status, "agree")

    def test_empty_base_and_empty_stalk_differ(self):
        self.assertEqual(Sheaf.from_cells({}, {}).section(Assignment()).values, {})
        empty = Sheaf.from_cells({"x": ()}, {})
        self.assertEqual(empty.check(Assignment()).missing, ("x",))
        with self.assertRaises(ModelError):
            empty.check(Assignment({"x": 1}))

    def test_citations_do_not_supply_an_observation(self):
        refs = {("c", 0): ["calibration"]}
        model = Sheaf.from_cells(
            self.model.stalks, self.model.restrictions, sources=refs
        )
        refs["c", 0].clear()
        self.assertIn("c", model.check(Assignment()).missing)
        result = model.check(Assignment({"c": 0}))
        (projection,) = result.comparisons["kelvin_100"].projections
        self.assertEqual(projection.observation.sources, ("calibration",))
        for key in ["c0", ("unknown", 0), ("c", 1), ("c", False)]:
            with self.subTest(key=key), self.assertRaises(ModelError):
                Sheaf.from_cells({"c": [0]}, {}, sources={key: ["ref"]})

    def test_defensive_copy_and_invalid_input(self):
        refs = ["p1"]
        reading = Observation("c", 20, refs)
        refs.append("p2")
        self.assertEqual(reading.sources, ("p1",))
        with self.assertRaises(FrozenInstanceError):
            reading.value = 0
        values = {"c": 20}
        a = Assignment(values)
        values.clear()
        self.assertEqual(a.observations, (Observation("c", 20),))
        for bad in [
            {"c": False},
            {"c": 0.0},
            {"f": 20},
            {"raw": 0},
            {"c": None},
            [("c", 0)],
        ]:
            with self.subTest(bad=bad), self.assertRaises(ModelError):
                self.model.check(Assignment(bad))
        with self.assertRaises(ModelError):
            Observation("c", 0, [" "])
