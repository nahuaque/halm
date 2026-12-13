# Test which revisions matter together

A rehearsal schedule says Monday and the room booking says Tuesday.
Both records are revised and they still disagree. Would either revision
alone have resolved the conflict?

```python
from halm import Assignment, Problem, Sheaf

days = ("Mon", "Tue")
model = Sheaf.from_cells(
    {"schedule": days, "booking": days},
    {("schedule", "booking"): {day: day for day in days}},
)
before = Problem(model, Assignment({"schedule": "Mon", "booking": "Tue"}))
after = Problem(model, Assignment({"schedule": "Tue", "booking": "Mon"}))
report = before.solve(project=()).counterfactuals(after.solve(project=()))
assert report.status == "complete"
assert [row.feasible for row in report.rows] == [False, True, True, False]
assert report.feasibility.offsets == (("cell:booking",), ("cell:schedule",))
```

Either revision alone would have worked. The two middle rows are
hypothetical. Each row keeps the exact problem, all distinct projected
answers, sample witnesses and every minimal assumption conflict.
Use `groups={"reschedule": ["cell:booking", "cell:schedule"]}` if the
two records must always change together.

The [workshop example](https://github.com/nahuaque/halm/blob/main/examples/workshop.py)
shows how either of two changes can make a booking feasible while both
are needed to offer the full choice of rooms. See the
[counterfactual contract](#counterfactual-comparisons)
for evidence keys, effect summaries and search limits.

## Counterfactual comparisons

`before.counterfactuals(after)` asks what would happen if only some
evidence revisions were applied. Supply two analyses from `solve` or
`replay`. The caller selects the historical records, checks their scope
and decides which changes can vary independently. Intermediate rows
describe hypothetical combinations. They establish neither chronology
nor causation. The report retains the [ordinary comparison](compare.md)
with both version IDs and any reasons for incomparability.

**Revisions.** Halm compares whole records under the following keys.
Additions, removals and changes to citations alone all count.

| Key | Records replaced together |
| --- | --- |
| `cell:<id>` | All observations, row citations and finite coverage on this cell |
| `assumption:<name>` | The named restriction, including its cell, allowed values and sources |
| `demand:<id>`, `capacity:<id>` | The endpoint amount or full conditional quantity table and endpoint coverage |
| `fixed:<demand>` | All fixed arc commitments for this demand |

By default each changed key is a separate revision. Pass `groups` to
rename a key or combine several. For example,
`groups={"delivery": ["capacity:hall", "fixed:class"]}` substitutes the
two changes as one. Remaining keys keep their own names. Each group needs
a nonempty name and one or more distinct changed keys. Overlap, unknown
or unchanged keys and names hiding an ungrouped key raise `ModelError`.
The report's `groups` maps each revision name to its keys. If two
independently revised readings enter a single total, model the readings
as separate observed cells and compute the total with a
[quantity table](quantities.md). A revised total alone
cannot identify its individual contributions.

**Results.** A complete report contains one row for every subset of
revision names, ordered by subset size and then by name. Each row's
`changes` come from the later problem. All other records come from the
earlier problem. The first and last rows recover the endpoints. Identical
inputs give one row. The three `RevisionEffect` summaries compare
feasibility, the set of whole projected answers and the set of minimal
conflicts independently.

| Field | Meaning for the selected outcome |
| --- | --- |
| `changed` | Whether the endpoint outcomes differ |
| `minimal_sufficient` | When changed, every inclusion-minimal subset that yields the final outcome on its own |
| `necessary` | Names present in every sufficient subset, equivalently the intersection of the minimal ones |
| `offsets` | When unchanged, every inclusion-minimal subset that would disturb the outcome before all changes restore it |

Unused fields contain empty tuples. A sufficient subset can have an
insufficient superset. Halm checks all rows and tracks whether any proper
subset already qualifies. In the [workshop](https://github.com/nahuaque/halm/blob/main/examples/workshop.py),
either repairing benches or opening the annex lets the class meet.
Only the combination provides both room choices. Inspect `report.feasibility`
for the first question and `report.answers` for the second. A feasible
empty projection has one answer, the empty mapping.

**Conflicts.** A blocked row lists every inclusion-minimal conflict
within each component. Halm starts with all its assumptions and uses
the same deletion test as `explain()`. Every other minimal conflict
must omit a member of the one just found. Search branches on those
omissions, skips repeated sets and stops a branch as soon as it fits.
An empty conflict means the fixed inputs alone are inconsistent.
Identity uses the component's cell and demand IDs and the assumption
names. Citations remain available on `row.problem`. This lets
`appeared_conflicts` and `resolved_conflicts` detect endpoint changes
even when the single explanation selected by `explain()` stays the same.

**Bounds.** With `k` groups, the `2**k` combinations include both
endpoints. Halm checks `max_combinations` (default 256) before any search.
`max_answers` (default 4096) counts distinct answers per row summed
across the table. Both caps must be positive integers. A fresh `Limits`
budget defaults to the earlier analysis's limits and covers all rows,
including the potentially exponential conflict search. Only retained
witnesses are capped by `limits.examples` per row.

Only `complete` returns rows, effects and conflict differences. Otherwise
rows are empty and those conclusions are `None`. Check
`comparison.incomparable_reasons` for `incomparable`. If mixing revisions
violates a model invariant, such as a fixed commitment exceeding a known
quantity, `invalid_combination` names the first offending subset. Review
which revisions belong together. Other stops are `combination_limit`,
`answer_limit`, `limited` and `cancelled`.
