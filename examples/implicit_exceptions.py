"""Plan under bounded cap exceptions without expanding the hidden cases.

Research solver for small allocation catalogues. Run
PYTHONPATH=src python3 -m examples.implicit_exceptions. See docs/implicit-exceptions.md.
"""

from dataclasses import dataclass
from fractions import Fraction
from math import inf
from types import MappingProxyType

from examples.cap_exceptions import _increases, replay
from examples.charge_bands import Node, _partitions
from examples.source_budgets import MODES, Offer, receipts
from halm._network import Budget, Network, Stopped
from halm.adaptive import Policy, _inputs

type Cost = int | Fraction
# Original case, delays spent, breaches spent, largest relative prefix price.
type Profile = tuple[tuple[str, int, int, Cost], ...]
type State = tuple[frozenset[str], Profile]


@dataclass(frozen=True)
class Result:
    """Completed offers or an empty tuple, with search counters in either case."""

    status: str
    offers: tuple[Offer, ...]
    states: int
    work: int
    peak_entries: int

    @property
    def best(self) -> Offer | None:
        return self.offers[0] if self.offers else None


def _caps(risk, increases, budget):
    """Match the nominal and raised endpoints of the HL23 maximal subsets."""
    limit = min(budget, risk.limit)
    caps = {}
    for case, row in risk.by_case.items():
        changes = increases[case]
        # If every positive increase fits, the only maximal subset includes
        # them all. Its raised caps alone suffice, even for exact replay.
        fold = sum(d > 0 for d in changes.values()) <= limit
        bounds = {}
        for name in sorted(row.keys() | changes.keys()):
            base = row.get(name, 0)
            high = base + (changes.get(name, 0) if limit else 0)
            bounds[name] = (high if fold else base, high)
        caps[case] = bounds
    return caps


def _advance(rows, low, high, *, hidden, work):
    """Price a positive band (low, high], or add zero too for hidden costs."""
    prices = {}
    for case, delays, breaches, paid, cap, raised in rows:
        work.start()
        if hidden:
            prices[case, delays, breaches] = max(
                prices.get((case, delays, breaches), -inf), paid
            )
        # The same signal may leave BOTH breach counts possible.
        if cap > low:
            key = case, delays + 1, breaches
            prices[key] = max(prices.get(key, -inf), paid + min(cap, high))
        if min(raised, high) > max(cap, low):
            key = case, delays + 1, breaches + 1
            prices[key] = max(prices.get(key, -inf), paid + min(raised, high))
    return prices


def _edge(known, base, prices) -> tuple[Cost, State]:
    # Future decisions are invariant under a common translation. A reply
    # eliminating the most expensive case can make the shift negative.
    shift = max(prices.values())
    profile = tuple((*key, paid - shift) for key, paid in sorted(prices.items()))
    return base + shift, (known, profile)


def _allocation(model, demands, ids, work):
    """Return a verified witness or the IDs that can increase matching rank."""
    capacities = {u: int(u in ids) for u in model.capacities}
    network = Network(demands, capacities, model.eligible, work)
    cut = network.fill() if demands else None
    if cut is not None:
        return None, cut.intersection(model.capacities) - ids
    witness = {
        arc: network.quantity(arc) for arc in model.eligible if network.quantity(arc)
    }
    return witness, None


