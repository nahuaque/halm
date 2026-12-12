"""Bounded finite section search on independent components."""

from collections import deque
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

from ._assignment import Assignment, Observation, Section, _validate
from ._base import Cover, ModelError
from ._sheaf import Sheaf
from .finite import Value

type _Feasibility = Literal["feasible", "infeasible", "undetermined"]
type _Multiplicity = Literal["zero", "one", "multiple", "undetermined"]
type _Computation = Literal["complete", "limited", "cancelled"]
type _Values = Mapping[str, Value]
type _Domains = dict[str, tuple[Value, ...]]
type _Trail = list[tuple[str, tuple[Value, ...]]]


@dataclass(frozen=True, slots=True)
class Limits:
    """Shared work budgets and a separate cap on retained examples."""

    nodes: int = 10_000
    revisions: int = 1_000_000
    examples: int = 2

    def __post_init__(self) -> None:
        for name, value in (("nodes", self.nodes), ("revisions", self.revisions)):
            if type(value) is not int or value < 0:
                raise ModelError(f"{name} must be a nonnegative integer")
        if type(self.examples) is not int or self.examples < 1:
            raise ModelError("examples must be a positive integer")


_DEFAULT_LIMITS = Limits()


@dataclass(frozen=True, slots=True)
class ComponentResult:
    """Local conclusions and complete value maps for this component alone."""

    cells: tuple[str, ...]
    project: tuple[str, ...]
    feasibility: _Feasibility
    multiplicity: _Multiplicity
    computation: _Computation
    forced: _Values
    witnesses: tuple[_Values, ...]
    nodes: int
    revisions: int


@dataclass(frozen=True, slots=True)
class Analysis:
    """Conclusions about the projection, supported by full sections."""

    project: tuple[str, ...]
    feasibility: _Feasibility
    multiplicity: _Multiplicity
    computation: _Computation
    forced: _Values
    witnesses: tuple[Section, ...]
    components: tuple[ComponentResult, ...]
    nodes: int
    revisions: int
    limits: Limits

    @property
    def answers(self) -> tuple[_Values, ...]:
        """Project the retained witnesses. These examples need not be exhaustive."""
        return tuple(
            MappingProxyType({cell: w.values[cell] for cell in self.project})
            for w in self.witnesses
        )


@dataclass(frozen=True, slots=True)
class Problem:
    """Search a closed finite model subject to every supplied observation."""

    model: Sheaf
    observed: Assignment = field(default_factory=Assignment)
    evidence: Literal["closed"] = "closed"

    def __post_init__(self) -> None:
        if self.evidence != "closed":
            raise ModelError("Only closed evidence is supported")
        _validate(self.model, self.observed)

    def verify(self, witness: Section) -> bool:
        """Check a section against this model and the original observations."""
        return (
            witness.model == self.model
            and self.model.check(witness.assignment).is_section
            and all(
                witness.values[o.cell] == o.value for o in self.observed.observations
            )
        )

    def solve(
        self,
        *,
        project: Iterable[str] | None = None,
        limits: Limits = _DEFAULT_LIMITS,
        cancelled: Callable[[], bool] | None = None,
    ) -> Analysis:
        """Decide feasibility, projected multiplicity and forced projected values."""
        if isinstance(project, str):
            raise ModelError("Pass a collection of cell IDs to project")
        fields = self.model.base.cells if project is None else tuple(project)
        for cell in fields:
            self.model.base._require_cell(cell)
        if len(set(fields)) != len(fields):
            raise ModelError("Duplicate projection cell")

        domains = dict(self.model.stalks)
        for obs in self.observed.observations:
            domains[obs.cell] = (obs.value,) if obs.value in domains[obs.cell] else ()
        work = _Budget(limits, cancelled)
        requested = set(fields)
        results = tuple(
            _solve_component(self.model, part, domains, requested, work)
            for part in _components(self.model)
        )
        return _combine(self, fields, results, work)


class _Stopped(Exception):
    """Interrupt search without confusing an unfinished branch with failure."""


@dataclass(slots=True)
class _Budget:
    limits: Limits
    cancelled: Callable[[], bool] | None
    nodes: int = 0
    revisions: int = 0
    status: _Computation = "complete"

    def node(self) -> None:
        self._check(self.nodes >= self.limits.nodes)
        self.nodes += 1

    def revise(self) -> None:
        self._check(self.revisions >= self.limits.revisions)
        self.revisions += 1

    def _check(self, exhausted: bool) -> None:
        if self.status == "complete":
            if self.cancelled is not None and self.cancelled():
                self.status = "cancelled"
            elif exhausted:
                self.status = "limited"
        if self.status != "complete":
            raise _Stopped


type _Part = dict[str, list[Cover]]


def _components(model: Sheaf) -> Iterator[_Part]:
    """Group incident covers, including a separate part for each isolated cell."""
    incident: _Part = {cell: [] for cell in model.base.cells}
    for edge in model.base.covers:
        for cell in edge:
            incident[cell].append(edge)
    for start in model.base.cells:
        if start not in incident:
            continue
        pending = [start]
        part: _Part = {}
        while pending:
            cell = pending.pop()
            if cell in part:
                continue
            part[cell] = incident.pop(cell)
            for p, q in part[cell]:
                pending.append(q if p == cell else p)
        yield part


