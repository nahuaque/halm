# Plan without expanding cap exceptions

Suppose up to three requests can run late and up to two can exceed
their usual price caps. With 34 checks and two possible cases, the
[expanded model](cap-exceptions.md#replanning-and-verification)
starts with 1,122 rows. **Two original cases suffice.** Keep track of
the allowances each case could still have, together with the most it
could have cost to get here.

On a synthetic order, invoice and receipt, both methods found a worst
cost of **39** and the same five checks to keep available. With exact
charge feedback the implicit solver visited 171 pricing states, down
from 5,857. The [measurements below](#measurements) include a control
where expansion was cheaper.

## Try a smaller investigation

An East invoice or archive B can exceed its usual cap by a tenth.
Only one may do so. A reviewer sees the reply, an on-time signal or
one of two positive charge bands. A single cut at 1.1 works for the
whole investigation.

```python
from fractions import Fraction

from examples.cap_exceptions import replay
from examples.implicit_exceptions import solve
from examples.source_budgets import choose, receipts

example = receipts()
changes = {"east": {"invoice": Fraction(1, 10), "B": Fraction(1, 10)}}
result = solve(*example, changes, 1, mode="shared", k=2, full=True)
assert result.status == "optimal"
assert choose(result.offers, 2) is None
offer = result.best
assert offer.retained == ("A", "B", "invoice")
assert offer.policy.check == "invoice"
assert offer.policy.cuts == (Fraction(11, 10),)
assert offer.cost == Fraction(51, 10)
assert replay(*example, offer, changes, 1, mode="shared").cost == offer.cost
```

The [research solver](https://github.com/nahuaque/halm/blob/main/examples/implicit_exceptions.py)
runs from a checkout or source distribution. It leaves the public
planner and auditor unchanged. Use valid [allocation inputs](adaptive.md#contract)
and the [two limits](cap-exceptions.md#two-separate-limits). The
`mode` argument selects the observation rule independently of
`risk.observable`. Choose `hidden`, `flag`, `shared`, `adaptive` or
`exact` (the default). For shared and adaptive thresholds, `k` counts
positive bands. Adaptive thresholds may depend on earlier observations
and must be chosen before the current reply.

By default, `best` minimizes the worst actual cost, then the number
of distinct checks across the tree, then their sorted names. With
`full=True`, `offers` contains every menu whose proper subsets all
cost more or are infeasible. Use [source budgets and standby fees](source-budgets.md)
to select among those menus. An impossible, limited or cancelled search
returns no offers and `best` is `None`. Only `impossible` proves that
the catalogue cannot supply enough evidence.

## What one observation can hide

Two required checks each cost 1 plus an extra normally capped at 1.
The first cap can rise to 2, the second to 10. Both may be late but
only one may breach its cap. If the first check is reported late, two
possibilities matter.

| First extra | Breaches left | Largest second extra | Total including both base charges |
| ---: | ---: | ---: | ---: |
| 1 | 1 | 10 | 13 |
| 2 | 0 | 1 | 5 |

Keeping only the largest first charge loses the worst path. Combining
the two largest charges would predict 14, which is impossible. The
planner must preserve **both** possibilities behind one signal and
choose the same next action for both.

## Why the representation is exact

A state holds the actual verified IDs and a table. For each possible
triple of original case, positive charges spent and breaches spent,
keep the greatest price of a prefix consistent with the observed
history. The hidden case stays fixed. Within that case every allowed
combination of replies is possible, each check is used once at most,
and only the counts constrain future charges. Hence any continuation
of a cheaper prefix in the same row is also possible after the most
expensive one. Prefixes from different cases or different counts
cannot be combined this way.

### Update one row

Discard cases incompatible with the reply. Add the check's base
price. Zero leaves both counts alone. For a positive band `(l, u]`,
a nominal cap `c` and an increase `d`, use the following transitions
only if a delay allowance remains.

| Kind | Condition | Largest extra | Counts spent now |
| --- | --- | --- | --- |
| Ordinary | `c > l` | `min(c, u)` | One delay |
| Breach | A breach is available and `min(c + d, u) > max(c, l)` | `min(c + d, u)` | One delay and one breach |

Both endpoints are attainable. Equality at the nominal cap is ordinary.
Merge equal triples by maximum **within each reply and observed signal**.
For a flag, take the entire positive range as one band. For hidden
charges, also merge the zero transition into that signal.

For exact charges, split at every possible nominal and raised cap for
that reply. Within each interval the possible cases and count changes
are constant. An action chosen for its upper endpoint works throughout
the interval at no greater cost. For bands, the
[threshold argument](charge-bands.md#how-to-search-exactly) applies
to the same endpoints. Moving a cut down to the preceding endpoint
moves only amounts that can be increased into the former upper band
without changing either count. Use endpoints across all replies of
the chosen check for adaptive cuts, or across the whole catalogue
for shared cuts.

If all named increases in a case fit within both limits, the breach
limit can never bind there. Use just the raised caps for that case.
This also gives the same exact observation intervals as expansion
with its single maximal subset. Otherwise a yet unused check can
still keep its nominal cap in some maximal subset. It can have its
raised cap in another whenever an allowance remains.

For `h` original cases, delay limit `Γ` and breach limit `B`, one
table has at most the following numbers of entries.

| Feedback | Entries | Reason |
| --- | ---: | --- |
| Hidden | `h (Γ + 1) (B + 1)` | Both counts can be unknown |
| Flag or bands | `h (B + 1)` | The positive count is observed |
| Exact | `h` | Each case determines both counts from the charges |

Only reachable triples are stored. These bounds describe **one state**.
The number of different states can still grow exponentially.

### Reuse a state without changing the price

Subtract the largest prefix price from every row and charge that
common amount on the incoming edge. This preserves price differences
between cases. If a reply eliminates the previously most expensive
case, the adjustment can be negative. The edge values telescope to the
actual worst price at a leaf. Equal normalized tables and verified IDs
can therefore share a continuation.

A residual allocation search supplies a witness or the IDs that
could increase matching rank. Skip a check when some reply preserves
all rows and adds no rank. Taking that reply with zero extra leaves
the same possibilities for future coverage by the
[matching argument](retention.md#a-depth-bound). Skipping the check
also saves its base price. This rule excludes every earlier check
because its observed reply is still possible and its resources are
already verified. Every remaining edge adds a verified ID or rules
out a case. The resulting graph is acyclic.

### Preserve the smallest menu

First price each state backwards. A verified leaf costs zero after
normalization. A move costs the largest edge value plus continuation
price over its signals. Choose the cheapest move. Then pass the optimal
root price down as a ceiling, subtracting edge values. Where histories
meet, keep the largest allowed ceiling and check each parent's own
limit again when combining branches. A cheap branch can afford a
locally more expensive source if another branch already needs it.

Combine child menus by union and costs by maximum. Discard a menu
when a subset costs no more. Any further unions preserve that
dominance. One feasible optimal tree bounds how many names the best
tree needs. Subtract the shortest prefix length to the current state
from that bound, since earlier names cannot recur below this point.
This limits the size of partial unions. The full frontier search
disables both the optimal price ceiling and this size bound.

## Measurements

Run from the root of the source tree.

```sh
PYTHONPATH=src python3 -m examples.implicit_exceptions
PYTHONPATH=src python3 -m examples.exception_benchmark --repeat 3
```

The [benchmark](https://github.com/nahuaque/halm/blob/main/examples/exception_benchmark.py)
adds an order to the [invoice and receipt](source-budgets.md#the-same-three-sources-a-different-decision).
Each archive has `n` service levels. A higher base price buys a lower
cap. All `2n + 2` checks can exceed their caps by one unit in either
case. With three delay allowances and two breaches, expansion needs
`2 × binomial(2n + 2, 2)` rows. The first trial disables breaches.

Pairs below give **expanded / implicit** measurements. Both methods
agreed on cost and sorted retained names in every run. Each policy
was independently [replayed](cap-exceptions.md#how-to-stress-a-policy-without-changing-it)
in the original cases outside the timer. Times are medians of three
planning runs on CPython 3.12.8 arm64, including expansion where
used. Peak Python allocations come from a separate run with
`tracemalloc` and exclude the input catalogue. They measure traced
allocations only. These are local observations on synthetic data.

| Feedback | n | B | Cost | Names | Pricing states | Time (ms) | Peak (KiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Exact | 4 | 0 | 12 | 5 | 74 / 74 | 1.39 / 1.81 | 371 / 392 |
| Exact | 1 | 2 | 10 | 4 | 263 / 161 | 3.65 / 2.48 | 710 / 538 |
| Exact | 4 | 2 | 15 | 5 | 901 / 171 | 21.35 / 5.99 | 4,086 / 1,079 |
| Exact | 8 | 2 | 23 | 5 | 2,105 / 171 | 117.37 / 14.40 | 17,161 / 1,971 |
| Exact | 12 | 2 | 31 | 5 | 3,757 / 171 | 622.13 / 35.35 | 45,167 / 3,586 |
| Exact | 16 | 2 | 39 | 5 | 5,857 / 171 | 2,853.09 / 74.62 | 98,156 / 6,414 |
| Adaptive, two bands | 4 | 2 | 15 | 5 | 4,536 / 286 | 105.01 / 10.54 | 9,625 / 1,700 |
| Adaptive, two bands | 8 | 2 | 23 | 5 | 14,929 / 286 | 1,091.04 / 24.37 | 56,999 / 2,963 |

The reference uses the public exact planner or the earlier band
experiment. The methods also differ in how they combine menus and
cache allocations. To isolate the effect of representation, the
[tests](https://github.com/nahuaque/halm/blob/main/tests/test_implicit_exceptions.py)
also pass the expanded cases to the **same implicit solver** with no
further exceptions. With four levels and two breaches the following
counts use the same search and work units on both sides.

| Feedback | Largest table | Pricing states | Work |
| --- | ---: | ---: | ---: |
| Exact | 90 / 2 | 901 / 171 | 171,396 / 12,090 |
| Adaptive, two bands | 90 / 4 | 1,509 / 286 | 387,859 / 20,091 |

### Where the savings stop

The implicit solver counts state visits, allocation searches, checks,
row transitions, pricing and menu operations, including attempted
unions and subset comparisons. State visits include leaves and sum
over trials of shared grids. Work units differ between implementations.
The earlier band experiment has no work counter. The benchmark allows
50 million work units where supported and requests one best menu.

On this family many service levels lead to the same normalized tables.
Even with exact feedback and 171 states, work grew from 12,090 at four
levels to 422,004 at sixteen. At 24 levels the default million units
ran out while combining menus. A separate implicit run took 1,904,840
units to return cost 55 and five names. The compact table does
nothing to bound the number of incomparable menus, threshold choices
or paths for exhaustive replay. The full frontier can be much more
expensive.

### Correctness checks

The [small exhaustive comparison](https://github.com/nahuaque/halm/blob/main/tests/test_cap_exceptions.py)
covers all 64 choices of which of six case/check caps may rise by a
half unit, with one breach allowed. It checks every available source
subset against explicit reply and charge combinations in all five
modes. A further 60 seeded catalogues exercise overlapping eligibility,
initially verified IDs and fractional charges. They compare both the
winner and all undominated offers with expansion. Replay checks leaf
allocations in the original cases. For hidden and exact charges the
public auditor also checks the returned trees against the expanded
inputs. Interrupted searches withhold even an earlier shared grid's
complete answer.
