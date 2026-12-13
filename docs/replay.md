# Save a problem and replay a decision

```python
from halm import Assignment, Problem, Sheaf

model = Sheaf.from_cells({"reading": [1, 2]}, {})
problem = Problem(model, Assignment({"reading": 2}))
snapshot = problem.to_json()
record = problem.solve().to_json()
restored = Problem.from_json(snapshot).replay(record)
assert restored.forced == {"reading": 2}
```

`analysis.to_json()` writes a versioned JSON record with Halm and backend
versions, ordered projection, limits, component and global claims, work
counts and example values. `analysis.digests` exposes four SHA-256 digests.

| Digest | Inputs |
| --- | --- |
| Model | Canonical stalks and restriction tables |
| Evidence | Row citations, observations and their sources, coverage and named restrictions |
| Query | Ordered projection |
| Configuration | Solver backend and limits |

JSON arrays encode tuples. Map entries with typed keys use ordered pairs,
preserving distinctions such as integer `1` and string `"1"`. Input order
for rows, references and assumptions does not affect the record.

`problem.replay(record)` requires the original problem and matching format
and backend versions. The package version identifies the writer. Pass
`strict_version=True` to require the same package version too. Early
records included the writer version in the configuration digest. Replay
verifies that digest, keeps the original record and content ID, and
normalizes the configuration for comparisons through `analysis.digests`.
It checks the input digests before solving,
recomputes the result, compares the full canonical record and checks each
global witness with `problem.verify`. For cancelled finite searches it
reproduces the stop after the recorded number of nodes plus revisions.
Composed searches also count cancellation checks inside flow traversal.
No callback is serialized. Replay accepts stored budgets up to `Limits()` by default.
Use `problem.replay(record, limits=ceiling)` to set different ceilings.
The record covers the solve. Run `explain()` on the replayed analysis to
repeat diagnosis with the desired budget.

Save `problem.to_json()` alongside the analysis. It writes a
`halm.problem/1` snapshot of all finite tables, evidence, assumptions
and allocation inputs. `Problem.from_json(snapshot).replay(record)`
reconstructs the model and checks the result without the original Python
code. The loader validates the inputs and requires the writer's canonical
array ordering. Whitespace and JSON object key order can vary.
Records can expose cell values and source
references. Digests detect mismatched inputs and provide no authentication
of the record's author.

**Command line.** Run `halm check problem.json [observations.json]` to
solve a saved problem with optional additional observations. Supply a
JSON object mapping cell IDs to values. Arrays represent tuple values.
Conflicting observations coexist. Use `--json` to print the replay record
and `halm replay problem.json result.json` to check a saved decision.
Pass the same extra file with `--observations observations.json` on replay.
The exit code is 0 for feasible, 1 for infeasible, 2 for invalid input
and 3 for an incomplete search or evidence gap with no decision.
