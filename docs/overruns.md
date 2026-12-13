# Plan for uncertain retrieval costs

A reviewer needs a receipt for one accepted item. Either the east or the
west archive holds it. A failed search can take much longer than a hit.
An index can tell us where to look. Two services can retrieve the receipt
without consulting the index.

Suppose **at most one check on the whole investigation can run late**.
Which request guarantees the receipt at the lowest worst-case cost?

| Request | Base cost | Maximum extra | What the reviewer learns |
| --- | ---: | ---: | --- |
| Index | 1 | 1 | Which archive holds the receipt |
| Either archive | 4 | 1 on a hit, 6 on a miss | Receipt or absence |
| Express service | 4 | 4 | Receipt |
| Standard service | 6½ | 0 | Receipt |

**Check the index, then the named archive.** The base cost is 5.
Either step can add 1. Both cannot run late together, and following
the index avoids the slow miss. The guarantee is 6. Express can cost
8 and standard costs 6½. All amounts are synthetic effort units.

## Plan and audit

The hidden case determines both the possible replies and the extra
costs. By default the policy sees only replies. If the charge is known
before the next decision, see [how to use observed charges](observable.md).
Either archive verifies the same resource ID as the retrieval services.

```python
from fractions import Fraction

from halm.adaptive import Check, Overruns, Reply, audit_policy, plan_allocation
from halm.flow import Allocation

invoice = Allocation(
    {"line": 1}, {"receipt": 1}, [("line", "receipt")], unit="item"
)
sites = ("east", "west")
checks = [
    Check("index", [Reply(s, cases=[s]) for s in sites], cost=1),
    Check("east", [
        Reply("found", ["receipt"], cases=["east"]),
        Reply("absent", cases=["west"]),
    ], cost=4),
    Check("west", [
        Reply("found", ["receipt"], cases=["west"]),
        Reply("absent", cases=["east"]),
    ], cost=4),
    Check("express", [Reply("confirmed", ["receipt"])], cost=4),
    Check("standard", [Reply("confirmed", ["receipt"])], cost=Fraction(13, 2)),
]
delays = Overruns(1, {
    "east": {"index": 1, "east": 1, "west": 6, "express": 4},
    "west": {"index": 1, "east": 6, "west": 1, "express": 4},
})
plan = plan_allocation(invoice, checks, cases=sites, overruns=delays)
assert plan.status == "optimal" and plan.cost == 6
assert plan.retained == ("east", "index", "west")
assert plan.policy.check == "index"
assert plan.policy.branches["west"].check == "west"

audit = audit_policy(invoice, checks, plan.policy, cases=sites, overruns=delays)
assert audit.status == "verified" and audit.cost == plan.cost
assert audit.retained == plan.retained
assert audit.case == "east" and audit.delayed == ("east",)
assert audit.path == (("index", "east"), ("east", "found"))

nominal = plan_allocation(invoice, checks, cases=sites)
assert nominal.cost == 4 and nominal.policy.check == "express"
assert audit_policy(
    invoice, checks, nominal.policy, cases=sites, overruns=delays
).cost == 8
```

### Input contract

The [adaptive allocation rules](adaptive.md#contract) still apply.
Use closed, unit-capacity resources, fixed eligibility and positive
check costs. Observed replies can establish several IDs or eliminate
hidden cases. A failed retrieval needs an explicit reply.

- `Overruns(limit, by_case)` takes a nonnegative integer limit and
  exactly one row per case. For a single unnamed case use `"default"`.
  Each row maps check names to nonnegative integers or fractions.
  An omitted check has zero extra cost. All costs share one unit.
- In a given case every allowed reply vector can occur with every set
  of up to `limit` delayed checks. A charge up to its stated maximum
  can be added to each delayed check. Only checks performed are paid for.
  The worst case charges the largest applicable extras on that path.
- One hidden case lasts for the whole path. With `observable=False`,
  costs are hidden. If a timeout is itself evidence,
  model it as a reply and specify the possible cases accordingly.
  The bound assumes the declared limit holds. Increasing it to two in
  the example makes the standard service preferable.
- Omitting `overruns` or setting its limit to zero uses fixed prices.
  The planner still minimizes the number of distinct checks retained
  at the best guaranteed cost, breaking menu ties by sorted names.

### What the audit proves

`audit_policy` walks every reachable branch, checks the exact set of
reply labels, rules out repeated checks, verifies each allocation and
checks that every used resource was actually verified. It prices each
leaf for every surviving case by sorting the path's extra costs. It
reports one attaining case, path and set of delayed checks, together
with the union of checks over the whole policy. `extras` gives one
extra charge per step in path order. Ties use sorted reply
and case order, then check name for equal extra costs.

This verifies the cost and evidence of the supplied policy. Optimality
and minimum menu size require a search. You can audit a plan made with
different prices against the same reply model. An invalid policy raises
`ModelError`. Both calls accept `max_work` and `cancelled`. A limited or
cancelled call withholds its decisions, even if some leaves passed.
Audit work counts visited nodes, examined replies and case evaluations
at leaves. An audit can expand shared subtrees repeatedly.

## How often does the choice matter?

Run `PYTHONPATH=src python3 -m examples.overruns` in a checkout.
The [experiment](https://github.com/nahuaque/halm/blob/main/examples/overruns.py)
varies index and hit extras over 0, 1, 2 each, miss extra over 0, 1, 6,
express extra over 0, 1, 2, 4 and standard price over 6, 6½, 8.
Reprice each selected policy under the same one-delay model.

| Comparison | Strict savings for the joint model out of 324 |
| --- | ---: |
| Choose by base prices | 90 |
| Add each check's largest extra to its base price | 31 |
| Keep the shared limit but charge the same maximum extra for a hit and a miss | 21 |
| Cheapest fixed set paid for in full | 51 |
| All four at once | 21 |
| All four even with favourable price ties for the alternatives | 17 |

Four comparisons change when a tie can favour an index lookup over a
one-check menu. In the remaining 17, even the cheaper of the two services
strictly beats the index under the unlinked prices and strictly loses to
it under the linked prices.

There is a short direct solution for this catalogue. A fixed set needs a
service or both archives. Both archives cost at least eight, so a service
always matches or beats them. Starting with an archive can miss, forcing
at least eight in base costs. After an index lookup a service would have
been cheaper on its own. Take the smaller of the best service price and
`5 + max(index extra, hit extra)`. This calculation agrees on all 324
inputs. These are sensitivity tests on one invented catalogue. They do
not estimate savings on real invoices.

See [how the planner handles a shared limit](thresholds.md) for the
recurrence and a bound on a cheaper pricing shortcut.
