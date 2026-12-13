"""One-step minimax decisions over a complete, bounded evidence analysis."""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from ._completions import CompletionAnalysis, _Status
from ._ranking import Question, _questions
from .finite import Value

type _Targets = frozenset[Value | None]


@dataclass(frozen=True, slots=True)
class DecisionScore:
    """Evidence counts and possible decision values after each observation."""

    question: Question
    counts: Mapping[Value, int]
    possibilities: Mapping[Value, _Targets]

    @property
    def worst_case(self) -> int:
        return max(map(len, self.possibilities.values()))


@dataclass(frozen=True, slots=True)
class DecisionRanking:
    """An empty best set means no guaranteed reduction or no complete ranking."""

    status: _Status | Literal["settled"]
    target: Question | None
    possibilities: _Targets
    scores: tuple[DecisionScore, ...]

    @property
    def best(self) -> tuple[DecisionScore, ...]:
        if not self.scores:
            return ()
        first = self.scores[0]
        worst = first.worst_case
        if worst == len(self.possibilities):
            return ()
        return tuple(
            s
            for s in self.scores
            if s.worst_case == worst and s.question.cost == first.question.cost
        )


def rank_decisions(
    analysis: CompletionAnalysis,
    questions: Iterable[Question],
    target: Question | None,
    cancelled: Callable[[], bool] | None,
) -> DecisionRanking:
    candidates = _questions(questions, analysis.fields)
    if target is not None:
        _questions((target,), analysis.project)
    if analysis.status != "complete":
        return DecisionRanking(analysis.status, target, frozenset(), ())

    # A single completion can still admit multiple decisions. Count it once
    # per observation, carrying *all* its target values to the same branch.
    alternatives: list[set[Value | None]] = []
    possible: set[Value | None] = set()
    for row in analysis.completions:
        if cancelled is not None and cancelled():
            return DecisionRanking("cancelled", target, frozenset(), ())
        outcomes: set[Value | None]
        if target is None:
            outcomes = {"feasible" if row.feasible else "infeasible"}
        elif not row.feasible:
            outcomes = {None}
        else:
            outcomes = {target._outcome(a) for a in row.answers}
        alternatives.append(outcomes)
        possible.update(outcomes)
    if len(possible) == 1:
        return DecisionRanking("settled", target, frozenset(possible), ())

    scores = []
    for question in candidates:
        counts = Counter[Value]()
        groups: dict[Value, set[Value | None]] = defaultdict(set)
        for row, values in zip(analysis.completions, alternatives, strict=True):
            if cancelled is not None and cancelled():
                return DecisionRanking("cancelled", target, frozenset(), ())
            key = question._outcome(row.evidence)
            counts[key] += 1
            groups[key].update(values)
        scores.append(
            DecisionScore(
                question,
                MappingProxyType(dict(counts)),
                MappingProxyType({k: frozenset(v) for k, v in groups.items()}),
            )
        )
    scores.sort(key=lambda s: (s.worst_case, s.question.cost, s.question.name))
    return DecisionRanking("complete", target, frozenset(possible), tuple(scores))
