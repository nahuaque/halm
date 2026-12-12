# Halm

**Computational sheaf theory for Python**

Halm models how local descriptions of a system fit together. An observation
can be projected into different representations. If two routes lead to the
same representation, they must give the same answer for every input.

Halm builds finite sheaves from cells or relations, checks partial
observations and validates complete sections. It requires Python 3.12 or
later and has no runtime dependencies. Search for compatible completions
is planned in the [design and roadmap](docs/design.md).

## A commuting diamond

A sensor records a temperature in two units. Either unit should lead to
the same classification. Each cell has a finite set of possible values
(its *stalk*). Each directed cover has a lookup table (its *restriction*).

```python
from halm import Sheaf

model = Sheaf.from_cells(
    stalks={
        "reading": ["low", "high"],
        "celsius": [5, 20],
        "fahrenheit": [41, 68],
        "band": ["cool", "warm"],
    },
    restrictions={
        ("reading", "celsius"): {"low": 5, "high": 20},
        ("reading", "fahrenheit"): {"low": 41, "high": 68},
        ("celsius", "band"): {5: "cool", 20: "warm"},
        ("fahrenheit", "band"): {41: "cool", 68: "warm"},
    },
)

assert model.restrict("reading", "band", "high") == "warm"
```

Changing the last table to classify 68 as `"cool"` raises `PathConflict` at
construction. Its `input_value`, `paths` and `images` show exactly where the
routes disagree. All model validation errors derive from `ModelError`.

`Sheaf.from_cells` infers the base from the two mappings. To reuse a topology
or detect omitted covers, construct `Base(cells, covers)` explicitly and pass
it to `Sheaf(base, stalks, restrictions)`. Supply only immediate covers.
Identity and longer restrictions are implicit. Each lookup table must have
exactly the keys in its source stalk and values in its target stalk.

Use nonempty string IDs and distinct stalk values made of strings, integers
or tuples of those values. Empty stalks are valid. Halm copies the inputs
into an immutable model.

## Check observations

Two probes report the same level in different units. Project both readings
to millimetres and keep the source of each reading attached.

```python
from halm import Assignment, Observation, Sheaf

probes = Sheaf.from_cells(
    stalks={"cm": [2, 3], "mm": [20, 30], "level_mm": [20, 30]},
    restrictions={
        ("cm", "level_mm"): {2: 20, 3: 30},
        ("mm", "level_mm"): {20: 20, 30: 30},
    },
)
readings = Assignment([
    Observation("cm", 2, sources=["probe-a:7"]),
    Observation("mm", 30, sources=["probe-b:9"]),
])
report = probes.check(readings)
assert report.missing == ("level_mm",)
conflict, = report.mismatches
assert conflict.target == "level_mm"
assert {p.value: p.observation.sources for p in conflict.projections} == {
    20: ("probe-a:7",),
    30: ("probe-b:9",),
}
```

Each comparison reports `agree`, `mismatch` or `unevaluated`. Halm compares
the projections even when nobody supplied a value at the target. That cell
stays in `missing`, and covers with an absent endpoint stay in
`unevaluated_covers`. A single projected reading leaves the comparison
unevaluated. Multiple paths carrying that same observation count once.

## Build a model from relations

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

## Development

From a checkout, run the wheel check with Python 3.12+ and uv 0.13.13.
It builds both distributions offline, checks the archives, installs the wheel
into a temporary environment and runs the tests there.

```sh
python3 scripts/verify_wheel.py
```
