"""Reprice fixed retrieval policies and replan with bounded cap exceptions.

Run PYTHONPATH=src python3 -m examples.cap_exceptions. See docs/cap-exceptions.md.
These experiments take small valid HL20 catalogues and policies from HL22.
"""

from bisect import bisect_left
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import cache
from itertools import combinations

from examples.charge_bands import Node
from examples.source_budgets import MODES, alternating, choose, frontier, receipts
from halm import ModelError
from halm.adaptive import Check, Overruns, Reply
from halm.flow import Allocation


def _increases(checks, risk, increases, budget):
    """Validate sparse, additive increments without changing the nominal caps."""
    names = {c.name for c in checks}
    if not increases.keys() <= risk.by_case.keys():
        raise ValueError("Unknown case in cap increases")
    extra = Overruns(budget, {s: increases.get(s, {}) for s in risk.by_case})
    if any(not row.keys() <= names for row in extra.by_case.values()):
        raise ValueError("Unknown check in cap increases")
    return extra.by_case


def expand(model, checks, risk, increases, budget):
    """Compile at most 'budget' cap breaches into ordinary hidden cases.

    Each positive charge still spends one of risk.limit allowances. A breach
    also spends one exception. Neither the case nor the breaches are reported.
    """
    checks = tuple(checks)
    bumps = _increases(checks, risk, increases, budget)
    rows = {}
    original = {}
    for case, caps in sorted(risk.by_case.items()):
        changed = sorted(name for name, value in bumps[case].items() if value)
        # Permitting a higher cap also permits every smaller amount, so
        # maximal subsets cover all paths using fewer exceptions.
        size = min(budget, risk.limit, len(changed))
        for allowed in combinations(changed, size):
            label = str(len(rows))
            original[label] = case
            row = dict(caps)
            for name in allowed:
                row[name] = caps.get(name, 0) + bumps[case][name]
            rows[label] = row

    def lift(reply):
        if reply.cases is None:
            return reply
        labels = [s for s, case in original.items() if case in reply.cases]
        return Reply(reply.name, reply.resources, cases=labels)

    expanded = [
        Check(c.name, [lift(r) for r in c.replies], cost=c.cost) for c in checks
    ]
    return model, expanded, Overruns(risk.limit, rows, observable=risk.observable)


@dataclass(frozen=True)
class Review:
    """An uncovered observation prefix or an attaining worst complete path."""

    cost: int | Fraction | None
    case: str
    path: tuple[tuple[str, str, int | Fraction], ...]
    breaches: int
    needs_evidence: bool = False


def replay(
    model,
    checks,
    risk,
    offer,
    increases,
    budget,
    *,
    mode,
    verified=(),
    recover=False,
    guard=False,
):
    """Stress a fixed policy in the original cases, independently of expand.

    Missing branches withhold the price. Prioritize a gap that still needs
    evidence, then one using fewer breaches. With recover=True, switch at the
    first unsupported observation to unused retained checks in name order.
    With guard=True, shift thresholds by the largest possible cap increase.
    A zero cap that can grow requires one more positive band for this rule.
    """
    checks = tuple(checks)
    bumps = _increases(checks, risk, increases, budget)
    banded = mode in ("flag", "shared", "adaptive")
    if mode not in MODES or isinstance(offer.policy, Node) != banded:
        raise ValueError("Use the feedback mode used to produce this policy")
    catalogue = {c.name: c for c in checks}
    verified = frozenset(verified)
    margin = 0
    split = False
    if guard and budget and risk.limit and mode != "hidden":
        for case, row in bumps.items():
            for name, value in row.items():
                margin = max(margin, value)
                if value and not risk.by_case[case].get(name, 0):
                    split = True
    worst = failure = None

    @cache
    def allocation_for(known):
        available = {u: int(u in known) for u in model.capacities}
        allocation = replace(model, capacities=available).solve()
        if allocation.feasibility == "undetermined":
            raise RuntimeError("Incomplete fallback allocation check")
        return allocation.witness

    def follow(node, reply, x):
        if isinstance(node, Node):
            # Compare with shifted cuts. With protected zeros even the
            # smallest positive amount must retain a positive signal.
            if x == 0 or (split and x <= margin):
                return node.children[reply, 0]
            return node.children[reply, 1 + bisect_left(node.cuts, x - margin)]
        return node.follow(reply, extra=max(0, x - margin) if mode == "exact" else 0)

    def walk(case, node, known, used, left, spent, cost, path):
        nonlocal worst, failure
        if node is None:
            # Fallback decisions depend only on observed evidence and used
            # names. An exception by itself never triggers this transition.
            witness = allocation_for(known)
            name = next((n for n in offer.retained if n not in used), None)
        else:
            name, witness = node.check, node.witness
        if witness is not None:
            if not model.verify(witness) or any(
                n and u not in known for (_, u), n in witness.items()
            ):
                raise ValueError("Invalid or unverified allocation")
            if worst is None or cost > worst.cost:
                worst = Review(cost, case, path, spent)
            return
        if name is None or name in used or name not in offer.retained:
            raise ValueError("Invalid check or incomplete allocation")
        check = catalogue[name]
        cap = risk.by_case[case].get(name, 0)
        high = cap + (bumps[case].get(name, 0) if spent < budget else 0)
        for reply in check.replies:
            if reply.cases is not None and case not in reply.cases:
                continue
            # Split the old decision intervals at both cost caps. The
            # maximum of each part preserves its signal and breach count.
            amounts = {0}
            if left:
                amounts.update((cap, high))
                if (split or mode == "exact") and 0 < margin < high:
                    amounts.add(margin)
                if isinstance(node, Node):
                    amounts.update(margin + t for t in node.cuts if margin + t < high)
                elif node is not None and mode == "exact":
                    amounts.update(
                        margin + t
                        for label, t in node.overrun_branches
                        if label == reply.name and margin + t < high
                    )
            for x in sorted(amounts):
                trail = (*path, (name, reply.name, x))
                breaches = spent + (x > cap)
                child = None
                if node is not None:
                    try:
                        child = follow(node, reply.name, x)
                    except (KeyError, ModelError):
                        if not recover:
                            missing = allocation_for(known | reply.resources) is None
                            if failure is None or (not missing, breaches) < (
                                not failure.needs_evidence,
                                failure.breaches,
                            ):
                                failure = Review(None, case, trail, breaches, missing)
                            continue
                walk(
                    case,
                    child,
                    known | reply.resources,
                    used | {name},
                    left - (x > 0),
                    breaches,
                    cost + check.cost + x,
                    trail,
                )

    for case in sorted(risk.by_case):
        walk(case, offer.policy, verified, frozenset(), risk.limit, 0, 0, ())
    return failure or worst


