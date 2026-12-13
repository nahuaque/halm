"""Small exact experiments with a separate on-time signal and k positive bands.

Run with PYTHONPATH=src python3 -m examples.charge_bands. See docs/charge-bands.md
for the model, proof and limits. These examples assume valid unit allocations
and check catalogues. They have no search budget or public policy interface.
"""

from bisect import bisect_left
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import cache
from itertools import combinations, product
from math import inf

from examples.observable import menu_family
from halm.adaptive import Check, Overruns, Reply
from halm.flow import Allocation


@dataclass
class Node:
    check: str | None
    cuts: tuple
    children: dict
    witness: dict | None = None

    def follow(self, reply, extra):
        """Replay a feasible observation, using only its band for the decision."""
        band = 0 if extra == 0 else 1 + bisect_left(self.cuts, extra)
        return self.children[reply, band]


def _partitions(caps, k):
    # Moving a boundary down to the last cap it passed preserves the
    # upper band's possible cases. Extra distinctions can always be ignored.
    cuts = sorted({c for c in caps if c > 0})[:-1]
    return combinations(cuts, min(k - 1, len(cuts)))


def _keep(options, menu, tree):
    if any(other <= menu for other in options):
        return
    for other in [other for other in options if menu < other]:
        del options[other]
    options[menu] = tree


def plan(model, checks, risk, k, *, shared=False, verified=(), stats=None):
    """Minimize worst cost, then menu size and names on tiny HL20 inputs.

    Choose thresholds before receiving the reply. By default the earlier
    history is available. With shared=True choose one global partition.
    Use risk's limit and caps regardless of its exact observation flag.
    An optional stats dict receives the number of cached pricing states.
    """
    if type(k) is not int or k < 1:
        raise ValueError("Use a positive number of delay bands")
    checks = sorted(checks, key=lambda c: c.name)
    rows = risk.by_case
    root = frozenset(verified), risk.limit, tuple((s, 0) for s in sorted(rows))

    @cache
    def witness(known):
        capacities = {u: int(u in known) for u in model.capacities}
        out = replace(model, capacities=capacities).solve()
        if out.feasibility == "undetermined":
            raise RuntimeError("Incomplete allocation check")
        return out.witness

    def moves(known, left, paid, fixed):
        for check in checks:
            # Drop checks with an on-time reply that can preserve every
            # case and every known ID. This also excludes all rereads.
            replies = []
            for reply in check.replies:
                possible = tuple(
                    (s, cost + check.cost, rows[s].get(check.name, 0))
                    for s, cost in paid
                    if reply.cases is None or s in reply.cases
                )
                if len(possible) == len(paid) and reply.resources <= known:
                    break
                if possible:
                    replies.append((reply.name, known | reply.resources, possible))
            else:
                caps = [rows[s].get(check.name, 0) for s, _ in paid] if left else []
                partitions = (fixed,) if fixed is not None else _partitions(caps, k)
                for cuts in partitions:
                    children = {}
                    for label, ids, possible in replies:
                        children[label, 0] = (
                            ids,
                            left,
                            tuple((s, cost) for s, cost, cap in possible),
                        )
                        if left:
                            for i, (low, high) in enumerate(
                                zip((0, *cuts), (*cuts, inf)), 1
                            ):
                                # Keep the largest compatible prefix *for each
                                # case*. The largest cap can change by check.
                                prices = tuple(
                                    (s, cost + min(high, cap))
                                    for s, cost, cap in possible
                                    if cap > low
                                )
                                if prices:
                                    children[label, i] = ids, left - 1, prices
                    yield check.name, cuts, children

    @cache
    def price(state, fixed):
        if witness(state[0]) is not None:
            return max(cost for _, cost in state[2])
        return min(
            (
                max(price(child, fixed) for child in children.values())
                for _, _, children in moves(*state, fixed)
            ),
            default=inf,
        )

    grids = (
        list(_partitions((c for row in rows.values() for c in row.values()), k))
        if shared
        else [None]
    )
    best = min(price(root, grid) for grid in grids)
    if stats is not None:
        stats["states"] = price.cache_info().currsize
    if best == inf:
        price.cache_clear()
        return inf, (), None

    @cache
    def trees(state, fixed):
        # All prices include the prefix. Siblings can use the entire
        # root ceiling, so only inclusion-minimal unions need to survive.
        proof = witness(state[0])
        if proof is not None:
            return {frozenset(): Node(None, (), {}, dict(proof))}
        options = {}
        for name, cuts, children in moves(*state, fixed):
            if any(price(child, fixed) > best for child in children.values()):
                continue
            partial = {frozenset([name]): {}}
            for signal, child in children.items():
                merged = {}
                for used, subtrees in partial.items():
                    for needed, subtree in trees(child, fixed).items():
                        _keep(merged, used | needed, {**subtrees, signal: subtree})
                partial = merged
            for menu, branches in partial.items():
                _keep(options, menu, Node(name, cuts, branches))
        return options

    choices = (
        (tuple(sorted(menu)), tree)
        for grid in grids
        if price(root, grid) == best
        for menu, tree in trees(root, grid).items()
    )
    names, tree = min(choices, key=lambda p: (len(p[0]), p[0]))
    trees.cache_clear()
    price.cache_clear()
    return best, names, tree


