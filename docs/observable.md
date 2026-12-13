# Choose the next check after seeing the charge

A reviewer needs two records. The first costs 1 and can run up to 3
over. For the second, a fast service costs 1 and can run up to 5 over.
A guaranteed service costs 4. At most one request can run late.
All three always return the requested record.

**Request the first record before choosing a service.** If the first
request costs exactly 1, use the guaranteed service. If it costs more,
the fast service is now safe. Both paths cost at most **5**.

| What the reviewer can use | Planned cost | Worst cost with delays | Checks to keep available |
| --- | ---: | ---: | --- |
| Base prices alone | 2 | 7 | First, fast |
| A shared delay limit, observed replies only | 7 | 7 | First, fast |
| The limit and the charge for each completed request | 5 | 5 | First, fast, guaranteed |

With hidden charges, choosing the guaranteed service up front would
cost up to 8. Observing the charge saves two units of worst-case effort
here, at the price of keeping both services available.

## Plan, follow and audit

Use `observable=True` only if the extra cost is known **before** the next
check. The default [hidden-charge model](overruns.md) still works when
invoices arrive later or the process reveals only the reply.

```python
from fractions import Fraction

from halm.adaptive import Check, Overruns, Reply, audit_policy, plan_allocation
from halm.flow import Allocation

model = Allocation(
    {"line-a": 1, "line-b": 1},
    {"a": 1, "b": 1},
    [("line-a", "a"), ("line-b", "b")],
    unit="item",
)
checks = [
    Check("first", [Reply("seen", ["a"])], cost=1),
    Check("fast", [Reply("seen", ["b"])], cost=1),
    Check("safe", [Reply("seen", ["b"])], cost=4),
]
caps = {"default": {"first": 3, "fast": 5}}
hidden = plan_allocation(model, checks, overruns=Overruns(1, caps))
assert hidden.cost == 7 and hidden.omitted == ("safe",)

delays = Overruns(1, caps, observable=True)
plan = plan_allocation(model, checks, overruns=delays)
assert plan.status == "optimal" and plan.cost == 5
assert plan.retained == ("fast", "first", "safe")
root = plan.policy
assert root.check == "first"
assert root.follow("seen", extra=0).check == "safe"
late = root.follow("seen", extra=Fraction(1, 2))
assert late.check == "fast"
assert model.verify(late.follow("seen").witness)

audit = audit_policy(model, checks, root, overruns=delays)
assert audit.status == "verified" and audit.cost == plan.cost
assert audit.retained == plan.retained
node = root
for (check, reply), extra in zip(audit.path, audit.extras, strict=True):
    assert check == node.check
    node = node.follow(reply, extra=extra)
assert model.verify(node.witness)
```

### What a charge reveals

