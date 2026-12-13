# Choose checks as answers arrive

Three workshop kits must be verified before class. Checking the individual
kits costs 4, 2 and 4 minutes. A five-minute scan of the packing list
verifies either the first two or the last two. Which checks must you keep
available? Which should you actually perform?

```python
from halm.adaptive import Check, Reply, plan_allocation
from halm.flow import Allocation

kits = Allocation(
    {"class": 3},
    {"red": 1, "blue": 1, "green": 1},
    [("class", kit) for kit in ("red", "blue", "green")],
    unit="kit",
)
checks = [
    Check("red kit", [Reply("seen", ["red"])], cost=4),
    Check("blue kit", [Reply("seen", ["blue"])], cost=2),
    Check("green kit", [Reply("seen", ["green"])], cost=4),
    Check("packing list", [
        Reply("front", ["red", "blue"]),
        Reply("back", ["blue", "green"]),
    ], cost=5),
]
plan = plan_allocation(kits, checks)
assert plan.status == "optimal" and plan.cost == 9
assert plan.retained == ("green kit", "packing list", "red kit")
assert plan.omitted == ("blue kit",)

start = plan.policy
assert start.check == "packing list"
assert start.branches["back"].check == "red kit"
next_step = start.branches["front"]
assert next_step.check == "green kit"
leaf = next_step.branches["seen"]
assert leaf.check is None and kits.verify(leaf.witness)
assert all(kit in {"red", "blue", "green"} for _, kit in leaf.witness)
```

Keep three checks available. Perform just two on either path. Starting
with the cheap blue check leaves both red and green to verify, costing
10 in total. Reading the list first guarantees both blue and one other
kit. A fixed checklist could verify all three individually for 10.

Use this planner when a reply **establishes usable resources**. For
checking which assumptions could explain a conflict, see
[plan inspections](inspections.md). For ranking a single observation
against a completed analysis, see [settle a decision](decisions.md).
If retrieval prices are uncertain, [plan for shared overruns](overruns.md)
and audit a policy under different costs.

## An answer can direct the search

A booking index identifies the site holding a key. Retrieving the key
from either site takes four minutes. Only one site has it. A central
service can always supply it in six.

```python
from halm.adaptive import Check, Reply, plan_allocation
from halm.flow import Allocation

key = Allocation({"door": 1}, {"key": 1}, [("door", "key")], unit="key")
sites = ("east", "west")
checks = [
    Check("index", [Reply(site, cases=[site]) for site in sites], cost=1),
    Check("east desk", [
        Reply("found", ["key"], cases=["east"]),
        Reply("absent", cases=["west"]),
    ], cost=4),
    Check("west desk", [
        Reply("found", ["key"], cases=["west"]),
        Reply("absent", cases=["east"]),
    ], cost=4),
    Check("central", [Reply("found", ["key"])], cost=6),
]
plan = plan_allocation(key, checks, cases=sites)
assert plan.cost == 5 and plan.omitted == ("central",)
assert plan.policy.check == "index"
for site in sites:
    branch = plan.policy.branches[site]
    assert branch.check == f"{site} desk"
    assert key.verify(branch.branches["found"].witness)
```

The index supplies no key. Its value lies in ruling out one of the
two cases. A fixed request to both desks costs eight, so the cheapest
fixed plan uses the central service for six.

## Contract

- Supply a closed [allocation](allocation.md) in integer mode, with known
  demands, unit capacities and no fixed arcs. A demand can require several
  units. List already usable IDs in `verified`. Every other resource
  requires an observed reply, even for a check with only one possible
  outcome. Include a failure reply if a record might be unavailable.
- Each check has a unique name, a positive integer or `Fraction` cost in
  one common unit, and at least one uniquely named reply. A reply
  verifies zero or more resource IDs at once. IDs stay verified and
  count once, even when two checks cite the same unit. Eligibility stays
  fixed. A correction that can invalidate a unit needs a fresh model.
- Give the possible hidden cases in `cases`. The default is one case
  called `"default"`. Omitting `Reply.cases` allows that reply in all cases.
  Every check must admit at least one reply per case. Within each case,
  **every combination of allowed replies across checks must be possible**.
  Replies are fixed, and each check is paid for at most once per path.
- Follow `policy.follow(reply_name)` after each observed answer. With
  [observable charges](observable.md) also supply `extra=amount`. Each
  branch includes only replies still possible. A leaf has `check=None`
  and a sparse witness. To audit a path, check `allocation.verify(witness)`
  and that every resource used is initially verified or named by an
  observed reply on that path. The full allocation alone cannot check
  which evidence the reviewer has seen.

## What can be omitted?

The primary objective minimizes the **maximum total price of a reachable
path**. Among all strategies attaining that price, minimize the number
of distinct checks used anywhere in the strategy. A check used on ten
different branches takes one place in the menu. Break remaining menu
ties by the lexicographically smallest sorted tuple of check names.
The report gives one policy for that menu.

`omitted` lists checks that can **all be removed together** for this
objective. Another optimal menu may use them. Removing a retained check
can require restoring an omitted alternative. The conclusion applies
to the supplied problem and prices. Keep the underlying records.

| Status | What is established |
| --- | --- |
| `optimal` | The cost, retained and omitted check names, and complete policy are available. An initially satisfied request costs zero. |
| `impossible` | No policy can guarantee verified capacity on every possible path. Particular replies could still work. |
| `limited`, `cancelled` | Search stopped before proving the result. |

Only `optimal` publishes decisions. Otherwise both tuples are empty and
the cost and policy are `None`. Invalid model data raise `ModelError`.

## Search limits

This exact search is intended for small investigations. States and sets
of alternative menus can both grow exponentially. `states` counts fully
expanded states. `work` charges one unit per state started, residual
network search, reply examined during expansion, move priced or checked
against the available budget, branch combination and comparison between
candidate menus. These counters describe algorithmic work independently
of inspection prices. They do not measure memory or elapsed time.

Set `max_work` to a nonnegative integer (default 1,000,000) or supply a
`cancelled` callback returning true to stop. If interrupted, rerun with
the same input and a larger limit. See [the search and its limits](retention.md)
for the recurrence, pruning arguments and a family where no check can be
removed.
