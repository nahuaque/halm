# Allocate shared capacity

Two workshops need three teaching hours each. Only Ada can cover the lab.
Even with six hours available overall, the lab is one hour short.

```python
from halm.flow import Allocation

hours = {"lab": 3, "seminar": 3}
eligible = [("lab", "Ada"), ("seminar", "Ada"), ("seminar", "Ben")]
week = Allocation(hours, {"Ada": 2, "Ben": 4}, eligible, unit="hour")
cut, = week.solve().cuts
assert cut.demands == ("lab",)
assert cut.resources == ("Ada",)
assert cut.shortfall == 1
assert week.verify_cut(cut)

revised = Allocation(hours, {"Ada": 3, "Ben": 3}, eligible, unit="hour")
result = revised.solve()
assert result.witness is not None and revised.verify(result.witness)
assert result.forced["seminar", "Ben"] == 3
assert result.forced["seminar", "Ada"] == 0
```

Use `fixed={("lab", "Ada"): 2}` to commit exactly two hours on that arc.
The default integer mode permits splitting whole hours across teachers.
For fractional hours choose `mode="rational"` and use `fractions.Fraction`.
Give every demand and resource a distinct ID. `None` marks an unknown
quantity and leaves that connected group undecided. See the
[allocation contract](#exact-allocation) for evidence,
verification and work limits.
If you also have exact subtotals, check [which distributions are reachable](#unit-transfers-under-fixed-subtotals)
by moving one unit at a time.

## Unit transfers under fixed subtotals

Two classes each need one session. One meets early and the other late.
Either room works, but the booking report says each room hosted one
session. Can a planner discover every possible timetable by moving one
session at a time while preserving that report?

```python
from halm.flow import Allocation

rooms = {"A-early": "A", "A-late": "A", "B-early": "B", "B-late": "B"}
day = Allocation(
    {"early": 1, "late": 1},
    dict.fromkeys(rooms, 1),
    [(time, slot) for time in ("early", "late") for slot in rooms
     if slot.endswith(time)],
    unit="session",
)
result = day.reachability(rooms, {"A": 1, "B": 1})
assert result.connectivity == "disconnected"
assert result.resources == ("A-early", "A-late", "B-early", "B-late")
assert result.components == (((0, 1, 1, 0),), ((1, 0, 0, 1),))
for counts, flow in result.witnesses.items():
    assert day.verify(flow)
    assert sum(counts[:2]) == sum(counts[2:]) == 1
```

Both timetables fit. Switching between them requires changing both
bookings together. A planner starting with either timetable and trying
only single transfers would miss the other.

`Allocation.reachability(groups, totals)` takes one group ID per resource
and an exact nonnegative integer count per group, including commitments.
Use integer mode. The groups partition the resources. For nested reports,
turn them into disjoint counts first. For example, 3 prepaid bookings
within 5 online bookings out of 8 total give counts of 3 prepaid online,
2 other online and 3 offline. Arbitrarily overlapping totals are outside
this interface.

Each vector counts units assigned to resources in `result.resources` order.
Different flows with the same counts give one vector. A move subtracts
one unit from a resource and adds it to another in the same group.
Both endpoints must be feasible. Several underlying assignments may
change to realize that move. Each `result.components` entry contains all
vectors reachable from one another, sorted by counts. The order inside
an entry need not be a sequence of legal moves.

| `result.connectivity` | What it establishes |
| --- | --- |
| `connected` | Every distribution can reach every other. This includes a single distribution. |
| `disconnected` | From any starting distribution, single transfers miss at least one feasible alternative. |
| `infeasible` | No allocation satisfies all the counts and constraints together. |
| `undetermined` | Evidence is incomplete or incomparable, or the computation stopped. Components and witnesses are withheld. |

Use this exact check for small cases. Halm enumerates bounded resource
counts after subtracting commitments. It tests each candidate as a set
of resource limits in a flow problem. Since the limits sum to remaining
demand, filling every demand fills each limit exactly. Halm keeps one
witness per feasible vector and follows transfers among those vectors.
`verify()` checks the underlying allocation. Check the reported counts
against the vector separately.

The number of candidate vectors can grow exponentially. All candidates
share `max_searches=10_000` residual path searches by default. This limit
does not count the subsequent traversal of feasible vectors. Both phases
support cooperative cancellation via `cancelled`. Check `result.evidence`
and `result.computation` if the answer is undetermined.

The [tour booking example](examples.md) shows why testing each reported
subtotal separately can miss a separation. A separation alone says
nothing about whether the alternatives change a business decision.

## Exact allocation

`halm.flow.Allocation(demands, capacities, eligible, unit=...)` describes
one bipartite graph. Give every demand and resource a distinct string ID
and supply each eligible `(demand, resource)` pair once. A solution fills
each demand exactly and stays within each resource's capacity. The caller
supplies quantities in one declared unit and handles any conversions.

- `mode="integer"` accepts whole units. A demand for several units may
  split across resources. `mode="rational"` accepts exact fractions too.
  Supply nonnegative integers or `fractions.Fraction` values. Halm rejects
  floats and booleans.
- `fixed` maps eligible arcs to exact commitments. Subtract each commitment
  at both endpoints and remove the arc from the remaining choices. A fixed
  zero forbids any use. Commitments exceeding a known endpoint quantity
  are invalid inputs and raise `ModelError`.
- `None` marks an unknown quantity. Use `evidence=[Coverage(...)]` with
  endpoint IDs to declare missing eligibility information or incomparable
  sources. A closed demand with no eligible resource can prove a shortage.
  If the options are missing, declare that gap explicitly.

Partition the declared eligibility graph before removing fixed arcs.
Every demand belongs to one component, including isolated demands.
Resources without any incident arc cannot affect a claim. A component
with missing quantities or open or incomparable sources reports
`undetermined` and retains its `missing` IDs and `coverage` records.
Independent closed components can still prove a shortage or an allocation.

For each closed component, send flow from a source to demand nodes, along
free eligible arcs to resources and then to a sink. The endpoint capacities
are the remaining quantities. Total remaining demand suffices as the bound
on each free arc. Augment along deterministic shortest residual paths until
all demand is served or the sink is unreachable.

**Feasible.** `result.witness` contains every eligible quantity, including
zeros. `allocation.verify(witness)` checks commitments, eligibility,
conservation and capacity directly. Omitted entries in a caller-supplied
witness count as zero. For each free arc, a change requires a residual
cycle. Test both directions with positive residual capacity, excluding
the direct reverse from the return path. Otherwise an immediate undo could
be mistaken for a second allocation. `forced` reports amounts shared by
every allocation, including forced zeros. `multiplicity` describes the
entire allocation.

**Infeasible.** Each entry in `result.cuts` names a deficient demand set
and all its free resource neighbors. `required` and `available` are sums
after commitments. Their difference bounds the shortage from below.
`cut.partial` includes the commitments and attains that bound across the
whole component. `allocation.verify_cut(cut)` checks both sides of this
proof without rerunning the solver. The cut proves an exact shortfall
even when plenty of unrelated capacity remains.

`solve(max_searches=10_000, cancelled=...)` shares a budget across all
components. Each breadth-first search for an augmenting path or a change
to an arc costs one search. Cancellation is cooperative during traversal.
Interruption before a decision leaves feasibility undetermined. Interruption
during the variation checks preserves the verified witness and any proven
ambiguity, withholding forced amounts for the unfinished component. A
global witness requires a verified allocation in every component.
