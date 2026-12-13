"""Computational sheaf theory on finite partially ordered sets."""

__version__ = "0.2.0.dev0"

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
from ._changes import AnalysisDiff, ComponentChange
from ._completions import Completion, CompletionAnalysis
from ._counterfactuals import (
    ConflictIdentity,
    Counterfactual,
    CounterfactualReport,
    RevisionEffect,
)
from ._decisions import DecisionRanking, DecisionScore
from ._diagnosis import Conflict, Explanation
from ._evidence import Assumption, Coverage
from ._inspections import Inspection, InspectionPlan, InspectionReport
from ._ranking import Question, QuestionScore, Ranking
from ._search import Analysis, ComponentResult, Limits, Problem
from ._sheaf import PathConflict, Sheaf
from .finite import Relation, Value
from .metric import Disagreement, Metric, MetricReport, ToleranceCheck

__all__ = [
    "AllocatedSection",
    "AllocationRelation",
    "Analysis",
    "AnalysisDiff",
    "Assignment",
    "Assumption",
    "Base",
    "BoundCut",
    "CheckResult",
    "Comparison",
    "Completion",
    "CompletionAnalysis",
    "ComponentChange",
    "ComponentResult",
    "Conflict",
    "ConflictIdentity",
    "Counterfactual",
    "CounterfactualReport",
    "Cover",
    "Coverage",
    "DecisionRanking",
    "DecisionScore",
    "Disagreement",
    "Explanation",
    "Inspection",
    "InspectionPlan",
    "InspectionReport",
    "Limits",
    "Metric",
    "MetricReport",
    "ModelError",
    "Observation",
    "PathConflict",
    "Problem",
    "Projection",
    "Question",
    "QuestionScore",
    "Ranking",
    "Relation",
    "RevisionEffect",
    "Section",
    "Sheaf",
    "ToleranceCheck",
    "Value",
]
