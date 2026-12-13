# Let choices set demand and capacity

A print shop needs the same number of maps and tickets. Each sheet
holds two copies of one design. A regular carton contains 90 sheets
and a large one contains 120. Which carton must the shop use for
120 copies of each design?

```python
from halm import AllocationRelation, Assignment, Problem, Sheaf
from halm.flow import Allocation

choices = Sheaf.from_cells({"copies": (80, 120), "carton": ("regular", "large")}, {})
stock = Allocation(
    {"map": None, "ticket": None}, {"paper": None},
    [("map", "paper"), ("ticket", "paper")], unit="sheet",
)
sheets = {80: 40, 120: 60}
run = AllocationRelation(stock, quantities={
    "map": ("copies", sheets),
    "ticket": ("copies", sheets),
    "paper": ("carton", {"regular": 90, "large": 120}),
})
order = Problem(choices, Assignment({"copies": 120}), allocation=run)
assert order.solve(project=["carton"]).forced == {"carton": "large"}

small = run.bind({"copies": 120, "carton": "regular"})
cut, = small.solve().cuts
assert small.verify_cut(cut) and cut.shortfall == 30
```

Set each controlled amount to `None` in the base allocation. Its table
must give an exact quantity for every value of the controlling cell.
An endpoint with neither an amount nor a table stays unknown.

The [print run example](https://github.com/nahuaque/halm/blob/main/examples/print_run.py)
combines these tables with paper eligibility and ranks questions about
the order. See [conditional quantities](#conditional-quantities)
for fixed commitments, conversion tables and partial choices.

## Conditional quantities

`AllocationRelation(base, quantities=tables, when=conditions)` lets a
finite choice control a demand or capacity. Both mappings are optional.
Each quantity entry maps an endpoint ID to a pair of a cell ID and a
total lookup table. Use `None` at that endpoint in the base allocation.
A known base amount cannot also have a table. Halm copies the tables
and checks their keys against the full controlling stalk when constructing
the problem, before applying observations or assumptions.

The [print run](https://github.com/nahuaque/halm/blob/main/examples/print_run.py) uses a common run length for
two designs. At two cards per sheet, 80 copies require 40 sheets per
design and 120 copies require 60. A second choice selects the size of
the gloss carton. The paper choice controls eligibility.

| Copies per design | Total sheets needed | Gloss, regular carton | Gloss, large carton | Recycled stock |
| ---: | ---: | --- | --- | --- |
| 80 | 80 | Fits in 90 | Fits in 120 | Fits in 90 |
| 120 | 120 | Short by 30 | Fits in 120 | Short by 30 |

Projecting onto copies and paper gives three distinct orders. Halm
counts the 80-copy gloss order once across both carton sizes. Asking
about copies and asking about paper each leave at most two orders.
The cheaper question wins. Confirming 120 copies forces gloss and the
large carton. All of these calculations use the same allocation relation.

**Units and binding.** Each entry is an absolute quantity in the base
unit. Use nonnegative whole amounts in integer mode and exact integers or
`Fraction` values in rational mode. For a conversion depending on several
fields, use a relation cell as the controller and its allowed tuples as
table keys. Several endpoints and arc conditions can share a controller.
This joins the affected finite components while each pool retains its own
resources. `bind(choices)` requires every control and produces a plain
allocation with the selected amounts and disabled arcs fixed to zero.

Fixed arc commitments apply in every branch. For each endpoint, sum
its commitments and exclude controller values whose amount is below
that sum. An explicit binding that violates a commitment raises
`ModelError`. A search with no compatible values is infeasible.

**Partial choices and cuts.** Use the exact amount when a controlling
cell has one possible value. Otherwise take the smallest demand and
largest capacity independently over each table, excluding entries
below the endpoint's commitments. These bounds use the full tables so
a partial `BoundCut` can be verified from its recorded choices alone.
An unresolved arc stays available. Every feasible completion could
satisfy this relaxation by reducing any excess free flow to the lower
demand. A shortage therefore rules out the branch. Success alone cannot
prove that the extrema can occur together. The final witness must pass
verification with its exact choices.

The search uses the [composed solver's budgets](compose.md).
It can reject a whole branch in one flow check, but the number of
remaining choices can still grow exponentially. Reuse requires equality
at controlled demands, sufficient capacity at controlled resources and
continued eligibility on every used arc.

**Evidence and replay.** `relation.missing` contains relevant endpoints
that have neither a known amount nor a table. Explicit open and
incomparable coverage still applies. In a bounded completion, constrain
a controlling cell through `domains`. Reserve the completion method's
`quantities` argument for genuinely missing amounts. The control links
and table keys enter the model digest. The exact numeric entries enter
the evidence digest. A table change invalidates reuse of the affected
component. Records without quantity tables keep their original encoding.
