# Python API

These signatures and descriptions are generated from the public classes
in the source tree. Start with [relations](relations.md) or
[solving a problem](solve.md) for executable examples.

The public type aliases use ordinary Python values. A `halm.Value` is
an integer, a string or a tuple of values. A `halm.Cover` and a
`halm.flow.Arc` are ordered pairs of string IDs. A `halm.flow.Quantity`
is an integer or a `fractions.Fraction`.

## Models and evidence

::: halm.Base
::: halm.Sheaf
::: halm.Relation
::: halm.Assignment
::: halm.Observation
::: halm.Assumption
::: halm.Coverage
::: halm.ModelError
::: halm.PathConflict

## Decisions and explanations

::: halm.Problem
::: halm.Limits
::: halm.Analysis
::: halm.ComponentResult
::: halm.Section
::: halm.Projection
::: halm.Comparison
::: halm.CheckResult
::: halm.Explanation
::: halm.Conflict

## Investigations

::: halm.Completion
::: halm.CompletionAnalysis
::: halm.Question
::: halm.QuestionScore
::: halm.Ranking
::: halm.DecisionScore
::: halm.DecisionRanking
::: halm.Inspection
::: halm.InspectionPlan
::: halm.InspectionReport
::: halm.AnalysisDiff
::: halm.ComponentChange
::: halm.Counterfactual
::: halm.CounterfactualReport
::: halm.RevisionEffect
::: halm.ConflictIdentity

## Allocation

::: halm.flow.Allocation
::: halm.flow.FlowResult
::: halm.flow.Reachability
::: halm.flow.FlowComponent
::: halm.flow.Cut
::: halm.AllocationRelation
::: halm.AllocatedSection
::: halm.BoundCut

## Adaptive allocation

See [choose checks as answers arrive](adaptive.md) and [use observed charges](observable.md)
for executable examples.

::: halm.adaptive.Check
::: halm.adaptive.Reply
::: halm.adaptive.Overruns
::: halm.adaptive.plan_allocation
::: halm.adaptive.Plan
::: halm.adaptive.Policy
::: halm.adaptive.audit_policy
::: halm.adaptive.PolicyAudit

## Measurements

::: halm.Metric
::: halm.MetricReport
::: halm.Disagreement
::: halm.ToleranceCheck

## Linear graphs

Install `halm[linear]` for these classes.

::: halm.linear.Edge
::: halm.linear.LinearSheaf
::: halm.linear.SectionSpace
::: halm.linear.CohomologySpace
::: halm.linear.Fit

## Robust calibration

Install `halm[robust]` on Python 3.13+ for [shared calibration errors](calibration.md).

::: halm.robust.compare_fits
::: halm.robust.FitComparison
::: halm.robust.Assessment
