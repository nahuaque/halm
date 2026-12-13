"""Versioned JSON replay against a caller-supplied problem."""

import json
from collections.abc import Mapping
from dataclasses import asdict
from hashlib import sha256
from itertools import count
from types import MappingProxyType

from . import __version__
from ._allocation import AllocatedSection, AllocationRelation, BoundCut, _Amounts
from ._base import ModelError
from ._search import Analysis, ComponentResult, Limits, Problem, _Backend
from .flow import Quantity

_FORMAT = "halm.analysis/1"


def _backend(problem: Problem, backend: _Backend = "default") -> str:
    family = "finite" if problem.allocation is None else "finite-flow"
    return family + ("-backjump/1" if backend == "backjump" else "/1")


def _limits(problem: Problem, limits: Limits) -> dict[str, int]:
    # Keep existing finite-only records byte-for-byte reproducible.
    values = asdict(limits)
    if problem.allocation is None:
        defaults = Limits()
        for key in ("flow_calls", "flow_searches"):
            if values[key] == getattr(defaults, key):
                del values[key]
    return values


def _exact(value: Quantity | None) -> tuple[int, int] | None:
    return None if value is None else (value.numerator, value.denominator)


def _amounts(flow: _Amounts) -> list[object]:
    return [(arc, _exact(value)) for arc, value in sorted(flow.items())]


def _cut(failure: BoundCut) -> dict[str, object]:
    cut = failure.cut
    return {
        "choices": dict(failure.choices),
        "unit": cut.unit,
        "demands": cut.demands,
        "resources": cut.resources,
        "required": _exact(cut.required),
        "available": _exact(cut.available),
        "partial": _amounts(cut.partial),
    }


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(scope: str, value: object) -> str:
    return sha256(_canonical((_FORMAT, scope, value)).encode("ascii")).hexdigest()


def allocation_inputs(
    link: AllocationRelation,
) -> tuple[dict[str, object], dict[str, object]]:
    """Split topology and evidence identically for replay and component comparison."""
    base = link.base
    topology: dict[str, object] = {
        "unit": base.unit,
        "mode": base.mode,
        "demands": tuple(base.demands),
        "resources": tuple(base.capacities),
        "eligible": base.eligible,
        "when": list(link.when.items()),
    }
    evidence: dict[str, object] = {
        "demands": {c: _exact(q) for c, q in base.demands.items()},
        "capacities": {c: _exact(q) for c, q in base.capacities.items()},
        "fixed": _amounts(base.fixed),
        "coverage": [asdict(record) for record in base.evidence],
    }
    # Keep records without quantity controls byte-for-byte unchanged.
    if link.quantities:
        topology["quantity_controls"] = {
            key: (cell, tuple(table)) for key, (cell, table) in link.quantities.items()
        }
        evidence["quantities"] = {
            key: [(v, _exact(q)) for v, q in table.items()]
            for key, (_, table) in link.quantities.items()
        }
    return topology, evidence


def problem_inputs(problem: Problem) -> tuple[dict[str, object], dict[str, object]]:
    model = problem.model
    # Covers and stalks already have canonical order. Represent non-string
    # lookup keys as values in pairs, never coerced JSON object keys.
    structure: dict[str, object] = {
        "stalks": dict(model.stalks),
        "maps": [
            (edge, list(model.restrictions[edge].items())) for edge in model.base.covers
        ],
    }
    evidence: dict[str, object] = {
        "sources": sorted(model.sources.items(), key=repr),
        # Keep the analysis/1 wire order independent of presentation order.
        "observed": [
            asdict(item)
            for item in sorted(
                problem.observed.observations, key=lambda o: repr((o.cell, o.value))
            )
        ],
        "coverage": [asdict(record) for record in problem.coverage],
        "assumptions": [asdict(rule) for rule in problem.assumptions],
    }
    if problem.allocation is not None:
        structure["allocation"], evidence["allocation"] = allocation_inputs(
            problem.allocation
        )
    return structure, evidence


def digests(
    problem: Problem, project: tuple[str, ...], limits: Limits, backend: _Backend
) -> Mapping[str, str]:
    structure, evidence = problem_inputs(problem)
    return MappingProxyType(
        {
            "model": _digest("model", structure),
            "evidence": _digest("evidence", evidence),
            "query": _digest("query", project),
            "configuration": _digest(
                "configuration",
                (_backend(problem, backend), _limits(problem, limits)),
            ),
        }
    )


