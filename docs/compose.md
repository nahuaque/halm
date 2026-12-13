# Combine choices with capacity

Two jobs each need one slot at their chosen site. Each site has one free
slot. Can both jobs run at the same site?

```python
from itertools import product

from halm import AllocatedSection, AllocationRelation, Problem, Sheaf
from halm.finite import Relation
from halm.flow import Allocation

jobs = ("first", "second")
sites = ("A", "B")
domains = {job: sites for job in jobs}
slots = Allocation(
    demands={job: 1 for job in jobs},
    capacities={"A": 1, "B": 1},
    eligible=product(jobs, sites),
    unit="slot",
)
# Each (job, site) arc is enabled exactly when that job chooses that site.
locations = AllocationRelation(
    slots, when={(job, site): (job, site) for job, site in slots.eligible}
)
together = Sheaf.from_relations(
    domains, [Relation("together", jobs, [(site, site) for site in sites])]
)
blocked = Problem(together, allocation=locations).solve(project=jobs)
assert blocked.feasibility == "infeasible"
failures = blocked.explain().cuts
assert len(failures) == 2
assert all(locations.verify_cut(f) and f.cut.shortfall == 1 for f in failures)

# Remove the co-location rule. The jobs still draw on the same two slots.
separate = Problem(Sheaf.from_cells(domains, {}), allocation=locations)
result = separate.solve(project=jobs)
assert result.multiplicity == "multiple"
for witness in result.witnesses:
    assert isinstance(witness, AllocatedSection) and separate.verify(witness)
    assert witness.values["first"] != witness.values["second"]
    assert sum(witness.allocation.values()) == 2
```

`when` maps an eligible arc to a `(cell, value)` condition. Other arcs
remain available. Several jobs can depend on one cell, and multiple
resources can satisfy the same choice. `multiplicity` counts distinct
answers on the requested finite fields. Each witness includes one checked
allocation. See the [composition contract](#composed-search)
for partial choices, evidence and work limits.

## Composed search

Pass `allocation=AllocationRelation(slots, when=conditions)` to `Problem`.
The scheduling example above uses
one graph of jobs and sites. Each entry maps an eligible arc to a finite
`(cell, value)` equality. Omitted arcs are unconditional. Multiple arcs may
depend on one cell. Use a finite relation to express more complex choices.
The caller supplies one graph in one unit, with one capacity per resource.
[Quantity tables](quantities.md) can also link choices to
the amounts on either side of that graph.

`relation.bind(choices)` fixes disabled arcs to zero. A positive fixed
commitment requires its condition to hold, so the search also pins that
cell before propagation. Demand, capacity and coverage stay in scope even
when a choice disables an arc.

**Components.** Start from the original eligibility graph. Connect every
finite cell controlling arcs or quantities in the same capacity pool, then include all
the ordinary cover connections. Each pool is solved jointly, including
unconditional demands. A pool with no controlling cells still contributes
its own decision. Missing quantities, open sources and incomparable
sources withhold conclusions throughout the affected component. Inspect
`explain().missing` for endpoint IDs and `explain().gaps` for source records.

**Search.** After propagation, apply the conditions of singleton cells.
Leave all other arcs available for an optimistic capacity check. If even
that graph has a shortage, no further restriction can make the branch
feasible. A successful partial check only permits continued search.
At a complete finite assignment the same check uses every condition.
Reuse a verified flow while its positive arcs remain enabled and it
still fills every demand within the current capacities. When
checking for alternative answers, try changing several requested values
at once before falling back to their original values. The solver branches
over finite values and never enumerates the possible flows.

**Witnesses.** An `AllocatedSection` carries the finite values and one
joint `allocation`. `problem.verify(witness)` checks both, including the
arc conditions. `forced` and `multiplicity` describe the requested finite
cells. Multiple ways of distributing quantities for the same choices
yield one projected answer. Use `relation.bind(witness.values).solve()`
to investigate variation in the allocation for that particular section.

**Shortages.** `explain().cuts` contains up to `Limits.examples` conditional
shortages per component. Each `BoundCut` records the choices used in the
capacity check and the verified [allocation cut](allocation.md). `relation.verify_cut(failure)`
rechecks the shortage for those choices. With a partial binding the exact
shortfall in the relaxed graph is a lower bound for any completion. A
rejected branch can coexist with a feasible alternative. Only a complete
decision can rule out the entire component. Assumption deletion uses the
same joint checks with the structural allocation held fixed.

**Limits and replay.** `Limits` adds shared ceilings of 10,000 `flow_calls`
and 100,000 `flow_searches`. A call tests one pool under one binding.
Each breadth-first residual search counts against the second ceiling.
Interrupted checks leave the branch undecided. The `finite-flow/1` replay
backend records both counts, exact numerator and denominator pairs, cuts
and joint witnesses. Conditions and topology enter the model digest.
Quantities, commitments and coverage enter the evidence digest. Existing
`finite/1` records keep their encoding.
