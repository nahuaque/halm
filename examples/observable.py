"""When does seeing the first retrieval charge change the next request?"""

from dataclasses import replace
from itertools import product

from examples.overruns import archive_prices, archives
from halm.adaptive import Check, Overruns, Reply, audit_policy, plan_allocation
from halm.flow import Allocation


def _two_records():
    return Allocation(
        {"line-a": 1, "line-b": 1},
        {"a": 1, "b": 1},
        [("line-a", "a"), ("line-b", "b")],
        unit="item",
    )


def records(first=3, fast=5, safe=4):
    """Two required records, two alternative sources for the second."""
    checks = [
        Check("first", [Reply("seen", ["a"])], cost=1),
        Check("fast", [Reply("seen", ["b"])], cost=1),
        Check("safe", [Reply("seen", ["b"])], cost=safe),
    ]
    return (
        _two_records(),
        checks,
        Overruns(1, {"default": {"first": first, "fast": fast}}),
    )


def compare(model, checks, risk):
    """Reprice all three policies with the same caps and delay limit."""
    risk = replace(risk, observable=False)
    reports = {}
    for label, delays in (
        ("nominal", None),
        ("hidden", risk),
        ("observed", replace(risk, observable=True)),
    ):
        plan = plan_allocation(model, checks, cases=risk.by_case, overruns=delays)
        if plan.status != "optimal":
            raise RuntimeError(plan.status)
        audit = audit_policy(
            model, checks, plan.policy, cases=risk.by_case, overruns=delays or risk
        )
        if (
            audit.status != "verified"
            or audit.retained != plan.retained
            or (delays is not None and audit.cost != plan.cost)
        ):
            raise RuntimeError("Policy audit failed")
        reports[label] = plan, audit
    return reports


def survey():
    """Check all three guarantees against direct arithmetic."""
    count = wins = larger = 0
    for a, b, f in product(range(1, 7), range(1, 7), range(2, 8)):
        reports = compare(*records(a, b, f))
        nominal, hidden, observed = (audit for _, audit in reports.values())
        fast = 2 + max(a, b)
        best = min(fast, 1 + a + f)
        switch = max(2 + a, 1 + f)
        if (nominal.cost, hidden.cost, observed.cost) != (
            fast,
            best,
            min(best, switch),
        ):
            raise RuntimeError("Direct two-record calculation disagrees")
        count += 1
        if (observed.cost < hidden.cost) != (len(observed.retained) == 3):
            raise RuntimeError("Unexpected menu for the two-record example")
        wins += observed.cost < hidden.cost
        larger += len(observed.retained) > len(hidden.retained)
    return count, wins, larger


def archive_survey():
    """Check whether the earlier single-record archive example also benefits."""
    count = wins = changed = 0
    for values in archive_prices():
        reports = compare(*archives(*values))
        hidden, observed = reports["hidden"][0], reports["observed"][0]
        count += 1
        wins += observed.cost < hidden.cost
        changed += observed.retained != hidden.retained
    return count, wins, changed


def bound_family(depth: int, limit: int, extra: int):
    """Approach the upper bound on the value of observing charges."""
    if depth < 2 or limit < 1 or extra < 1:
        raise ValueError("Use depth >= 2 and a positive limit and extra cost")
    cheap = [f"record-{i}" for i in range(1, depth)]
    units = [*cheap, "last"]
    model = Allocation(
        {f"need-{u}": 1 for u in units},
        dict.fromkeys(units, 1),
        [(f"need-{u}", u) for u in units],
        unit="item",
    )
    checks = [
        *(Check(u, [Reply("seen", [u])], cost=1) for u in cheap),
        Check("last", [Reply("seen", ["last"])], cost=1 + extra),
        Check("backup", [Reply("seen", units)], cost=1),
    ]
    hidden = depth + extra * (1 + min(depth - 1, limit))
    risk = Overruns(
        limit,
        {"local": dict.fromkeys(cheap, extra), "remote": {"backup": hidden + 1}},
    )
    return model, checks, risk


def menu_family(n: int):
    """Two steps can require an arbitrarily large menu of second sources."""
    if n < 2:
        raise ValueError("Use at least two positive charge levels")
    checks = [
        Check("first", [Reply("seen", ["a"])], cost=1),
        Check("bundle", [Reply("seen", ["a", "b"])], cost=2 * n + 1),
        *(
            Check(f"source-{i}", [Reply("seen", ["b"])], cost=n + 1 - i)
            for i in range(n + 1)
        ),
    ]
    rows = {
        f"case-{i}": {
            "first": i,
            **{f"source-{j}": 2 * n + 2 for j in range(i + 1, n + 1)},
        }
        for i in range(n + 1)
    }
    return _two_records(), checks, Overruns(2, rows)


def main() -> None:
    for name, (plan, audit) in compare(*records()).items():
        print(name, "planned", plan.cost, "worst", audit.cost, "retain", plan.retained)
        if name == "observed":
            print("On time, use", plan.policy.follow("seen").check)
            print("After a delay, use", plan.policy.follow("seen", extra=1).check)
    count, wins, larger = survey()
    print(count, "prices,", wins, "strict savings,", larger, "larger menus")
    count, wins, changed = archive_survey()
    print(count, "archive prices,", wins, "strict savings,", changed, "changed menus")
    for name, (plan, audit) in compare(*bound_family(4, 2, 100)).items():
        print("Bound example", name, "worst", audit.cost, "retain", plan.retained)
    for name, (plan, audit) in compare(*menu_family(8)).items():
        print("Menu example", name, "worst", audit.cost, "retain", len(plan.retained))


if __name__ == "__main__":
    main()
