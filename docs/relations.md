# Build a model from relations

A relation supplies allowed tuples over ordered field IDs. Halm turns each
row into a possible value at the relation cell, with one projection per field.
Use `section` when you already have a complete choice of rows and field values.

```python
from halm import Assignment, Sheaf
from halm.finite import Relation

jobs = ("job_1", "job_2")
schedule = Sheaf.from_relations(
    domains={job: ("A", "B") for job in jobs},
    relations=[
        Relation("together", jobs, rows=[("A", "A"), ("B", "B")]),
        Relation("slots", jobs, rows=[("A", "A"), ("A", "B"), ("B", "A")]),
    ],
)
choice = Assignment({
    "together": ("A", "A"), "slots": ("A", "A"),
    "job_1": "A", "job_2": "A",
})
section = schedule.section(choice)
assert section.values["job_2"] == "A"
```

`section` raises `ModelError` if a cell is missing or any comparison fails.
For partial data, `check` reports what can already be compared. It leaves
the question of whether an assignment can be completed open.

## Row citations and validation

`Relation(name, fields, rows, sources=...)` accepts ordered, distinct fields
and a set of allowed tuples, supplied as an iterable. The optional source
mapping associates a row tuple with one or more source IDs. Identical rows
collapse to one choice. The equivalent `Sheaf.from_cells` constructor accepts
`sources` keyed by `(cell, value)`. Citations accompany a selected value
without selecting it. All references are opaque, nonempty strings.

The compiler rejects unknown fields, name collisions, malformed rows and
values outside the declared domains. Unused fields remain isolated cells.
An empty relation produces an empty stalk. The checker only inspects the
given observations, so it leaves infeasibility proofs to the search stage.

## Import a DataFrame

If pandas is already installed, you can read ordered fields from a table.
The index is ignored. Rows with the same values share all their citations.

```python
import pandas as pd
from halm import Relation

frame = pd.DataFrame({"room": ["A", "A"], "seats": [10, 10], "ref": ["r1", "r2"]})
rooms = Relation.from_dataframe("rooms", frame, fields=["room", "seats"], source="ref")
assert rooms.sources["A", 10] == ("r1", "r2")
```

Omit `fields` to take every column except the named source column in
frame order. Resolve missing values and choose exact integer or string
columns before importing. Floating-point columns and booleans are rejected.
