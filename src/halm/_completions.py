"""Bounded evidence alternatives, kept separate from the decision constraints."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import TYPE_CHECKING, Literal

from ._allocation import AllocationRelation
from ._assignment import Assignment, Observation, Section
from ._base import ModelError
from ._evidence import Coverage
from ._search import (
    Limits,
    Problem,
    _Bindings,
    _Budget,
    _components,
    _extensions,
    _restrict,
    _section,
    _Stopped,
    _Values,
)
from ._sheaf import Sheaf
from .finite import Relation, Value
from .flow import Allocation

if TYPE_CHECKING:
    from ._decisions import DecisionRanking
    from ._ranking import Question

type _Status = Literal[
    "complete",
    "empty",
    "open",
    "incomparable",
    "limited",
    "cancelled",
    "completion_limit",
    "answer_limit",
]
type _Feasibility = Literal["all", "some", "none"]


@dataclass(frozen=True, slots=True)
class Completion:
    """One hypothetical evidence assignment, including cases with no solution."""

    evidence: _Values
    problem: Problem = field(repr=False)
    answers: tuple[_Values, ...]
    witnesses: tuple[Section, ...]

    @property
    def feasible(self) -> bool:
        return bool(self.answers)


@dataclass(frozen=True, slots=True)
class CompletionAnalysis:
    """Exact conclusions conditional on the supplied finite evidence model."""

    problem: Problem = field(repr=False)
    evidence_model: Sheaf = field(repr=False)
    fields: tuple[str, ...]
    project: tuple[str, ...]
    status: _Status
    completions: tuple[Completion, ...]
    feasibility: _Feasibility | None
    common_answers: tuple[_Values, ...]
    if_feasible: _Values
    max_completions: int
    max_answers: int
    limits: Limits
    decision_searches: int
    nodes: int
    revisions: int
    flow_calls: int
    flow_searches: int
    _verified: bool = field(default=False, init=False, repr=False, compare=False)

    @property
    def invariant(self) -> _Values:
        """Fields forced across all solutions when every completion works."""
        return self.if_feasible if self.feasibility == "all" else MappingProxyType({})

    def rank_for_decision(
        self,
        questions: Iterable[Question],
        *,
        target: Question | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> DecisionRanking:
        """Rank evidence checks by remaining feasibility or projected target values."""
        from ._decisions import rank_decisions

        if not self._verified:
            raise ModelError("Ranking requires an analysis returned by completions")
        return rank_decisions(self, questions, target, cancelled)

    def rank_questions(
        self,
        questions: Iterable[Question],
        *,
        target: Question | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> DecisionRanking:
        """Compatibility alias for rank_for_decision."""
        return self.rank_for_decision(questions, target=target, cancelled=cancelled)


def _bounds(
    problem: Problem,
    domains: Mapping[str, Iterable[Value]],
    quantities: Mapping[str, Iterable[int]],
    observables: Mapping[str, Iterable[Value]],
    relations: Iterable[Relation],
) -> tuple[Sheaf, _Status]:
    if not all(isinstance(d, Mapping) for d in (domains, quantities, observables)):
        raise ModelError("Expected mappings of evidence fields to finite domains")
    alternatives = {**domains, **quantities, **observables}
    if len(alternatives) != len(domains) + len(quantities) + len(observables):
        raise ModelError(
            "Use distinct evidence IDs for cells, quantities and observables"
        )
    model = Sheaf.from_relations(alternatives, relations)
    for cell in domains:
        problem.model.base._require_cell(cell)
        if not set(model.stalks[cell]).issubset(problem.model.stalks[cell]):
            raise ModelError(f"Evidence outside stalk {cell!r}")

    coverage = problem.coverage
    unresolved = any(c.status == "open" and c.cell not in domains for c in coverage)
    missing = set()
    if problem.allocation is not None:
        base = problem.allocation.base
        missing = set(problem.allocation.missing)
        unresolved |= any(
            c.status == "open" and c.cell not in quantities for c in base.evidence
        )
        coverage += base.evidence
    if not missing.issuperset(quantities):
        raise ModelError("Quantity bounds must name unknown allocation endpoints")
    for key in quantities:
        if any(type(n) is not int or n < 0 for n in model.stalks[key]):
            raise ModelError("Quantity alternatives must be nonnegative integers")
    if any(c.status == "incomparable" for c in coverage):
        return model, "incomparable"
    if unresolved or missing.difference(quantities):
        return model, "open"
    return model, "complete"


def _hypothetical(coverage: tuple[Coverage, ...]) -> tuple[Coverage, ...]:
    # Only called after checking that every open source is explicitly bounded.
    return tuple(
        Coverage(item.cell, item.source, "closed", "hypothetical completion")
        if item.status == "open"
        else item
        for item in coverage
    )


def _bind(
    problem: Problem,
    evidence: _Values,
    cells: tuple[str, ...],
    endpoints: tuple[str, ...],
) -> Problem:
    observations = list(problem.observed.observations)
    observations.extend(Observation(c, evidence[c]) for c in cells)
    relation = problem.allocation
    if relation is not None and endpoints:
        base = relation.base
        demands, capacities = dict(base.demands), dict(base.capacities)
        for key in endpoints:
            quantity = evidence[key]
            assert isinstance(quantity, int)
            values = demands if key in demands else capacities
            values[key] = quantity
        allocation = Allocation(
            demands,
            capacities,
            base.eligible,
            unit=base.unit,
            mode=base.mode,
            fixed=base.fixed,
            evidence=_hypothetical(base.evidence),
        )
        relation = replace(relation, base=allocation)
    return Problem(
        problem.model,
        Assignment(observations),
        _hypothetical(problem.coverage),
        assumptions=problem.assumptions,
        allocation=relation,
    )


def _projections(
    problem: Problem, fields: tuple[str, ...], work: _Budget
) -> Iterator[tuple[_Values, Section]]:
    """One joint search streams distinct projections, including the empty tuple."""
    domains = problem._pinned()
    _restrict(domains, problem.assumptions)
    part = {}
    blocks: list[AllocationRelation] = []
    for component, pools in _components(problem):
        part.update(component)
        blocks.extend(pools)
    bindings = _Bindings(tuple(blocks))
    for values in _extensions(
        problem.model,
        part,
        domains.copy(),
        problem.model.base.covers,
        domains,
        work,
        bindings,
        frozenset(fields),
    ):
        answer = MappingProxyType({c: values[c] for c in fields})
        yield answer, _section(problem, values, bindings.amounts())


def _answers(
    problem: Problem, fields: tuple[str, ...], work: _Budget, remaining: int
) -> tuple[tuple[_Values, ...], tuple[Section, ...]] | None:
    """Keep all distinct answers and bounded witnesses, or signal overflow."""
    answers: list[_Values] = []
    examples: list[Section] = []
    for answer, section in _projections(problem, fields, work):
        if len(answers) == remaining:
            return None
        answers.append(answer)
        if len(examples) < work.limits.examples:
            examples.append(section)
    return tuple(answers), tuple(examples)


def _summarize(
    rows: tuple[Completion, ...],
) -> tuple[_Feasibility | None, tuple[_Values, ...], _Values]:
    if not rows:
        return None, (), MappingProxyType({})
    if not any(row.feasible for row in rows):
        return "none", (), MappingProxyType({})
    # Intersect whole tuples to preserve correlations. A blocked completion
    # has an empty answer set, but contributes no conditional field values.
    shared = {tuple(a.items()) for a in rows[0].answers}
    forced = dict(next(row.answers[0] for row in rows if row.feasible))
    for row in rows:
        shared.intersection_update(tuple(a.items()) for a in row.answers)
        for answer in row.answers:
            for c in tuple(forced):
                if answer[c] != forced[c]:
                    del forced[c]
    common = tuple(a for a in rows[0].answers if tuple(a.items()) in shared)
    return (
        "all" if all(row.feasible for row in rows) else "some",
        common,
        MappingProxyType(forced),
    )


def completions(
    problem: Problem,
    domains: Mapping[str, Iterable[Value]] | None,
    quantities: Mapping[str, Iterable[int]] | None,
    observables: Mapping[str, Iterable[Value]] | None,
    relations: Iterable[Relation],
    project: tuple[str, ...],
    max_completions: int,
    max_answers: int,
    limits: Limits,
    cancelled: Callable[[], bool] | None,
) -> CompletionAnalysis:
    for name, value in (
        ("max_completions", max_completions),
        ("max_answers", max_answers),
    ):
        if type(value) is not int or value < 1:
            raise ModelError(f"{name} must be a positive integer")
    if not isinstance(limits, Limits):
        raise ModelError("Expected Limits for completion search")
    domains = {} if domains is None else domains
    quantities = {} if quantities is None else quantities
    observables = {} if observables is None else observables
    model, status = _bounds(problem, domains, quantities, observables, relations)
    cells, endpoints = tuple(sorted(domains)), tuple(sorted(quantities))
    inputs = cells + endpoints
    fields = inputs + tuple(sorted(observables))
    work = _Budget(limits, cancelled)
    searches = 0

    def finish(state: _Status, rows: tuple[Completion, ...] = ()) -> CompletionAnalysis:
        result = CompletionAnalysis(
            problem,
            model,
            fields,
            project,
            state,
            rows,
            *_summarize(rows),
            max_completions,
            max_answers,
            limits,
            searches,
            work.nodes,
            work.revisions,
            work.flow_calls,
            work.flow_searches,
        )
        object.__setattr__(result, "_verified", True)
        return result

    if status != "complete":
        return finish(status)
    completed: list[Completion] = []
    solved: dict[tuple[Value, ...], Completion] = {}
    remaining = max_answers
    try:
        # Enumerating only successful decisions would erase the counterexamples.
        for evidence, _ in _projections(Problem(model), fields, work):
            if len(completed) == max_completions:
                return finish("completion_limit")
            # Only cells and quantities enter the hypothetical problem.
            # Keep each observation history, even on a repeated binding.
            key = tuple(evidence[c] for c in inputs)
            if previous := solved.get(key):
                if len(previous.answers) > remaining:
                    return finish("answer_limit")
                remaining -= len(previous.answers)
                completed.append(replace(previous, evidence=evidence))
                continue
            bound = _bind(problem, evidence, cells, endpoints)
            searches += 1
            result = _answers(bound, project, work, remaining)
            if result is None:
                return finish("answer_limit")
            row = Completion(evidence, bound, *result)
            remaining -= len(row.answers)
            if observables:
                solved[key] = row
            completed.append(row)
    except _Stopped:
        return finish(work.status)
    return finish("complete" if completed else "empty", tuple(completed))
