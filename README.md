# Halm

[![CI](https://github.com/nahuaque/halm/actions/workflows/ci.yml/badge.svg)](https://github.com/nahuaque/halm/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](https://github.com/nahuaque/halm/blob/main/pyproject.toml)
[![MIT license](https://img.shields.io/badge/license-MIT-green)](https://github.com/nahuaque/halm/blob/main/LICENSE)

Halm helps you answer a practical question about records from different
sources. **Can they all be true at once?** If they can, Halm gives you a
solution you can verify. If they conflict, you can trace the disagreement
to its sources. Missing evidence and unfinished searches stay visible.

The library uses finite sheaves to connect records through shared fields.
You can start with ordinary tables of allowed combinations.

## Install

The core needs Python 3.12+ and has no runtime dependencies.

```sh
python -m pip install halm
```

For linear sheaves on graphs, install `halm[linear]`. For
[shared calibration errors](https://github.com/nahuaque/halm/blob/main/docs/calibration.md),
use `halm[robust]` on Python 3.13+. This README tracks
development. Check the [changelog](https://github.com/nahuaque/halm/blob/main/CHANGELOG.md)
for unreleased features.

## Can we choose a room yet?

A class needs a projector. Two rooms have one, but only one of those is
available on Friday. The equipment list and booking calendar each leave
several choices open.

```python
from halm import Problem, Relation, Sheaf

model = Sheaf.from_relations(
    {"room": ["A", "B", "C"]},
    [
        Relation("projector", ["room"], [("A",), ("B",)]),
        Relation("friday", ["room"], [("B",), ("C",)]),
    ],
)
problem = Problem(model)
result = problem.solve(project=["room"])
assert result.forced == {"room": "B"}
assert problem.verify(result.witnesses[0])
assert problem.replay(result.to_json()).forced == result.forced
```

## What can I do with Halm?

| Task | Start here |
| --- | --- |
| Connect measurements or records | [Check observations](https://github.com/nahuaque/halm/blob/main/docs/observations.md) · [Build relations from tables](https://github.com/nahuaque/halm/blob/main/docs/relations.md) |
| Find every field the evidence settles | [Project solutions](https://github.com/nahuaque/halm/blob/main/docs/solve.md) · [Explain conflicts](https://github.com/nahuaque/halm/blob/main/docs/conflicts.md) |
| Decide what to investigate | [Bound missing inputs](https://github.com/nahuaque/halm/blob/main/docs/completions.md) · [Rank checks](https://github.com/nahuaque/halm/blob/main/docs/decisions.md) · [Plan inspections](https://github.com/nahuaque/halm/blob/main/docs/inspections.md) |
| Check whether capacity covers demand | [Verify shortages](https://github.com/nahuaque/halm/blob/main/docs/allocation.md) · [Combine choices and allocation](https://github.com/nahuaque/halm/blob/main/docs/compose.md) |
| Decide which checks to keep available | [Choose checks adaptively](https://github.com/nahuaque/halm/blob/main/docs/adaptive.md) · [Understand the limits](https://github.com/nahuaque/halm/blob/main/docs/retention.md) |
| Plan for uncertain retrieval costs | [Share a delay limit](https://github.com/nahuaque/halm/blob/main/docs/overruns.md) · [Choose the next check after seeing the charge](https://github.com/nahuaque/halm/blob/main/docs/observable.md) |
| Audit a decision | [Save and replay](https://github.com/nahuaque/halm/blob/main/docs/replay.md) · [Compare revisions](https://github.com/nahuaque/halm/blob/main/docs/revisions.md) |
| Work with measurements | [Measure disagreement](https://github.com/nahuaque/halm/blob/main/docs/metrics.md) · [Fit a linear sheaf](https://github.com/nahuaque/halm/blob/main/docs/linear.md) |

## When to use Halm

Choose Halm when you need to explain how evidence, restrictions and shared
capacity support a decision, retain citations and replay the result later.
Exact finite search can grow exponentially. For a different starting point,
consider [python-constraint](https://github.com/python-constraint/python-constraint)
for finite-domain puzzles, [OR-Tools CP-SAT](https://developers.google.com/optimization/cp/cp_solver)
for integer optimization, [NetworkX maximum flow](https://networkx.org/documentation/stable/reference/algorithms/generated/networkx.algorithms.flow.maximum_flow.html)
for flow between two nodes, or [PySheaf](https://github.com/kb1dds/pysheaf)
for cellular sheaf models and assignment fusion.

[All guides](https://github.com/nahuaque/halm/blob/main/docs/index.md) · [Mathematical model](https://github.com/nahuaque/halm/blob/main/docs/design.md) ·
[Benchmarks](https://github.com/nahuaque/halm/blob/main/docs/benchmarks.md) · [Contributing](https://github.com/nahuaque/halm/blob/main/CONTRIBUTING.md)
