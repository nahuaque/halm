# Check observations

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

## Agreement and coverage

`Assignment({"cell": value})` records one observation per supplied cell.
Use an iterable of `Observation(cell, value, sources=...)` to supply citations
or multiple reports for the same cell. Repeated claims pool their source IDs.
Contradictory claims remain visible even on an isolated cell. Unknown cells
and values outside their stalks raise `ModelError`.

`model.check(assignment)` groups comparisons by target. For every cell with
incoming covers, compare direct observations and the images reaching it.
Also compare conflicting reports at a cell without predecessors. A
`Projection` contains the original observation and its value at the target.
One observation reaching the target along multiple paths contributes once.
Across a missing intermediate cell, carry the upstream projections forward.
At an observed cell, compare first, then project its own observations onward.
This keeps a disagreement localized at the observed boundary.

`CheckResult.missing` lists unobserved cells, including isolated cells.
`unevaluated_covers` lists covers lacking a direct observation at either
endpoint. A shared target can still have two comparable projections. Fewer
than two contributions leave its comparison `unevaluated`. Otherwise it
reports `agree` or `mismatch`. The result is a section only if every cell
was supplied and every comparison agrees. `model.section(assignment)` and
`Section(model, assignment)` enforce that condition over the whole base.
