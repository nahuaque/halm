# Choose the next observation

A parcel is in one of four bins. Asking which aisle it occupies leaves
two possible bins either way. Asking whether it is in bin 1 can leave
three. At equal cost, the aisle check gives the better worst case.

```python
from halm import Limits, Problem, Question, Sheaf

bins = Sheaf.from_cells({"bin": (1, 2, 3, 4)}, {})
result = Problem(bins).solve(limits=Limits(examples=1))
questions = [
    Question("aisle", "bin", outcomes={1: "A", 2: "A", 3: "B", 4: "B"}),
    Question("bin 1?", "bin", outcomes={1: "yes", 2: "no", 3: "no", 4: "no"}),
]
ranking = result.rank_questions(questions, max_answers=4)
assert len(result.answers) == 1
assert ranking.answer_count == 4
assert [s.question.name for s in ranking.best] == ["aisle"]
assert ranking.best[0].counts == {"A": 2, "B": 2}
assert [s.worst_case for s in ranking.scores] == [2, 3]
```

Ranking runs its own bounded search. Only a complete count supports a
recommendation. If `best` is empty, check `status`. The question may
already be settled, no candidate may distinguish the answers, or the
evidence or search may be incomplete. See the [ranking contract](#ranking-and-limits)
and [schedule example](https://github.com/nahuaque/halm/blob/main/examples/questions.py) for ties and observation costs.

## Ranking and limits

Call `analysis.rank_questions(questions, max_answers=1024, limits=None,
cancelled=None)` on a solved or replayed analysis. Each candidate describes
an observation the caller could obtain. Every distinct projected answer
must predict exactly one outcome for each candidate.

**Questions.** `Question(name, fields, cost=0, outcomes=None)` accepts one
projected field ID or an ordered sequence of distinct projected IDs.
Names must be unique within the request. Direct observation of one field
returns its value. Observing several together returns a tuple in the
supplied order. An optional lookup table maps those values or tuples to
outcome labels. Use Halm's finite values for keys and labels. A missing
entry for a feasible key during scoring raises `ModelError`. A hidden
field could vary between completions of the same answer, so a question
cannot refer to it. Change the projection explicitly to include it.

**Scoring.** `QuestionScore.counts` gives the number of projected answers
consistent with each possible outcome. The largest count is `worst_case`.
Sort by increasing worst case, then increasing observation cost, a
nonnegative integer or `Fraction` in a common unit chosen by the caller.
Names give a deterministic display order. `Ranking.best` keeps every
question tied on both criteria. Constant questions appear in `scores`
but never in `best`. The method makes no probability assumptions.

**Counting.** A completed solve can prove ambiguity with only two
witnesses. Ranking therefore performs a separate bounded enumeration.
Reuse proven unique projections. In each ambiguous component, branch
on projected fields first, keeping the usual propagation, pins,
assumptions and allocation checks. After finding a full witness, skip
the remaining hidden choices for that projection. Alternative hidden
values and feasible flows contribute no extra weight. Combine component
answers by streaming their Cartesian product so questions can span groups.
An independent ambiguous group at least doubles the answer count. This
lower bound can rule out enumeration before the first search node.

**Limits and results.** Ranking receives fresh work budgets, defaulting
to the original `Limits`. `examples` bounds the solve's displayed
witnesses. `max_answers` bounds the number of distinct global projections
for ranking. An exact fit is allowed if the search proves exhaustion.
Cancellation is checked during search and while scoring the product.

| `Ranking.status` | `answer_count` | Result |
| --- | --- | --- |
| `complete` | Exact, at least two | All scores. `best` is empty if no question distinguishes answers |
| `unique` or `infeasible` | One or zero | No further disambiguation. For a conflict inspect `analysis.explain()` |
| `open` or `incomparable` | `None` | Inspect missing sources and coverage before collecting more observations |
| `limited` or `cancelled` | `None` | The original solve or the ranking search stopped early |
| `answer_limit` | `None` | The projected answer count exceeds `max_answers` |

Every incomplete result withholds all scores. The ranking records
`analysis_version`, its limits and its own node, revision and flow
counts. Ranking never changes the original replay record. Reproduce it
by supplying the same questions and budgets to the replayed analysis.
The [schedule example](https://github.com/nahuaque/halm/blob/main/examples/questions.py) shows how the caller
can incorporate a real observation in a new problem and ask again.
