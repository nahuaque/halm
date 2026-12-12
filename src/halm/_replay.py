"""Versioned JSON replay against a caller-supplied problem."""

import json
from collections.abc import Mapping
from dataclasses import asdict
from hashlib import sha256
from itertools import count
from types import MappingProxyType

from . import __version__
from ._base import ModelError
from ._search import Analysis, ComponentResult, Limits, Problem

_FORMAT = "halm.analysis/1"
_BACKEND = "finite/1"


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(scope: str, value: object) -> str:
    return sha256(_canonical((_FORMAT, scope, value)).encode("ascii")).hexdigest()


def digests(
    problem: Problem, project: tuple[str, ...], limits: Limits
) -> Mapping[str, str]:
    model = problem.model
    # Covers and stalks already have canonical order. Represent non-string
    # lookup keys as values in pairs, never coerced JSON object keys.
    structure = {
        "stalks": dict(model.stalks),
        "maps": [
            (edge, list(model.restrictions[edge].items())) for edge in model.base.covers
        ],
    }
    evidence = {
        "sources": sorted(model.sources.items(), key=repr),
        "observed": [asdict(item) for item in problem.observed.observations],
        "coverage": [asdict(record) for record in problem.coverage],
        "assumptions": [asdict(rule) for rule in problem.assumptions],
    }
    return MappingProxyType(
        {
            "model": _digest("model", structure),
            "evidence": _digest("evidence", evidence),
            "query": _digest("query", project),
            "configuration": _digest(
                "configuration", (__version__, _BACKEND, asdict(limits))
            ),
        }
    )


def _claims(result: Analysis | ComponentResult) -> dict[str, object]:
    return {
        "evidence": result.evidence,
        "feasibility": result.feasibility,
        "multiplicity": result.multiplicity,
        "computation": result.computation,
        "forced": dict(result.forced),
        "nodes": result.nodes,
        "revisions": result.revisions,
    }


def encode(analysis: Analysis) -> str:
    return _canonical(
        {
            "format": _FORMAT,
            "version": __version__,
            "backend": _BACKEND,
            "limits": asdict(analysis.limits),
            "project": analysis.project,
            "digests": dict(analysis.digests),
            "result": {
                **_claims(analysis),
                "witnesses": [dict(w.values) for w in analysis.witnesses],
                "components": [
                    {
                        **_claims(part),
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
        raise ModelError("Duplicate JSON key in replay record")
    return obj


def replay(problem: Problem, record: str, limits: Limits) -> Analysis:
    """Rebuild checked sections instead of trusting claims or executing stored code."""
    try:
        data = json.loads(record, object_pairs_hook=_unique)
        if (data["format"], data["version"], data["backend"]) != (
            _FORMAT,
            __version__,
            _BACKEND,
        ):
            raise ModelError("Unsupported replay format, version or backend")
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
        canonical = _canonical(data)
    except ModelError:
        raise
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        raise ModelError("Invalid analysis record") from exc

    if (
        stored.nodes > limits.nodes
        or stored.revisions > limits.revisions
        or stored.examples > limits.examples
    ):
        raise ModelError("Stored limits exceed replay ceilings")
    if data["digests"] != digests(problem, project, stored):
        raise ModelError("Replay input digests do not match")

    # The search polls immediately before each node and each revision.
    # A cancelled run finished exactly this many units before its final poll.
    polls = count()

    def stopped() -> bool:
        return next(polls) == nodes + revisions

    actual = problem.solve(
        project=project, limits=stored, cancelled=stopped if interrupted else None
    )
    if actual.to_json() != canonical or not all(
        problem.verify(w) for w in actual.witnesses
    ):
        raise ModelError("Replay did not reproduce the recorded result")
    return actual