def _propagate(
    model: Sheaf,
    part: _Part,
    domains: _Domains,
    edges: Iterable[Cover],
    work: _Budget,
    trail: _Trail,
) -> bool:
    """Keep only values supported in both directions across each cover."""
    queue = deque(edges)
    queued = set(queue)
    while queue:
        work.revise()
        edge = queue.popleft()
        queued.remove(edge)
        p, q = edge
        table = model.restrictions[edge]
        allowed = set(domains[q])
        left = tuple(x for x in domains[p] if table[x] in allowed)
        if not left:
            return False
        images = {table[x] for x in left}
        right = tuple(y for y in domains[q] if y in images)
        for cell, reduced in ((p, left), (q, right)):
            if len(reduced) < len(domains[cell]):
                trail.append((cell, domains[cell]))
                domains[cell] = reduced
                for other in part[cell]:
                    if other != edge and other not in queued:
                        queue.append(other)
                        queued.add(other)
    return True


def _find(
    model: Sheaf,
    part: _Part,
    root: _Domains,
    edges: tuple[Cover, ...],
    original: _Domains,
    work: _Budget,
) -> _Values | None:
    """Propagate the root in place, then try alternatives depth first."""
    work.node()
    if not all(root.values()) or not _propagate(model, part, root, edges, work, []):
        return None

    domains = root.copy()
    trail: _Trail = []
    stack: list[tuple[str, Iterator[Value], int]] = []
    while True:
        choice = min(
            ((len(d), c) for c, d in domains.items() if len(d) > 1), default=None
        )
        if choice is None:
            values = {c: d[0] for c, d in domains.items()}
            if any(v not in original[c] for c, v in values.items()) or any(
                model.restrictions[p, q][values[p]] != values[q] for p, q in edges
            ):
                raise RuntimeError("Invalid component witness")
            return MappingProxyType(values)

        # Each frame stores the alternatives and where to undo its changes.
        cell = choice[1]
        stack.append((cell, iter(domains[cell]), len(trail)))
        while stack:
            cell, choices, mark = stack[-1]
            while len(trail) > mark:
                changed, previous = trail.pop()
                domains[changed] = previous
            value = next(choices, None)
            if value is None:
                stack.pop()
                continue
            work.node()
            trail.append((cell, domains[cell]))
            domains[cell] = (value,)
            if _propagate(model, part, domains, part[cell], work, trail):
                break
        else:
            return None


def _solve_component(
    model: Sheaf, part: _Part, domains: _Domains, requested: set[str], work: _Budget
) -> ComponentResult:
    cells = tuple(sorted(part))
    fields = tuple(c for c in cells if c in requested)
    edges = tuple(edge for c in cells for edge in part[c] if edge[0] == c)
    root = {c: domains[c] for c in cells}
    start_nodes, start_revisions = work.nodes, work.revisions
    witnesses: list[_Values] = []
    forced: dict[str, Value] = {}
    feasibility: _Feasibility = "undetermined"
    multiplicity: _Multiplicity = "undetermined"
    try:
        first = _find(model, part, root, edges, domains, work)
        if first is None:
            feasibility, multiplicity = "infeasible", "zero"
        else:
            feasibility = "feasible"
            witnesses.append(first)
            # A different projection must differ in at least one coordinate.
            # Exclude that value at the propagated root, keeping hidden choices free.
            candidates = {c: first[c] for c in fields}
            for cell in fields:
                if cell not in candidates or len(root[cell]) == 1:
                    continue
                other = tuple(x for x in root[cell] if x != first[cell])
                alternative = _find(
                    model, part, root | {cell: other}, edges, domains, work
                )
                if alternative is None:
                    continue
                multiplicity = "multiple"
                if len(witnesses) < work.limits.examples:
                    witnesses.append(alternative)
                for c in tuple(candidates):
                    if alternative[c] != first[c]:
                        del candidates[c]
            if multiplicity != "multiple":
                multiplicity = "one"
            forced = candidates
    except _Stopped:
        pass
    return ComponentResult(
        cells,
        fields,
        feasibility,
        multiplicity,
        work.status,
        MappingProxyType(forced),
        tuple(witnesses),
        work.nodes - start_nodes,
        work.revisions - start_revisions,
    )


def _combine(
    problem: Problem,
    fields: tuple[str, ...],
    parts: tuple[ComponentResult, ...],
    work: _Budget,
) -> Analysis:
    forced: dict[str, Value] = {}
    witnesses: list[Section] = []
    feasibility: _Feasibility
    multiplicity: _Multiplicity
    if any(p.feasibility == "infeasible" for p in parts):
        feasibility, multiplicity = "infeasible", "zero"
    elif any(p.feasibility == "undetermined" for p in parts):
        feasibility, multiplicity = "undetermined", "undetermined"
    else:
        feasibility = "feasible"
        if any(p.multiplicity == "multiple" for p in parts):
            multiplicity = "multiple"
        elif all(p.multiplicity == "one" for p in parts):
            multiplicity = "one"
        else:
            multiplicity = "undetermined"
        forced = {c: v for p in parts for c, v in p.forced.items()}
        # Vary just one component at a time. Never enumerate the product.
        baseline = {c: v for p in parts for c, v in p.witnesses[0].items()}

        def section(values: _Values) -> Section:
            observations = list(problem.observed.observations)
            observations.extend(Observation(c, v) for c, v in values.items())
            return problem.model.section(Assignment(observations))

        witnesses.append(section(baseline))
        for part in parts:
            for alternative in part.witnesses[1:]:
                if len(witnesses) >= work.limits.examples:
                    break
                witnesses.append(section({**baseline, **alternative}))
    return Analysis(
        fields,
        feasibility,
        multiplicity,
        work.status,
        MappingProxyType(forced),
        tuple(witnesses),
        parts,
        work.nodes,
        work.revisions,
        work.limits,
    )