def factor(q, k):
    """Upper bound with q potentially informative positive charges."""
    if q < 0 or k < 1:
        raise ValueError("Use q >= 0 and k >= 1")
    a = Fraction(1)
    for _ in range(q):
        a += 1 / sum(a**j for j in range(k))
    return a


def grid_factor(q, k, n):
    """Exact layered optimum excluding unit bases, divided by n**q.

    Compute the scalar recurrence without building (n+1)**q cases.
    For a previous factor a/b, each block [l,r] costs
    (b*r + a*(n-l))/(n*b). At a trial ceiling take the longest
    affordable block. Starting the next block later can only help.
    """
    if q < 0 or min(k, n) < 1:
        raise ValueError("Use q >= 0, k >= 1 and n >= 1")
    previous = Fraction(1)
    for _ in range(q):
        a, b = previous.as_integer_ratio()
        low, high = n * a, n * (a + b)
        while low < high:
            trial = (low + high) // 2
            start = 1
            for _ in range(k):
                end = (trial - a * (n - start)) // b
                if end >= n:
                    break
                start = end + 1
            if end >= n:
                high = trial
            else:
                low = trial + 1
        previous = Fraction(low, n * b)
    return previous


def _records(count):
    ids = [f"file-{i}" for i in range(count)]
    return Allocation(
        {f"need-{u}": 1 for u in ids},
        dict.fromkeys(ids, 1),
        [(f"need-{u}", u) for u in ids],
        unit="item",
    )


def routing():
    """Earlier replies can change the best threshold for the same check."""
    model = _records(3)
    checks = [
        Check(
            "route",
            [
                Reply("near", ["file-0"], cases=["1", "2"]),
                Reply("far", ["file-0"], cases=["3", "4"]),
            ],
            cost=1,
        ),
        Check("request", [Reply("seen", ["file-1"])], cost=1),
        *(
            Check(f"source-{j}", [Reply("seen", ["file-2"])], cost=5 - j)
            for j in range(1, 5)
        ),
    ]
    rows = {
        str(i): {"request": i, **{f"source-{j}": 10 for j in range(i + 1, 5)}}
        for i in range(1, 5)
    }
    return model, checks, Overruns(2, rows)


def layered(q, n):
    """Integer instances approaching the adaptive bound at depth q + 1."""
    if q < 0 or n < 1:
        raise ValueError("Use q >= 0 and n >= 1")
    initial = n**q
    penalty = (q + 2) * (initial + 1)
    states = list(product(range(n + 1), repeat=q))
    rows = {str(s): {} for s in states}
    remaining = dict.fromkeys(states, initial)
    checks = []
    for i in range(q + 1):
        for size in sorted(set(remaining.values())):
            name = f"level-{i}-{size}"
            base = 1 if i < q else 1 + size
            checks.append(Check(name, [Reply("seen", [f"file-{i}"])], cost=base))
            for s, need in remaining.items():
                if size < need:
                    rows[str(s)][name] = penalty
                elif i < q:
                    rows[str(s)][name] = size * s[i] // n
        if i < q:
            remaining = {s: size * (n - s[i]) // n for s, size in remaining.items()}
    return _records(q + 1), checks, Overruns(q + 1, rows)


def main():
    for k in (1, 2, 3, 4, 8):
        cost, names, _ = plan(*menu_family(8), k)
        print("Two records,", k, "positive bands, cost", cost, "retain", len(names))
    for shared in (True, False):
        cost, names, _ = plan(*routing(), 2, shared=shared)
        print("Routing, shared", shared, "cost", cost, "retain", len(names))
    q, k = 2, 2
    for n in (2, 3, 4, 10, 100, 10_000):
        exact = q + 1 + n**q
        coarse = q + 1 + n**q * grid_factor(q, k, n)
        if n <= 4 and plan(*layered(q, n), k)[0] != coarse:
            raise RuntimeError("Unrestricted search disagrees with the recurrence")
        print(
            "Layered, n",
            n,
            "cost",
            coarse,
            "exact",
            exact,
            "ratio",
            float(coarse / exact),
        )
    print("Limiting ratio", factor(q, k))


if __name__ == "__main__":
    main()
