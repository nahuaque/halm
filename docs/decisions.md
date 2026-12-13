# Choose a check to settle a decision

A live show needs three uninterrupted hours in one studio. The main
studio has two, three or four hours free. The loft has zero or two.
Can we book the show before both calendars arrive?

```python
from halm import AllocationRelation, Problem, Question, Sheaf
from halm.flow import Allocation

rooms = ("main", "loft")
hours = Allocation(
    {"show": 3}, {"main": None, "loft": None},
    [("show", room) for room in rooms], unit="hour",
)
problem = Problem(
    Sheaf.from_cells({"studio": rooms}, {}),
    allocation=AllocationRelation(
        hours, when={("show", room): ("studio", room) for room in rooms}
    ),
)
assert problem.solve().evidence == "open"
report = problem.completions(
    quantities={"main": (2, 3, 4), "loft": (0, 2)}, project=["studio"]
)
assert report.feasibility == "some"
assert report.if_feasible == {"studio": "main"}
assert not report.invariant

ranking = report.rank_for_decision([
    Question("Loft open?", "loft", outcomes={0: "no", 2: "yes"}),
    Question("Three hours in main?", "main", outcomes={2: "no", 3: "yes", 4: "yes"}),
])
check, = ranking.best
assert check.possibilities == {"no": {"infeasible"}, "yes": {"feasible"}}
```

Four of six calendars allow the show. Asking about the loft splits them
evenly, but either reply leaves the booking undecided. Asking about the
main studio settles feasibility either way.

The [broadcast example](https://github.com/nahuaque/halm/blob/main/examples/broadcast.py)
also covers a day when one studio is guaranteed to be free. It uses
`target=Question("Where?", "studio")` to decide which room to book.
See the [bounded evidence contract](completions.md)
for correlated inputs, limits and counterexamples.

## Scoring a decision

Call `report.rank_for_decision(checks, target=None, cancelled=None)` on
a completion analysis. Each candidate is a [Question](questions.md)
about the evidence fields. A target is a separate question about the
projected decision fields. Its outcome table can group several answers
into one decision. Only candidate costs enter scoring.

By default the possible decisions are `"feasible"` and `"infeasible"`.
For an explicit target, each feasible completion contributes every target
value predicted by its answers. Blocked completions contribute `None`,
which is distinct from every finite value. Each observed outcome retains
the union of these possibilities over the evidence assignments that predict it.

For each question, `counts` records how many evidence assignments predict
each outcome. `possibilities` records which decisions remain after that
outcome. Minimize the largest **number of remaining decisions** across
outcomes, then observation cost. Keep all ties in name order. Return no
recommendation when even the best check cannot guarantee a smaller set.
This is a one-step worst-case objective with no probability assumptions.

In the [broadcast example](https://github.com/nahuaque/halm/blob/main/examples/broadcast.py), a live show needs
three hours in a single studio. The main studio has two, three or four
hours free. The loft has zero or two.

| Check | Calendars per outcome | Decisions after no | Decisions after yes | Worst case |
| --- | --- | --- | --- | ---: |
| Is the loft open? | 3 / 3 | Both | Both | 2 |
| Is the main studio free for three hours? | 2 / 4 | Infeasible | Feasible | 1 |

On the second date, maintenance leaves exactly one studio with three
hours. Feasibility is settled. With `target=Question("Where?", "studio")`,
both checks resolve the room and the cheaper check wins.

Ranking reads the complete answer sets without solving again. An
already determined target gives `settled`. An incomplete analysis
passes through its status. Cancellation during scoring discards every
score and recommendation. For a closed problem,
[projected answer ranking](questions.md) counts distinct answers.
