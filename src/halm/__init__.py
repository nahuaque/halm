"""Computational sheaf theory on finite partially ordered sets."""

from ._allocation import AllocatedSection, AllocationRelation, BoundCut
from ._assignment import (
    Assignment,
    CheckResult,
    Comparison,
    Observation,
    Projection,
    Section,
)
from ._base import Base, Cover, ModelError
from ._diagnosis import Conflict, Explanation
from ._evidence import Assumption, Coverage
from ._search import Analysis, ComponentResult, Limits, Problem
from ._sheaf import PathConflict, Sheaf
from .finite import Relation, Value

__version__ = "0.1.0"

__all__ = [
    "AllocatedSection",
    "AllocationRelation",
    "Analysis",
    "Assignment",
    "Assumption",
    "Base",
    "BoundCut",
    "CheckResult",
    "Comparison",
    "ComponentResult",
    "Conflict",
    "Cover",
    "Coverage",
    "Explanation",
    "Limits",
    "ModelError",
    "Observation",
    "PathConflict",
    "Problem",
    "Projection",
    "Relation",
    "Section",
    "Sheaf",
    "Value",
]
