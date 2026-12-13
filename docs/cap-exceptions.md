# What if a retrieval charge exceeds its cap?

In the [invoice and receipt example](source-budgets.md#the-same-three-sources-a-different-decision),
an invoice extra above 1 rules out East. The reviewer goes straight
to archive A, which always succeeds in West. Now let East charge up
to **1.1** on the invoice. The very same signal can lead to an A
miss, with the receipt still missing. The old policy has no branch
for this observation.

**Moving the threshold from 1 to 1.1 restores coverage** with the same
three checks. The worst cost rises from 5 to 5.1. Waiting for the miss
and only then trying B can cost 6.1.

| Response to the revised East cap | Guaranteed cost | What happens after a 1.1 invoice extra |
| --- | ---: | --- |
| Keep the old two-band policy | Uncovered | An A miss has no continuation |
| Complete missing branches | 6.1 | Try A, then B on a miss |
| Move the cut to 1.1 | 5.1 | Try B, then A on a miss |
| Replan with two bands or exact charges | 5.1 | B must come before A at 1.1 |
| Replan with hidden charges or a late flag | 6 | Always trying B first suffices |

The example uses a **bound on the number and size of exceptions**
in one investigation. It makes no assumption about their frequency
in a population. It keeps replies, eligibility, base prices and the
[delay limit](overruns.md) unchanged.

## Two separate limits

A single hidden case still explains the whole path. For a check in
that case, let `c` be the original extra cap and `d ≥ 0` its permitted
increase. Omitted increases are zero. Any rational extra `x` from zero
through `c + d` is possible subject to both limits.

- At most `Γ` checks have `x > 0`.
- At most `B` checks have `x > c`. Equality with the cap is ordinary.
  A breach spends one allowance from each limit.

The reviewer learns only the usual reply and the chosen
[charge signal](charge-bands.md#what-the-reviewer-learns). Whether an
extra is a breach can depend on the unknown case. Even the exact
amount need not reveal that a breach occurred.

### Reproduce the failure and the repair

Run `PYTHONPATH=src python3 -m examples.cap_exceptions` in a checkout
or source distribution. The [research example](https://github.com/nahuaque/halm/blob/main/examples/cap_exceptions.py)
uses small valid inputs and the policies returned by the
[source budget experiment](source-budgets.md). Its stress test is
separate from the public policy auditor.

```python
from fractions import Fraction

from examples.cap_exceptions import expand, replay
from examples.source_budgets import choose, frontier, receipts

example = receipts()
old = choose(frontier(*example, "shared", k=2), 3)
changes = {"east": {"invoice": Fraction(1, 10)}}
trial = (*example, old, changes, 1)
gap = replay(*trial, mode="shared")
assert gap.cost is None and gap.needs_evidence
assert gap.case == "east" and gap.breaches == 1
assert gap.path == (("invoice", "found", Fraction(11, 10)), ("A", "miss", 0))
assert replay(*trial, mode="shared", recover=True).cost == Fraction(61, 10)
assert replay(*trial, mode="shared", guard=True).cost == Fraction(51, 10)

revised = expand(*example, changes, 1)
options = frontier(*revised, "shared", k=2)
assert choose(options, 2) is None
new = choose(options, 3)
assert new.cost == Fraction(51, 10)
assert replay(*example, new, changes, 1, mode="shared").cost == new.cost
```

For an East increase `0 ≤ δ ≤ 1`, East can charge the full
`1 + δ` and B can charge 2. A can miss. This forces at least
`2 + (1 + δ) + 2 = 5 + δ`. After the invoice, try B up through
`1 + δ`. A West miss then needs A but B can charge only 1, so that
path costs at most `3 + (1 + δ) + 1`. Above the cut only West
remains possible and A always hits. This proves optimality. A flag
cannot separate the two full invoice charges. Trying A first risks
an East miss, and trying B first risks a West miss. The flag price
stays at 6. All three checks remain necessary for coverage.

If both the invoice and B in East may run **one unit** above their
caps, exact replanning gives 5, 6 and 7 for exception budgets 0, 1
and 2 respectively. Raising all caps independently would overprice
the one-exception problem.

## How to stress a policy without changing it

`replay` takes the original cases and a trusted policy. Supply the
same feedback mode used to produce it. It tries every compatible
reply in each case and tracks both remaining allowances. At a leaf
it verifies the allocation and that the observed replies supplied
every resource used.

Split charges at zero, the original and increased caps, and every
threshold of the **policy being followed**. For an exact policy use
the stored upper endpoints for that reply. Inside each interval,
open on the left and closed on the right, the next branch, delay
count and breach count agree. The upper endpoint maximizes cost and
leaves exactly the same future options. This covers intermediate
rational charges without choosing a tick size.

A complete tree returns its worst cost and one attaining path.
If a signal lacks a branch, the result withholds the price and gives
a failing prefix. It prioritizes a gap where the known resources still
fall short, then fewer breaches. A missing branch can also occur on
the final hit, when the evidence already suffices. The path lists
actual extras even if the policy saw only a band or no charge at all.

### Completing missing branches always restores evidence here

With `recover=True`, at the first missing branch check the allocation
again. If needed, use the remaining retained names in sorted order
until it succeeds. This rule depends only on observations available
to the reviewer. It never uses the identity of the case or the breach.

To see why this works, fix the actual case and complete its replies
for all retained checks. With those replies and zero extras, the
original policy must have succeeded using a subset of the menu. The
full menu therefore verifies enough resources. More verified IDs
cannot invalidate the allocation. This argument depends on unchanged
reply support, independent replies within each case and checks that
can be used once in any order. If a new kind of miss is possible,
the argument no longer applies.

### A complete tree can still be arbitrarily expensive

In `penalty(M)`, all checks always hit. Keep the two invoice caps
1 and 2, base 1 and two allowances. A costs 1 plus up to `M` in East
or 2 in West. B costs 4 with no extra. Take `M > 6`.

A two-band optimum costs 6. Request the invoice, use B through 1
and A above it. At a West charge of 2 the invoice and A can cost
`1 + 2 + 1 + 2 = 6`. Starting with A risks the East price and
starting with B can cost 7. Any invoice extra above 1 forces A to
meet 6, even if exact amounts are available.

Now permit one East invoice increase of `0 < δ ≤ 1`. The invoice
can cost `1 + (1 + δ)` and A can then cost `1 + M` in the same case.
The **two-band** policy sees supported signals throughout. Both
`M` and 2 land above the cut of 1. No fallback fires. The cost
is `M + 3 + δ`, while moving the cut to `1 + δ` gives the optimum
`6 + δ`. Any repair preserving the old decision on that invoice
signal has already committed to A before it can discover the error.
Even a very small cap increase gives no uniform cost ratio for that
kind of repair.

## A price bound without reoptimization

Let `V` be a policy's original worst cost and `δ` the largest named
increase. The following rules keep the original menu. They are
implemented by `guard=True`. The actual charge always determines
the bill.

| Signals | Rule | Maximum cost |
| --- | --- | ---: |
| Hidden | Keep the reply-only policy | `V + min(B, Γ) δ` |
| Exact | Simulate `max(0, x − δ)` | `V + Γ δ` |
| Bands, zero caps stay zero | Raise every positive cut by `δ` | `V + Γ δ` |
| Bands, zero caps can grow | Also separate `(0, δ]` and follow the old on-time branch there | `V + Γ δ` |

For hidden charges, clip each actual extra to the original cap of
its true case **in the proof**. The decisions remain identical, and
only breaches lose cost. The same tighter argument applies to a late
flag when zero caps stay zero, since clipping preserves positivity.

For exact feedback the simulated amount is always within the original
cap of the true case. It spends no more allowances than the actual
path. Thus the original tree supports the entire simulated history.
The actual path pays at most `δ` more per positive charge. This proves
the bound without having to guess which check breached its cap.

For bands, shifted cuts implement the same decisions using only the
new signal. If zero caps stay zero, any positive charge comes from a
positive original cap. When `0 < x ≤ δ`, one can simulate a sufficiently
small **positive** amount in the first band instead. This eliminates
the extra cut at `δ`. Shared cuts stay shared and adaptive cuts are
still selected before the reply. A guard may require new reporting
thresholds. A workflow locked to the original cut cannot assume this
bound.

### One breach can cost the entire delay allowance

Even after optimal replanning with exact amounts, replacing `Γ` by
`B` in the bound fails. In `paired(g, δ)` set `Γ = g`, `B = 1` and
`K = 1 + g δ`. Require an invoice and a proof for each of `g` indices.

- Invoice i costs 1. Its extra cap is 1 in case i and `1 + δ` in
  every other case. Only invoice caps can increase, each by `δ`.
- A safe proof costs `K + δ`. The corresponding archive costs
  `K` and may miss only in case i. Neither proof source runs late.

Originally, buy each invoice. Above 1 its archive must succeed.
Otherwise use the safe proof. This costs at most `V = g (2 + K + δ)`.
At invoice extras all equal to 1, every case is possible. The first
archive tried can miss in its own case. The wasted `K` exceeds all
possible savings `g δ` on proofs. This proves the matching lower
bound, including policies that try an archive before its invoice.

With one breach, **all** invoice extras can equal `1 + δ` in
**every** case. A different invoice breaches in each case. The
same first-archive argument forces at least `V + g δ`. Always taking
the safe proofs attains it since the invoices together can charge
at most `g (1 + δ)` extra. This proves sharpness with positive caps
and an unchanged catalogue.

### When one more band is necessary

Start with the [alternating archive family](source-budgets.md#three-mandatory-checks-can-need-arbitrarily-many-bands)
with `r = k` and step `L ≥ 1`. In `zero_boundary(k, L)` subtract 1
from every numbered invoice cap, giving `0, L, …, kL`. The separate
zero signal and `k` positive bands implement the exact price
`V = 2 + kL`. The two unnumbered miss cases cost at most 3.

Raise only level zero's cap to `0 < δ < L`. Exact feedback or
`k + 1` positive bands give `V + δ` by distinguishing the new low
positive interval. With only `k` bands two adjacent full positive
charges share a signal and force opposite archive choices. One costs
at least `V + L`. Starting with an archive has the same risk.
Always trying A first among the archives attains `V + L`.
As `L` grows the additional loss is unbounded at fixed `δ`.
This holds for both shared and adaptive bands.

## Replanning and verification

`expand` turns each original case with `n` named positive increases
into one hidden row per subset of size `min(B, Γ, n)`. Raise exactly
those caps, carry over the original reply permissions, and keep the
delay limit. The row label never appears in the reply. Each row
permits only valid paths. Conversely, every valid path's breached
checks fit in at least one of these subsets. Smaller subsets are
unnecessary since a raised cap still allows every smaller charge.

This exact reduction can produce exponentially many rows. The
[implicit solver](implicit-exceptions.md) keeps the original cases
and tracks how many allowances each possible history has spent. The
[tests](https://github.com/nahuaque/halm/blob/main/tests/test_cap_exceptions.py)
independently enumerate charges and replies in the original cases,
filter actual breaches and compare every available source subset
under all five feedback models. The public planning API is unchanged.

On the receipt example, allow **one** half-unit breach among each of
the 63 nonempty subsets of the six case/check entries. For the specific
two-band policy returned by the example, 60 subsets expose a missing
branch. In 56 of those, some gap still needs evidence. Of the three
fully covered subsets, two exceed the old price. Fresh planning beats
the fallback in 36 settings and the shifted cuts in 35. Each comparison
allows the fresh planner the same number of positive bands as that
alternative, including a third when the guard splits off small extras.

These counts describe synthetic choices of uncertain entries. They
are neither estimated failure rates nor evidence of research priority.