def _moves(state, useful, checks, caps, limit, budget, mode, k, fixed, work):
    known, profile = state
    for check in checks:
        work.start()
        # The observed reply of an earlier check would preserve all rows
        # and add no rank. Zero is always possible, so drop such moves.
        replies = []
        for reply in check.replies:
            possible = []
            for case, delays, breaches, paid in profile:
                work.start()
                if reply.cases is not None and case not in reply.cases:
                    continue
                cap, raised = caps[case].get(check.name, (0, 0))
                if delays >= limit:
                    cap = raised = 0
                elif breaches >= budget:
                    raised = cap
                possible.append((case, delays, breaches, paid, cap, raised))
            if len(possible) == len(profile) and useful.isdisjoint(reply.resources):
                break
            if possible:
                replies.append((reply.name, known | reply.resources, possible))
        else:
            # Adaptive cuts are selected BEFORE seeing the current reply.
            grids = (fixed,)
            if mode == "adaptive":
                grids = _partitions(
                    (x for _, _, rows in replies for row in rows for x in row[-2:]), k
                )
            for cuts in grids:
                children = {}
                for label, ids, rows in replies:
                    if mode == "hidden":
                        prices = _advance(rows, 0, inf, hidden=True, work=work)
                    else:
                        prices = {r[:3]: r[3] for r in rows}
                    children[label, 0] = _edge(ids, check.cost, prices)
                    if mode == "hidden":
                        continue
                    if mode == "exact":
                        ends = sorted({x for row in rows for x in row[-2:] if x})
                    else:
                        ends = (*cuts, inf)
                    low = 0
                    for band, high in enumerate(ends, 1):
                        prices = _advance(rows, low, high, hidden=False, work=work)
                        if prices:
                            signal = high if mode == "exact" else band
                            children[label, signal] = _edge(ids, check.cost, prices)
                        low = high
                yield check.name, cuts, children


def _node(banded, name, cuts, children, witness=None):
    if banded:
        return Node(name, cuts, children, witness)
    zero = {label: child for (label, x), child in children.items() if not x}
    positive = {key: child for key, child in children.items() if key[1]}
    if witness is not None:
        witness = MappingProxyType(witness)
    return Policy(name, MappingProxyType(zero), witness, MappingProxyType(positive))


def _insert(groups, used, cost, value, work):
    """Keep cost/subset minima. Equal-size sets only compete by identity."""
    work.start()
    size = len(used)
    peers = groups.setdefault(size, {})
    if used in peers and peers[used][0] <= cost:
        return
    for n, group in groups.items():
        if n < size:
            for names, (price, _) in group.items():
                work.start()
                if price <= cost and names < used:
                    return
    for n, group in groups.items():
        if n > size:
            for names in list(group):
                work.start()
                if cost <= group[names][0] and names > used:
                    del group[names]
    peers[used] = cost, value


def _items(groups):
    for group in groups.values():
        yield from group.items()


def _menus(moves, solved, ceiling, room, banded, work):
    """Include alternatives with slack so siblings can share source names."""
    choices = {}
    for name, cuts, children in moves:
        partial = {1: {frozenset([name]): (-inf, {})}}
        for signal, (delta, child) in children.items():
            merged = {}
            for used, (worst, branches) in _items(partial):
                for required, (cost, tree) in _items(solved[child]):
                    work.start()
                    names = used | required
                    if delta + cost <= ceiling and len(names) <= room:
                        _insert(
                            merged,
                            names,
                            max(worst, delta + cost),
                            {**branches, signal: tree},
                            work,
                        )
            partial = merged
            if not partial:
                break
        for used, (cost, branches) in _items(partial):
            _insert(choices, used, cost, _node(banded, name, cuts, branches), work)
    return choices


def _optimize(root: State, graph, leaves, banded, full, work):
    """Price the DAG, propagate branch allowances, then minimize menu unions."""
    # Each edge increases the verified set or strictly reduces the case set.
    order = sorted(graph, key=lambda s: (len(s[0]), -len({r[0] for r in s[1]})))
    prices = dict.fromkeys(leaves, 0)
    # One feasible menu per state gives an upper bound on the number of
    # names needed at the optimal root price. This need not be minimal.
    greedy = dict.fromkeys(leaves, frozenset())
    for state in reversed(order):
        best = inf
        for name, _, edges in graph[state]:
            work.start()
            cost = max(d + prices[t] for d, t in edges.values())
            if cost < inf and cost <= best:
                used = frozenset([name]).union(*(greedy[t] for _, t in edges.values()))
                if cost < best or len(used) < len(greedy[state]):
                    greedy[state] = used
                best = cost
        prices[state] = best
    if prices[root] == inf:
        return {}

    ceilings = {root: inf if full else prices[root]}
    bound = inf if full else len(greedy[root])
    depth = {root: 0}
    for state in order:
        if state not in ceilings:
            continue
        viable = []
        for move in graph[state]:
            work.start()
            edges = move[2].values()
            if all(
                prices[t] < inf and d + prices[t] <= ceilings[state] for d, t in edges
            ):
                viable.append(move)
                for d, t in edges:
                    ceilings[t] = max(ceilings.get(t, -inf), ceilings[state] - d)
                    depth[t] = min(depth.get(t, inf), depth[state] + 1)
        graph[state] = viable
    solved = {
        state: {0: {frozenset(): (0, _node(banded, None, (), {}, witness))}}
        for state, witness in leaves.items()
        if state in ceilings
    }
    for state in reversed(order):
        if state in ceilings:
            # Earlier names on this path cannot recur in any descendant.
            solved[state] = _menus(
                graph[state],
                solved,
                ceilings[state],
                bound - depth[state],
                banded,
                work,
            )
    return solved[root]


