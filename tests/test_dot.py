from unittest import TestCase

from examples.workshop import workshop
from halm import Assumption, Problem, Sheaf


class DotTests(TestCase):
    def test_nodes_are_distinct_and_user_text_is_quoted(self):
        name = 'x"\\\n]; injected -> y'
        model = Sheaf.from_cells({name: [1], "y": [1]}, {(name, "y"): {1: 1}})
        problem = Problem(model, assumptions=[Assumption(name, "y", [])])
        dot = problem.to_dot()
        self.assertIn("n0 -> n1;", dot)
        self.assertIn("n2 -> n1", dot)
        self.assertNotIn("firebrick", dot)
        self.assertNotIn(name, dot)
        self.assertEqual(problem.solve().to_dot().count("color=firebrick"), 3)

    def test_conditional_shortages_are_labelled_with_their_binding(self):
        result = workshop(12, 10)
        dot = result.to_dot()
        self.assertIn("Short by 2 seat", dot)
        self.assertIn("when {'room': 'studio'}", dot)
        self.assertIn("color=darkorange", dot)
        self.assertIn("booking", dot)
        self.assertEqual(result.to_dot(), dot)
        self.assertNotIn("Short by", result.problem.to_dot())
