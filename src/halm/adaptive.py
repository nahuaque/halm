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

__all__ = ["Check", "Plan", "Policy", "Reply", "plan_allocation"]

type _Cost = int | Fraction
type _IDs = frozenset[str]
type _State = tuple[_IDs, _IDs]  # remaining cases, verified resource IDs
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
    solved: dict[_State, _Frontier[Policy]],
    budget: Budget,
) -> _Frontier[Policy]:
    # Every edge loses a case or adds at least one verified ID.
    order = sorted(graph, key=lambda s: len(s[0]) - len(s[1]))
    prices: dict[_State, _Cost] = dict.fromkeys(solved, 0)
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
    for state in order:
        if state in viable:
            solved[state] = _combine(viable[state], solved, ceilings[state], budget)
    return solved[root]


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


def plan_allocation(
    allocation: Allocation,
    checks: Iterable[Check],
    *,
    cases: Iterable[str] = ("default",),
    verified: Iterable[str] = (),
    max_work: int = 1_000_000,
    cancelled: Callable[[], bool] | None = None,
) -> Plan:
    """Minimize worst path cost, then distinct checks across the entire policy.

    Use a closed integer allocation with unit capacities and no fixed arcs.
    Only verified resources and those named by observed replies may be used.
    Within each case every combination of its allowed replies must be possible.
    Interrupted searches withhold the policy and both menu lists.
    """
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
    budget = Budget(max_work, cancelled)
    solved: dict[_State, _Frontier[Policy]] = {}
    graph: dict[_State, list[_Move]] = {}
    pending = [root]
    try:
        # Keep the actual IDs for leaf witnesses, even for equal matching ranks.
        while pending:
            state = pending.pop()
            if state in graph or state in solved:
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
                leaf = Policy(None, MappingProxyType({}), MappingProxyType(witness))
                solved[state] = {frozenset(): (0, leaf)}
                continue
            # A new capacity can increase this maximum flow exactly when
            # its vertex is reachable from the source in the residual graph.
            useful = {name for name in resources - known if name in cut}
            graph[state] = _moves(state, menu, useful, budget)
            for _, children in graph[state]:
                pending.extend(children.values())
        choices = _solve(root, graph, solved, budget)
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
            len(graph.keys() | solved.keys()),
            budget.searches,
        )

    states = len(graph.keys() | solved.keys())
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
