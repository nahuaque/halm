# Which sources are worth keeping?

A reviewer needs an invoice and a receipt. Both receipt archives must
stay available because either can miss. Can better information about
retrieval effort still help? **Yes.** One threshold on the invoice
charge cuts the worst total from 6 to 5 with the same three checks.

There is a different explanation for the savings in the earlier
[two-service example](observable.md). The reviewer needs a third check
available to switch services after a delay. With a budget of two,
every one of the 55 improvements disappears.

This research example separates three decisions.

- **Source budget** `m` limits the number of different check names
  across the whole policy. Each branch can use a different subset.
  A supplier offering several checks may count more than once.
- **Fixed availability** restricts the allowed names too. This lets
  us compare policies on exactly the same catalogue.
- **Standby fees** charge for each retained name once, even on paths
  that never use it. Retrieval cost still counts only checks made.
  Use comparable units and a common time horizon for the two costs.

We use the [shared delay limit and hidden case](overruns.md) throughout.
One case must permit all replies and extras on a path. A check can
run at most once. The [feedback models](charge-bands.md) range from
hidden charges to the exact extra learned before the next request.
A late flag distinguishes zero from positive. With `k` positive bands
there are `k − 1` cuts plus the separate zero signal. Shared cuts
apply everywhere. Adaptive cuts can depend on earlier observations
and must be chosen before the current reply.

## The same three sources, a different decision

In `receipts()` every check costs 1 before extras. At most two can
run late. Only the invoice check verifies the invoice. A hit from
either archive verifies the receipt.

| Case | Invoice extra cap | A reply | A extra cap | B reply | B extra cap |
| --- | ---: | --- | ---: | --- | ---: |
| East | 1 | Hit or miss | 0 | Hit | 2 |
| West | 2 | Hit | 0 | Hit or miss | 1 |

Get the invoice first. When the extra is at most 1, try B. If B
misses, the case is West and A will hit. In East the maximum is
`2 + 1 + 2 = 5`. In West even a miss costs at most `3 + 1 + 1 = 5`.
Above 1, go straight to A because only West remains possible. That
path costs at most 4. In East, a possible A miss and full invoice
and B charges force at least 5 even with exact information.

With a late flag, a positive invoice extra leaves both cases possible.
Trying A first risks an East miss and a total of `3 + 1 + 2 = 6`.
Trying B first risks a West miss and `3 + 2 + 1 = 6`. The same
adversarial replies apply if the reviewer tries an archive before
the invoice. Getting both documents always costs at most 6.

The example is synthetic. A threshold has this meaning only if a
charge above 1 really rules out East. An empirical average or a
percentile would provide a different guarantee.
See [cap exceptions](cap-exceptions.md) for what happens if East
can exceed the threshold and how to restore a cost guarantee.

## Run a comparison

