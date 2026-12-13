# Plan inspections

A sculpture needs an indoor gallery, but the booking lists the courtyard.
Checking the booking alone leaves a second difficulty. The north gallery's
ceiling is too low and the south gallery's door is too narrow.

```python
from halm import Assumption, Inspection, Problem, Sheaf

rooms = Sheaf.from_cells({"room": ("north", "south", "courtyard")}, {})
result = Problem(rooms, assumptions=[
    Assumption("ceiling", "room", ["south", "courtyard"]),
    Assumption("door", "room", ["north", "courtyard"]),
    Assumption("indoors", "room", ["north", "south"], sources=["loan-terms"]),
    Assumption("reservation", "room", ["courtyard"]),
]).solve()

report = result.plan_inspections([
    Inspection("Read loan terms", "indoors", cost=3),
    Inspection("Check calendar", "reservation", cost=2),
    Inspection("Check both measurements", ["ceiling", "door"], cost=2),
])
assert report.status == "optimal" and report.cost == 3
plan, = report.plans
assert [item.name for item in plan.inspections] == ["Read loan terms"]
assert plan.problem.verify(plan.witness)
assert plan.witness.values["room"] == "courtyard"
assert result.feasibility == "infeasible"
```

The indoor requirement belongs to both conflicts. Reading the loan terms
costs three units. Checking the calendar and both measurements costs four.
The witness shows what would fit if the indoor requirement were set aside.
The lender may confirm that requirement, leaving the original conflict intact.

The [exhibition example](https://github.com/nahuaque/halm/blob/main/examples/inspections.py)
prices the measurements separately and shows how three plans can tie.
See the [inspection contract](#costs-and-guarantees)
for cost units, search limits and cases where no plan is available.

## Costs and guarantees

For a closed, infeasible analysis, call
`analysis.plan_inspections(inspections, max_candidates=1024, limits=None, cancelled=None)`.
Each `Inspection(name, assumptions, cost=...)` identifies a distinct check.
Supply one assumption name or a collection of names. The caller specifies
which assertions each check can review. Several checks may cover the same
assertion, and a single check can span independent components.

Use positive integers or exact `Fraction` costs in one common unit.
Omit unavailable checks. An offered check with `cost=None` has unknown
cost and blocks a price comparison. Inspection and assumption names
come from separate namespaces. The original assumptions retain their
source references.

**What a plan proves.** Temporarily set aside the union of the inspected
assumptions. Keep every other rule, observation, allocation and coverage
record fixed. A plan succeeds if the resulting problem admits a section.
Equivalently, it must touch every minimal conflict. Any untouched conflict
still rules out a section. Conversely, if the remaining problem is
infeasible, deleting redundant assumptions yields an untouched conflict.

The [exhibition](https://github.com/nahuaque/halm/blob/main/examples/inspections.py) has two conflicts. The
reservation disagrees with the indoor requirement. Independently, the
two clearance measurements exclude both indoor rooms. Each calendar or
measurement check costs two units.

| Cost to review the indoor requirement | Minimum total | All minimum plans |
| ---: | ---: | --- |
| 3 | 3 | Review the loan terms |
| 4 | 4 | Review the terms, or check the calendar plus either measurement |

An `InspectionPlan` records its inspections, total cost, relaxed assumptions,
hypothetical problem and one checked witness. Use
`plan.problem.verify(plan.witness)` to check the section, including its
allocation where applicable. Inspections can confirm every source. The
objective prices the checks and makes no prediction about which source
is wrong or the cost of resolving the conflict.

**Search.** Visit distinct sets of inspections in increasing total cost,
then lexicographic order of their sorted names. Begin with the empty set
and reuse the original solve. For a known conflict that remains untouched,
branch on inspections that cover at least one of its assumptions. Every
successful extension must contain one of those checks. Each check is
charged once, regardless of how many conflicts it covers.

When all discovered conflicts are covered, solve the remaining problem
for feasibility. Failure yields further minimal conflicts via the same
component-local deletion trials as `explain()`. Success yields a witness
and establishes the optimum cost. Finish every pending set through that
cost to retain all ties, including sets of different sizes. Strictly
positive costs rule out further extensions at the optimum.

The report records the original `analysis_version`, sorted `inspections`
and the verified `conflicts` encountered. More minimal conflicts may
exist. For a small independent audit, enumerate inspection subsets up to
the reported cost. Each must either miss a recorded conflict or appear
among the winners. Verify the witness for each winner. To repeat planning,
replay the original analysis and supply the same inspections and budgets.

| Status | Meaning |
| --- | --- |
| `optimal` | `cost` and `plans` include all minimum-cost alternatives. |
| `already_feasible` | The original problem already has a section. |
| `fixed_conflict` | Even the fixed facts alone conflict in a component. |
| `uncovered` | At least one conflict has no available inspection. |
| `unpriced` | An offered inspection lacks a cost. |
| `open`, `incomparable` | Evidence prevents a whole-problem plan. |
| `limited`, `cancelled`, `candidate_limit` | The original solve or the planning search did not finish. |

Only `optimal` returns a cost and plans. An interruption after the first
winner withholds all winners. Completed conflict proofs remain available.
`candidates` counts visited sets, including the empty set. `solves` counts
fresh feasibility solves and `checks` counts completed deletion trials.
They share one fresh node, revision and flow budget, defaulting to the
original limits. The example limit never truncates ties. Candidate counts
can grow exponentially with the number of available checks.