Supply the **extra above the base price** as an integer or `Fraction`.
Zero is possible in every case and leaves the allowance intact. Each
positive charge spends one allowance, even a small fraction. It rules
out cases with a lower cap for this check. The same hidden case must
explain all replies and charges. The [allocation contract](adaptive.md#contract)
still applies. A charge alone never verifies a record.

Suppose two cases allow the same reply but have caps ½ and 2½. With at
least one delay left, the policy has three branches for this reply.

| Extra | Cases still possible | Allowances spent by this check |
| --- | --- | ---: |
| 0 | Both | 0 |
| Above 0 through ½ | Both | 1 |
| Above ½ through 2½ | Only the case with cap 2½ | 1 |

An extra of exactly ½ can come from **either** case. A late flag alone
cannot distinguish the last two rows. A process allowing only full
surcharges has fewer possible outcomes than this model allows.

If the reviewer learns only a range, see the [charge bands experiment](charge-bands.md)
for the cost of using less precise feedback.

`policy.branches` holds the zero-extra children. The keys of
`policy.overrun_branches` are pairs `(reply_name, upper_endpoint)` for
the positive intervals. `follow` selects the smallest endpoint covering
the observed extra for that reply. It raises `ModelError` for an
impossible observation, including a positive charge after the allowance
is exhausted. Pass only the reply for a policy with hidden charges.

`audit_policy` reconstructs the intervals from the surviving cases,
checks every child and allocation, and returns one attaining charge
per path step in `extras`. Ties use sorted replies, increasing extras
and sorted cases. Audit with the same observation model and caps used
to build the tree. A missing or surplus branch raises `ModelError`.
For hidden charges the audit computes extras after reaching a leaf.

## Why finitely many branches suffice

Within one positive interval every charge leaves the same cases,
verified IDs and remaining allowance. Every possible continuation at
the upper endpoint is also possible at each smaller charge in that
interval, and conversely. Use the endpoint's continuation throughout.
This substitution cannot increase the maximum cost or introduce a new
check. It preserves the optimum even among policies that could branch
on every exact rational charge.

For each check, minimize the worst remaining cost using

```text
base price + max over (reply, endpoint) of [endpoint + cost of child]
```

Include zero as an endpoint. Every path through these transitions
has a surviving case supporting the whole path. Conversely, every
permitted sequence can follow the same branches as its rounded-up
charges. Since zero is always possible, the [pruning argument](retention.md#how-halm-finds-the-smallest-menu-for-one-instance)
still applies. A reply that preserves every case and adds no matching
rank can also arrive on time. Skipping that check leaves a valid
continuation and cannot make the guarantee worse.

To find a smallest menu, subtract each branch's **own** charge from
the parent's remaining cost ceiling. A cheaper branch may spend its
slack on a check already used elsewhere. Compare whole unions of check
names, breaking ties by sorted names.

Search can still be exponential. In addition to [ordinary work](adaptive.md#search-limits),
expansion counts inspected case caps and distinct positive endpoints.
The [audit](overruns.md#what-the-audit-proves) also counts caps read,
case comparisons at each endpoint and supplied overrun keys. Both
operations withhold decisions on interruption.

## How much can observing charges save?

Write `N` for the base-price optimum, `H` for the hidden-charge
guarantee and `V` for the observed-charge guarantee. Let `Γ` be the
limit and `L` the maximum number of checks on an all-on-time path of
an optimal observed policy. For a feasible request with `L ≥ 1`,

```text
N ≤ V ≤ H ≤ min(Γ + 1, L) V.
```

All three models agree on feasibility. A policy can ignore extra
information, and following only its zero-extra branches gives a valid
reply-only policy. An initially satisfied request costs zero throughout.

To prove the upper bound, take that reply-only policy from an optimal
observed tree. Fix a path of length `ℓ` and a compatible case. Its
base total `b` is at most `V`. For `Γ ≥ 1`, delay any one check to
its cap with all previous charges zero. The same prefix reaches that
check, so its base prefix plus its cap is at most `V`. Thus each cap
is at most `V`, giving `b + Γ V ≤ (Γ + 1) V`. For the last check,
**the whole base total plus its cap** is at most `V`. The other
`ℓ − 1` checks add at most `V` apiece, giving the second bound.
When `Γ = 0` all three prices agree.

### A family approaching the bound

Take `L ≥ 2` mandatory records and `Γ ≥ 1`. Each of the first `L − 1`
costs 1. The last costs `M + 1`. A backup gets all records for 1.
Every reply always succeeds. In the local case each cheap check can
add `M`. In the remote case only the backup can run late, by more than
the worst cost of buying all records separately.

- With hidden charges, using the backup risks the remote penalty.
  Buying all records separately costs up to `H = L + M + min(Γ, L − 1) M`.
- With observed charges, try the cheap records first. Any positive
  charge identifies the local case, so immediately take the backup.
  Otherwise buy the last record. This guarantees `V = L + M`. The
  all-on-time path must avoid the backup because a remote delay could
  still hit it. That path needs all the separate records.

As `M` grows, `H/V` approaches `min(Γ + 1, L)`. For `L = 4`, `Γ = 2`
and `M = 100`, the guarantees are **304 and 104**.

### Two checks per path can need arbitrarily many sources

If `V = H`, ignoring the charge attains the best price with at most
the hidden policy's menu size. When the price improves, even a
two-step guarantee can require a much larger menu.

Take `n ≥ 2` and cases `i = 0,…,n`. At most two checks can run late.
All replies succeed and are identical across cases.

| Check | What it gets | Base price | Extra cap in case `i` |
| --- | --- | ---: | --- |
| First | A | 1 | `i` |
| Source `j` for `j = 0,…,n` | B | `n + 1 − j` | 0 if `j ≤ i`, otherwise `2n + 2` |
| Bundle | A and B | `2n + 1` | 0 |

With hidden charges the **bundle alone** wins. Every positive-index
source risks the large penalty in case zero. Source zero plus A can
cost `2n + 2`.

With observed charges, buy A. For extra `x` use source `j = ⌈x⌉`.
All surviving cases have `i ≥ j`, so this costs at most **`n + 2`**
in total. To attain this price one must start with A, since every
other start either risks the large penalty or costs too much in case
`n`. At an integer charge `i`, case `i` is still possible. Every
source above `i` risks the penalty, and every source below `i` costs
too much. Source `i` is forced. Thus **all `n + 2` individual checks**
must stay available. For `n = 8` the guarantee falls from 17 to 10
and the menu grows from one check to ten.

## Reproduce the comparisons

Run `PYTHONPATH=src python3 -m examples.observable`. The
[example](https://github.com/nahuaque/halm/blob/main/examples/observable.py)
includes both families and varies the opening example's first and fast
caps `a, b` over 1 through 6 and the guaranteed price `f` over 2 through 7.
With hidden costs take `min(2 + max(a, b), 1 + a + f)`. The only other
choice that can improve the guarantee is switching services after
checking A, at `max(2 + a, 1 + f)`. Switching in the other direction
leaves the fast service exposed to a delay and costs at least as much
as always choosing it or always choosing the guaranteed service.

Observed charges strictly improve **55 of 216** price combinations.
Each improvement requires all three checks.

The [earlier single-record archive](overruns.md#how-often-does-the-choice-matter)
gives a useful counterexample. In **all 324** price combinations, the
guarantee and the retained menu stay the same. A service ends the
investigation immediately. After a delayed index lookup, the correct
archive is at least as cheap as either service. Buying a service after
an on-time lookup would have been cheaper without the lookup. These
are synthetic inputs. They give no estimate of savings on real investigations.
