"""Bounded comparisons of whole evidence revisions."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from itertools import combinations
from types import MappingProxyType
from typing import Literal

from ._assignment import Section
from ._base import ModelError
from ._changes import AnalysisDiff, _key
from ._completions import _answers
from ._diagnosis import _conflict_searches
from ._revisions import mix, revisions
from ._search import Analysis, Limits, Problem, _Budget, _Stopped, _Values

type _Status = Literal[
    "complete",
    "incomparable",
    "combination_limit",
    "invalid_combination",
    "answer_limit",
    "limited",
    "cancelled",
]
type _Names = tuple[str, ...]


@dataclass(frozen=True, slots=True, order=True)
class ConflictIdentity:
    """One component and one inclusion-minimal set of assumption names."""

    cells: _Names
    demands: _Names
    assumptions: _Names


@dataclass(frozen=True, slots=True)
class Counterfactual:
    """Result with exactly these revisions taken from the later problem."""

    changes: _Names
    problem: Problem = field(repr=False)
    answers: tuple[_Values, ...]
    witnesses: tuple[Section, ...]
    conflicts: tuple[ConflictIdentity, ...]

    @property
    def feasible(self) -> bool:
        return bool(self.answers)


@dataclass(frozen=True, slots=True)
class RevisionEffect:
    """Minimal changes reproducing a new outcome or disturbing a stable one."""

    changed: bool
    minimal_sufficient: tuple[_Names, ...]
    necessary: _Names
    offsets: tuple[_Names, ...]


@dataclass(frozen=True, slots=True)
class CounterfactualReport:
    """Complete evidence substitutions and effects, or the reason for withholding them."""

    comparison: AnalysisDiff
    status: _Status
    groups: Mapping[str, _Names]
    invalid_combination: _Names | None
    rows: tuple[Counterfactual, ...]
    feasibility: RevisionEffect | None
    answers: RevisionEffect | None
    conflicts: RevisionEffect | None
    max_combinations: int
    max_answers: int
    limits: Limits
    nodes: int
    revisions: int
    flow_calls: int
    flow_searches: int

    @property
    def appeared_conflicts(self) -> tuple[ConflictIdentity, ...] | None:
        if not self.rows:
            return None
        return tuple(
            sorted(set(self.rows[-1].conflicts).difference(self.rows[0].conflicts))
        )

    @property
    def resolved_conflicts(self) -> tuple[ConflictIdentity, ...] | None:
        if not self.rows:
            return None
        return tuple(
            sorted(set(self.rows[0].conflicts).difference(self.rows[-1].conflicts))
        )


def _effect(
    rows: tuple[Counterfactual, ...], target: Callable[[Counterfactual], object]
) -> RevisionEffect:
    final = target(rows[-1])
    changed = target(rows[0]) != final
    minimal = []
    # Rows arrive in order of size. Propagate the existence of a matching
    # subset even through nonmatching supersets. Outcomes need not be monotone.
    contains: set[frozenset[str]] = set()
    for row in rows:
        names = frozenset(row.changes)
        if any(names - {name} in contains for name in names):
            contains.add(names)
            continue
        outcome = target(row)
        qualifies = outcome == final if changed else outcome != final
        if qualifies:
            minimal.append(row.changes)
            contains.add(names)
    if not changed:
        return RevisionEffect(False, (), (), tuple(minimal))
    necessary = set(minimal[0])
    for group in minimal[1:]:
        necessary.intersection_update(group)
    return RevisionEffect(True, tuple(minimal), tuple(sorted(necessary)), ())


def _inventory(problem: Problem, work: _Budget) -> tuple[ConflictIdentity, ...]:
    conflicts = []
    for search, rules in _conflict_searches(problem, work):
        key = _key(search.part, search.blocks)
        for core in search.all_cores(rules):
            conflicts.append(ConflictIdentity(*key, core))
    return tuple(sorted(conflicts))


def counterfactuals(
    before: Analysis,
    after: Analysis,
    groups: Mapping[str, str | Iterable[str]] | None,
    max_combinations: int,
    max_answers: int,
    limits: Limits,
    cancelled: Callable[[], bool] | None,
) -> CounterfactualReport:
    if (
        before._reused is None
        or not isinstance(after, Analysis)
        or after._reused is None
    ):
        raise ModelError("Counterfactuals require analyses returned by solve or replay")
    for name, value in (
        ("max_combinations", max_combinations),
        ("max_answers", max_answers),
    ):
        if type(value) is not int or value < 1:
            raise ModelError(f"{name} must be a positive integer")
    if not isinstance(limits, Limits):
        raise ModelError("Expected Limits for counterfactual search")
    comparison = before.compare(after)
    work = _Budget(limits, cancelled, backend=before.backend)
    changes: Mapping[str, _Names] = MappingProxyType({})

    def finish(
        status: _Status,
        rows: tuple[Counterfactual, ...] = (),
        *,
        invalid: _Names | None = None,
    ) -> CounterfactualReport:
        return CounterfactualReport(
            comparison,
            status,
            changes,
            invalid,
            rows,
            _effect(rows, lambda r: r.feasible) if rows else None,
            _effect(rows, lambda r: frozenset(tuple(a.items()) for a in r.answers))
            if rows
            else None,
            _effect(rows, lambda r: r.conflicts) if rows else None,
            max_combinations,
            max_answers,
            limits,
            work.nodes,
            work.revisions,
            work.flow_calls,
            work.flow_searches,
        )

    if not comparison.comparable:
        return finish("incomparable")
    left, right = before.problem, after.problem
    changes = revisions(left, right, groups)
    if len(changes) >= max_combinations.bit_length():
        return finish("combination_limit")

    remaining = max_answers
    results = []
    try:
        for size in range(len(changes) + 1):
            for chosen in combinations(changes, size):
                work._check(False)
                if not chosen:
                    problem = left
                elif size == len(changes):
                    problem = right
                else:
                    keys = {k for group in chosen for k in changes[group]}
                    try:
                        problem = mix(left, right, keys)
                    except ModelError:
                        # Two valid versions can mix into an invalid commitment.
                        return finish("invalid_combination", invalid=chosen)
                result = _answers(problem, before.project, work, remaining)
                if result is None:
                    return finish("answer_limit")
                answers, examples = result
                remaining -= len(answers)
                conflicts = () if answers else _inventory(problem, work)
                results.append(
                    Counterfactual(chosen, problem, answers, examples, conflicts)
                )
    except _Stopped:
        return finish(work.status)
    return finish("complete", tuple(results))
