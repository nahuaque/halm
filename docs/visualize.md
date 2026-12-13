# Draw a model and its conflicts

Use `problem.to_dot()` to inspect cells, restriction maps, assumptions,
allocation pools and controls. Use `analysis.to_dot()` to add a diagnosis
and the shortage cuts recorded during search.

```python
from halm import Assumption, Problem, Sheaf

model = Sheaf.from_cells({"day": ("Mon", "Tue")}, {})
problem = Problem(model, assumptions=[
    Assumption("calendar", "day", ["Mon"]),
    Assumption("request", "day", ["Tue"]),
])
diagram = problem.solve().to_dot()
assert "firebrick" in diagram
```

Save the string to `model.dot` and run `dot -Tsvg model.dot -o model.svg`
with Graphviz installed. Export itself uses only the core package.

Red outlines identify cells in a blocked component and the assumptions
in the conflict returned by a fresh `explain()` call. Diagnosis inherits
the analysis limits. An interrupted reduction can include extra rules.
Orange octagons show shortage amounts and their particular bindings.
A failed branch can have a shortage even when another branch works.
Check the overall feasibility separately. Labels may contain sensitive
cell names and choices.
