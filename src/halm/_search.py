"""Bounded finite section search on independent components."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from hashlib import sha256
from html import escape
from reprlib import repr as short_repr
from types import MappingProxyType
from typing import TYPE_CHECKING, Literal

from ._allocation import AllocatedSection, AllocationRelation, BoundCut, _Amounts
from ._assignment import Assignment, Observation, Section, _validate
from ._base import Cover, ModelError
from ._evidence import Assumption, Coverage, _Status, _status
from ._network import Budget as FlowBudget
from ._sheaf import Sheaf
from .finite import Relation, Value
from .flow import FlowComponent

if TYPE_CHECKING:
    from ._changes import AnalysisDiff
    from ._completions import CompletionAnalysis
    from ._counterfactuals import CounterfactualReport
    from ._diagnosis import Explanation
    from ._inspections import Inspection, InspectionReport
    from ._ranking import Question, Ranking

type _Feasibility = Literal["feasible", "infeasible", "undetermined"]
type _Multiplicity = Literal["zero", "one", "multiple", "undetermined"]
type _Computation = Literal["complete", "limited", "cancelled"]
type _Backend = Literal["default", "backjump"]
type _Values = Mapping[str, Value]
type _Domains = dict[str, tuple[Value, ...]]
type _Trail = list[tuple[str, tuple[Value, ...]]]


@dataclass(frozen=True, slots=True)
class Limits:
    """Shared work budgets and a separate cap on retained examples."""

    nodes: int = 10_000
    revisions: int = 1_000_000
    examples: int = 2
    flow_calls: int = 10_000
    flow_searches: int = 100_000

    def __post_init__(self) -> None:
        for name, value in (
            ("nodes", self.nodes),
            ("revisions", self.revisions),
            ("flow_calls", self.flow_calls),
            ("flow_searches", self.flow_searches),
        ):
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
    coverage: tuple[Coverage, ...]
    missing: tuple[str, ...] = ()
    allocations: tuple[_Amounts, ...] = ()
    cuts: tuple[BoundCut, ...] = ()
    flow_calls: int = 0
    flow_searches: int = 0

    @property
    def evidence(self) -> _Status:
        status = _status(self.coverage)
        return "open" if self.missing and status == "closed" else status


@dataclass(frozen=True, slots=True)
class Analysis:
    """Conclusions about the projection, supported by full sections."""

    project: tuple[str, ...]
    feasibility: _Feasibility
    multiplicity: _Multiplicity
    computation: _Computation
    forced: _Values
    witnesses: tuple[Section, ...] = field(repr=False)
    components: tuple[ComponentResult, ...] = field(repr=False)
    nodes: int
    revisions: int
    limits: Limits
    problem: Problem = field(repr=False)
    flow_calls: int = 0
    flow_searches: int = 0
    cancel_after: int | None = None
    backend: _Backend = "default"
    # Only solve (including replay) fills this in. A manually assembled
    # Analysis or dataclasses.replace copy cannot supply cached proofs.
    _reused: tuple[int, ...] | None = field(
        default=None, init=False, repr=False, compare=False
    )
    # Preserve the identity of replayed records across package upgrades.
    _producer: str | None = field(default=None, init=False, repr=False, compare=False)
    _legacy_config: bool = field(default=False, init=False, repr=False, compare=False)

    def summary(self) -> str:
        """Summarize global claims and work without expanding the model or witnesses."""
        return (
            f"{self.feasibility} · multiplicity {self.multiplicity} · "
            f"evidence {self.evidence} · computation {self.computation}\n"
            f"Projection {short_repr(self.project)} · forced {short_repr(dict(self.forced))}\n"
            f"Examples retained {len(self.witnesses)} · nodes {self.nodes} · "
            f"revisions {self.revisions} · flow calls {self.flow_calls}"
        )

    def __str__(self) -> str:
        return self.summary()

    def _repr_html_(self) -> str:
        return f"<pre>{escape(self.summary())}</pre>"

    def to_dot(self) -> str:
        """Draw the problem with a bounded diagnosis and recorded shortage cuts."""
        from ._dot import draw

        return draw(self.problem, self.explain())

    @property
    def reused_indices(self) -> tuple[int, ...]:
        """Positions in components whose search was skipped during this run."""
        return self._reused or ()

    @property
    def version(self) -> str:
        """Content ID of the full canonical replay record."""
        return sha256(self.to_json().encode("ascii")).hexdigest()

    def compare(self, later: Analysis) -> AnalysisDiff:
        """Describe changes from this version to a later analysis."""
        from ._changes import compare

        return compare(self, later)

    def counterfactuals(
        self,
        later: Analysis,
        *,
        groups: Mapping[str, str | Iterable[str]] | None = None,
        max_combinations: int = 256,
        max_answers: int = 4096,
        limits: Limits | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> CounterfactualReport:
        """Compare every subset of evidence revisions under a shared budget.

        Group related evidence keys to substitute them together. Only a
        complete report contains rows, effects and conflict differences.
        """
        from ._counterfactuals import counterfactuals

        return counterfactuals(
            self,
            later,
            groups,
            max_combinations,
            max_answers,
            self.limits if limits is None else limits,
            cancelled,
        )

    def rank_questions(
        self,
        questions: Iterable[Question],
        *,
        max_answers: int = 1024,
        limits: Limits | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> Ranking:
        """Rank observations only after accounting for every distinct projected answer."""
        from ._ranking import rank_questions

        if self._reused is None:
            raise ModelError("Ranking requires an analysis returned by solve or replay")
        return rank_questions(
            self,
            questions,
            max_answers,
            self.limits if limits is None else limits,
            cancelled,
        )

    @property
    def evidence(self) -> _Status:
        statuses = {part.evidence for part in self.components}
        if "incomparable" in statuses:
            return "incomparable"
        return "open" if "open" in statuses else "closed"

    def explain(
        self,
        *,
        limits: Limits | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> Explanation:
        """Diagnose proven conflicts with a fresh, separately bounded search."""
        from ._diagnosis import explain

        return explain(self, self.limits if limits is None else limits, cancelled)

    def plan_inspections(
        self,
        inspections: Iterable[Inspection],
        *,
        max_candidates: int = 1024,
        limits: Limits | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> InspectionReport:
        """Find all cheapest sets of inspections covering every conflict."""
        from ._inspections import plan_inspections

        if self._reused is None:
            raise ModelError(
                "Planning requires an analysis returned by solve or replay"
            )
        return plan_inspections(
            self,
            inspections,
            max_candidates,
            self.limits if limits is None else limits,
            cancelled,
        )

    @property
    def digests(self) -> Mapping[str, str]:
        """Identify the model, evidence, query and solver configuration."""
        from ._replay import digests

        return digests(self.problem, self.project, self.limits, self.backend)

    def to_json(self) -> str:
        """Encode a deterministic replay record for this problem."""
        from ._replay import encode

        return encode(self)

    @property
    def answers(self) -> tuple[_Values, ...]:
        """Project the retained witnesses. These examples need not be exhaustive."""
        return tuple(
            MappingProxyType({cell: w.values[cell] for cell in self.project})
            for w in self.witnesses
        )


@dataclass(frozen=True, slots=True)
class Problem:
    """A fixed model and observations, source coverage and removable assumptions."""

    model: Sheaf
    observed: Assignment
    evidence: Literal["closed"] | tuple[Coverage, ...]
    assumptions: tuple[Assumption, ...]
    allocation: AllocationRelation | None

    def __init__(
        self,
        model: Sheaf,
        observed: Assignment | None = None,
        evidence: Literal["closed"] | Iterable[Coverage] = "closed",
        *,
        assumptions: Iterable[Assumption] = (),
        allocation: AllocationRelation | None = None,
    ) -> None:
        if observed is None:
            observed = Assignment()
        _validate(model, observed)
        if allocation is not None:
            if not isinstance(allocation, AllocationRelation):
                raise ModelError("Expected an AllocationRelation")
            allocation._validate(model)
        if isinstance(evidence, str):
            if evidence != "closed":
                raise ModelError(
                    "Supply coverage records for missing or incomparable sources"
                )
            evidence = ()
        records = {}
        for item in evidence:
            if not isinstance(item, Coverage):
                raise ModelError("Expected a Coverage record")
            model.base._require_cell(item.cell)
            key = (item.cell, item.source)
            if key in records:
                raise ModelError(f"Duplicate evidence for {key!r}")
            records[key] = item
        rules = {}
        for rule in assumptions:
            if not isinstance(rule, Assumption):
                raise ModelError("Expected an Assumption")
            model.base._require_cell(rule.cell)
            if rule.name in rules:
                raise ModelError(f"Duplicate assumption {rule.name!r}")
            if not set(rule.allowed).issubset(model.stalks[rule.cell]):
                raise ModelError(f"Allowed value outside stalk {rule.cell!r}")
            rules[rule.name] = rule
        object.__setattr__(self, "model", model)
        object.__setattr__(self, "observed", observed)
        object.__setattr__(
            self, "evidence", tuple(records[k] for k in sorted(records)) or "closed"
        )
        object.__setattr__(self, "assumptions", tuple(rules[k] for k in sorted(rules)))
        object.__setattr__(self, "allocation", allocation)

    @property
    def coverage(self) -> tuple[Coverage, ...]:
        return () if isinstance(self.evidence, str) else self.evidence

    def to_json(self) -> str:
        """Save the entire finite problem, including sources and allocation inputs."""
        from ._serialization import encode_problem

        return encode_problem(self)

    def to_dot(self) -> str:
        """Export the model, assumptions and allocation graph in Graphviz DOT."""
        from ._dot import draw

        return draw(self)

    @classmethod
    def from_json(cls, record: str) -> Problem:
        """Load a versioned problem snapshot through the public validators."""
        from ._serialization import decode_problem

        return decode_problem(record)

    def replay(
        self,
        record: str,
        *,
        limits: Limits = _DEFAULT_LIMITS,
        strict_version: bool = False,
    ) -> Analysis:
        """Recompute a stored analysis, subject to caller-controlled ceilings."""
        from ._replay import replay

        return replay(self, record, limits, strict_version)

    def verify(self, witness: Section) -> bool:
        """Check the section, observations and all named restrictions."""
        return (
            witness.model == self.model
            and self.model.check(witness.assignment).is_section
            and all(
                witness.values[o.cell] == o.value for o in self.observed.observations
            )
            and all(witness.values[r.cell] in r.allowed for r in self.assumptions)
            and (
                self.allocation is None
                or (
                    isinstance(witness, AllocatedSection)
                    and self.allocation._accepts(witness.values, witness.allocation)
                )
            )
        )

    def _pinned(self) -> _Domains:
        domains = dict(self.model.stalks)
        for obs in self.observed.observations:
            domains[obs.cell] = (obs.value,) if obs.value in domains[obs.cell] else ()
        if self.allocation is not None:
            self.allocation._pin(domains)
        return domains

    def completions(
        self,
        domains: Mapping[str, Iterable[Value]] | None = None,
        *,
        quantities: Mapping[str, Iterable[int]] | None = None,
        observables: Mapping[str, Iterable[Value]] | None = None,
        relations: Iterable[Relation] = (),
        project: Iterable[str] = (),
        max_completions: int = 1024,
        max_answers: int = 4096,
        limits: Limits = _DEFAULT_LIMITS,
        cancelled: Callable[[], bool] | None = None,
    ) -> CompletionAnalysis:
        """Test the same decision under every admissible completion of evidence.

        Bound finite cells with domains and unknown allocation endpoints with
        quantities. Relations can link them to additional observables that
        exist only in the evidence. The default projection asks about feasibility.
        """
        from ._completions import completions

        return completions(
            self,
            domains,
            quantities,
            observables,
            relations,
            self._projection(project),
            max_completions,
            max_answers,
            limits,
            cancelled,
        )

    def _projection(self, project: Iterable[str]) -> tuple[str, ...]:
        if isinstance(project, str):
            raise ModelError("Pass a collection of cell IDs to project")
        fields = tuple(project)
        for cell in fields:
            self.model.base._require_cell(cell)
        if len(set(fields)) != len(fields):
            raise ModelError("Duplicate projection cell")
        return fields

    def solve(
        self,
        *,
        project: Iterable[str] | None = None,
        limits: Limits = _DEFAULT_LIMITS,
        cancelled: Callable[[], bool] | None = None,
        reuse: Analysis | None = None,
        backend: _Backend = "default",
    ) -> Analysis:
        """Decide feasibility, projected multiplicity and forced projected values."""
        if backend not in ("default", "backjump"):
            raise ModelError("Expected the default or backjump backend")
        fields = self.model.base.cells if project is None else self._projection(project)

        domains = self._pinned()
        _restrict(domains, self.assumptions)
        by_cell: dict[str, list[Coverage]] = defaultdict(list)
        for item in self.coverage:
            by_cell[item.cell].append(item)
        work = _Budget(limits, cancelled, backend=backend)
        requested = set(fields)
        cache = None
        if reuse is not None:
            from ._changes import _Reuse

            if not isinstance(reuse, Analysis) or reuse._reused is None:
                raise ModelError(
                    "Reuse requires an analysis returned by solve or replay"
                )
            # A callback must see every poll, including residual graph traversal.
            if (
                cancelled is None
                and reuse.limits == limits
                and reuse.backend == backend
                and ((self.allocation is None) == (reuse.problem.allocation is None))
            ):
                cache = _Reuse(reuse, self, requested)
        results: list[ComponentResult] = []
        reused = []
        for part, blocks in _components(self):
            if cache is not None:
                candidate = cache.lookup(part, blocks)
                if candidate is not None and work.reserve(candidate):
                    reused.append(len(results))
                    results.append(candidate)
                    continue
            coverage = tuple(
                item for cell in sorted(part) for item in by_cell.get(cell, ())
            )
            results.append(
                _solve_component(
                    self.model, part, domains, requested, work, coverage, blocks
                )
            )
        analysis = _combine(self, fields, tuple(results), work)
        object.__setattr__(analysis, "_reused", tuple(reused))
        return analysis


def _restrict(domains: _Domains, assumptions: Iterable[Assumption]) -> None:
    for rule in assumptions:
        allowed = set(rule.allowed)
        domains[rule.cell] = tuple(x for x in domains[rule.cell] if x in allowed)


class _Stopped(Exception):
    """Interrupt search without confusing an unfinished branch with failure."""


@dataclass(slots=True)
class _Budget:
    limits: Limits
    cancelled: Callable[[], bool] | None
    nodes: int = 0
    revisions: int = 0
    status: _Computation = "complete"
    flow_calls: int = 0
    flow_searches: int = 0
    polls: int = 0
    backend: _Backend = "default"

    def reserve(self, result: ComponentResult) -> bool:
        """Charge the full logical cost or let normal search find the cutoff."""
        if (
            self.status != "complete"
            or result.computation != "complete"
            or self.nodes + result.nodes > self.limits.nodes
            or self.revisions + result.revisions > self.limits.revisions
            or self.flow_calls + result.flow_calls > self.limits.flow_calls
            or self.flow_searches + result.flow_searches > self.limits.flow_searches
        ):
            return False
        self.nodes += result.nodes
        self.revisions += result.revisions
        self.flow_calls += result.flow_calls
        self.flow_searches += result.flow_searches
        return True

    def _cancelled(self) -> bool:
        if self.cancelled is not None and self.cancelled():
            return True
        self.polls += 1
        return False

    def allocate(self, block: AllocationRelation, choices: _Values) -> FlowComponent:
        self._check(self.flow_calls >= self.limits.flow_calls)
        self.flow_calls += 1
        bound = block._relax(choices)
        (part,) = bound._parts
        flow = FlowBudget(
            self.limits.flow_searches - self.flow_searches, self._cancelled
        )
        result = bound._solve(part, flow, classify=False)
        self.flow_searches += flow.searches
        if flow.status != "complete":
            self.status = flow.status
            raise _Stopped
        return result

    def node(self) -> None:
        self._check(self.nodes >= self.limits.nodes)
        self.nodes += 1

    def revise(self) -> None:
        self._check(self.revisions >= self.limits.revisions)
        self.revisions += 1

    def _check(self, exhausted: bool) -> None:
        if self.status == "complete":
            if self._cancelled():
                self.status = "cancelled"
            elif exhausted:
                self.status = "limited"
        if self.status != "complete":
            raise _Stopped


type _Part = dict[str, list[Cover]]


type _Blocks = tuple[AllocationRelation, ...]


def _components(problem: Problem) -> Iterator[tuple[_Part, _Blocks]]:
    """Connect all finite cells controlling the same original capacity pool."""
    model = problem.model
    links: dict[str, list[str]] = defaultdict(list)
    anchored: dict[str, list[AllocationRelation]] = defaultdict(list)
    standalone = []
    if problem.allocation is not None:
        for block in problem.allocation._blocks():
            if not block.controls:
                standalone.append(block)
                continue
            anchor, *others = block.controls
            anchored[anchor].append(block)
            for other in others:
                links[other].append(anchor)
                links[anchor].append(other)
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
            pending.extend(links.get(cell, ()))
            for p, q in part[cell]:
                pending.append(q if p == cell else p)
        yield part, tuple(b for c in part for b in anchored.get(c, ()))
    for block in standalone:
        yield {}, (block,)


@dataclass(slots=True)
class _Causes:
    """One bit per active decision. Record conservative causes of each domain."""

    domains: dict[str, int]
    previous: list[int] = field(default_factory=list)
    failures: list[int] = field(default_factory=list)
    conflict: int = 0

    def narrow(self, cell: str, reason: int) -> None:
        self.previous.append(self.domains[cell])
        self.domains[cell] |= reason

    def jump(self, conflict: int) -> int:
        """Return to the latest contributing decision and explain its failed value."""
        depth = conflict.bit_length()
        del self.failures[depth:]
        if depth:
            self.failures[-1] |= conflict ^ (1 << (depth - 1))
        return depth


def _propagate(
    model: Sheaf,
    part: _Part,
    domains: _Domains,
    edges: Iterable[Cover],
    work: _Budget,
    trail: _Trail,
    causes: _Causes | None = None,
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
            if causes is not None:
                causes.conflict = causes.domains[p] | causes.domains[q]
            return False
        images = {table[x] for x in left}
        right = tuple(y for y in domains[q] if y in images)
        for cell, reduced in ((p, left), (q, right)):
            if len(reduced) < len(domains[cell]):
                trail.append((cell, domains[cell]))
                if causes is not None:
                    causes.narrow(cell, causes.domains[p] | causes.domains[q])
                domains[cell] = reduced
                for other in part[cell]:
                    if other != edge and other not in queued:
                        queue.append(other)
                        queued.add(other)
    return True


@dataclass(slots=True)
class _Bindings:
    """Keep one verified allocation per pool, plus bounded cut examples."""

    blocks: _Blocks
    latest: dict[int, _Amounts] = field(default_factory=dict)
    cuts: list[BoundCut] = field(default_factory=list)

    def accept(self, domains: _Domains, work: _Budget) -> bool:
        for i, block in enumerate(self.blocks):
            choices = {c: domains[c][0] for c in block.controls if len(domains[c]) == 1}
            if i in self.latest and block._matches(choices, self.latest[i]):
                continue
            result = work.allocate(block, choices)
            if result.cut is not None:
                failure = BoundCut(MappingProxyType(choices), result.cut)
                if len(self.cuts) < work.limits.examples and failure not in self.cuts:
                    self.cuts.append(failure)
                return False
            if result.witness is None:
                raise RuntimeError("Missing decision for closed allocation")
            self.latest[i] = result.witness
        return True

    def amounts(self) -> _Amounts:
        return MappingProxyType(
            {arc: q for flow in self.latest.values() for arc, q in flow.items()}
        )


def _extensions(
    model: Sheaf,
    part: _Part,
    root: _Domains,
    edges: tuple[Cover, ...],
    original: _Domains,
    work: _Budget,
    bindings: _Bindings,
    project: frozenset[str] = frozenset(),
) -> Iterator[_Values]:
    """Propagate the root in place. Yield one witness per distinct projection."""
    work.node()
    if not all(root.values()) or not _propagate(model, part, root, edges, work, []):
        return
    if not bindings.accept(root, work):
        return

    domains = root.copy()
    trail: _Trail = []
    stack: list[tuple[str, Iterator[Value], int]] = []
    # Projected enumeration must retain every answer, even when a branch
    # already produced a witness. Jump only in single-witness searches.
    causes = (
        _Causes(dict.fromkeys(domains, 0))
        if work.backend == "backjump" and not project
        else None
    )
    while True:
        # Decide projected fields before hidden ones. With an empty projection
        # this is the ordinary smallest-domain search for a single witness.
        choice = min(
            (
                (c not in project, len(d), -len(part[c]) if causes else 0, c)
                for c, d in domains.items()
                if len(d) > 1
            ),
            default=None,
        )
        if choice is None:
            values = {c: d[0] for c, d in domains.items()}
            if any(v not in original[c] for c, v in values.items()) or any(
                model.restrictions[p, q][values[p]] != values[q] for p, q in edges
            ):
                raise RuntimeError("Invalid component witness")
            yield MappingProxyType(values)
            # Hidden branches can only give another witness for this answer.
            # The next projected frame's mark undoes all their changes too.
            while stack and stack[-1][0] not in project:
                stack.pop()
        else:
            cell = choice[-1]
            stack.append((cell, iter(domains[cell]), len(trail)))
            if causes is not None:
                # Values absent before branching depend on these decisions.
                causes.failures.append(causes.domains[cell])
        while stack:
            cell, choices, mark = stack[-1]
            while len(trail) > mark:
                changed, previous = trail.pop()
                domains[changed] = previous
                if causes is not None:
                    causes.domains[changed] = causes.previous.pop()
            value = next(choices, None)
            if value is None:
                stack.pop()
                if causes is not None:
                    depth = causes.jump(causes.failures.pop())
                    del stack[depth:]
                continue
            work.node()
            trail.append((cell, domains[cell]))
            domains[cell] = (value,)
            if causes is not None:
                causes.narrow(cell, 1 << (len(stack) - 1))
            if _propagate(model, part, domains, part[cell], work, trail, causes):
                if bindings.accept(domains, work):
                    break
                # A cut can depend on several controls. Conservatively keep
                # all current decisions when no finite explanation is known.
                if causes is not None:
                    causes.conflict = (1 << len(stack)) - 1
            if causes is not None:
                del stack[causes.jump(causes.conflict) :]
        else:
            return


def _solve_component(
    model: Sheaf,
    part: _Part,
    domains: _Domains,
    requested: set[str],
    work: _Budget,
    coverage: tuple[Coverage, ...] = (),
    blocks: _Blocks = (),
) -> ComponentResult:
    cells = tuple(sorted(part))
    fields = tuple(c for c in cells if c in requested)
    pools = tuple(block.base._parts[0] for block in blocks)
    coverage += tuple(item for pool in pools for item in pool.coverage)
    missing = tuple(c for block in blocks for c in block.missing)
    if missing or _status(coverage) != "closed":
        return ComponentResult(
            cells,
            fields,
            "undetermined",
            "undetermined",
            "complete",
            MappingProxyType({}),
            (),
            0,
            0,
            coverage,
            missing,
        )
    edges = tuple(edge for c in cells for edge in part[c] if edge[0] == c)
    root = {c: domains[c] for c in cells}
    start_nodes, start_revisions = work.nodes, work.revisions
    start_calls, start_searches = work.flow_calls, work.flow_searches
    bindings = _Bindings(blocks)
    allocations: list[_Amounts] = []
    witnesses: list[_Values] = []
    forced: dict[str, Value] = {}
    feasibility: _Feasibility = "undetermined"
    multiplicity: _Multiplicity = "undetermined"
    try:
        first = next(
            _extensions(model, part, root, edges, domains, work, bindings), None
        )
        if first is None:
            feasibility, multiplicity = "infeasible", "zero"
        else:
            feasibility = "feasible"
            witnesses.append(first)
            if blocks:
                allocations.append(bindings.amounts())
            # A different projection must differ in at least one coordinate.
            # Exclude that value at the propagated root, keeping hidden choices free.
            candidates = {c: first[c] for c in fields}
            if blocks:
                # Each joint flow is expensive. Try to refute many coordinates
                # at once, while keeping the original values as fallbacks.
                for cell, value in candidates.items():
                    if len(root[cell]) > 1:
                        root[cell] = tuple(x for x in root[cell] if x != value) + (
                            value,
                        )
            for cell in fields:
                if cell not in candidates or len(root[cell]) == 1:
                    continue
                other = tuple(x for x in root[cell] if x != first[cell])
                alternative = next(
                    _extensions(
                        model,
                        part,
                        root | {cell: other},
                        edges,
                        domains,
                        work,
                        bindings,
                    ),
                    None,
                )
                if alternative is None:
                    continue
                multiplicity = "multiple"
                if len(witnesses) < work.limits.examples:
                    witnesses.append(alternative)
                    if blocks:
                        allocations.append(bindings.amounts())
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
        coverage,
        allocations=tuple(allocations),
        cuts=tuple(bindings.cuts),
        flow_calls=work.flow_calls - start_calls,
        flow_searches=work.flow_searches - start_searches,
    )


def _section(problem: Problem, values: _Values, flow: _Amounts) -> Section:
    observations = list(problem.observed.observations)
    observations.extend(Observation(c, v) for c, v in values.items())
    assignment = Assignment(observations)
    if problem.allocation is not None:
        return AllocatedSection(problem.model, assignment, problem.allocation, flow)
    return problem.model.section(assignment)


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
        amounts = {
            a: q for p in parts if p.allocations for a, q in p.allocations[0].items()
        }

        witnesses.append(_section(problem, baseline, amounts))
        for part in parts:
            for index, alternative in enumerate(part.witnesses[1:], 1):
                if len(witnesses) >= work.limits.examples:
                    break
                flow = (
                    {**amounts, **part.allocations[index]}
                    if part.allocations
                    else amounts
                )
                witnesses.append(_section(problem, {**baseline, **alternative}, flow))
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
        problem,
        work.flow_calls,
        work.flow_searches,
        work.polls if work.status == "cancelled" else None,
        work.backend,
    )
