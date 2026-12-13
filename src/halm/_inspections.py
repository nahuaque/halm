"""Least-cost source inspections using verified, incremental conflict diagnosis."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from fractions import Fraction
from heapq import heappop, heappush
from typing import Literal

from ._assignment import Section
from ._base import ModelError, _check_id
from ._diagnosis import Conflict, Explanation
from ._evidence import Assumption
from ._search import Analysis, Limits, Problem

type _Cost = int | Fraction
type _Status = Literal[
    "optimal",
    "already_feasible",
    "fixed_conflict",
    "uncovered",
    "unpriced",
    "open",
    "incomparable",
    "limited",
    "cancelled",
    "candidate_limit",
]


@dataclass(frozen=True, slots=True)
class Inspection:
    """One check of one or more named assumptions, charged once."""

    name: str
    assumptions: tuple[str, ...]
    cost: _Cost | None

    def __init__(
        self, name: str, assumptions: str | Iterable[str], *, cost: _Cost | None
    ) -> None:
        _check_id(name)
        if isinstance(assumptions, str):
            assumptions = (assumptions,)
        if not isinstance(assumptions, Iterable):
            raise ModelError("Expected assumption names")
        names = tuple(assumptions)
        for key in names:
            _check_id(key)
        if not names or len(set(names)) != len(names):
            raise ModelError("An inspection needs distinct assumption names")
        if cost is not None and (type(cost) not in (int, Fraction) or cost <= 0):
            raise ModelError("Inspection cost must be a positive integer or Fraction")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "assumptions", tuple(sorted(names)))
        object.__setattr__(self, "cost", cost)


@dataclass(frozen=True, slots=True)
class InspectionPlan:
    """A counterfactual witness with the inspected assumptions set aside."""

    inspections: tuple[Inspection, ...]
    cost: _Cost
    relaxed: tuple[Assumption, ...]
    problem: Problem = field(repr=False)
    witness: Section


@dataclass(frozen=True, slots=True)
class InspectionReport:
    """All tied optima and the minimal conflicts encountered during search."""

    analysis_version: str
    status: _Status
    inspections: tuple[Inspection, ...]
    plans: tuple[InspectionPlan, ...]
    conflicts: tuple[Conflict, ...]
    candidates: int
    max_candidates: int
    solves: int
    checks: int
    limits: Limits
    nodes: int
    revisions: int
    flow_calls: int
    flow_searches: int

    @property
    def cost(self) -> _Cost | None:
        return self.plans[0].cost if self.plans else None


def _catalogue(
    problem: Problem, inspections: Iterable[Inspection]
) -> dict[str, Inspection]:
    rules = {rule.name for rule in problem.assumptions}
    catalogue = {}
    for item in inspections:
        if not isinstance(item, Inspection):
            raise ModelError("Expected an Inspection")
        if item.name in catalogue:
            raise ModelError(f"Duplicate inspection {item.name!r}")
        if not rules.issuperset(item.assumptions):
            raise ModelError(f"Unknown assumption in inspection {item.name!r}")
        catalogue[item.name] = item
    return catalogue


def _remaining(limits: Limits, result: Analysis | Explanation) -> Limits:
    """Each solve and its deletion trials draw from the same allowance."""
    return replace(
        limits,
        nodes=limits.nodes - result.nodes,
        revisions=limits.revisions - result.revisions,
        flow_calls=limits.flow_calls - result.flow_calls,
        flow_searches=limits.flow_searches - result.flow_searches,
    )


def _relax(
    original: Problem, actions: tuple[Inspection, ...]
) -> tuple[Problem, tuple[Assumption, ...]]:
    omit = {key for item in actions for key in item.assumptions}
    retained = tuple(r for r in original.assumptions if r.name not in omit)
    relaxed = tuple(r for r in original.assumptions if r.name in omit)
    return replace(original, assumptions=retained), relaxed


def plan_inspections(
    analysis: Analysis,
    inspections: Iterable[Inspection],
    max_candidates: int,
    limits: Limits,
    cancelled: Callable[[], bool] | None,
) -> InspectionReport:
    if type(max_candidates) is not int or max_candidates < 1:
        raise ModelError("max_candidates must be a positive integer")
    if not isinstance(limits, Limits):
        raise ModelError("Expected Limits for inspection planning")
    original = analysis.problem
    catalogue = _catalogue(original, inspections)
    remaining = limits
    candidates = solves = checks = 0
    winners: list[InspectionPlan] = []
    conflicts: list[Conflict] = []
    # Each conflict requires at least one of its listed inspections.
    requirements: list[frozenset[str]] = []

    def finish(status: _Status) -> InspectionReport:
        return InspectionReport(
            analysis.version,
            status,
            tuple(catalogue[k] for k in sorted(catalogue)),
            tuple(winners) if status == "optimal" else (),
            tuple(conflicts),
            candidates,
            max_candidates,
            solves,
            checks,
            limits,
            limits.nodes - remaining.nodes,
            limits.revisions - remaining.revisions,
            limits.flow_calls - remaining.flow_calls,
            limits.flow_searches - remaining.flow_searches,
        )

    if analysis.computation != "complete":
        return finish(analysis.computation)
    if analysis.evidence != "closed":
        return finish(analysis.evidence)
    if analysis.feasibility == "feasible":
        return finish("already_feasible")
    if any(item.cost is None for item in catalogue.values()):
        return finish("unpriced")

    queue: list[tuple[_Cost, tuple[str, ...]]] = [(0, ())]
    seen: set[tuple[str, ...]] = {()}
    while queue and (not winners or queue[0][0] <= winners[0].cost):
        if cancelled is not None and cancelled():
            return finish("cancelled")
        if candidates == max_candidates:
            return finish("candidate_limit")
        cost, chosen = heappop(queue)
        candidates += 1
        missed = next((r for r in requirements if r.isdisjoint(chosen)), None)
        if missed is None:
            # The empty candidate already has a verified solve. A candidate
            # covering all known conflicts can still expose a new one.
            trial = analysis
            if chosen:
                actions = tuple(catalogue[name] for name in chosen)
                residual, relaxed = _relax(original, actions)
                trial = residual.solve(
                    project=(),
                    limits=remaining,
                    cancelled=cancelled,
                    backend=analysis.backend,
                )
                solves += 1
                remaining = _remaining(remaining, trial)
                if trial.computation != "complete":
                    return finish(trial.computation)
                if trial.feasibility == "feasible":
                    witness = trial.witnesses[0]
                    if not residual.verify(witness):
                        raise RuntimeError("Invalid inspection witness")
                    winners.append(
                        InspectionPlan(actions, cost, relaxed, residual, witness)
                    )
                    continue

            diagnosis = trial.explain(limits=remaining, cancelled=cancelled)
            remaining = _remaining(remaining, diagnosis)
            checks += diagnosis.checks
            if diagnosis.computation != "complete":
                return finish(diagnosis.computation)
            if not diagnosis.conflicts or any(
                c.minimal is not True for c in diagnosis.conflicts
            ):
                raise RuntimeError("Expected a verified minimal conflict")
            conflicts.extend(diagnosis.conflicts)
            if any(not c.assumptions for c in diagnosis.conflicts):
                return finish("fixed_conflict")
            for conflict in diagnosis.conflicts:
                rules = {r.name for r in conflict.assumptions}
                options = frozenset(
                    item.name
                    for item in catalogue.values()
                    if not rules.isdisjoint(item.assumptions)
                )
                if not options:
                    return finish("uncovered")
                requirements.append(options)
            missed = requirements[-1]

        # Every feasible extension must inspect a member of this conflict.
        # Positive costs rule out supersets once the optimum has been reached.
        if winners:
            continue
        for name in sorted(missed):
            if cancelled is not None and cancelled():
                return finish("cancelled")
            extension = tuple(sorted((*chosen, name)))
            if extension not in seen:
                seen.add(extension)
                price = catalogue[name].cost
                assert price is not None
                heappush(queue, (cost + price, extension))

    return finish("optimal" if winners else "uncovered")
