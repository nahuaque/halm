"""Exact worst-case rankings over distinct projected answers."""

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from types import MappingProxyType
from typing import Any, Literal

from ._base import ModelError, _check_id
from ._search import (
    Analysis,
    Limits,
    _Bindings,
    _Budget,
    _components,
    _extensions,
    _restrict,
    _Stopped,
    _Values,
)
from .finite import Value, _check_value

type _Status = Literal[
    "complete",
    "unique",
    "infeasible",
    "open",
    "incomparable",
    "limited",
    "cancelled",
    "answer_limit",
]


@dataclass(frozen=True, slots=True)
class Question:
    """Observe projected fields directly or map their values to outcome labels."""

    name: str
    fields: tuple[str, ...]
    cost: int | Fraction
    outcomes: Mapping[Value, Value] | None

    def __init__(
        self,
        name: str,
        fields: str | Sequence[str],
        *,
        cost: int | Fraction = 0,
        outcomes: Mapping[Any, Value] | None = None,
    ) -> None:
        _check_id(name)
        if not isinstance(fields, Sequence) or not fields:
            raise ModelError("A question needs at least one projected field")
        columns = (fields,) if isinstance(fields, str) else tuple(fields)
        for column in columns:
            _check_id(column)
        if len(set(columns)) != len(columns):
            raise ModelError(f"Duplicate field in question {name!r}")
        if type(cost) not in (int, Fraction) or cost < 0:
            raise ModelError(
                "Observation cost must be a nonnegative integer or Fraction"
            )
        if outcomes is not None:
            if not isinstance(outcomes, Mapping):
                raise ModelError("Expected an outcome table")
            for key, label in outcomes.items():
                _check_value(key)
                _check_value(label)
                if len(columns) > 1 and (
                    type(key) is not tuple or len(key) != len(columns)
                ):
                    raise ModelError(
                        f"Expected a {len(columns)}-tuple in question {name!r}"
                    )
            outcomes = MappingProxyType(dict(outcomes))
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "fields", columns)
        object.__setattr__(self, "cost", cost)
        object.__setattr__(self, "outcomes", outcomes)

    def _outcome(self, answer: _Values) -> Value:
        key = (
            answer[self.fields[0]]
            if len(self.fields) == 1
            else tuple(answer[c] for c in self.fields)
        )
        if self.outcomes is None:
            return key
        if key not in self.outcomes:
            raise ModelError(f"Question {self.name!r} has no outcome for {key!r}")
        return self.outcomes[key]


@dataclass(frozen=True, slots=True)
class QuestionScore:
    """How many projected answers remain for each possible observation."""

    question: Question
    counts: Mapping[Value, int]

    @property
    def worst_case(self) -> int:
        return max(self.counts.values())


@dataclass(frozen=True, slots=True)
class Ranking:
    """The result and independent work budget of a next-observation search."""

    analysis_version: str
    status: _Status
    answer_count: int | None
    scores: tuple[QuestionScore, ...]
    max_answers: int
    limits: Limits
    nodes: int
    revisions: int
    flow_calls: int
    flow_searches: int

    @property
    def best(self) -> tuple[QuestionScore, ...]:
        """Keep all equally useful, equally costly winners. Skip constant questions."""
        if not self.scores:
            return ()
        worst = self.scores[0].worst_case
        if worst == self.answer_count:
            return ()
        cost = self.scores[0].question.cost
        return tuple(
            score
            for score in self.scores
            if score.worst_case == worst and score.question.cost == cost
        )


class _AnswerLimit(Exception):
    """The Cartesian product exceeds the caller's bound."""


def _partitions(
    analysis: Analysis, questions: tuple[Question, ...], max_answers: int, work: _Budget
) -> tuple[int, tuple[QuestionScore, ...]]:
    problem = analysis.problem
    domains = problem._pinned()
    _restrict(domains, problem.assumptions)
    groups = []
    total = 1
    for result, (part, blocks) in zip(
        analysis.components, _components(problem), strict=True
    ):
        # A unique component contributes one known projection even when there
        # are many ways to complete its hidden cells or allocate resources.
        if result.multiplicity == "one":
            continue
        root = {c: domains[c] for c in result.cells}
        edges = tuple(e for c in result.cells for e in part[c] if e[0] == c)
        answers: list[dict[str, Value]] = []
        for witness in _extensions(
            problem.model,
            part,
            root,
            edges,
            domains,
            work,
            _Bindings(blocks),
            frozenset(result.project),
        ):
            if (len(answers) + 1) * total > max_answers:
                raise _AnswerLimit
            answers.append({c: witness[c] for c in result.project})
        if len(answers) < 2:
            raise RuntimeError("Enumeration did not reproduce projected ambiguity")
        total *= len(answers)
        groups.append(answers)

    # Count only after exhausting every component. Stream the product so
    # questions can span groups without retaining global witnesses.
    counts = [Counter[Value]() for _ in questions]
    answer = dict(analysis.forced)
    for combination in product(*groups):
        work._check(False)
        for local in combination:
            answer.update(local)
        for question, counter in zip(questions, counts, strict=True):
            counter[question._outcome(answer)] += 1
    scores = [
        QuestionScore(q, MappingProxyType(dict(counter)))
        for q, counter in zip(questions, counts, strict=True)
    ]
    scores.sort(key=lambda s: (s.worst_case, s.question.cost, s.question.name))
    return total, tuple(scores)


def _questions(
    questions: Iterable[Question], fields: tuple[str, ...]
) -> tuple[Question, ...]:
    candidates = tuple(questions)
    names = set()
    project = set(fields)
    for question in candidates:
        if not isinstance(question, Question):
            raise ModelError("Expected a Question")
        if question.name in names:
            raise ModelError(f"Duplicate question {question.name!r}")
        names.add(question.name)
        if not project.issuperset(question.fields):
            raise ModelError(f"Question {question.name!r} uses an unprojected field")
    return candidates


def rank_questions(
    analysis: Analysis,
    questions: Iterable[Question],
    max_answers: int,
    limits: Limits,
    cancelled: Callable[[], bool] | None,
) -> Ranking:
    if type(max_answers) is not int or max_answers < 1:
        raise ModelError("max_answers must be a positive integer")
    if not isinstance(limits, Limits):
        raise ModelError("Expected Limits for ranking")
    candidates = _questions(questions, analysis.project)

    work = _Budget(limits, cancelled, backend=analysis.backend)

    def finish(
        status: _Status,
        count: int | None = None,
        scores: tuple[QuestionScore, ...] = (),
    ) -> Ranking:
        return Ranking(
            analysis.version,
            status,
            count,
            scores,
            max_answers,
            limits,
            work.nodes,
            work.revisions,
            work.flow_calls,
            work.flow_searches,
        )

    if analysis.computation != "complete":
        return finish(analysis.computation)
    if analysis.evidence != "closed":
        return finish(analysis.evidence)
    if analysis.feasibility == "infeasible":
        return finish("infeasible", 0)
    if analysis.multiplicity == "one":
        return finish("unique", 1)
    # Each ambiguous component contributes at least two independent answers.
    # Reject an oversized product even before enumerating its first factor.
    ambiguous = sum(c.multiplicity == "multiple" for c in analysis.components)
    if ambiguous >= max_answers.bit_length():
        return finish("answer_limit")
    try:
        count, scores = _partitions(analysis, candidates, max_answers, work)
    except _AnswerLimit:
        return finish("answer_limit")
    except _Stopped:
        return finish(work.status)
    return finish("complete", count, scores)
