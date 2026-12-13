# Why pricing one branch at a time can fail

The [retrieval planner](overruns.md) lets up to `Γ` checks on a path
incur an extra cost. This page covers the default where only replies
are observed. [Observable charges](observable.md) also tell the policy
how much of the allowance remains.

Consider two required records. Each has a fast source costing 1 with
possible extra 5 and a reliable source costing 4. With one overrun
allowed, the reliable source is cheaper for either record considered
alone. Together the two fast sources guarantee 7, beating the reliable
pair at 8. Charging a fresh overrun to each continuation loses this plan.

## What the exact solver keeps

Use the [adaptive state graph](retention.md#how-halm-finds-the-smallest-menu-for-one-instance).
The same pruning argument applies. If a reply can leave all cases and
matching rank unchanged, skip the check and follow the continuation for
that reply. Every later reply combination remains possible. Dropping
a check cannot increase the sum of base costs or the largest extras.
Rebuild the leaf witness from the actual verified IDs.

For **one fixed continuation policy** keep a table `F(s,j)` of worst
remaining cost in each surviving case `s` with at most `j` more overruns.
Columns run from zero to `Γ`. A successful leaf has all entries zero.
For a check priced at `b` with extra `d(s)`, each compatible reply
contributes the following entries from its chosen child's table `G`.

```text
j = 0    b + G(s,0)
j > 0    b + max(G(s,j), d(s) + G(s,j−1))
```

Take the maximum across compatible replies in each entry. A single
child policy must supply **all** entries for its reply. Minimizing each
entry separately would let the reviewer see the hidden case or the
unspent allowance. The recurrence follows by splitting every possible
delay set according to whether it includes the current check. Each
choice on the right can be realized by a fixed delay set on that path.

Combine sibling menus by union. Discard a candidate when another uses
a subset of checks and costs no more in every entry. Both the recurrence
and menu union preserve that ordering under any prefix. At the root
minimize `max_s F(s,Γ)`, then menu size and sorted names. This proves
the result by induction on the acyclic graph.

For `h` cases and unit demand total `k`, the policy depth is at most
`k + h − 1`. The table needs at most `h(Γ + 1)` entries. The solver caps
`Γ` by depth and by the largest number of positive extras in any case.
It avoids enumerating delay sets. The number of incomparable tables
and menus can still be exponential. The robust search charges expansion
as in [fixed-price planning](adaptive.md#search-limits), then counts
checks considered, positive-budget entries computed, branch combinations,
comparisons between candidates and final root candidates.

## A shortcut with a sharp worst-case bound

For one path in a fixed case, let `b` be its base cost and `dᵢ` its
nonnegative extras. The sum of the largest `Γ` extras equals

```text
min over θ ≥ 0 of    Γθ + Σ max(0, dᵢ − θ).
```

Indeed, this expression covers any `Γ` extras. Equality holds at the
`Γ`-th largest extra, padding with zeros if necessary. This is the
budgeted-cost reduction of [Bertsimas and Sim](https://www.mit.edu/~dbertsim/papers/Robust%20Optimization/Robust%20Discrete%20optimization%20and%20Network%20Flows.pdf).

Suppose instead we optimize **one threshold for the entire tree**.
Choose a policy and a common `θ` to minimize the maximum over reachable
case/path pairs of `b + Γθ + Σ max(0, dᵢ − θ)`. Prices for fixed `θ`
are additive within each case. This shortcut can overprice a policy
because different paths can require different thresholds.

**Bound.** Suppose some exact optimum costs `T` and has depth at most
`L`, where `1 ≤ Γ ≤ L`. The shortcut's objective and the true cost of
its selected policy are at most `(2 − Γ/L) T`. At zero budget or with
enough budget to cover every check of an optimal policy, the shortcut
is exact.

**Proof.** Evaluate that optimal policy at `θ = (1/Γ − 1/L) T`.
On any path let `m` count extras exceeding `θ`. If `m ≤ Γ`, then
`b + Σ max(0, dᵢ − θ) ≤ T`. Otherwise the average of those `m`
extras cannot exceed the average of the largest `Γ`. Hence

```text
b + Σ max(0, dᵢ − θ) ≤ b + (m/Γ)(T − b) − mθ
                       = (1 − m/Γ)b + (m/L)T ≤ T.
```

Adding `Γθ` gives the bound. Optimizing over policies and thresholds
can only improve it. The true cost never exceeds that common-threshold
objective.

### A family approaching the bound

Fix `1 ≤ Γ < L` and a positive integer extra `M`. Require a gate record,
a file and `L−1` separate slots, each with its own eligible unit. Set
`T = L + ΓM`. The gate costs 1 and reveals which of two cases holds.

| Case | Gate verifies | Remaining checks | Extras |
| --- | --- | --- | --- |
| single | Gate and all slots | File priced at `T−1` | None |
| many | Gate and file | Each slot priced at 1 | Gate and every slot can each add `M` |

With just these checks, opening the gate first costs at worst `T`.
Every successful policy must include the gate and the listed remaining
checks in the corresponding case, regardless of order. Consequently the
best common-threshold objective is the minimum over `θ ≥ 0` of

```text
Γθ + max(T, L + L max(0, M − θ)).
```

It is minimized at `θ* = (1 − Γ/L)M`, where the two terms inside the
maximum meet. Now offer a reliable backup verifying everything for
`T + Γθ* − min(1, Γθ*/2)`. Its price is strictly between the true
optimum and the shortcut's previous minimum. Any path using the backup
pays at least that price. Thus the shortcut picks the backup alone
at threshold zero. The exact policy still starts with the gate. As
`M` grows the ratio of actual costs approaches `2 − Γ/L`.

For `L=4`, `Γ=1`, `M=12`, the exact price is **16**. A common threshold
prices the best gate policy at **25** and selects the **24** backup.
Run `PYTHONPATH=src python3 -m examples.overruns` to reproduce the exact
choice. The [checks](https://github.com/nahuaque/halm/blob/main/tests/test_overruns.py)
also enumerate worlds and subcatalogues at the breakpoints.

## Scope and related work

This bound concerns the specified common-threshold shortcut. It places
no restriction on other ways of solving robust adaptive problems.
[Robust shortest-path labels](https://optimization-online.org/2014/10/4601/)
provide a related use of dynamic programming under a deviation budget.
[Response-dependent costs](https://arxiv.org/abs/1602.07120) and
[worst-case adaptive cover](https://arxiv.org/abs/2210.13694) address
related acquisition problems. Here the same reply can have several
hidden costs, and the menu counts distinct checks across branches.
The derivation above makes no priority claim.