def solve(
    model,
    checks,
    risk,
    increases,
    budget,
    *,
    mode="exact",
    k=2,
    verified=(),
    full=False,
    max_work=1_000_000,
    cancelled=None,
) -> Result:
    """Minimize worst cost, then retained count and names.

    The mode selects feedback independently of risk.observable. With full=True
    return all menus undominated by a subset with equal or lower price.
    A cancelled or limited search withholds all offers, even for shared grids.
    """
    if mode not in MODES or type(k) is not int or k < 1:
        raise ValueError("Use a known feedback mode and a positive band count")
    demands, (_, known, _), checks = _inputs(
        model, checks, risk.by_case, verified, risk, max_work
    )
    increases = _increases(checks, risk, increases, budget)
    work = Budget(max_work, cancelled)
    states = peak = 0
    root = known, tuple((s, 0, 0, 0) for s in sorted(risk.by_case))
    banded = mode in ("flag", "adaptive", "shared")
    allocations = {}
    choices = {}
    try:
        work.poll()
        caps = _caps(risk, increases, budget)
        grids = ((),)
        if mode == "shared" and risk.limit:
            grids = _partitions(
                (x for row in caps.values() for pair in row.values() for x in pair), k
            )
        for grid in grids:
            graph, leaves = {}, {}
            pending = [root]
            while pending:
                state = pending.pop()
                if state in graph or state in leaves:
                    continue
                work.start()
                states += 1
                ids, profile = state
                peak = max(peak, len(profile))
                if ids not in allocations:
                    allocations[ids] = _allocation(model, demands, ids, work)
                witness, useful = allocations[ids]
                if witness is not None:
                    leaves[state] = witness
                    continue
                moves = list(
                    _moves(
                        state,
                        useful,
                        checks,
                        caps,
                        risk.limit,
                        budget,
                        mode,
                        k,
                        grid,
                        work,
                    )
                )
                graph[state] = moves
                for _, _, edges in moves:
                    pending.extend(child for _, child in edges.values())

            local = _optimize(root, graph, leaves, banded, full, work)
            for used, (price, policy) in _items(local):
                _insert(choices, used, price, policy, work)
        work.poll()
    except Stopped:
        return Result(work.status, (), states, work.searches, peak)
    offers = [
        Offer(cost, tuple(sorted(names)), tree)
        for names, (cost, tree) in _items(choices)
    ]
    offers.sort(key=lambda o: (o.cost, len(o.retained), o.retained))
    return Result(
        "optimal" if offers else "impossible",
        tuple(offers if full else offers[:1]),
        states,
        work.searches,
        peak,
    )


def main():
    example = receipts()
    changes = {"east": {"invoice": Fraction(1, 10), "B": Fraction(1, 10)}}
    for mode in MODES:
        result = solve(*example, changes, 1, mode=mode)
        if result.status != "optimal":
            raise RuntimeError(result.status)
        check = replay(*example, result.best, changes, 1, mode=mode)
        if check.cost != result.best.cost:
            raise RuntimeError("Independent replay disagrees")
        print(mode, check.cost, result.best.retained, result.states, "states")


if __name__ == "__main__":
    main()