From a checkout or source distribution run
`PYTHONPATH=src python3 -m examples.source_budgets`.
The [example](https://github.com/nahuaque/halm/blob/main/examples/source_budgets.py)
prints rows when a cost changes. A dash means infeasible. These
helpers assume valid small inputs. They leave the public planner and
auditor unchanged.

```python
from examples.source_budgets import choose, frontier, receipts

options = frontier(*receipts(), "shared", k=2)
assert choose(options, 2) is None
best = choose(options, 3, available=["invoice", "A", "B"])
assert best.cost == 5
assert best.retained == ("A", "B", "invoice")
assert best.policy.check == "invoice"
assert best.policy.follow("found", 1).check == "B"
assert best.policy.follow("found", 2).check == "A"
```

The example below charges a standby fee for the guaranteed service.
At a fee of 2 the savings exactly pay for the extra source. The tie
goes to the smaller menu. If all three contracts are already paid for,
use `available` alone. A sunk fee is common to all alternatives.

```python
from examples.observable import records
from examples.source_budgets import choose, frontier

options = frontier(*records(), "flag")
fees = {"safe": 1}
switch = choose(options, 3, standby=fees)
assert (switch.cost, switch.total(fees)) == (5, 6)
assert choose(options, 3, standby={"safe": 2}).retained == ("fast", "first")
assert choose(options, 3, available=["first", "safe"]).cost == 8
```

## Equal budgets

Each cell gives the minimum worst retrieval cost at the stated budget.
Here both band models use **two** positive bands.

| Catalogue | Budget | Hidden | Flag | Shared | Adaptive | Exact |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Invoice and receipt | 3 | 6 | 6 | 5 | 5 | 5 |
| Two services | 2 | 7 | 7 | 7 | 7 | 7 |
| Two services | 3 | 7 | 5 | 5 | 5 | 5 |
| [Routing](charge-bands.md#a-threshold-that-depends-on-a-previous-reply) | 3 | 10 | 10 | 10 | 10 | 10 |
| Routing | 4–5 | 8 | 8 | 8 | 8 | 8 |
| Routing | 6 | 8 | 8 | 8 | 7 | 7 |
| [Eight caps](observable.md#two-checks-per-path-can-need-arbitrarily-many-sources) | 1–2 | 17 | 17 | 17 | 17 | 17 |
| Eight caps | 3 | 17 | 17 | 14 | 14 | 14 |
| Eight caps | 4–5 | 17 | 17 | 13 | 13 | 12 |
| Eight caps | 6–9 | 17 | 17 | 13 | 13 | 11 |
| Eight caps | 10–11 | 17 | 17 | 13 | 13 | 10 |

Across the earlier 216 two-service prices, the flag and exact amount
each beat hidden charges in 0 cases at budget two and 55 at budget
three. Across the 324 [one-record archive prices](overruns.md#how-often-does-the-choice-matter)
neither improved the price at **any** budget from one through five.
In the [seeded tests](https://github.com/nahuaque/halm/blob/main/tests/test_overruns.py),
seed 55 still improves from 17 to 16 with a single shared cut when
restricted to A, B and C. These counts describe the fixtures only.

### Why adding one source can require a replacement

For eight caps with exact charges, the two optimal three-name menus
both use the first check and source 0, plus either source 4 or 5.
The only four-name optimum uses the first check and sources 0, 3 and
6. Extending an existing three-name optimum by one check misses the
price of 12. Reconsider the earlier choices too.

A uniform standby fee also misses some hard-budget optima. At fee
`f ≥ 0` the three-name solution would have to beat both the bundle
and the four-name solution. The inequalities `14 + 3f ≤ 17 + f`
and `14 + 3f ≤ 12 + 4f` require both `f ≤ 3/2` and `f ≥ 2`.
There is no such fee.

### Joint price formula for the two-step family

In the [general construction](observable.md#two-checks-per-path-can-need-arbitrarily-many-sources)
there are `n` positive invoice charge levels. Budget one buys only the
bundle. For `m ≥ 2` and either band model,

```text
w = max(⌈n/k⌉, ⌈(n + 1)/(m − 1)⌉)
price = min(2n + 1, n + 1 + w).
```

Use `k = n` for exact feedback. Hidden charges and a flag both give
the bundle price. When the bundle ties, keep only the bundle.
Otherwise the smallest menu has `1 + ⌈(n + 1)/w⌉` names.

To beat the bundle, the [two-step argument](charge-bands.md#exact-price-and-menu-for-two-steps)
forces the first check. Some band contains at least `⌈n/k⌉` positive
integers. At a ceiling of `n + 1 + w`, each second source covers at
most `w` consecutive integer charges, counting zero too. At most
`m − 1` sources must cover all `n + 1` charges. These give the two
lower bounds on `w`. Partition the integers from zero into blocks
of width `w`, shortening the first as needed. Use the source at each
block's start. This meets both limits, since a singleton zero needs
no positive band and otherwise zero shares the first block's source.

## How many sources can make precision matter?

With **two** available names the charge cannot improve the price.
After the first reply either the evidence suffices or the only unused
check is forced. The same argument applies to the last two unused
names in a larger policy. Completion depends only on verified IDs.

With **three**, only the first charge can influence which check to
use next. Its thresholds are chosen before seeing any reply, so
shared and adaptive bands have the same value. For exact optimum
`V` and `k` positive bands, the price is at most `(1 + 1/k) V`.
For `V > 0` cut the first charge at multiples of `V/k` below `V`.
Simulate the lower endpoint, possibly zero. The actual case permits
that prefix and all actual future charges, since the simulation can
only save allowances. Follow the resulting continuation, ignoring
later charges when making decisions. Only the first charge can be
understated, by at most `V/k`.

### Three mandatory checks can need arbitrarily many bands

In `alternating(r, L)` use the invoice and archives above, with the
same unit base prices and two allowances. Keep East and West with
their possible misses, setting their extra caps to zero. This forces
all three names to stay available. Add cases `i = 0,…,r` with
identical successful replies. For positive integers `r, L`, use

| Check | Extra cap in case i |
| --- | ---: |
| Invoice | `xᵢ = 1 + i L` |
| Preferred archive, A for even i and B for odd i | `(r − i) L` |
| Other archive | `(r − i + 1) L` |

Exact feedback guarantees `V = 3 + r L`. After a positive invoice
charge use the archive preferred by the smallest compatible level
`i`. Every higher level supports at most that archive's level-`i`
cap. At zero, try A then B on a miss. Conversely, in any numbered
case with full charges, the invoice and even the cheaper archive
cost at least `V`.

With at most `r` positive bands two adjacent full invoice charges
share a signal. Their preferred archives differ. In one of these
cases the chosen archive costs an extra `L`. Starting with an
archive also risks the wrong choice. The worst price is exactly
`V + L`, attained by always trying A then B if necessary. With
`r + 1` positive bands the exact policy works. Thus menu size alone
cannot bound the precision needed for exact pricing. Taking `r = k`
and increasing `L` approaches the three-name upper bound.

## How many lookups can replace precision?

Now add optional checks that reveal one bit each about which pair of
adjacent invoice levels is possible. Each costs 1, has no extra and
verifies no record. In `alternating(r, L, routed=True)`, replace the
numbered cases by one case for each endpoint of each adjacent pair
`j, j + 1` for `0 ≤ j < r`. Endpoints retain their previous caps.
Both endpoints of a pair give the **same** lookup replies.

Use `d = ⌈log₂ r⌉` bits for the integer `⌊j 2^d / r⌋`. East and West
report zeros. The first `b` most significant bits group the pairs in
consecutive blocks of at most `⌈r / 2^b⌉` pairs. Every bit reply is
determined by the case, even if the checks are reordered.

**Exact trade-off.** For `m ≥ 3` and `k ≥ 2` let `b` be the smallest
nonnegative integer satisfying

```text
(k − 1) 2^b ≥ r.
```

With adaptive cuts the price is `V + min(b, L)` if `m ≥ 3 + b`,
and `V + L` otherwise. Hidden charges and a flag give `V + L`.
Shared cuts give `V + L` until `k ≥ r + 1`, then `V`. Exact
feedback always gives `V`. Budgets below three are infeasible.

**Upper bound.** Read the first `b` bits before requesting the
invoice. Each resulting block has at most `k − 1` adjacent pairs.
Separate every adjacent pair in it by a cut at its lower charge.
The previous archive choice now works. Alternatively skip the
lookups and pay at most `V + L`.

**Lower bound, allowing arbitrary order.** To beat `V + L`, neither
archive can be tried before the invoice on a numbered case. Both
endpoints are still possible and one would punish that choice. At
the moment of the invoice, the cuts must separate the endpoints
of **every** pair reaching that history. If a pair shares a band,
even reading all remaining bits leaves its two full charges
indistinguishable. One cut can separate only one adjacent pair
because the required cut ranges `[xⱼ, xⱼ₊₁)` are disjoint.

With at most `t` binary lookups before the invoice on any numbered
path, there are at most `2^t` invoice histories, each separating
at most `k − 1` pairs. Hence `t ≥ b`. A longest such path uses at
least `b` distinct lookup names and can pay full invoice and archive
charges, costing at least `V + b`. Shared cuts must separate all
pairs with the same partition. The proof also covers policies that
stop reading bits early on some paths.

### Four names suffice for adaptive cuts to help

Take `r = 2`, `L = 10` and two positive bands. With three names
both policies cost 33. With four, one lookup lets the reviewer choose
the appropriate cut and pay at most **24**. A shared cut still costs
33. The three-name argument proves four is minimal for this strict
advantage in the stated observation model.

For `r = 4`, `L = 10`, a single adaptive cut requires **both**
lookups to improve the price. Each alone saves nothing. Two cuts
need just one lookup. Four cuts need neither.

| Maximum names | Shared, 2 bands | Adaptive, 2 bands | Adaptive, 3 bands | Exact |
| ---: | ---: | ---: | ---: | ---: |
| 3 | 53 | 53 | 53 | 43 |
| 4 | 53 | 53 | 44 | 43 |
| 5 | 53 | 45 | 44 | 43 |

With two adaptive bands the two lookup fees together must be below
8 for a strict saving. The 45 already includes the two retrievals.

## How the experiment enumerates choices

For one feedback model, `frontier` keeps a policy for every feasible
set of names whose proper subsets all cost more or are infeasible.
Comparing by set inclusion preserves alternatives needed for restricted
catalogues or different fees. Two equally large sets with different
names can both matter.

1. Solve on the available names, minimizing retrieval cost and then
   menu size. Keep every case when restricting the cap table.
2. Record the winning menu. Any proper superset is dominated since
   it cannot beat the winner on price. Every other undominated menu
   must omit at least one winning name.
3. For each winning name, remove it from the **available catalogue**
   and solve again. Visit each available set once. Infeasibility
   excludes every subset. An interrupted solve aborts the experiment.
4. Filter the recorded menus by the budget and allowed names. Minimize
   retrieval cost plus nonnegative standby fees, then menu size and
   sorted names. A dominated menu cannot win these comparisons.

This can take exponentially many planner calls. Hidden and exact
feedback use the public planner. The band experiment uses the small
[reference search](charge-bands.md#how-to-search-exactly), which
has no work limit or public policy audit.

The [tests](https://github.com/nahuaque/halm/blob/main/tests/test_source_budgets.py)
compare fixed catalogues and fees with explicit worlds, check the
two-step formula for `n = 2,…,6` and the binary lookup formula for
`r = 1,…,5` and `L = 1, 10`. The earlier tests now compare every
undominated menu against direct enumeration on the 512 graph inputs
and 96 seeded catalogues for hidden, flag and exact charges. They also
cover both two-band models on 54 three-case inputs and the routing
example. The formulas and experiments apply to this model. They
establish neither real-world savings nor research priority.
