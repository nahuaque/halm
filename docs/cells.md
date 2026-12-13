# Construct cells and restriction maps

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

## Construction and validation

Use `Base(cells, covers)` to specify the topology independently of the data.
Cells are ordered topologically, with reproducible tie-breaking. Duplicate
cells, duplicate covers and redundant transitive edges are invalid.
`Sheaf(base, stalks, restrictions)` checks the supplied maps against all
covers. `Sheaf.from_cells(stalks, restrictions)` infers the topology.

To check path agreement, start at every cell with multiple immediate
successors. Any disagreeing paths must first diverge at one such cell.
For each input, propagate one image per reachable cell in topological order,
keeping one predecessor to reconstruct the paths on a mismatch. This visits
each reachable cover once per input at each fork, even when the number of
paths is exponential. The check includes values outside the image of earlier
maps. Once validated, `model.restrict(source, target, value)` can use any
path. Incomparable cells and invalid arguments raise `ModelError`.
