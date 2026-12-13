"""Price source availability separately from the work on a retrieval path.

Run PYTHONPATH=src python3 -m examples.source_budgets. This is a small
research experiment on valid HL20 inputs. See docs/source-budgets.md.
"""

from dataclasses import dataclass, field
from fractions import Fraction
from itertools import product
from math import inf

from examples.charge_bands import Node, plan, routing
from examples.observable import menu_family, records
from examples.overruns import archive_prices, archives
from halm.adaptive import Check, Overruns, Policy, Reply, plan_allocation

MODES = ("hidden", "flag", "shared", "adaptive", "exact")


@dataclass(frozen=True)
class Offer:
    """One attainable worst cost and the union of checks its policy uses."""

    cost: int | Fraction
    retained: tuple[str, ...]
    policy: Policy | Node = field(compare=False, repr=False)

    def total(self, standby):
        """Add each retained check's standby fee once across the whole tree."""
        return self.cost + sum(standby.get(name, 0) for name in self.retained)


def frontier(model, checks, risk, mode, *, k=2, verified=()):
    """Find every menu whose proper subsets all cost more or are infeasible.

    For shared and adaptive feedback, k counts positive bands. Zero always
    has a separate signal there. Reuse the HL20 and HL21 planners without
    changing how they select individual policies. Exponential on large inputs.
    """
    if mode not in MODES or type(k) is not int or k < 1:
        raise ValueError("Use a known feedback mode and a positive band count")
    checks = tuple(checks)
    catalogue = {c.name: c for c in checks}
    if len(catalogue) != len(checks):
        raise ValueError("Check names must be distinct")
    if any(not row.keys() <= catalogue.keys() for row in risk.by_case.values()):
        raise ValueError("Unknown check in overrun costs")
    verified = tuple(verified)
    pending = [frozenset(catalogue)]
    visited = set()
    offers = {}
    while pending:
        available = pending.pop()
        if available in visited:
            continue
        visited.add(available)
        subset = [catalogue[name] for name in sorted(available)]
        # Keep every case, even if all its nonzero caps have disappeared.
        rows = {
            s: {name: cap for name, cap in row.items() if name in available}
            for s, row in risk.by_case.items()
        }
        delays = Overruns(risk.limit, rows, observable=mode == "exact")
        if mode in ("hidden", "exact"):
            result = plan_allocation(
                model, subset, cases=rows, verified=verified, overruns=delays
            )
            if result.status == "impossible":
                continue
            if result.status != "optimal":
                raise RuntimeError(f"Incomplete menu search: {result.status}")
            offer = Offer(result.cost, result.retained, result.policy)
        else:
            cost, names, policy = plan(
                model,
                subset,
                delays,
                1 if mode == "flag" else k,
                shared=mode == "shared",
                verified=verified,
            )
            if cost == inf:
                continue
            offer = Offer(cost, names, policy)
        offers[offer.retained] = offer
        # Any other undominated menu must omit a name of this winner.
        # Branch even on a repeated winner if its available set differs.
        pending.extend(available - {name} for name in offer.retained)

    return tuple(
        sorted(offers.values(), key=lambda o: (len(o.retained), o.cost, o.retained))
    )


def choose(offers, budget, *, available=None, standby=None):
    """Select by total cost, size and names, or return None if infeasible."""
    if type(budget) is not int or budget < 0:
        raise ValueError("Use a nonnegative integer source budget")
    allowed = None if available is None else frozenset(available)
    fees = {} if standby is None else standby
    if any(type(fee) not in (int, Fraction) or fee < 0 for fee in fees.values()):
        raise ValueError("Standby fees must be nonnegative integers or fractions")
    return min(
        (
            offer
            for offer in offers
            if len(offer.retained) <= budget
            and (allowed is None or allowed.issuperset(offer.retained))
        ),
        key=lambda o: (o.total(fees), len(o.retained), o.retained),
        default=None,
    )


