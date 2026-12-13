# Halm

Use Halm to check whether local records agree and whether a shared decision
follows from them. Install the dependency-free core with
`python -m pip install halm` on Python 3.12 or later. For work with a
checkout, see the [contribution guide](https://github.com/nahuaque/halm/blob/main/CONTRIBUTING.md).

## Start with your data

- **Tables and rules.** [Build relations](relations.md) from tuples or
  DataFrames, then [solve for the fields that matter](solve.md).
- **Measurements.** [Connect representations](cells.md),
  [check observations](observations.md) and [measure disagreement](metrics.md).
  The optional [linear module](linear.md) fits real-valued graph models.
  [Robust fitting](calibration.md) accounts for shared calibration errors.
- **Shared resources.** [Check capacity](allocation.md),
  [add eligibility conditions](compose.md) and
  [let choices set quantities](quantities.md).

## Investigate a decision

| Question | Guide |
| --- | --- |
| Why does a proposal fail? | [Explain conflicts](conflicts.md) and [draw the model](visualize.md) |
| What should we inspect first? | [Plan inspections](inspections.md) |
| Which checks must stay available to verify an allocation? | [Choose checks adaptively](adaptive.md) and [understand the limits](retention.md) |
| What if a few requests run late? | [Plan for uncertain retrieval costs](overruns.md) or [use the charge to choose the next check](observable.md) |
| Does the answer depend on a missing record? | [Bound the missing evidence](completions.md) |
| Which observation would help most? | [Distinguish possible solutions](questions.md) or [settle one decision](decisions.md) |
| Which changes made the difference? | [Compare analyses](compare.md) and [test combinations of revisions](revisions.md) |
| Can another person check the result? | [Save and replay a decision](replay.md) |

## Go deeper

Follow a [sensor investigation](investigate.md) from missing evidence
through recalibration, or run the [examples](examples.md) and inspect
the [benchmarks](benchmarks.md). The [mathematical model](design.md)
explains how the pieces fit together. The [implementation history](roadmap.md)
lists the checks for each milestone.

The [Python API reference](api.md) is generated when you build the site.
From a checkout, run `uv run --locked --group docs --extra linear mkdocs serve`
and open the local address it prints.
