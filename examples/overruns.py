"""Which receipt should we request if retrieval times also depend on its location?"""

from fractions import Fraction
from itertools import product

from halm.adaptive import Check, Overruns, Reply, audit_policy, plan_allocation
from halm.flow import Allocation

SITES = ("east", "west")


def archives(index=1, hit=1, miss=6, express=4, standard=Fraction(13, 2)):
    """One accepted unit. Both retrieval services can independently document it."""
    allocation = Allocation(
        {"invoice": 1}, {"receipt": 1}, [("invoice", "receipt")], unit="item"
    )
    confirmed = Reply("confirmed", ["receipt"])
    checks = [
        Check("index", [Reply(s, cases=[s]) for s in SITES], cost=1),
        Check("express", [confirmed], cost=4),
        Check("standard", [confirmed], cost=standard),
    ]
    extras = {}
    for site, other in (SITES, SITES[::-1]):
        checks.append(
            Check(
                site,
                [
                    Reply("found", ["receipt"], cases=[site]),
                    Reply("absent", cases=[other]),
                ],
                cost=4,
            )
        )
        extras[site] = {"index": index, site: hit, other: miss, "express": express}
    return allocation, checks, Overruns(1, extras)


def compare(allocation, checks, delays):
    """Plan with four assumptions. Reprice all four trees under the true inputs."""
    peaks = {
        c.name: max(row.get(c.name, 0) for row in delays.by_case.values())
        for c in checks
    }
    inflated = [Check(c.name, c.replies, cost=c.cost + peaks[c.name]) for c in checks]
    independent = Overruns(delays.limit, dict.fromkeys(SITES, peaks))
    reports = {}
    for name, menu, model in (
        ("nominal", checks, None),
        ("inflated", inflated, None),
        ("unlinked", checks, independent),
        ("joint", checks, delays),
    ):
        plan = plan_allocation(allocation, menu, cases=SITES, overruns=model)
        if plan.status != "optimal":
            raise RuntimeError(plan.status)
        audit = audit_policy(
            allocation, checks, plan.policy, cases=SITES, overruns=delays
        )
        if audit.status != "verified" or (name == "joint" and plan.cost != audit.cost):
            raise RuntimeError("Policy audit failed")
        reports[name] = audit
    return reports


def archive_prices():
    """Vary four surcharges and one fallback price on the same small catalogue."""
    extras = (0, 1, 2)
    return product(extras, extras, (0, 1, 6), (0, 1, 2, 4), (6, Fraction(13, 2), 8))


def survey():
    """Compare the robust archive policy with four alternatives."""
    wins = dict.fromkeys(
        ("nominal", "inflated", "unlinked", "fixed", "all", "all_with_best_ties"), 0
    )
    count = 0
    for values in archive_prices():
        index, hit, miss, express, standard = values
        prices = {k: v.cost for k, v in compare(*archives(*values)).items()}
        # Both archives cost at least eight. The standard service costs at
        # most eight. Without either service a fixed set needs both archives.
        prices["fixed"] = min(4 + express, standard)
        best = prices.pop("joint")
        if best != min(prices["fixed"], 5 + max(index, hit)):
            raise RuntimeError("Direct archive calculation disagrees")
        for label, price in prices.items():
            wins[label] += best < price
        wins["all"] += best < min(prices.values())
        # If the unlinked model ties on price, its menu tie-break favours
        # a single service. Count separately wins that survive a friendly tie.
        unlinked_index = 5 + max(index, hit, miss)
        wins["all_with_best_ties"] += best < prices["fixed"] < unlinked_index
        count += 1
    return count, wins


def threshold_family(depth: int, limit: int, extra: int):
    """One common threshold selects a backup that the exact planner can omit."""
    if not 1 <= limit < depth or extra < 1:
        raise ValueError("Use 1 <= limit < depth and a positive extra cost")
    slots = [f"slot{i}" for i in range(1, depth)]
    units = ["gate", "file", *slots]
    allocation = Allocation(
        {f"need-{u}": 1 for u in units},
        {u: 1 for u in units},
        [(f"need-{u}", u) for u in units],
        unit="item",
    )
    optimum = depth + limit * extra
    threshold = Fraction((depth - limit) * extra, depth)
    backup = optimum + limit * threshold - min(1, limit * threshold / 2)
    checks = [
        Check(
            "gate",
            [
                Reply("single", ["gate", *slots], cases=["single"]),
                Reply("many", ["gate", "file"], cases=["many"]),
            ],
            cost=1,
        ),
        Check("file", [Reply("seen", ["file"])], cost=optimum - 1),
        *(Check(u, [Reply("seen", [u])], cost=1) for u in slots),
        Check("backup", [Reply("seen", units)], cost=backup),
    ]
    costs = Overruns(
        limit, {"single": {}, "many": dict.fromkeys(["gate", *slots], extra)}
    )
    return allocation, checks, costs


def main() -> None:
    for name, audit in compare(*archives()).items():
        print(name, audit.cost, audit.case, audit.path, "delayed", audit.delayed)
    count, wins = survey()
    print("Strict savings in", count, "price combinations", wins)
    model, checks, delays = threshold_family(4, 1, 12)
    plan = plan_allocation(model, checks, cases=delays.by_case, overruns=delays)
    print("Threshold example", plan.cost, "omitted", plan.omitted)


if __name__ == "__main__":
    main()
