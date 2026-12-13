from importlib.util import find_spec
from unittest import SkipTest, TestCase

from halm import ModelError, Relation

if find_spec("pandas") is None:
    raise SkipTest("Install pandas to test DataFrame input")

import pandas as pd


class DataFrameTests(TestCase):
    def test_select_fields_and_merge_repeated_row_sources(self):
        frame = pd.DataFrame(
            {
                "src": ["line2", "line1"],
                "a": pd.array([2, 2], dtype="Int64"),
                "b": ["x", "x"],
                "unused": [0.0, 1.0],
            }
        )
        result = Relation.from_dataframe("r", frame, fields=["b", "a"], source="src")
        self.assertEqual(
            result,
            Relation(
                "r", ("b", "a"), [("x", 2)], sources={("x", 2): ["line1", "line2"]}
            ),
        )
        self.assertEqual(
            Relation.from_dataframe("r", frame[["a", "b"]]).fields, ("a", "b")
        )
        self.assertEqual(
            Relation.from_dataframe("r", frame[["src", "b"]], source="src").fields,
            ("b",),
        )
        self.assertFalse(
            Relation.from_dataframe("r", frame.iloc[:0], fields=["a"]).rows
        )

    def test_no_silent_coercion_or_column_loss(self):
        for v in [True, 1.0, None, pd.NA, [1]]:
            with self.subTest(value=v), self.assertRaises(ModelError):
                Relation.from_dataframe("r", pd.DataFrame({"a": [v]}))
        for frame in [pd.DataFrame(columns=["x", "x"]), pd.DataFrame(columns=[0])]:
            with self.assertRaises(ModelError):
                Relation.from_dataframe("r", frame)
        for kwargs in [
            {"fields": ["y"]},
            {"source": "y"},
            {"fields": ["x"], "source": "x"},
        ]:
            with self.assertRaises(ModelError):
                Relation.from_dataframe("r", pd.DataFrame({"x": [1]}), **kwargs)
