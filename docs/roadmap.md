# Implementation history

Each increment produces a runnable example or benchmark and acceptance
tests. Package releases are listed in the [changelog](https://github.com/nahuaque/halm/blob/main/CHANGELOG.md).

## Exact finite models

| Increment | Deliverable | Acceptance checks |
| --- | --- | --- |
| **HL01** | [Package, immutable finite base, stalks and maps](cells.md) | Install a wheel offline in a clean environment. Reject duplicate IDs, cycles and invalid maps. Accept a commuting diamond and report both paths for a failing one. |
| **HL02** | [Assignment checks, sections and the relation constructor](observations.md) | Compare the explicit and compiled scheduling models. Distinguish missing values from mismatches. Project two sensors into a shared unit with citations. |
| **HL03** | [Bounded search, witnesses and projected answers](solve.md) | Compare small diagrams against exhaustive enumeration. Reject the two-color triangle. Verify a unique projection with several full sections. Stop after one witness without claiming uniqueness. |
| **HL04** | [Evidence coverage, conflict diagnosis and replay](conflicts.md) | Cover the four scheduling cases, including missing capacity. Verify every minimal conflict by deletion. Reorder rows without changing the answer. Round-trip a result and verify its witness. |

The finite API covers the opening example, including the missing observation
in the last case.

## Composed constraints

| Increment | Deliverable | Acceptance checks |
| --- | --- | --- |
| **HL05** | [Exact bipartite allocation](allocation.md) | Test zero capacity, rational splits, integer units, fixed arcs and missing coverage. Verify conservation and cut certificates against small exhaustive cases. |
| **HL06** | [Finite choices with implicit allocation relations](compose.md) | Reproduce the scheduling table without enumerating allocations. Remove the co-location rule and recover the mixed solution. Verify shared slots cannot be consumed twice. |
| **HL07** | [Public examples and comparative benchmarks](examples.md) | Compare synthetic scheduling and business reconciliation cases with a direct calculation. Include conflicting rules and incomplete data. Report verdicts, work counts, latency and peak memory. Explain any differences. |

## Change and investigation

The [tank investigation](investigate.md) combines the comparison
API from HL08 with next-observation ranking from HL09.

| Increment | Deliverable | Acceptance checks |
| --- | --- | --- |
| **HL08** | [Versioned comparison and reuse of unchanged components](compare.md) | Replay an earlier result after a correction. Compare incremental and fresh solves as relations join or split components. Separate changes to data, model and query. |
| **HL09** | [Next-observation ranking](questions.md) | Prefer a two-versus-two split to a three-versus-one split at equal cost. Preserve ties. Suppress exact ranking when the answer set is incomplete. |
| **HL10** | [End-to-end investigation example](investigate.md) | Follow a synthetic sensor network through a missing reading, a late observation and a calibration change. Identify what changed, preserve prior results and verify the suggested next reading. |

## Optional research track

The linear and metric modules extend the assignment model.

| Increment | Deliverable | Acceptance checks |
| --- | --- | --- |
| **HL11** | [Sparse linear sheaves on graphs, coboundary, Laplacian and anchored least squares](linear.md) | Check that the constant scalar sheaf on a connected graph has a one-dimensional section space. Reverse edge orientation and verify an unchanged Laplacian. Compare sparse and dense answers. |
| **HL12** | [Metric assignments, local disagreement and tolerance sweeps](metrics.md) | Show per-comparison units and scales. Refuse an aggregate across incompatible scales. Check monotonicity on fixed complete examples. Keep estimates separate from observations. |

See the [linear module contract](linear.md) for
orientation, numerical tolerances and residuals, and the
[metric contract](metrics.md) for distances and coverage.

## Bounded investigations

| Increment | Deliverable | Acceptance checks |
| --- | --- | --- |
| **HL13** | [Bounded completions](completions.md) | Separate universal feasibility, common answers and conditional fields. Recheck correlated inputs and withhold incomplete reports. |
| **HL14** | [Decision-specific ranking](decisions.md) | Prefer the check that settles feasibility over a balanced split. Change the target, preserve ties and compare all binary decision tables with direct enumeration. |
| **HL15** | [Least-cost inspections](inspections.md) | Cover overlapping conflicts, charge shared checks once, verify all tied plans against exhaustive subsets and withhold interrupted optima. |
| **HL16** | [Conditional quantities](quantities.md) | Combine eligibility, demand and capacity in one graph. Check exact conversions, partial cuts, replay and all two-by-two eligibility graphs against direct integer splits. |
| **HL17** | [Counterfactual comparisons](revisions.md) | Test joint, alternative and offsetting revisions against every three-input Boolean table. Compare all minimal conflicts with exhaustive assumption subsets and withhold partial results. |
| **HL18** | [Adaptive allocation checks](adaptive.md) and [minimum menu size](retention.md) | Verify reachable leaves, compare optimal cost and retained checks with exhaustive enumeration, test limits and replan after individual removals. |
| **HL19** | [Shared retrieval overruns](overruns.md) and [common-threshold bound](thresholds.md) | Compare exact cost and retained checks with explicit worlds, reprice every reachable branch, withhold partial audits and exhibit a family approaching the bound. |
| **HL20** | [Observable retrieval charges](observable.md) | Check decisions and retained menus against explicit worlds with partial charges. Audit each charge interval, bound the value of observing costs and exhibit a two-step family requiring arbitrarily many sources. |
| **HL21** | [Partial charge feedback](charge-bands.md) (research example) | Compare shared and adaptive thresholds with explicit worlds. Bound the price of coarse feedback, test the two-step menu formula and check the matching family with unrestricted search. |
| **HL22** | [Source budgets and standby fees](source-budgets.md) (research example) | Compare feedback at equal budgets and on fixed catalogues. Check every undominated menu against explicit worlds and derive the trade-off between binary lookups and charge precision. |
| **HL23** | [Bounded cap exceptions](cap-exceptions.md) (research example) | Replay fixed decisions under higher caps, distinguish missing branches from higher costs, compare replanning against explicit worlds and test the sharp cost bound for shifted thresholds. |
| **HL24** | [Plan without expanding cap exceptions](implicit-exceptions.md) (research example) | Compare prices and retained menus under all five feedback modes with explicit worlds and expanded cases. Replay the policies and measure states, work, time and memory as the catalogue grows. |
| **HL25** | [Unit transfers under fixed subtotals](allocation.md#unit-transfers-under-fixed-subtotals) | Compare reachable distributions with direct placement on every two-demand, four-resource graph. Verify flow witnesses, exercise joint subtotals and withhold interrupted partitions. |
