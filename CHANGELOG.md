# Changelog

Package versions identify releases. The HL numbers in the design notes
identify individual pieces of work. Development builds use a `.devN`
suffix until the next release.

## Unreleased · 0.2.0.dev0

### Decisions and investigation

- Check [single-unit transfers under fixed subtotals](docs/allocation.md#unit-transfers-under-fixed-subtotals)
  with `Allocation.reachability()`. For small integer models, find which
  resource distributions are mutually reachable and get a checkable
  allocation for each one.
- Evaluate bounded evidence completions and rank observations for a decision.
  Use `CompletionAnalysis.rank_for_decision()`. The original
  `rank_questions()` method remains available.
- Find minimum-cost inspection plans for overlapping conflicts.
- Use `halm.adaptive.plan_allocation()` to minimize worst-case verification
  cost and find the smallest set of checks needed across all branches.
  See the [guide](docs/adaptive.md) and [retention bounds](docs/retention.md).
- Share a [retrieval overrun limit](docs/overruns.md) across checks.
  Link extra costs to the same cases as evidence availability, then use
  `halm.adaptive.audit_policy()` to verify every branch and price a worst path.
- Set `Overruns(..., observable=True)` to [choose the next check after
  seeing the charge](docs/observable.md). Use `Policy.follow(reply, extra=amount)`
  for partial or full charges. The audit reports each step's extra cost.
- Explore [partial charge feedback](docs/charge-bands.md) in a research
  example with a late flag, shared thresholds and thresholds chosen after
  earlier replies. The public planning and audit APIs are unchanged.
- Compare [source budgets and standby fees](docs/source-budgets.md) in
  a research example. Test which savings survive a fixed catalogue
  and how many binary lookups can replace a more precise charge.
- Stress policies under [bounded cap exceptions](docs/cap-exceptions.md)
  in a research example. Compare missing-branch recovery, shifted charge
  thresholds and replanning with the same sources.
- Plan for [cap exceptions without expanding the cases](docs/implicit-exceptions.md)
  in a research example. Compare prices, retained checks and search costs
  with the expanded model and replay the policies in the original cases.
- Let finite choices control allocation quantities and compare subsets
  of evidence revisions.
- Try `solve(backend="backjump")` for problems with many decisions
  unrelated to a conflict. The default search order is unchanged.

### Records and presentation

- Replay compatible records across package versions. Use
  `strict_version=True` to require an exact version match. Existing
  records retain their content IDs.
- Save complete problems with `Problem.to_json()` and load them with
  `Problem.from_json()`. Check snapshots with `halm check` and verify
  stored analyses with `halm replay`.
- Read concise analysis summaries in terminals and notebooks. Observations
  now sort by cell, type and value, including numeric order for integers.
- Import DataFrame columns and row citations with `Relation.from_dataframe()`.
  Export problems and analyses to Graphviz DOT.

### Mathematics and documentation

- Preserve the hybrid calibration benchmark's dimension-eight split
  across Residopt's SDP and spectral SOCP formulations.
- Compute consistency radii for complete finite assignments and first
  cohomology for linear sheaves on graphs.
- Compare ordinary and robust fits under [shared calibration errors](docs/calibration.md)
  with `halm.robust.compare_fits()`. Install `halm[robust]` on Python
  3.13+ for Residopt 0.3 and CVXPY. Run the
  [network benchmark](docs/calibration-benchmark.md) to compare checked
  formulations and repeated updates.
- Browse [task guides](docs/index.md) and build the searchable reference
  from source. CI exercises the examples, generated solver comparisons,
  static checks and core and linear wheels on Python 3.12 through 3.14.

## 0.1.0

- Model finite sheaves, relations, observations and coverage.
- Search projected answers, explain conflicts and verify replay records.
- Allocate shared capacity with exact quantities and verifiable cuts.
- Compare analyses, reuse components and rank the next observations.
- Measure local disagreement and fit linear sheaves with the numerical extra.
