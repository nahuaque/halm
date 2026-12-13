# Explain a conflict or missing input

Two jobs must run together and each site has one slot. To find out which
rules are necessary for the conflict, start with all possible pairs and
give each restriction a name. Halm can then test each relaxation without
changing the model or the observations.

```python
from itertools import product

from halm import Assumption, Coverage, Problem, Sheaf
from halm.finite import Relation

jobs = ("job_1", "job_2")
sites = ("A", "B")
pairs = tuple(product(sites, repeat=2))
model = Sheaf.from_relations(
    {job: sites for job in jobs}, [Relation("plan", jobs, pairs)]
)
together = Assumption("together", "plan", [("A", "A"), ("B", "B")])
one_a = Assumption("one-A", "plan", [p for p in pairs if p != ("A", "A")],
                   sources=["slots:A"])
one_b = Assumption("one-B", "plan", [p for p in pairs if p != ("B", "B")],
                   sources=["slots:B"])

problem = Problem(model, assumptions=[together, one_a, one_b])
result = problem.solve(project=jobs)
assert result.feasibility == "infeasible"
conflict, = result.explain().conflicts
assert conflict.minimal is True
assert [rule.name for rule in conflict.assumptions] == ["one-A", "one-B", "together"]

missing = Coverage("plan", "slots:B", "open")
partial = Problem(model, assumptions=[together, one_a], evidence=[missing])
pending = partial.solve(project=jobs)
assert pending.feasibility == "undetermined"
assert pending.explain().gaps == (missing,)

# A second slot at A makes the pair feasible. Replay with the same inputs.
expanded = Problem(model, assumptions=[together, one_b])
record = expanded.solve(project=jobs).to_json()
restored = expanded.replay(record)
assert restored.forced == {"job_1": "A", "job_2": "A"}
assert expanded.verify(restored.witnesses[0])
```

`minimal=True` means removing any remaining assumption permits a solution
in that component. A limited or cancelled diagnosis can leave `minimal=None`.
Missing or incomparable sources leave the affected component undecided.
Independent components still report their own conclusions.

Keep the original problem alongside the JSON record. Replay checks the
input digests, repeats the bounded search and verifies the witnesses.
See the [replay contract](replay.md) for limits
and version requirements.

## Evidence and assumptions

`Problem` defaults to `evidence="closed"`. The caller declares that the
alternatives exhaust the scope. Halm cannot infer completeness from observed
values. Pass an iterable of `Coverage(cell, source, status, reason=None)`
records to declare individual sources. Each cell and source pair is unique.
Unlisted inputs retain the closed default.

- `closed` records a source available for this comparison.
- `open` names a missing input, such as a capacity report for site B.
- `incomparable` requires a reason, such as incompatible reporting periods.

Coverage follows the undirected components of the original model. Halm
skips a component with any gap and returns undetermined feasibility and
multiplicity, no forced values and no witnesses for it. A skipped component
costs zero search nodes. This can leave computation complete while evidence
is open. The aggregate evidence status gives incomparable sources precedence
over open ones. `result.explain().gaps` retains every gap. A contradiction
proved in an independent closed component still rules out a global section.

`Assumption(name, cell, allowed, sources=...)` restricts one cell to an
admissible subset of its original stalk. A relation cell can express a rule
over many fields. Give each rule a unique ID and keep independently
relaxable restrictions separate. An empty allowed set is a valid impossible
rule. Unknown cells and values outside the original stalk are errors.
Halm intersects restrictions with all observed pins. `problem.verify`
checks the model, pins and restrictions. Source completeness remains a
separate declaration.

## Diagnosing conflicts

`result.explain()` reports direct observation mismatches, missing or
incomparable inputs, retained witnesses and one conflict for every proven
infeasible component. `sources` collects references from closed declarations,
observations, selected values and supplied rules. Consult the rules on each
conflict for the references specific to the reduced set.

Keep the structural model and observations fixed. Test removing each named
assumption in stable ID order, restricting the trial to the affected
component. Drop an assumption only after proving the smaller set still
infeasible. If the smaller set has a witness, retain the assumption. This
witness remains valid without that assumption when more rules are relaxed,
so one pass suffices. A conflict with no assumptions already follows from
the model and fixed observations.

`minimal=True` certifies inclusion-minimality. Other conflicts may have
fewer members. Diagnosis gets a fresh budget shared across deletion trials,
defaulting to the original search limits. `explain(limits=..., cancelled=...)`
can override it. The explanation reports its own computation status,
completed checks, nodes and revisions. Interruption preserves the last
proven conflict with `minimal=None` for unfinished reductions. Explanation
never changes the original search result.
For overlapping conflicts, [plan inspections](inspections.md)
across the whole problem.
