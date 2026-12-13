"""Explanations and deletion checks for finite conflicts."""

from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass

from ._allocation import BoundCut
from ._assignment import Comparison, Section
from ._evidence import Assumption, Coverage
from ._search import (
    Analysis,
    Limits,
    Problem,
    _Blocks,
    _Budget,
    _components,
    _Computation,
    _Domains,
    _Part,
    _restrict,
    _solve_component,
    _Stopped,
)
from ._sheaf import Sheaf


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


@dataclass(slots=True)
class _ConflictSearch:
    """Test relaxations locally so independent failures cannot mask a witness."""

    model: Sheaf
    part: _Part
    blocks: _Blocks
    pinned: _Domains
    work: _Budget
    checks: int = 0

    def blocked(self, rules: Iterable[Assumption]) -> bool:
        domains = {c: self.pinned[c] for c in self.part}
        _restrict(domains, rules)
        trial = _solve_component(
            self.model, self.part, domains, set(), self.work, blocks=self.blocks
        )
        if self.work.status != "complete":
            raise _Stopped
        if trial.feasibility == "undetermined":
            raise RuntimeError("Conflict search requires closed evidence")
        self.checks += 1
        return trial.feasibility == "infeasible"

    def reduce(self, core: dict[str, Assumption]) -> None:
        """Shrink a proven conflict in place, retaining a proof even on interruption."""
        for name in sorted(core):
            if self.blocked(r for key, r in core.items() if key != name):
                del core[name]
            # Otherwise the witness still works after any later relaxations.

    def all_cores(self, rules: dict[str, Assumption]) -> set[tuple[str, ...]]:
        found = set()
        pending: list[frozenset[str]] = [frozenset()]
        seen = set(pending)
        while pending:
            omitted = pending.pop()
            core = {k: r for k, r in rules.items() if k not in omitted}
            if not self.blocked(core.values()):
                continue
            self.reduce(core)
            found.add(tuple(sorted(core)))
            # Every other minimal conflict omits at least one member of this
            # core. Feasible branches stay feasible under further removals.
            for name in sorted(core):
                child = omitted | {name}
                if child not in seen:
                    seen.add(child)
                    pending.append(child)
        return found


def _conflict_searches(
    problem: Problem, work: _Budget
) -> Iterator[tuple[_ConflictSearch, dict[str, Assumption]]]:
    pinned = problem._pinned()
    by_cell: dict[str, list[Assumption]] = defaultdict(list)
    for rule in problem.assumptions:
        by_cell[rule.cell].append(rule)
    for part, blocks in _components(problem):
        rules = {r.name: r for c in part for r in by_cell.get(c, ())}
        yield _ConflictSearch(problem.model, part, blocks, pinned, work), rules


def explain(
    analysis: Analysis, limits: Limits, cancelled: Callable[[], bool] | None
) -> Explanation:
    problem = analysis.problem
    model = problem.model
    work = _Budget(limits, cancelled, backend=analysis.backend)
    conflicts = []
    checks = 0
    for result, (search, core) in zip(
        analysis.components, _conflict_searches(problem, work), strict=True
    ):
        if result.feasibility != "infeasible":
            continue
        minimal: bool | None = True
        try:
            search.reduce(core)
        except _Stopped:
            minimal = None
        checks += search.checks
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
