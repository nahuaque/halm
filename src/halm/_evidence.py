"""Declared coverage and named, removable domain restrictions."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from ._base import ModelError, _check_id
from .finite import Value, _check_value, _sources

type _Status = Literal["closed", "open", "incomparable"]


@dataclass(frozen=True, slots=True)
class Coverage:
    """One source's coverage of a cell. An open source identifies a missing input."""

    cell: str
    source: str
    status: _Status
    reason: str | None = None

    def __post_init__(self) -> None:
        _check_id(self.cell)
        _check_id(self.source)
        if self.status not in ("closed", "open", "incomparable"):
            raise ModelError("Unknown evidence status")
        if self.reason is not None and (
            type(self.reason) is not str or not self.reason.strip()
        ):
            raise ModelError("Expected a nonempty coverage reason")
        if self.status == "incomparable" and self.reason is None:
            raise ModelError("Incomparable sources require a reason")


def _status(coverage: Iterable[Coverage]) -> _Status:
    statuses = {item.status for item in coverage}
    if "incomparable" in statuses:
        return "incomparable"
    return "open" if "open" in statuses else "closed"


@dataclass(frozen=True, slots=True)
class Assumption:
    """A named subset of one stalk, including a subset of a relation's rows."""

    name: str
    cell: str
    allowed: tuple[Value, ...]
    sources: tuple[str, ...]

    def __init__(
        self,
        name: str,
        cell: str,
        allowed: Iterable[Value],
        *,
        sources: Iterable[str] = (),
    ) -> None:
        _check_id(name)
        _check_id(cell)
        if isinstance(allowed, (str, bytes)):
            raise ModelError("Pass a collection of allowed values")
        values = set()
        for value in allowed:
            _check_value(value)
            values.add(value)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "cell", cell)
        object.__setattr__(self, "allowed", tuple(sorted(values, key=repr)))
        object.__setattr__(self, "sources", _sources(sources))
