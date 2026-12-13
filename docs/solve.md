# Solve for the fields that matter

Two machines can run a job at site A. A third machine at B is unavailable.
Can we commit to a site before choosing a machine?

```python
from halm import Assignment, Limits, Problem, Sheaf

machines = Sheaf.from_cells(
    stalks={"machine": [1, 2, 3], "site": ["A", "B"], "available": [0, 1]},
    restrictions={
        ("machine", "site"): {1: "A", 2: "A", 3: "B"},
        ("machine", "available"): {1: 1, 2: 1, 3: 0},
    },
)
problem = Problem(machines, observed=Assignment({"available": 1}))
sites = problem.solve(project=["site"])
assert sites.multiplicity == "one"
assert sites.forced == {"site": "A"}
assert problem.verify(sites.witnesses[0])

choices = problem.solve(project=["machine"])
assert choices.multiplicity == "multiple"
assert choices.answers == ({"machine": 1}, {"machine": 2})

partial = problem.solve(project=["machine"], limits=Limits(nodes=2))
assert partial.computation == "limited"
assert partial.feasibility == "feasible"
assert partial.multiplicity == "undetermined"
```

By default Halm treats the alternatives as complete. Omit `project` to
consider all cells, or pass `project=()` to ask only about feasibility.
`witnesses` contains checked sections and `answers` shows their requested
fields. Use `multiplicity` to distinguish zero, one, multiple and undetermined
answers. `Limits(examples=1)` keeps just one example while still searching
for evidence of ambiguity.

Use `print(sites)` or `sites.summary()` for a short account of the
decision and its search costs. Notebooks display the same summary.

## Search and limits

`Problem(model, observed=assignment).solve(project=fields)` intersects each
domain with every observation at that cell. Invalid IDs and out-of-stalk
observations raise `ModelError`. Two contradictory observations leave an
empty domain. Omitting `project` selects the whole base. An empty projection
has exactly one possible answer, the empty tuple, if a section exists.

Search the connected components of the undirected cover graph independently,
including isolated cells. On each cover, discard source values whose images
are unavailable, then retain only the supported images at the target. Revisit
adjacent covers after a change. Local support alone cannot rule out a
two-color triangle. After propagation, branch on a smallest nonsingleton
domain, breaking ties by cell ID and trying values in stalk order. An
iterative depth-first search records domain changes to undo on backtracking.

**Alternative search.** `problem.solve(backend="backjump")` breaks
smallest-domain ties in favor of cells with more incident covers.
For each narrowed domain it tracks which active decisions contributed.
When all values fail, it combines the reasons for their removal and
jumps to the latest contributing decision. A flow failure conservatively
keeps every current decision. Full projected enumeration still visits
each distinct answer. The extra bookkeeping can help when many choices
are irrelevant to a contradiction. It can cost more on easy instances.
The backend enters the replay record and configuration digest. Component
reuse requires the same backend. Omitting `backend` retains the original
search order.

Check a first witness against the original pinned domains and covers. To
test a requested cell, exclude its witnessed value from the propagated root
and search again. A counterexample can settle several cells at once. A
singleton at the root or a failed exhaustive counterexample search proves
that cell forced. Uniqueness follows when every requested cell is forced.
This avoids enumerating completions that differ only on hidden cells.

`Analysis.components` retains local conclusions, work counts and complete
component value maps. A single impossible component rules out a global
section. A global witness requires a witness from every component. Combine
one choice per component, then vary one component at a time for examples.
Each global `Section` passes the original model's checker with all observed
claims included. `problem.verify(section)` checks model agreement, section
validity and the pins. `answers` projects these examples in query order.

`Limits(nodes=10_000, revisions=1_000_000, examples=2)` gives the defaults.
Each component root, trial branch and counterexample root costs one node.
Each visit to a cover during propagation costs one revision. These budgets
are shared across components. Pass `cancelled=event.is_set` to `solve` for
cooperative cancellation before nodes and revisions. The budgets cover
search work. They do not bound elapsed time, input validation, component
construction or final witness checks.

`computation` records whether all component searches finished. On interruption,
retain verified witnesses and proven ambiguity. Leave multiplicity undetermined
after a single witness unless the projection was proved unique. Report
`forced` only from completed components and only for a feasible result.
`examples` caps retained witnesses per component and globally. Searches
collect distinguishing examples, so even a complete result may show fewer
than the cap. No total count is implied.