def receipts():
    """An invoice and a receipt. Each archive can miss in just one case."""
    model, _, _ = records()
    found = Reply("found", ["b"])
    checks = [
        Check("invoice", [Reply("found", ["a"])], cost=1),
        Check("A", [found, Reply("miss", cases=["east"])], cost=1),
        Check("B", [found, Reply("miss", cases=["west"])], cost=1),
    ]
    rows = {"east": {"invoice": 1, "B": 2}, "west": {"invoice": 2, "B": 1}}
    return model, checks, Overruns(2, rows)


def alternating(r, step, *, routed=False):
    """Force r+1 shared bands. Optional binary lookups guide adaptive cuts."""
    if any(type(x) is not int or x < 1 for x in (r, step)):
        raise ValueError("Use a positive number of gaps and a positive step")
    model, checks, _ = receipts()
    # The two original cases force both archives to be kept. In the
    # additional cases both archives succeed but their cost caps alternate.
    rows = {"east": {}, "west": {}}

    def caps(i):
        return {
            "invoice": 1 + i * step,
            "A": (r - i + i % 2) * step,
            "B": (r - i + 1 - i % 2) * step,
        }

    if routed:
        # Duplicate interior levels so each case has a single fixed route.
        # The first b bits split the pairs into balanced consecutive blocks.
        bits = (r - 1).bit_length()
        codes = {"east": 0, "west": 0}
        for j in range(r):
            for i in (j, j + 1):
                name = f"pair-{j}-level-{i}"
                rows[name] = caps(i)
                codes[name] = (j << bits) // r
        for bit in reversed(range(bits)):
            replies = [
                Reply(
                    str(v),
                    cases=[s for s, code in codes.items() if ((code >> bit) & 1) == v],
                )
                for v in (0, 1)
            ]
            checks.append(Check(f"bit-{bit}", replies, cost=1))
    else:
        rows.update((str(i), caps(i)) for i in range(r + 1))
    return model, checks, Overruns(2, rows)


def routed_price(r, step, budget, k):
    """Closed form for adaptive bands on the routed family, without searching."""
    if any(type(x) is not int or x < 1 for x in (r, step, k)):
        raise ValueError("Use positive integers for gaps, step and bands")
    if type(budget) is not int or budget < 0:
        raise ValueError("Use a nonnegative integer source budget")
    if budget < 3:
        return inf
    optimum = 3 + r * step
    if k == 1:
        return optimum + step
    # Smallest b with (k - 1) * 2**b >= r.
    bits = ((r - 1) // (k - 1)).bit_length()
    return optimum + (min(bits, step) if budget >= 3 + bits else step)


def survey():
    """Count strict savings over hidden charges at each equal budget."""

    def count(trials):
        wins = {}
        for example in trials:
            hidden, flag, exact = (
                frontier(*example, mode) for mode in ("hidden", "flag", "exact")
            )
            for budget in range(1, len(example[1]) + 1):
                baseline, late, full = (
                    choose(options, budget) for options in (hidden, flag, exact)
                )
                if baseline is not None:
                    feasible, flags, amounts = wins.get(budget, (0, 0, 0))
                    wins[budget] = (
                        feasible + 1,
                        flags + (late.cost < baseline.cost),
                        amounts + (full.cost < baseline.cost),
                    )
        return wins

    return (
        count(records(*p) for p in product(range(1, 7), range(1, 7), range(2, 8))),
        count(archives(*p) for p in archive_prices()),
    )


def main():
    for title, example in (
        ("Invoice and receipt", receipts()),
        ("Two services", records()),
        ("Routing", routing()),
        ("Eight caps", menu_family(8)),
        ("Alternating caps", alternating(2, 100)),
        ("Optional binary lookups", alternating(4, 10, routed=True)),
    ):
        print(title)
        menus = [frontier(*example, mode) for mode in MODES]
        print("budget", *MODES)
        previous = None
        for budget in range(1, len(example[1]) + 1):
            best = [choose(options, budget) for options in menus]
            costs = [offer.cost if offer else "-" for offer in best]
            if costs != previous:
                print(budget, *costs)
                previous = costs
    for name, wins in zip(("Two services", "Archive"), survey(), strict=True):
        print(name, "budget -> (feasible, flag savings, exact savings)", wins)


if __name__ == "__main__":
    main()
