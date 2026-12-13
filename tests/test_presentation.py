from unittest import TestCase

from halm import Assignment, Coverage, Limits, Problem, Sheaf


class PresentationTests(TestCase):
    def test_analysis_and_sections_skip_large_back_references(self):
        model = Sheaf.from_cells({"x": range(1000), "<t>": ["<script>"]}, {})
        result = Problem(model, Assignment({"x": 2})).solve()
        self.assertNotIn("Sheaf(", repr(result.witnesses[0]))
        self.assertNotIn("ComponentResult", repr(result))
        self.assertLess(len(repr(result)), 500)
        self.assertEqual(str(result), result.summary())
        self.assertIn("multiplicity one", str(result))
        self.assertIn("&lt;script&gt;", result._repr_html_())
        self.assertNotIn("<script>", result._repr_html_())
        self.assertTrue(result.problem.verify(result.witnesses[0]))

    def test_incomplete_conclusions_remain_visible(self):
        model = Sheaf.from_cells({"x": [0, 1]}, {})
        gap = Problem(model, evidence=[Coverage("x", "meter", "open")])
        self.assertIn("evidence open", str(gap.solve()))
        limited = Problem(model).solve(limits=Limits(nodes=0))
        self.assertIn("undetermined", str(limited))
        self.assertIn("computation limited", str(limited))
