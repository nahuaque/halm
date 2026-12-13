"""Finite relations and the values used in their stalks."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from numbers import Integral
from types import MappingProxyType
from typing import Any, Protocol

from ._base import ModelError, _check_id

__all__ = ["Relation", "Value"]

type Value = int | str | tuple[Value, ...]
type _Row = tuple[Value, ...]


class _Frame(Protocol):
    @property
    def columns(self) -> Iterable[object]: ...

    def itertuples(self, *, index: bool, name: None) -> Iterable[tuple[Any, ...]]: ...


def _check_value(value: Value) -> None:
    # Validate before hashing. True and 1 (likewise 1.0 and 1) compare equal.
    if type(value) is tuple:
        for item in value:
            _check_value(item)
    elif type(value) not in (int, str):
        raise ModelError(f"Expected a string, integer or tuple, got {value!r}")


def _sources(refs: Iterable[str]) -> tuple[str, ...]:
    if isinstance(refs, str):
        refs = (refs,)
    if not isinstance(refs, Iterable):
        raise ModelError("Expected an iterable of source IDs")
    distinct = set()
    for ref in refs:
        if type(ref) is not str or not ref.strip():
            raise ModelError(f"Invalid source reference {ref!r}")
        distinct.add(ref)
    return tuple(sorted(distinct))


@dataclass(frozen=True, slots=True)
class Relation:
    """Allowed rows over ordered field IDs, with optional citations per row."""

    name: str
    fields: tuple[str, ...]
    rows: tuple[_Row, ...]
    sources: Mapping[_Row, tuple[str, ...]]

    @classmethod
    def from_dataframe(
        cls,
        name: str,
        frame: _Frame,
        *,
        fields: Sequence[str] | None = None,
        source: str | None = None,
    ) -> "Relation":
        """Read selected columns in order, ignoring the index and pooling row citations."""
        columns = list(frame.columns)
        if len(set(columns)) != len(columns):
            raise ModelError("Duplicate DataFrame column")
        if source is not None:
            _check_id(source)
            if source not in columns:
                raise ModelError("Unknown source column")
        if fields is None:
            fields = tuple(c for c in columns if isinstance(c, str) and c != source)
            if len(fields) + int(source is not None) != len(columns):
                raise ModelError("Select named string columns")
        if isinstance(fields, str) or not isinstance(fields, Sequence):
            raise ModelError("Pass ordered field names")
        if any(c not in columns or c == source for c in fields):
            raise ModelError("Unknown or reserved field column")
        indices = [columns.index(c) for c in fields]
        ref = columns.index(source) if source is not None else None
        citations: dict[_Row, list[str]] = {}
        for values in frame.itertuples(index=False, name=None):
            # Nullable integer columns can yield NumPy integer scalars.
            row = tuple(
                int(v) if isinstance(v, Integral) and not isinstance(v, bool) else v
                for v in (values[i] for i in indices)
            )
            _check_value(row)
            refs = citations.setdefault(row, [])
            if ref is not None:
                refs.append(values[ref])
        return cls(name, fields, citations, sources=citations)

    def __init__(
        self,
        name: str,
        fields: Sequence[str],
        rows: Iterable[_Row],
        *,
        sources: Mapping[Any, Iterable[str]] | None = None,
    ) -> None:
        _check_id(name)
        if isinstance(fields, str) or not isinstance(fields, Sequence):
            raise ModelError("Pass an ordered sequence of field IDs")
        columns = tuple(fields)
        for column in columns:
            _check_id(column)
        if len(set(columns)) != len(columns):
            raise ModelError(f"Duplicate field in relation {name!r}")

        distinct: set[_Row] = set()
        for row in rows:
            if type(row) is not tuple or len(row) != len(columns):
                raise ModelError(
                    f"Expected a {len(columns)}-tuple in {name!r}, got {row!r}"
                )
            _check_value(row)
            distinct.add(row)

        citations: dict[_Row, tuple[str, ...]] = {}
        if sources is not None:
            for row, refs in sources.items():
                _check_value(row)
                if row not in distinct:
                    raise ModelError(f"Unknown cited row {row!r} in {name!r}")
                if ids := _sources(refs):
                    citations[row] = ids

        object.__setattr__(self, "name", name)
        object.__setattr__(self, "fields", columns)
        object.__setattr__(self, "rows", tuple(sorted(distinct, key=repr)))
        object.__setattr__(self, "sources", MappingProxyType(citations))
