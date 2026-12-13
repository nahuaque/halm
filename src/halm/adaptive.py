"""Minimum-cost adaptive checks for allocations with verifiable unit resources."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from fractions import Fraction
from types import MappingProxyType
from typing import Literal

from ._base import ModelError, _check_id
from ._network import Budget, Network, Stopped
from .flow import Allocation, Arc, Quantity

__all__ = [
    "Check",
    "Overruns",
    "Plan",
    "Policy",
    "PolicyAudit",
    "Reply",
    "audit_policy",
    "plan_allocation",
]

type _Cost = int | Fraction
type _IDs = frozenset[str]
type _State = tuple[_IDs, _IDs]  # remaining cases, verified resource IDs
type _Path = tuple[tuple[str, str], ...]
type _Move = tuple[Check, dict[str, _State]]
type _Frontier[T] = dict[_IDs, tuple[_Cost, T]]


def _ids(values: Iterable[str]) -> _IDs:
    if isinstance(values, (str, bytes)) or not isinstance(values, Iterable):
        raise ModelError("Pass a collection of IDs")
    result: set[str] = set()
    for value in values:
        _check_id(value)
        if value in result:
            raise ModelError(f"Duplicate ID {value!r}")
        result.add(value)
    return frozenset(result)


@dataclass(frozen=True, slots=True)
class Reply:
    """One observable answer. Omit cases to allow the answer in every case."""

    name: str
    resources: _IDs
    cases: _IDs | None

    def __init__(
        self,
        name: str,
        resources: Iterable[str] = (),
        *,
        cases: Iterable[str] | None = None,
    ) -> None:
        _check_id(name)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "resources", _ids(resources))
        object.__setattr__(self, "cases", None if cases is None else _ids(cases))
        if self.cases == frozenset():
            raise ModelError("A reply needs at least one possible case")


@dataclass(frozen=True, slots=True)
class Check:
    """Pay once to obtain exactly one of the named replies."""

    name: str
    replies: tuple[Reply, ...]
    cost: _Cost

    def __init__(self, name: str, replies: Iterable[Reply], *, cost: _Cost) -> None:
        _check_id(name)
        if type(cost) not in (int, Fraction) or cost <= 0:
            raise ModelError("Check cost must be a positive integer or Fraction")
        if not isinstance(replies, Iterable):
            raise ModelError("Expected replies")
        by_name: dict[str, Reply] = {}
        for reply in replies:
            if not isinstance(reply, Reply) or reply.name in by_name:
                raise ModelError("Expected replies with distinct names")
            by_name[reply.name] = reply
        if not by_name:
            raise ModelError("A check needs at least one reply")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "replies", tuple(by_name[k] for k in sorted(by_name)))
        object.__setattr__(self, "cost", cost)


@dataclass(frozen=True, slots=True)
class Overruns:
    """At most limit checks incur their case-specific extra cost on a path."""

    limit: int
    by_case: Mapping[str, Mapping[str, _Cost]]

    def __init__(self, limit: int, by_case: Mapping[str, Mapping[str, _Cost]]) -> None:
        if type(limit) is not int or limit < 0:
            raise ModelError("Expected a nonnegative integer overrun limit")
        if not isinstance(by_case, Mapping) or not by_case:
            raise ModelError("Supply extra costs by case and check")
        rows: dict[str, Mapping[str, _Cost]] = {}
        for case, prices in by_case.items():
            _check_id(case)
            if not isinstance(prices, Mapping):
                raise ModelError("Supply extra costs by check")
            for name, price in prices.items():
                _check_id(name)
                if type(price) not in (int, Fraction) or price < 0:
                    raise ModelError("Use nonnegative integer or Fraction extra costs")
            rows[case] = MappingProxyType(dict(prices))
        object.__setattr__(self, "limit", limit)
        object.__setattr__(self, "by_case", MappingProxyType(rows))

    def _effective_limit(self, demand: int) -> int:
        # A check cannot repeat. Each step adds rank or rules out a case,
        # and a delay on a zero surcharge has no effect.
        return min(
            self.limit,
            demand + len(self.by_case) - 1,
            max(
                sum(price > 0 for price in row.values())
                for row in self.by_case.values()
            ),
        )


@dataclass(frozen=True, slots=True)
class Policy:
    """Follow branches by reply name until a leaf supplies a sparse allocation."""

    check: str | None
    branches: Mapping[str, Policy] = field(repr=False)
    witness: Mapping[Arc, Quantity] | None


@dataclass(frozen=True, slots=True)
class Plan:
    """One smallest menu attaining the minimum worst cost, if proved."""

    status: Literal["optimal", "impossible", "limited", "cancelled"]
    cost: _Cost | None
    retained: tuple[str, ...]
    omitted: tuple[str, ...]
    policy: Policy | None
    states: int
    work: int


@dataclass(frozen=True, slots=True)
class PolicyAudit:
    """Repriced policy and one worst path. Verification does not prove optimality."""

    status: Literal["verified", "limited", "cancelled"]
    cost: _Cost | None
    case: str | None
    path: _Path
    delayed: tuple[str, ...]
    retained: tuple[str, ...]
    work: int


def _offer[T](
    frontier: _Frontier[T], used: _IDs, cost: _Cost, value: T, budget: Budget
) -> None:
    # Counting checks locally loses sharing between different branches.
    dominated = []
    for other, (price, _) in frontier.items():
        budget.start()
        if other <= used and price <= cost:
            return
        if used <= other and cost <= price:
            dominated.append(other)
    for other in dominated:
        del frontier[other]
    frontier[used] = cost, value


def _combine(
    moves: list[_Move],
    solved: Mapping[_State, _Frontier[Policy]],
    ceiling: _Cost,
    budget: Budget,
) -> _Frontier[Policy]:
    best: _Frontier[Policy] = {}
    for check, successors in moves:
        partial: _Frontier[dict[str, Policy]] = {frozenset([check.name]): (0, {})}
        for label, state in successors.items():
            merged: _Frontier[dict[str, Policy]] = {}
            for used, (worst, branches) in partial.items():
                for required, (cost, child) in solved[state].items():
                    budget.start()
                    if check.cost + cost > ceiling:
                        continue
                    _offer(
                        merged,
                        used | required,
                        max(worst, cost),
                        {**branches, label: child},
                        budget,
                    )
            partial = merged
            if not partial:
                break
        for used, (worst, branches) in partial.items():
            policy = Policy(check.name, MappingProxyType(branches), None)
            _offer(best, used, check.cost + worst, policy, budget)
    return best


def _solve(
    root: _State,
    graph: Mapping[_State, list[_Move]],
    leaves: Mapping[_State, Policy],
    budget: Budget,
) -> _Frontier[Policy]:
    # Every edge loses a case or adds at least one verified ID.
    order = sorted(graph, key=lambda s: len(s[0]) - len(s[1]))
    prices: dict[_State, _Cost] = dict.fromkeys(leaves, 0)
    for state in order:
        for check, replies in graph[state]:
            budget.start()
            if all(child in prices for child in replies.values()):
                cost = check.cost + max(prices[child] for child in replies.values())
                prices[state] = min(prices.get(state, cost), cost)
    if root not in prices:
        return {}

    # A branch can use the slack left by a costlier sibling. Pass down the
    # largest possible allowance at each state before building any menus.
    ceilings = {root: prices[root]}
    viable: dict[_State, list[_Move]] = {}
    for state in reversed(order):
        if state not in ceilings:
            continue
        viable[state] = []
        for check, replies in graph[state]:
            budget.start()
            left = ceilings[state] - check.cost
            if all(t in prices and prices[t] <= left for t in replies.values()):
                viable[state].append((check, replies))
                for t in replies.values():
                    ceilings[t] = max(left, ceilings.get(t, left))
    solved: dict[_State, _Frontier[Policy]] = {
        state: {frozenset(): (0, leaf)} for state, leaf in leaves.items()
    }
    for state in order:
        if state in viable:
            solved[state] = _combine(viable[state], solved, ceilings[state], budget)
    return solved[root]


# A table has one row per root case and columns for 0..limit delays.
# Impossible cases stay zero. All entries belong to one policy.
type _Table = tuple[_Cost, ...]
type _Profiles[T] = dict[tuple[_IDs, _Table], T]


def _keep[T](
    profiles: _Profiles[T], used: _IDs, table: _Table, value: T, budget: Budget
) -> None:
    dominated = []
    for other, prices in profiles:
        budget.start()
        if other <= used and all(x <= y for x, y in zip(prices, table, strict=True)):
            return
        if used <= other and all(x <= y for x, y in zip(table, prices, strict=True)):
            dominated.append((other, prices))
    for key in dominated:
        del profiles[key]
    profiles[used, table] = value


def _robust(
    root: _State,
    graph: Mapping[_State, list[_Move]],
    leaves: Mapping[_State, Policy],
    overruns: Overruns,
    limit: int,
    budget: Budget,
) -> _Frontier[Policy]:
    width = limit + 1
    cases = sorted(root[0])
    zero: _Table = (0,) * (len(cases) * width)
    solved: dict[_State, _Profiles[Policy]] = {
        state: {(frozenset(), zero): leaf} for state, leaf in leaves.items()
    }
    for state in sorted(graph, key=lambda s: len(s[0]) - len(s[1])):
        best: _Profiles[Policy] = {}
        for check, replies in graph[state]:
            budget.start()
            partial: _Profiles[dict[str, Policy]] = {
                (frozenset([check.name]), zero): {}
            }
            for label, child in replies.items():
                merged: _Profiles[dict[str, Policy]] = {}
                for (required, suffix), policy in solved[child].items():
                    # The adversary can spend one overrun here or save it.
                    # Only cases compatible with this reply pay for this branch.
                    branch: list[_Cost] = list(zero)
                    for i, case in enumerate(cases):
                        if case not in child[0]:
                            continue
                        extra = overruns.by_case[case].get(check.name, 0)
                        start = i * width
                        branch[start] = check.cost + suffix[start]
                        for j in range(start + 1, start + width):
                            budget.start()
                            branch[j] = check.cost + max(
                                suffix[j], extra + suffix[j - 1]
                            )
                    for (used, table), children in partial.items():
                        budget.start()
                        prices = tuple(map(max, table, branch))
                        _keep(
                            merged,
                            used | required,
                            prices,
                            {**children, label: policy},
                            budget,
                        )
                partial = merged
                if not partial:
                    break
            for (used, table), children in partial.items():
                node = Policy(check.name, MappingProxyType(children), None)
                _keep(best, used, table, node, budget)
        solved[state] = best

    # Collapse to one price per menu only after there is no prefix left.
    choices: _Frontier[Policy] = {}
    for (used, table), policy in solved[root].items():
        budget.start()
        cost = max(table[width - 1 :: width])
        if used not in choices or cost < choices[used][0]:
            choices[used] = cost, policy
    return choices


def _catalogue(
    checks: Iterable[Check], cases: _IDs, resources: _IDs
) -> tuple[Check, ...]:
    if not isinstance(checks, Iterable) or isinstance(checks, (str, bytes)):
        raise ModelError("Pass a collection of checks")
    by_name: dict[str, Check] = {}
    for check in checks:
        if not isinstance(check, Check) or check.name in by_name:
            raise ModelError("Expected checks with distinct names")
        covered: set[str] = set()
        for reply in check.replies:
            if not reply.resources <= resources:
                raise ModelError(f"Unknown resource in check {check.name!r}")
            covered.update(cases if reply.cases is None else reply.cases)
        if covered != cases:
            raise ModelError(
                f"Replies must cover exactly the cases in check {check.name!r}"
            )
        by_name[check.name] = check
    return tuple(by_name[key] for key in sorted(by_name))


def _moves(
    state: _State, checks: tuple[Check, ...], useful: set[str], budget: Budget
) -> list[_Move]:
    cases, verified = state
    moves = []
    for check in checks:
        successors = {}
        for reply in check.replies:
            budget.start()
            left = cases if reply.cases is None else cases & reply.cases
            if not left:
                continue
            if left == cases and useful.isdisjoint(reply.resources):
                # The adversary can leave both the cases and the matching
                # span unchanged. This also excludes every previous check.
                break
            successors[reply.name] = left, verified | reply.resources
        else:
            moves.append((check, successors))
    return moves


def _inputs(
    allocation: Allocation,
    checks: Iterable[Check],
    cases: Iterable[str],
    verified: Iterable[str],
    overruns: Overruns | None,
    max_work: int,
) -> tuple[dict[str, Quantity], _State, tuple[Check, ...]]:
    if (
        not isinstance(allocation, Allocation)
        or allocation.mode != "integer"
        or allocation.fixed
    ):
        raise ModelError("Expected an integer allocation without fixed arcs")
    if any(item.status != "closed" for item in allocation.evidence):
        raise ModelError("Allocation evidence must be closed")
    if any(amount != 1 for amount in allocation.capacities.values()):
        raise ModelError("Expected unit capacities")
    demands: dict[str, Quantity] = {}
    for name, amount in allocation.demands.items():
        if amount is None:
            raise ModelError("Demand must be known")
        demands[name] = amount
    if type(max_work) is not int or max_work < 0:
        raise ModelError("Expected a nonnegative integer work limit")
    resources = frozenset(allocation.capacities)
    root = _ids(cases), _ids(verified)
    if not root[0] or not root[1] <= resources:
        raise ModelError("Expected nonempty cases and known verified resources")
    menu = _catalogue(checks, root[0], resources)
    if overruns is not None:
        if not isinstance(overruns, Overruns) or overruns.by_case.keys() != root[0]:
            raise ModelError("Supply overrun rows for exactly the declared cases")
        names = {check.name for check in menu}
        if any(not row.keys() <= names for row in overruns.by_case.values()):
            raise ModelError("Unknown check in overrun costs")
    return demands, root, menu


def plan_allocation(
    allocation: Allocation,
    checks: Iterable[Check],
    *,
    cases: Iterable[str] = ("default",),
    verified: Iterable[str] = (),
    overruns: Overruns | None = None,
    max_work: int = 1_000_000,
    cancelled: Callable[[], bool] | None = None,
) -> Plan:
    """Minimize worst path cost, then distinct checks across the entire policy.

    Use a closed integer allocation with unit capacities and no fixed arcs.
    Only verified resources and those named by observed replies may be used.
    Within each case every combination of its allowed replies must be possible.
    Optional overruns share one limit across a path. Only replies inform decisions.
    Interrupted searches withhold the policy and both menu lists.
    """
    demands, root, menu = _inputs(
        allocation, checks, cases, verified, overruns, max_work
    )
    resources = frozenset(allocation.capacities)
    budget = Budget(max_work, cancelled)
    leaves: dict[_State, Policy] = {}
    graph: dict[_State, list[_Move]] = {}
    pending = [root]
    try:
        # Keep the actual IDs for leaf witnesses, even for equal matching ranks.
        while pending:
            state = pending.pop()
            if state in graph or state in leaves:
                continue
            budget.start()
            known = state[1]
            capacities: dict[str, Quantity] = {
                name: int(name in known) for name in allocation.capacities
            }
            network = Network(demands, capacities, allocation.eligible, budget)
            cut = network.fill() if demands else None
            if cut is None:
                witness = {
                    arc: network.quantity(arc)
                    for arc in allocation.eligible
                    if network.quantity(arc)
                }
                leaves[state] = Policy(
                    None, MappingProxyType({}), MappingProxyType(witness)
                )
                continue
            # A new capacity can increase this maximum flow exactly when
            # its vertex is reachable from the source in the residual graph.
            useful = {name for name in resources - known if name in cut}
            graph[state] = _moves(state, menu, useful, budget)
            for _, children in graph[state]:
                pending.extend(children.values())
        limit = overruns._effective_limit(int(sum(demands.values()))) if overruns else 0
        if overruns is None or limit == 0 or root in leaves:
            choices = _solve(root, graph, leaves, budget)
        else:
            choices = _robust(root, graph, leaves, overruns, limit, budget)
        budget.poll()
    except Stopped:
        status: Literal["limited", "cancelled"] = (
            "cancelled" if budget.status == "cancelled" else "limited"
        )
        return Plan(
            status,
            None,
            (),
            (),
            None,
            len(graph) + len(leaves),
            budget.searches,
        )

    states = len(graph) + len(leaves)
    if not choices:
        return Plan("impossible", None, (), (), None, states, budget.searches)
    used, (price, policy) = min(
        choices.items(),
        key=lambda item: (item[1][0], len(item[0]), sorted(item[0])),
    )
    omitted = tuple(check.name for check in menu if check.name not in used)
    return Plan(
        "optimal",
        price,
        tuple(sorted(used)),
        omitted,
        policy,
        states,
        budget.searches,
    )


def audit_policy(
    allocation: Allocation,
    checks: Iterable[Check],
    policy: Policy,
    *,
    cases: Iterable[str] = ("default",),
    verified: Iterable[str] = (),
    overruns: Overruns | None = None,
    max_work: int = 1_000_000,
    cancelled: Callable[[], bool] | None = None,
) -> PolicyAudit:
    """Verify all reachable branches and price the worst path without planning.

    Raise ModelError on an invalid policy. A stopped audit withholds all results.
    """
    _, root, menu = _inputs(allocation, checks, cases, verified, overruns, max_work)
    catalogue = {c.name: c for c in menu}
    budget = Budget(max_work, cancelled)
    worst: _Cost | None = None
    worst_case: str | None = None
    worst_path: _Path = ()
    delayed: tuple[str, ...] = ()
    retained: set[str] = set()
    pending: list[tuple[Policy, _IDs, _IDs, _Path]] = [(policy, *root, worst_path)]
    try:
        while pending:
            budget.start()
            node, surviving, known, path = pending.pop()
            if not isinstance(node, Policy) or not isinstance(node.branches, Mapping):
                raise ModelError("Expected a policy node")
            if node.check is None:
                if (
                    node.branches
                    or node.witness is None
                    or not allocation.verify(node.witness)
                ):
                    raise ModelError("Invalid allocation leaf")
                if any(r not in known and n for (_, r), n in node.witness.items()):
                    raise ModelError("Allocation uses unverified evidence")
                names = [name for name, _ in path]
                base = sum(catalogue[name].cost for name in names)
                for case in sorted(surviving):
                    budget.start()
                    cost = base
                    charged: tuple[str, ...] = ()
                    if overruns is not None:
                        row = overruns.by_case[case]
                        risks = [name for name in names if row.get(name, 0)]
                        risks.sort(key=lambda name: (-row[name], name))
                        charged = tuple(risks[: overruns.limit])
                        cost += sum(row[name] for name in charged)
                    if worst is None or cost > worst:
                        worst, worst_case, worst_path, delayed = (
                            cost,
                            case,
                            path,
                            charged,
                        )
                continue

            _check_id(node.check)
            if node.witness is not None or node.check not in catalogue:
                raise ModelError("Invalid policy check")
            if any(name == node.check for name, _ in path):
                raise ModelError("Policy repeats a check")
            retained.add(node.check)
            labels = set()
            for reply in reversed(catalogue[node.check].replies):
                budget.start()
                left = surviving if reply.cases is None else surviving & reply.cases
                if left:
                    labels.add(reply.name)
                    if reply.name not in node.branches:
                        raise ModelError("Policy omits a reachable reply")
                    pending.append(
                        (
                            node.branches[reply.name],
                            left,
                            known | reply.resources,
                            (*path, (node.check, reply.name)),
                        )
                    )
            if node.branches.keys() != labels:
                raise ModelError("Policy includes an unreachable reply")
        budget.poll()
    except Stopped:
        status: Literal["limited", "cancelled"] = (
            "cancelled" if budget.status == "cancelled" else "limited"
        )
        return PolicyAudit(status, None, None, (), (), (), budget.searches)
    return PolicyAudit(
        "verified",
        worst,
        worst_case,
        worst_path,
        delayed,
        tuple(sorted(retained)),
        budget.searches,
    )
