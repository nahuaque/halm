# How precise must a retrieval charge be?

A reviewer can see that the first request ran late. The invoice arrives
tomorrow. Is the late flag enough to choose the next source?

**Yes for the [two-record example](observable.md).** Any delay spends
the only allowance. The reviewer can safely choose the fast service.
This recovers all 55 improvements in the 216 synthetic prices.

**Sometimes the amount matters.** A larger delay can rule out a case
that a small delay leaves possible. In the [two-step family](observable.md#two-checks-per-path-can-need-arbitrarily-many-sources)
with eight positive caps, one extra threshold cuts the guaranteed cost
from 17 to 13. Achieving 10 requires all eight positive bands and keeping
ten checks available.

See [source budgets](source-budgets.md) to compare the feedback
models at equal menu sizes or with specific sources already available.

| Positive bands | Worst cost | Minimum checks to retain at that cost |
| ---: | ---: | ---: |
| 1 | 17 | 1 |
| 2 | 13 | 4 |
| 3 | 12 | 4 |
| 4 | 11 | 6 |
| 8 | 10 | 10 |

This is a **research example**. Run
`PYTHONPATH=src python3 -m examples.charge_bands` from the source tree.
The [reference search](https://github.com/nahuaque/halm/blob/main/examples/charge_bands.py)
has exponential cost and assumes valid small inputs. The public planner
and auditor still support [hidden](overruns.md) and [exact](observable.md)
charges. Do not pass an estimated amount to an exact policy.

## What the reviewer learns

Keep the [allocation contract](adaptive.md#contract). One hidden case
must explain the entire path. It permits any combination of its allowed
replies and rational extras from zero to the corresponding caps, with
at most `Γ` positive extras. Each check can be used once. Only the reply
verifies resources. The objective is the worst **actual** total cost,
then the number of distinct checks across the tree, then sorted names.

With `k ≥ 1` positive bands, a request reports its reply and one signal.

- Zero always has its own signal.
- A positive amount falls in one of at most `k` consecutive intervals,
  open on the left and closed on the right. The last extends to infinity.
  Thus `k = 1` means on time or late.
- With **shared** thresholds, one partition applies everywhere. With
  **adaptive** thresholds, choose the partition for a check using only
  earlier replies and signals, before getting its reply or charge.
  Neither model exposes a running total.

Write `V` for the optimum with exact charges, `C(k)` for adaptive bands,
`G(k)` for shared bands and `H` for hidden charges. Ignoring information
gives

```text
V ≤ C(k) ≤ G(k) ≤ H.
```

All agree on feasibility. If every check has at most `k` distinct
positive caps, adaptive bands can reproduce the exact price and minimum
menu. Cut at all but the largest positive cap for that check. This
distinguishes every [relevant interval](observable.md#why-finitely-many-branches-suffice)
even though the reply is still unknown. Shared bands suffice when there
are at most `k` distinct positive caps across the catalogue.

## A threshold that depends on a previous reply

Three records are required. Cases are numbered 1 to 4. At most two
checks can run late. Every listed check delivers its record.

| Check | Base | Extra cap in case i | Reply |
| --- | ---: | ---: | --- |
| Route | 1 | 0 | Near for 1, 2 and far for 3, 4 |
| Request | 1 | i | Seen |
| Source j for j from 1 to 4 | 5 − j | 10 if j > i, otherwise 0 | Seen |

Read the route first. Set the request threshold to 1 if near or 3 if
far. Use the lower source in the pair unless the charge exceeds that
threshold. This guarantees **7** and requires all six checks.

To guarantee 7, a request charged exactly `i` in case `i` forces
source `i`. A cheaper source risks the penalty, and a more expensive
one exceeds the ceiling. Choosing a source before the request cannot
resolve this choice. Within each route the two integer amounts must
therefore be separated. One shared threshold cannot separate both
pairs. Using source 1 near and source 3 far guarantees **8** with
four checks. Two shared thresholds, 1 and 3, recover 7.

```python
from examples.charge_bands import plan, routing

catalogue = routing()
cost, names, tree = plan(*catalogue, 2)
assert (cost, len(names)) == (7, 6)
assert tree.check == "route"
assert tree.follow("near", 0).cuts == (1,)
assert tree.follow("far", 0).cuts == (3,)
assert plan(*catalogue, 2, shared=True)[0] == 8
```

## How to search exactly

**Keep a separate maximum prefix cost for each surviving case.**
For an observed band `(l, u]` and a compatible reply, a case with cap
`d` survives precisely when `d > l` and an allowance remains. Add the
base and `min(d, u)` to its own prefix and spend one allowance. Zero
adds only the base. These maxima are attainable because charges at
different checks are independent within a case given the positive
count. For example, two required checks costing 1 each with caps
`(2, 1)` or `(1, 2)` and two allowances cost at most 5. Taking separate
maxima across cases would predict 6.

**Only cap thresholds need testing.** Move a boundary down to the
largest cap at or below it, or to zero if none exists. Every positive
amount moved into the upper band comes from a case that could already
produce that band, with the same reply and a larger charge. Reusing its
continuation is safe. The lower band can only get cheaper. Collapse
empty bands. Apply this argument to all caps for a shared grid or to
all surviving caps of the chosen check for an adaptive grid. Extra
distinctions can always be ignored.

The search tests each useful check and partition, then takes the
maximum over reachable children. An on-time reply preserving all
cases and adding no new IDs lets us skip a check by using just that
child. This also excludes rereads. At the optimum, run a second pass
under the **root** price ceiling. Keep inclusion-minimal unions of
names, including children with slack. A branch can use a locally more
expensive source already needed elsewhere.

## Exact price and menu for two steps

For the [family behind the table](observable.md#two-checks-per-path-can-need-arbitrarily-many-sources)
let `w = ⌈n/k⌉`. In either model the price is `n + 1 + w`. The smallest
menu has size 1 for `k = 1` and `1 + ⌈(n + 1)/w⌉` otherwise.

Some band contains at least `w` of the integers 1 through `n`. If its
first and last are `l, r`, safety at `l` requires source `j ≤ l`.
At `r` the total is at least `n + 2 + r − l`. The bundle costs
`2n + 1` and ties this bound for one band. Starting with a source
either risks the penalty or requires source zero and then A, costing
up to `2n + 2` or more.

For more than one band the bundle loses. Each retained source `j`
can cover only integer extras `j` through `j + w − 1` at this price.
Cover 0 through `n` in consecutive blocks of length `w`, shortening
the first as needed. Use the source at the start of each block.
This reaches the menu lower bound. If the first block contains zero
alone, it needs no positive band. Otherwise it shares its source with
the separate zero signal. At most `k` positive bands suffice.

## Bounds at any depth

Take an optimal exact tree of maximum depth `D ≥ 1` over **all** its
paths. Write `q = min(Γ, D − 1)`. An already verified request costs zero.
For either guarantee below we can use only checks from this tree.

```text
G(k) ≤ (1 + q/k) V

C(k) ≤ A(q) V
A(0) = 1
A(j) = a + 1 / (1 + a + … + a^(k−1)),   a = A(j−1).
```

Each increment is at most `1/k`. With two positive bands the adaptive
factors for `q = 1, 2, 3` are `3/2`, `19/10` and `651/290`. The
adaptive bound is sharp as a supremum when `Γ ≥ D`, as shown below.

### One shared grid

Cut at multiples of `V/k` below `V`. Follow the exact tree by simulating
the lower endpoint of every positive band, possibly zero. The actual
case still supports this prefix, which spends at most as many allowances.
The next actual extra could occur after that prefix, so it cannot exceed
`V`. Each simulated extra loses at most `V/k`.

Count only the losses **before the last check**. The simulated prefix
followed by the actual final reply and charge costs at most `V`, even
if the exact tree would continue from there. There are at most `q`
positive extras before the last check.

### Thresholds chosen before each request

Induct on the remaining depth. Let `T` be a ceiling for the exact
subtree, `b` the current base and `B = T − b`. Every possible current
extra is at most `B`. Use the local value `j = min(allowances, depth − 1)`.
When `j = 0`, either all charges are zero or this is the last check.
In the latter case the reply alone suffices for the witness. If
`B = 0` only zero is possible.

Otherwise put `a = A(j − 1)` and `c = A(j) − a`. Choose normalized
endpoints by

```text
t₀ = 0,    tᵢ = a tᵢ₋₁ + c,    tₖ = 1.
```

Use the internal thresholds `B tᵢ`. The zero branch has the same
allowance and smaller depth, so induction gives cost at most
`b + A(j) B`. For a positive band `i` and the observed reply, simulate
the **smallest compatible cap** `e > B tᵢ₋₁`. Every surviving case
supports this simulated charge. It may exceed the band, but it spends
exactly one allowance and the exact subtree after it costs at most
`B − e`. Its remaining index is at most `j − 1`. The actual cost is
bounded by

```text
b + B tᵢ + a (B − e) ≤ b + (a + c) B ≤ A(j) T.
```

The next ceiling comes from the simulated charge. The reviewer never
needs to know the actual total.

## A matching family with no prescribed order

The idea is to require one record per level. A high charge may let the
reviewer use a smaller source at the next level. Two charges in the
same band force the reviewer to allow for the smaller charge while
possibly paying the larger one.

Take `q + 1` levels numbered 0 through `q`, `Γ = q + 1`, grid size
`n ≥ 1` and `R = n^q`. A case picks `pᵢ` independently from
`0, 1/n, …, 1` for each `i < q`. Define its required sizes by

```text
s₀ = R,    sᵢ₊₁ = sᵢ (1 − pᵢ).
```

At each level offer one source for every size `S` that occurs there in
any case. All return the same reply and verify only that level's record.
At levels before the last the base is 1. At the last it is `1 + S`.

- If `S < sᵢ`, the cap is `M = (q + 2)(R + 1)`, more than buying the
  largest size everywhere even at its worst price.
- Otherwise the cap is `S pᵢ` before the last level and zero at the last.

With exact feedback, start at size `R`. After paying extra `x`, use the
smallest grid fraction `p` with `S p ≥ x` and choose size `S(1 − p)`
next. It is offered, covers the next requirement and drops by at least
`x`. The extras plus final size telescope to at most `R`. In the case
with all fractions zero every level needs size `R` to avoid a possible
penalty. Thus `V = q + 1 + R`.

### Finite grid optimum

Write `F(h)` for the normalized cost excluding the unit bases with
`h` levels before the last. Partition the integers 1 through `n` into
at most `k` consecutive blocks. For `a = F(h − 1)`, set

```text
F(0) = 1
F(h) = max(a, min over partitions of
                 max over blocks [l,r] of (r/n + a (1 − l/n)))
C(k) = q + 1 + R F(q).
```

In level order use a minimizing partition scaled by `S/n`. For a
positive extra in `((l−1)S/n, r S/n]` the case has `pᵢ ≥ l/n`.
Pay at most `r S/n` extra and choose size `S(1 − l/n)` next. Zero
keeps size `S`, giving the term `a`. This proves the upper bound.

**Why reordering cannot beat it.** Start with a provisional case of
all zeros. On the first visit to level `i < q`, suppose the size
`Sᵢ` covers the current requirement. Restrict its chosen bands to
the positive grid charges `Sᵢ/n, …, Sᵢ`. For `h = q − i`, some
block with fractions `u = l/n` and `v = r/n` satisfies

```text
v + F(h − 1) (1 − u) ≥ F(h).
```

Use `u = v = 0` if the zero term wins. With size zero just return
zero. Otherwise set the provisional fraction `pᵢ = u` and report the
signal common to `Sᵢ u` and `Sᵢ v`. Remember `v` as well. Give
zero on additional visits and at the final level.

Increasing provisional fractions only decreases required sizes.
Thus earlier covered requests stay covered and their lower charges
remain possible. If a request is ever undersized, the current
provisional case supports the whole prefix and can charge the penalty.
At most `q` previous charges were positive, so an allowance remains.

If no penalty occurs, replace all provisional lower fractions by their
remembered upper fractions simultaneously. This gives **one fixed
case** supporting all higher charges, with the same signals and hence
the same decisions. Use the sizes `sᵢ` of the final *lower* case in
the following inequality. Every first size satisfies `Sᵢ ≥ sᵢ`, so

```text
v Sᵢ ≥ F(h) sᵢ − F(h − 1) sᵢ₊₁.
```

For size zero both sides vanish. Summing and including at least
`s_q` in the final base gives the claimed lower bound, even if the
reviewer visited levels out of order or bought extra sources.

### Taking the limit

For a partition with normalized right endpoints `tᵢ`, the next block
starts at `tᵢ + 1/n`. Each block's cost is at most `F(h)` in a
minimizing partition. Rearrange and iterate from 0 to 1 in at most
`k` steps to get

```text
tᵢ ≤ a tᵢ₋₁ + F(h) − a + a/n
F(h) ≥ a + 1 / (1 + a + … + a^(k−1)) − a/n.
```

Induct on `h`. The lower bound tends to `A(h)` when the previous
factor tends to `A(h − 1)`. The adaptive upper bound applied to the
depth-`h + 1` family gives the matching upper limit. For fixed
`q ≥ 1`, the unit bases become negligible and `C(k)/V → A(q)`.

### One shared threshold can lose more

For `q = k = 2` the same family gives `G(2)/V → 2`. Clamp the shared
cut `t` to `[0,R]`. Apply the preceding provisional-case argument to
the first visits to the two nonfinal levels, in either order.

1. The first size must be `R`. Report the lower band at the largest
   grid charge at most `t`, using zero if necessary. The high charge
   is at least `t − R/n` and the provisional fraction at most `1/n`.
2. The second size `S` is at least `R(1 − 1/n)`. Report the band
   containing `S` and realize that full amount in the high case.
   The lowest grid fraction in the band is at most `t/S + 1/n`
   for `n ≥ 2`.

The final required size in the lower case is at least
`R(1 − 1/n) − t − R/n`, since `R(1 − 1/n) ≤ S`. The two high
charges plus final size therefore total at least `2R − 4R/n`.
The shared upper bound is 2. This proves a strict limiting separation
from `19/10`. Sharpness for every shared grid size or for smaller
allowances remains open here.

## What was checked

For `q = k = 2` the first three rows compare unrestricted search to
the recurrence. The last three use **only the recurrence**. The example
finds its value by binary search over integer numerators. At each
trial ceiling, take the longest affordable block from the next index.
Starting the following block later can only reduce its cost for a
given end.

| n | Exact | Adaptive | Adaptive / exact | Shared by search |
| ---: | ---: | ---: | ---: | ---: |
| 2 | 7 | 7 | 1.0000 | 8 |
| 3 | 12 | 16 | 1.3333 | 17 |
| 4 | 19 | 26 | 1.3684 | 28 |
| 10 | 103 | 173 | 1.6796 | — |
| 100 | 10,003 | 18,794 | 1.8788 | — |
| 10,000 | 100,000,003 | 189,979,004 | 1.8998 | — |

The [band tests](https://github.com/nahuaque/halm/blob/main/tests/test_charge_bands.py)
replay reachable endpoints in each case and verify allocations using
only observed IDs. They compare the recurrence with all small block
partitions and the planner with an independent search over fixed worlds,
source subsets, orders and every tick threshold on 54 three-case inputs
and the routing example. The grid tests supplement the cap argument
for intermediate charges.

The [earlier test catalogues](https://github.com/nahuaque/halm/blob/main/tests/test_overruns.py)
gave a useful negative result. Exact amounts beat the late flag in
**0 of 224** feasible two-by-two instances out of 512 and **1 of 43**
feasible seeded instances out of 96. Two positive bands recovered the
exact price and menu in both suites. These are synthetic inputs. They
give no estimate of savings on real document requests.

The broader question of choosing when to learn uncertain parameters
appears in [decision-dependent information discovery](https://arxiv.org/abs/2004.08490)
and [robust combinatorial optimization with cost queries](https://ojmo.centre-mersenne.org/articles/10.5802/ojmo.33/).
Here the experiment limits how precisely the reviewer learns an already
incurred charge. The proofs concern this model and make no priority claim.
