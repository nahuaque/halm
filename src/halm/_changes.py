"""Compare immutable analyses and identify exact local search inputs."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from ._base import ModelError
from ._replay import allocation_inputs
from ._search import Analysis, ComponentResult, Problem, _Blocks, _components, _Part
from .finite import Value

# Standalone allocation pools have no finite cells. Demands distinguish
# them even when the allocation and finite namespaces use the same IDs.
type _Key = tuple[tuple[str, ...], tuple[str, ...]]


@dataclass(frozen=True, slots=True)
class ComponentChange:
    """One matched group or one side of an addition, removal, join or split."""

    cells: tuple[str, ...]
    demands: tuple[str, ...]
    before: ComponentResult | None
    after: ComponentResult | None
    changed_inputs: tuple[str, ...] | None


@dataclass(frozen=True, slots=True)
class AnalysisDiff:
    """Descriptive differences. Check comparability before interpreting changes."""

    before_version: str
    after_version: str
    changed_inputs: tuple[str, ...]
    changed_claims: tuple[str, ...]
    forced_changes: Mapping[str, tuple[Value | None, Value | None]]
    components: tuple[ComponentChange, ...]
    incomparable_reasons: tuple[str, ...]

    @property
    def comparable(self) -> bool:
        """Both decisions are complete and closed under the same rules and query."""
        return not self.incomparable_reasons


@dataclass(frozen=True, slots=True)
class _Inputs:
    model: tuple[object, ...]
    evidence: tuple[object, ...]
    query: tuple[str, ...]


def _key(part: _Part, blocks: _Blocks) -> _Key:
    demands = tuple(sorted(d for block in blocks for d in block.base.demands))
    return tuple(sorted(part)), demands


class _Index:
    """Group provenance once, including citations that don't affect pinned domains."""

    def __init__(self, problem: Problem, requested: set[str]) -> None:
        self.model = problem.model
        self.requested = requested
        self.records: dict[str, list[object]] = defaultdict(list)
        for (cell, value), sources in sorted(self.model.sources.items(), key=repr):
            self.records[cell].append((value, sources))
        for obs in problem.observed.observations:
            self.records[obs.cell].append(obs)
        for rule in problem.assumptions:
            self.records[rule.cell].append(rule)
        for record in problem.coverage:
            self.records[record.cell].append(record)

    def inputs(self, key: _Key, part: _Part, blocks: _Blocks) -> _Inputs:
        cells, _ = key
        pools = tuple(allocation_inputs(block) for block in blocks)
        # Preserve incident edge and pool order. Both affect bounded traversal.
        return _Inputs(
            model=(
                tuple((c, self.model.stalks[c], part[c]) for c in cells),
                tuple(
                    self.model.restrictions[e]
                    for c in cells
                    for e in part[c]
                    if e[0] == c
                ),
                tuple(topology for topology, _ in pools),
            ),
            evidence=(
                tuple((c, self.records[c]) for c in cells if c in self.records),
                tuple(data for _, data in pools),
            ),
            query=tuple(c for c in cells if c in self.requested),
        )


def _groups(analysis: Analysis) -> dict[_Key, tuple[_Inputs, ComponentResult]]:
    index = _Index(analysis.problem, set(analysis.project))
    result = {}
    for (part, blocks), decision in zip(
        _components(analysis.problem), analysis.components, strict=True
    ):
        key = _key(part, blocks)
        result[key] = index.inputs(key, part, blocks), decision
    return result


class _Reuse:
    """A per-solve lookup, never a global cache or a chain of prior versions."""

    def __init__(
        self, previous: Analysis, problem: Problem, requested: set[str]
    ) -> None:
        self.previous = _groups(previous)
        self.index = _Index(problem, requested)

    def lookup(self, part: _Part, blocks: _Blocks) -> ComponentResult | None:
        key = _key(part, blocks)
        if key in self.previous:
            old, result = self.previous[key]
            if old == self.index.inputs(key, part, blocks):
                return result
        return None


def _changes(before: Analysis, after: Analysis) -> tuple[ComponentChange, ...]:
    left, right = _groups(before), _groups(after)
    changes = []
    for key in sorted(left.keys() | right.keys()):
        if key not in left:
            changes.append(ComponentChange(*key, None, right[key][1], None))
        elif key not in right:
            changes.append(ComponentChange(*key, left[key][1], None, None))
        else:
            old, first = left[key]
            new, second = right[key]
            scopes = tuple(
                name
                for name in ("model", "evidence", "query")
                if getattr(old, name) != getattr(new, name)
            )
            if scopes or first != second:
                changes.append(ComponentChange(*key, first, second, scopes))
    return tuple(changes)


def compare(before: Analysis, after: Analysis) -> AnalysisDiff:
    if not isinstance(after, Analysis):
        raise ModelError("Expected an Analysis to compare")
    left, right = before.digests, after.digests
    changed = tuple(name for name in left if left[name] != right[name])
    claims = tuple(
        name
        for name in ("evidence", "feasibility", "multiplicity", "computation", "forced")
        if getattr(before, name) != getattr(after, name)
    )
    forced = {
        c: (before.forced.get(c), after.forced.get(c))
        for c in sorted(before.forced.keys() | after.forced.keys())
        if before.forced.get(c) != after.forced.get(c)
    }
    reasons = [name for name in changed if name != "evidence"]
    if before.evidence != "closed" or after.evidence != "closed":
        reasons.append("evidence")
    if before.computation != "complete" or after.computation != "complete":
        reasons.append("computation")
    return AnalysisDiff(
        before.version,
        after.version,
        changed,
        claims,
        MappingProxyType(forced),
        _changes(before, after),
        tuple(reasons),
    )