def _claims(result: Analysis | ComponentResult, composed: bool) -> dict[str, object]:
    claims: dict[str, object] = {
        "evidence": result.evidence,
        "feasibility": result.feasibility,
        "multiplicity": result.multiplicity,
        "computation": result.computation,
        "forced": dict(result.forced),
        "nodes": result.nodes,
        "revisions": result.revisions,
    }
    if composed:
        claims["flow_calls"] = result.flow_calls
        claims["flow_searches"] = result.flow_searches
        if isinstance(result, Analysis):
            claims["cancel_after"] = result.cancel_after
            claims["allocations"] = [
                _amounts(w.allocation)
                for w in result.witnesses
                if isinstance(w, AllocatedSection)
            ]
        else:
            claims["missing"] = result.missing
            claims["allocations"] = [_amounts(a) for a in result.allocations]
            claims["cuts"] = [_cut(c) for c in result.cuts]
    return claims


def _legacy_digest(problem: Problem, limits: Limits, producer: str) -> str:
    return _digest(
        "configuration", (producer, _backend(problem), _limits(problem, limits))
    )


def encode(analysis: Analysis) -> str:
    composed = analysis.problem.allocation is not None
    version = analysis._producer or __version__
    inputs = dict(analysis.digests)
    if analysis._legacy_config:
        inputs["configuration"] = _legacy_digest(
            analysis.problem, analysis.limits, version
        )
    return _canonical(
        {
            "format": _FORMAT,
            "version": version,
            "backend": _backend(analysis.problem, analysis.backend),
            "limits": _limits(analysis.problem, analysis.limits),
            "project": analysis.project,
            "digests": inputs,
            "result": {
                **_claims(analysis, composed),
                "witnesses": [dict(w.values) for w in analysis.witnesses],
                "components": [
                    {
                        **_claims(part, composed),
                        "cells": part.cells,
                        "project": part.project,
                        "coverage": [asdict(record) for record in part.coverage],
                        "witnesses": [dict(values) for values in part.witnesses],
                    }
                    for part in analysis.components
                ],
            },
        }
    )


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ModelError("Duplicate JSON key in record")
    return obj


def replay(
    problem: Problem, record: str, limits: Limits, strict_version: bool
) -> Analysis:
    """Rebuild checked sections instead of trusting claims or executing stored code."""
    try:
        data = json.loads(record, object_pairs_hook=_unique)
        version = data["version"]
        backend: _Backend = (
            "backjump"
            if data["backend"] == _backend(problem, "backjump")
            else "default"
        )
        if data["format"] != _FORMAT or data["backend"] != _backend(problem, backend):
            raise ModelError("Unsupported replay format or backend")
        if type(version) is not str or not version.strip():
            raise ModelError("Invalid producer version")
        if strict_version and version != __version__:
            raise ModelError("Replay requires the same library version")
        if not isinstance(data["project"], list):
            raise ModelError("Expected replay projection")
        project = tuple(data["project"])
        stored = Limits(**data["limits"])
        result = data["result"]
        nodes, revisions = result["nodes"], result["revisions"]
        if (
            type(nodes) is not int
            or type(revisions) is not int
            or min(nodes, revisions) < 0
        ):
            raise ModelError("Invalid replay work counts")
        interrupted = result["computation"] == "cancelled"
        cutoff = nodes + revisions
        if interrupted and problem.allocation is not None:
            cutoff = result["cancel_after"]
            if type(cutoff) is not int or cutoff < 0:
                raise ModelError("Invalid cancellation checkpoint")
        canonical = _canonical(data)
    except ModelError:
        raise
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        raise ModelError("Invalid analysis record") from exc

    if (
        stored.nodes > limits.nodes
        or stored.revisions > limits.revisions
        or stored.examples > limits.examples
        or stored.flow_calls > limits.flow_calls
        or stored.flow_searches > limits.flow_searches
    ):
        raise ModelError("Stored limits exceed replay ceilings")
    expected = dict(digests(problem, project, stored, backend))
    legacy = data["digests"] != expected
    if legacy:
        # Early analysis/1 writers included the producer in the configuration.
        expected["configuration"] = _legacy_digest(problem, stored, version)
        if backend != "default" or data["digests"] != expected:
            raise ModelError("Replay input digests do not match")

    # Flow searches also poll inside residual graph traversal.
    polls = count()

    def stopped() -> bool:
        return next(polls) == cutoff

    actual = problem.solve(
        project=project,
        limits=stored,
        cancelled=stopped if interrupted else None,
        backend=backend,
    )
    object.__setattr__(actual, "_producer", version)
    object.__setattr__(actual, "_legacy_config", legacy)
    if actual.to_json() != canonical or not all(
        problem.verify(w) for w in actual.witnesses
    ):
        raise ModelError("Replay did not reproduce the recorded result")
    return actual
