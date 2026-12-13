# Compare corrected results

Three cartons were first recorded as 18 tins. The corrected receipt says
36. The green tea pack size changes from six to twelve. The independent
black tea count stays fixed.

```python
from halm import Assignment, Problem, Sheaf

goods = Sheaf.from_cells(
    {"green-pack": (6, 12), "green-tins": (18, 36), "black-tins": (24,)},
    {("green-pack", "green-tins"): {6: 18, 12: 36}},
)
fields = ("green-pack", "black-tins")
initial = Problem(goods, Assignment({"green-tins": 18}))
before = initial.solve(project=fields)
record = before.to_json()

corrected = Problem(goods, Assignment({"green-tins": 36}))
after = corrected.solve(project=fields, reuse=before)
change = initial.replay(record).compare(after)
assert change.comparable
assert change.changed_inputs == ("evidence",)
assert change.forced_changes == {"green-pack": (6, 12)}
assert [after.components[i].cells for i in after.reused_indices] == [("black-tins",)]
assert after.version == corrected.solve(project=fields).version
```

`before.compare(after)` also works on two independent solves. Check
`incomparable_reasons` when the model, query or limits change, evidence
is missing or a search stops early. See the [comparison contract](#comparison-and-component-reuse)
and the [100-line correction example](https://github.com/nahuaque/halm/blob/main/examples/corrections.py).

## Comparison and component reuse

Keep the original `Problem` and its `analysis.to_json()` together. A
correction creates a new problem. Either solve it independently or pass
`reuse=previous` to `solve`. The [worked example](https://github.com/nahuaque/halm/blob/main/examples/corrections.py)
follows a missing receipt through a first count and a correction.

**Identity.** `analysis.version` is the SHA-256 hex digest of the canonical
replay record. It covers the four input digests, conclusions, examples and
logical work, including any early stop. Identical records share a version.
The caller supplies chronology, effective dates and storage. To recover
an older analysis, use the original problem's `replay` method. Replay
always recomputes the solve.

**Comparison.** `before.compare(after)` returns an immutable `AnalysisDiff`
with both version IDs. It works independently of how the analyses were
computed.

| Field | Meaning |
| --- | --- |
| `changed_inputs` | Which replay digests changed, in model, evidence, query and configuration order |
| `changed_claims` | Which global evidence, feasibility, multiplicity, computation or forced-value claims changed |
| `forced_changes` | Old and new values by field. `None` means that side makes no global forced claim for the field |
| `components` | Added, removed or changed groups, including local conclusions when the global answer is undetermined |
| `incomparable_reasons` | Changed model, query or configuration, non-closed evidence or incomplete computation |

`comparable` is true when the reasons are empty. The raw differences
remain visible in either case. For example, closing an evidence gap can
make many previously local conclusions available globally. A field
removed from the projection also loses its global forced claim. Neither
transition establishes that the underlying quantity changed. Even a
comparable pair can contain several simultaneous evidence changes.

**Component identity.** Match the exact sorted cell IDs and demand IDs
in separate namespaces. This distinguishes allocation pools with no
finite cells. A join or split removes the old groups and adds the new
ones. A `ComponentChange` has `before` and `after` results where available.
Its `changed_inputs` lists local changes to model, evidence and projected
membership for matched groups. It is `None` for an addition or removal.
An empty tuple can accompany a different result if an earlier component
consumed more of the shared budget.

**Reuse.** The solver partitions the new problem from scratch. It checks
stalks, ordered covers, maps, observations, citations, assumptions, coverage,
allocation topology, conditions, quantities and fixed arcs for the whole
group. Only an exact match with a completed local result and the same
local projection qualifies. Reordering the query changes the query digest
but leaves local membership unchanged. The solver rebuilds the global
answer in the new order and checks the newly assembled witnesses.

Use an analysis returned by `solve` or `replay`. No global cache or
chain of earlier analyses is retained. A different backend or limits, or
a cancellation callback on the new solve, disables reuse. This preserves
every cancellation poll. Completed groups from a partially finished run
can still qualify on a later solve.

`reused_indices` gives zero-based positions in the new `components` tuple
and stays outside equality and replay. Charge each reused group's full
logical work against all four search budgets in traversal order. If any
remaining budget is too small, run that group normally to reproduce the
exact cutoff. This keeps incremental and fresh records byte-identical.
Matching inputs and rebuilding witnesses still cost time. Reuse helps most
when the skipped search is expensive compared with those checks.