def penalty(amount):
    """Both archives always hit. A large East fee hides in the top band."""
    model, _, _ = receipts()
    checks = [
        Check("invoice", [Reply("found", ["a"])], cost=1),
        Check("A", [Reply("found", ["b"])], cost=1),
        Check("B", [Reply("found", ["b"])], cost=4),
    ]
    rows = {"east": {"invoice": 1, "A": amount}, "west": {"invoice": 2, "A": 2}}
    return model, checks, Overruns(2, rows)


def zero_boundary(k, step):
    """Shift the first of k+1 alternating charge levels down to zero."""
    model, checks, risk = alternating(k, step)
    rows = {s: dict(row) for s, row in risk.by_case.items()}
    for i in range(k + 1):
        rows[str(i)]["invoice"] -= 1
    return model, checks, Overruns(risk.limit, rows)


def paired(g, delta):
    """One breach can make g apparently safe archive choices ambiguous."""
    if type(g) is not int or g < 1 or type(delta) not in (int, Fraction) or delta <= 0:
        raise ValueError("Use a positive pair count and a positive rational increment")
    cases = [str(i) for i in range(g)]
    ids = [f"{kind}-{i}" for i in cases for kind in ("invoice", "proof")]
    model = Allocation(
        {f"need-{u}": 1 for u in ids},
        dict.fromkeys(ids, 1),
        [(f"need-{u}", u) for u in ids],
        unit="item",
    )
    checks = []
    fee = 1 + g * delta
    for i in cases:
        found = Reply("found", [f"proof-{i}"])
        checks.extend(
            (
                Check(f"invoice-{i}", [Reply("found", [f"invoice-{i}"])], cost=1),
                Check(f"archive-{i}", [found, Reply("miss", cases=[i])], cost=fee),
                Check(f"safe-{i}", [found], cost=fee + delta),
            )
        )
    rows = {
        s: {f"invoice-{i}": 1 if s == i else 1 + delta for i in cases} for s in cases
    }
    increases = {s: dict.fromkeys(row, delta) for s, row in rows.items()}
    return (model, checks, Overruns(g, rows)), increases


def survey():
    """Allow a single half-unit breach among each subset of six table entries."""
    example = receipts()
    _, checks, risk = example
    entries = [(s, c.name) for s in risk.by_case for c in checks]
    original = choose(frontier(*example, "shared"), 3)
    missing = incomplete = expensive = gains = guarded_gains = 0
    for mask in range(1, 1 << len(entries)):
        changes = {s: {} for s in risk.by_case}
        for i, (s, name) in enumerate(entries):
            if mask >> i & 1:
                changes[s][name] = Fraction(1, 2)
        args = (*example, original, changes, 1)
        fixed = replay(*args, mode="shared")
        fallback = replay(*args, mode="shared", recover=True)
        guarded = replay(*args, mode="shared", guard=True)
        updated = expand(*example, changes, 1)
        best = choose(frontier(*updated, "shared"), 3)
        # If either A cap can become positive the guard uses a third
        # band. Give the fresh planner the same number of bands.
        guarded_best = best
        if any("A" in row for row in changes.values()):
            guarded_best = choose(frontier(*updated, "shared", k=3), 3)
        missing += fixed.cost is None
        incomplete += fixed.needs_evidence
        expensive += fixed.cost is not None and fixed.cost > original.cost
        gains += best.cost < fallback.cost
        guarded_gains += guarded_best.cost < guarded.cost
    return missing, incomplete, expensive, gains, guarded_gains


def main():
    changes = {"east": {"invoice": Fraction(1, 10)}}
    for example in (receipts(), penalty(100)):
        old = choose(frontier(*example, "shared"), 3)
        print("Original guarantee", old.cost)
        for label in ("unchanged", "recover", "guard"):
            result = replay(
                *example,
                old,
                changes,
                1,
                mode="shared",
                recover=label == "recover",
                guard=label == "guard",
            )
            print(label, "cost", result.cost, result.case, result.path)
        revised = expand(*example, changes, 1)
        for mode in MODES:
            best = choose(frontier(*revised, mode), 3)
            print(mode, best.cost, best.retained)
    for budget in (0, 1, 2):
        revised = expand(*receipts(), {"east": {"invoice": 1, "B": 1}}, budget)
        print(
            "Exception limit",
            budget,
            "cost",
            choose(frontier(*revised, "exact"), 3).cost,
        )
    print(
        "63 subsets (missing, need evidence, over price, replan beats recovery, replan beats guard)",
        survey(),
    )


if __name__ == "__main__":
    main()
