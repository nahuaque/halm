# Halm

**Computational sheaf theory for Python**

Halm models how local descriptions of a system fit together. An observation
can be projected into different representations. If two routes lead to the
same representation, they must give the same answer for every input.

The first increment, **HL01**, builds and validates finite sheaves on
partially ordered sets. Halm requires Python 3.12 or later and has no
runtime dependencies. Assignment checks, a relational interface and search
are planned in the [design and roadmap](docs/design.md).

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

## Development

From a checkout, run the wheel check with Python 3.12+ and uv 0.13.13.
It builds both distributions offline, checks the archives, installs the wheel
into a temporary environment and runs the tests there.

```sh
python3 scripts/verify_wheel.py
```
