"""Explanations and deletion checks for finite conflicts."""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass

from ._allocation import BoundCut
from ._assignment import Comparison, Section
from ._evidence import Assumption, Coverage
from ._search import (
    Analysis,
    Limits,
    _Budget,
    _components,
    _Computation,
    _restrict,
    _solve_component,
)


@dataclass(frozen=True, slots=True)
class Conflict:
    """These assumptions suffice for infeasibility with the fixed model and pins."""

    cells: tuple[str, ...]
    assumptions: tuple[Assumption, ...]
    minimal: bool | None


@dataclass(frozen=True, slots=True)
class Explanation:
    """Search findings and the work spent on conflict reduction alone."""

    gaps: tuple[Coverage, ...]
    mismatches: tuple[Comparison, ...]
    witnesses: tuple[Section, ...]
    sources: tuple[str, ...]
    conflicts: tuple[Conflict, ...]
    computation: _Computation
    checks: int
    nodes: int
    revisions: int
    limits: Limits
    cuts: tuple[BoundCut, ...]
    missing: tuple[str, ...]
    flow_calls: int
    flow_searches: int


def explain(
    analysis: Analysis, limits: Limits, cancelled: Callable[[], bool] | None
) -> Explanation:
    problem = analysis.problem
    model = problem.model
    pinned = problem._pinned()
    by_cell: dict[str, list[Assumption]] = defaultdict(list)
    for rule in problem.assumptions:
        by_cell[rule.cell].append(rule)
    work = _Budget(limits, cancelled)
    conflicts = []
    checks = 0
    for result, (part, blocks) in zip(
        analysis.components, _components(problem), strict=True
    ):
        if result.feasibility != "infeasible":
            continue
        core = {r.name: r for c in part for r in by_cell.get(c, ())}
        minimal: bool | None = True
        for name in sorted(core):
            if work.status != "complete":
                minimal = None
                break
            domains = {c: pinned[c] for c in part}
            _restrict(domains, (r for key, r in core.items() if key != name))
            # Only this component matters. An independent conflict must not
            # make the removed assumption look redundant.
            trial = _solve_component(model, part, domains, set(), work, blocks=blocks)
            if trial.feasibility == "undetermined":
                minimal = None
                break
            checks += 1
            if trial.feasibility == "infeasible":
                del core[name]
            # Otherwise the witness still works after any later relaxations.
        conflicts.append(
            Conflict(result.cells, tuple(core[k] for k in sorted(core)), minimal)
        )

    coverage = tuple(item for part in analysis.components for item in part.coverage)
    sources = {item.source for item in coverage if item.status == "closed"}
    for obs in problem.observed.observations:
        sources.update(obs.sources)
        sources.update(model.sources.get((obs.cell, obs.value), ()))
    for witness in analysis.witnesses:
        for item in witness.values.items():
            sources.update(model.sources.get(item, ()))
    for rule in problem.assumptions:
        sources.update(rule.sources)
    return Explanation(
        gaps=tuple(item for item in coverage if item.status != "closed"),
        mismatches=model.check(problem.observed).mismatches,
        witnesses=analysis.witnesses,
        sources=tuple(sorted(sources)),
        conflicts=tuple(conflicts),
        computation=work.status,
        checks=checks,
        nodes=work.nodes,
        revisions=work.revisions,
        limits=limits,
        cuts=tuple(cut for part in analysis.components for cut in part.cuts),
        missing=tuple(c for part in analysis.components for c in part.missing),
        flow_calls=work.flow_calls,
        flow_searches=work.flow_searches,
    )
