# Halm library design

**December 2026 · HL01–HL03 implemented**

Halm asks when local descriptions of a system can fit together. A sensor
reports a temperature. A scheduling rule constrains two jobs. A transaction
appears in several records. In each case, the sources describe different
things in different terms, but some of what they say must agree.

Halm gives these problems two entry points. Start with **relations** over
shared fields, or construct a **sheaf** directly from cells, stalks and
restriction maps. Both produce the same inspectable model.

The first release targets exact reasoning over finite sets. Later releases
add efficient allocation, comparisons between analyses, and optional linear
and metric methods. See the [working examples](../README.md) for the current
construction, checking and search API. Conflict diagnosis is planned for HL04.

## A small example

Two jobs must run at the same site during the same hour. Either site can
run either job. Each site has one free slot, and each job needs one slot.

| Source | Allowed pairs of sites for jobs 1 and 2 |
| --- | --- |
| Co-location rule | (A, A), (B, B) |
| Available slots | (A, B), (B, A) |

Check either job in isolation and both sources allow both sites. Check the
pair and there is no solution. This distinction matters whenever a summary
of each field loses information about which values can occur together.

A useful explanation cites the rule and both capacity observations. Choosing
A leaves one job without a slot at A. Choosing B leaves one job without a
slot at B. Removing the co-location rule permits either split. Halm can show
the consequences of relaxing the rule. The caller decides whether that
change is legitimate.

| Slots at A | Slots at B | Conclusion under the co-location rule |
| --- | --- | --- |
| 1 | 1 | No feasible pair |
| 2 | 1 | Both jobs must run at A |
| 2 | 2 | Either site works |
| 1 | Unknown | The B capacity observation is missing |

These four cases form the first regression suite. The final row describes
an evidence gap. Representing the missing observation as zero would produce
a false shortage.

## Three operations

1. **Check** a supplied assignment. Report agreement, disagreement and
   unevaluated comparisons. Agreement on the observed portion leaves the
   question of an extension open.
2. **Solve** for compatible assignments subject to the supplied observations
   and assumptions. Ask which answers are possible or forced for particular
   fields, even when other fields remain ambiguous.
3. **Explain** an outcome. Return source references, concrete alternatives,
   a conflict or an account of what remains unknown.

### Checking the example

```python
from halm import Assignment, Sheaf
from halm.finite import Relation

jobs = ("job_1", "job_2")
model = Sheaf.from_relations(
    domains={job: ("A", "B") for job in jobs},
    relations=[
        Relation("together", jobs, rows=[("A", "A"), ("B", "B")]),
        Relation("slots", jobs, rows=[("A", "B"), ("B", "A")]),
    ],
)

observed = Assignment({"job_1": "A"})
checks = model.check(observed)
assert checks.comparisons["job_1"].status == "unevaluated"
assert not checks.is_section
assert not checks.mismatches
```

Neither relation has a supplied row to compare with the observed job value.
The lack of mismatches leaves feasibility open.

### Solving the example

```python
from halm import Limits, Problem

problem = Problem(model, evidence="closed")
result = problem.solve(project=jobs, limits=Limits(nodes=10_000))
assert result.feasibility == "infeasible"
assert result.multiplicity == "zero"
assert result.computation == "complete"
```

The search asks whether **any** pair works,
so it uses the original model without pinning job 1. To ask whether the
observation extends to a section, pass `observed=observed` to `Problem`.
Both searches fail for the one-slot example.

`evidence="closed"` is the default and the only supported mode in HL03.
The caller declares that the example tables exhaust the alternatives.
Halm cannot establish the completeness of a source by inspecting its values.
Per-source coverage and `result.explain()` are planned for HL04.

## Mathematical model

Let the base be a finite partially ordered set. For `p ≤ q`, the restriction
`ρ[p,q]` maps a value at `p` into the space of values at `q`. On the face
poset of a graph this convention sends each vertex to its incident edges.
A **section** selects a value at every cell in scope satisfying

```text
ρ[p,q](x[p]) = x[q]     for every cover p < q.
```

| Object | Contract |
| --- | --- |
| `Base` | Stable cell IDs and cover relations. Identity maps are implicit. |
| `Sheaf` | A stalk of possible values at each cell and a total, typed map for each cover. Compositions between the same endpoints agree. |
| `Assignment` | Observations at any subset of cells, with optional source references. Preserve conflicting reports as separate constraints. |
| `Section` | An assignment complete on its stated scope that passes every restriction equality. |
| `Problem` | A model, observations, admissible subsets, named assumptions and evidence coverage. |
| `Analysis` | Component results, requested answers, supporting evidence and computational limits. |

### How relations become a sheaf

In the example, each relation is a cell whose stalk consists of its allowed
rows. Each job is a cell with stalk `{A, B}`. The four maps project a row to
the appropriate column.

```mermaid
flowchart TD
    T["together"] -->|first| J1["job_1"]
    T -->|second| J2["job_2"]
    S["slots"] -->|first| J1
    S -->|second| J2
```

A global section selects one row from each table with the same job values.
In database terms, the natural join on the two job IDs is empty. The direct constructor
`Sheaf.from_cells(...)` must give the same answer as the relation constructor.

In the finite implementation, use strings, integers and tuples as portable
values. Use explicit field IDs and domains for sharing. Retain all source
references for a row without multiplying the number of semantic answers.

Reject cycles in the base, missing endpoints, partial maps, out-of-domain
values and disagreeing compositions. Validate finite path agreement by
propagating composed maps in topological order. On failure, return both paths
and an input on which they disagree. Such a failure makes the model invalid.
A well-formed model can legitimately have no sections.

### HL01 construction

Use `Base(cells, covers)` to specify the topology independently of the data.
Cells are ordered topologically, with reproducible tie-breaking. Duplicate
cells, duplicate covers and redundant transitive edges are invalid.
`Sheaf(base, stalks, restrictions)` checks the supplied maps against all
covers. `Sheaf.from_cells(stalks, restrictions)` infers the topology.

To check path agreement, start at every cell with multiple immediate
successors. Any disagreeing paths must first diverge at one such cell.
For each input, propagate one image per reachable cell in topological order,
keeping one predecessor to reconstruct the paths on a mismatch. This visits
each reachable cover once per input at each fork, even when the number of
paths is exponential. The check includes values outside the image of earlier
maps. Once validated, `model.restrict(source, target, value)` can use any
path. Incomparable cells and invalid arguments raise `ModelError`.

### HL02 observations, sections and relations

`Assignment({"cell": value})` records one observation per supplied cell.
Use an iterable of `Observation(cell, value, sources=...)` to supply citations
or multiple reports for the same cell. Repeated claims pool their source IDs.
Contradictory claims remain visible even on an isolated cell. Unknown cells
and values outside their stalks raise `ModelError`.

`model.check(assignment)` groups comparisons by target. For every cell with
incoming covers, compare direct observations and the images reaching it.
Also compare conflicting reports at a cell without predecessors. A
`Projection` contains the original observation and its value at the target.
One observation reaching the target along multiple paths contributes once.
Across a missing intermediate cell, carry the upstream projections forward.
At an observed cell, compare first, then project its own observations onward.
This keeps a disagreement localized at the observed boundary.

`CheckResult.missing` lists unobserved cells, including isolated cells.
`unevaluated_covers` lists covers lacking a direct observation at either
endpoint. A shared target can still have two comparable projections. Fewer
than two contributions leave its comparison `unevaluated`. Otherwise it
reports `agree` or `mismatch`. The result is a section only if every cell
was supplied and every comparison agrees. `model.section(assignment)` and
`Section(model, assignment)` enforce that condition over the whole base.

`Relation(name, fields, rows, sources=...)` accepts ordered, distinct fields
and a set of allowed tuples, supplied as an iterable. The optional source
mapping associates a row tuple with one or more source IDs. Identical rows
collapse to one choice. The equivalent `Sheaf.from_cells` constructor accepts
`sources` keyed by `(cell, value)`. Citations accompany a selected value
without selecting it. All references are opaque, nonempty strings.

The compiler rejects unknown fields, name collisions, malformed rows and
values outside the declared domains. Unused fields remain isolated cells.
An empty relation produces an empty stalk. The checker only inspects the
given observations, so it leaves infeasibility proofs to the search stage.

## What an answer means

Return results per connected component. A new shared constraint can join two
previously independent components. Keep the following dimensions separate.

| Dimension | Possible reports |
| --- | --- |
| Evidence | Closed for the declared scope, open with missing references, or incomparable with reasons |
| Feasibility | Feasible with a verified section, infeasible after a complete decision, or undetermined |
| Distinct projected answers | Zero, one, multiple or undetermined |
| Computation | Complete for the claim, limited, cancelled or unsupported |
| Explanation | Direct mismatch, alternative witnesses, verified capacity cut, conflicting assumptions or incomplete diagnosis |

**Projection matters.** There may be ten ways to assign individual machines
at site A even though every solution uses site A. Prove uniqueness of the site
by excluding that projected answer and establishing that no other site works.
Two witnesses establish ambiguity only if their projections differ.

**Missing evidence differs from a free choice.** A free job location can
legitimately range over a complete domain. An absent capacity report leaves
a required input open. Withhold unconditional shortage and uniqueness claims
for affected components. Any conditional answer must carry its assumptions.

**Limits travel with the result.** A search stopped after finding one
witness establishes feasibility and leaves uniqueness open. A display limit
on examples does not change a completed proof. Never report the number of
displayed examples as the total without a complete count.

## Algorithms

### HL03 finite search

`Problem(model, observed=assignment).solve(project=fields)` intersects each
domain with every observation at that cell. Invalid IDs and out-of-stalk
observations raise `ModelError`. Two contradictory observations leave an
empty domain. Omitting `project` selects the whole base. An empty projection
has exactly one possible answer, the empty tuple, if a section exists.

Search the connected components of the undirected cover graph independently,
including isolated cells. On each cover, discard source values whose images
are unavailable, then retain only the supported images at the target. Revisit
adjacent covers after a change. Local support alone cannot rule out a
two-color triangle. After propagation, branch on a smallest nonsingleton
domain, breaking ties by cell ID and trying values in stalk order. An
iterative depth-first search records domain changes to undo on backtracking.

Check a first witness against the original pinned domains and covers. To
test a requested cell, exclude its witnessed value from the propagated root
and search again. A counterexample can settle several cells at once. A
singleton at the root or a failed exhaustive counterexample search proves
that cell forced. Uniqueness follows when every requested cell is forced.
This avoids enumerating completions that differ only on hidden cells.

`Analysis.components` retains local conclusions, work counts and complete
component value maps. A single impossible component rules out a global
section. A global witness requires a witness from every component. Combine
one choice per component, then vary one component at a time for examples.
Each global `Section` passes the original model's checker with all observed
claims included. `problem.verify(section)` checks model agreement, section
validity and the pins. `answers` projects these examples in query order.

`Limits(nodes=10_000, revisions=1_000_000, examples=2)` gives the defaults.
Each component root, trial branch and counterexample root costs one node.
Each visit to a cover during propagation costs one revision. These budgets
are shared across components. Pass `cancelled=event.is_set` to `solve` for
cooperative cancellation before nodes and revisions. The budgets cover
search work. They do not bound elapsed time, input validation, component
construction or final witness checks.

`computation` records whether all component searches finished. On interruption,
retain verified witnesses and proven ambiguity. Leave multiplicity undetermined
after a single witness unless the projection was proved unique. Report
`forced` only from completed components and only for a feasible result.
`examples` caps retained witnesses per component and globally. Searches
collect distinguishing examples, so even a complete result may show fewer
than the cap. No total count is implied.

### Capacity and composition

A table of every feasible allocation can be enormous. Represent it implicitly
with `halm.flow.Allocation`. Bind its finite parameters, then test feasibility
by maximum flow over demands, resources and eligible arcs. Return an allocation
or a cut identifying the demands, reachable capacity and exact shortfall.
The explicit and implicit representations must agree on small examples.

For the two jobs, selecting a site enables only the arcs to that site. Solve
one joint flow for all jobs sharing capacity under that binding. Keep choices
about indivisible groups explicit. Integer flow can split a multi-unit demand
across resources, even when each unit is indivisible.

Use integers or exact rational quantities within one declared unit per flow.
The caller supplies justified conversions. Reject binary floats in exact
quantity fields. Expose unsupported forms of coupling explicitly.

### Explanations and follow-up

Keep structural rules fixed and give removable assumptions stable IDs. Reduce
a proven conflict by removing one assumption at a time while infeasibility
persists. An inclusion-minimal conflict requires proof that each remaining
member is necessary. A smaller conflict may exist elsewhere. On interruption,
return the last proven conflict and mark minimality unknown.

When the projected answer set has been completely enumerated, a caller can
supply questions that partition it. Prefer the question with the smallest
worst-case remaining set, then the lower observation cost. Preserve ties.
For open evidence, identify missing sources. For a contradiction, identify
assumptions worth checking. Halm never edits observations on the caller's behalf.

## Initial use cases

| Area | Shared facts | Question |
| --- | --- | --- |
| Sensor networks | Time, location and calibrated readings | Which sensors disagree after projection into common units? |
| Resource allocation | Eligibility, capacity and grouping constraints | Which assignments remain possible when several requests compete for one resource? |
| Business reconciliation | Identifiers, units, quantities and reporting periods | Can orders, receipts and invoices be interpreted consistently? Which records would resolve a discrepancy? |

Each application defines its own comparison scope, evidence quality and
policy. The library operates on supplied values and returns findings. The
caller owns acquisition, permissions, persistence and decisions.

## Reproducibility and packaging

- Target Python 3.12+ with type annotations and `py.typed`. Keep the finite
  core and flow solver free of mandatory third-party runtime dependencies.
  Offer numerical methods through an optional `halm[linear]` extra.
- Keep models immutable. Reference sources by caller-supplied IDs. Separate
  model, evidence, query and configuration digests. Record library version,
  backend, limits and completeness so an analysis can be replayed.
- Use deterministic ordering and versioned data encodings. Validate a
  deserialized witness with `problem.verify(witness)` before relying on it.
  Keep executable callbacks and credentials out of serialized models.
- Bound preprocessing, search nodes, flow calls, diagnosis and examples.
  Support cancellation. Use deterministic work budgets in regression tests.
  Exact search may grow exponentially in the size of a connected component.
- Keep computation independent of ambient time, storage and network access.
  Ship self-contained examples with synthetic data. Benchmark one highly
  connected model as well as many small independent ones.

## Implementation roadmap

Each increment produces a runnable example or benchmark and acceptance
tests. Release numbers describe proposed milestones.

### v0.1 · Exact finite models

| Increment | Deliverable | Acceptance checks |
| --- | --- | --- |
| **HL01** | Package, immutable finite base, stalks and maps | Install a wheel offline in a clean environment. Reject duplicate IDs, cycles and invalid maps. Accept a commuting diamond and report both paths for a failing one. |
| **HL02** | Assignment checks, sections and the relation constructor | Compare the explicit and compiled scheduling models. Distinguish missing values from mismatches. Project two sensors into a shared unit with citations. |
| **HL03** | Bounded search, witnesses and projected answers | Compare small diagrams against exhaustive enumeration. Reject the two-color triangle. Verify a unique projection with several full sections. Stop after one witness without claiming uniqueness. |
| **HL04** | Evidence coverage, conflict diagnosis and replay | Cover the four scheduling cases, including missing capacity. Verify every minimal conflict by deletion. Reorder rows without changing the answer. Round-trip a result and verify its witness. |

The first usable release should let a developer reproduce the opening example,
inspect the conflict and identify the additional observation needed in the
last case.

### v0.2 · Composed constraints

| Increment | Deliverable | Acceptance checks |
| --- | --- | --- |
| **HL05** | Exact bipartite allocation | Test zero capacity, rational splits, integer units, fixed arcs and missing coverage. Verify conservation and cut certificates against small exhaustive cases. |
| **HL06** | Finite choices with implicit allocation relations | Reproduce the scheduling table without enumerating allocations. Remove the co-location rule and recover the mixed solution. Verify shared slots cannot be consumed twice. |
| **HL07** | Public examples and comparative benchmarks | Compare synthetic scheduling and business reconciliation cases with a direct calculation. Include conflicting rules and incomplete data. Report verdicts, work counts, latency and peak memory. Explain any differences. |

### v0.3 · Change and investigation

HL08 and HL09 can proceed independently after HL07. HL10 exercises both.

| Increment | Deliverable | Acceptance checks |
| --- | --- | --- |
| **HL08** | Versioned comparison and reuse of unchanged components | Replay an earlier result after a correction. Compare incremental and fresh solves as relations join or split components. Separate changes to data, model and query. |
| **HL09** | Next-observation ranking | Prefer a two-versus-two split to a three-versus-one split at equal cost. Preserve ties. Suppress exact ranking when the answer set is incomplete. |
| **HL10** | End-to-end investigation example | Follow a synthetic sensor network through a missing reading, a late observation and a calibration change. Identify what changed, preserve prior results and verify the suggested next reading. |

### Optional research track

These increments can branch from HL02. The finite releases can ship independently.

| Increment | Deliverable | Acceptance checks |
| --- | --- | --- |
| **HL11** | Sparse linear sheaves on graphs, coboundary, Laplacian and anchored least squares | Check that the constant scalar sheaf on a connected graph has a one-dimensional section space. Reverse edge orientation and verify an unchanged Laplacian. Compare sparse and dense answers. |
| **HL12** | Metric assignments, local disagreement and tolerance sweeps | Show per-comparison units and scales. Refuse an aggregate across incompatible scales. Check monotonicity on fixed complete examples. Keep estimates separate from observations. |

For an oriented edge from `u` to `v`, use the difference of the two projected
vertex values as the coboundary. With standard inner products the Laplacian
is `L = δᵀδ`. Report numerical tolerances and residuals explicitly.

For metric assignments, distinguish the largest observed discrepancy from
the consistency radius, which requires a stated treatment of extensions of
partial assignments. Varying tolerance with fixed evidence and changing
evidence over time answer different questions.

## References

- [PySheaf](https://github.com/kb1dds/pysheaf) provides the original inspiration
  for working with cellular sheaves and assignments in Python.
- Michael Robinson, [Assignments to sheaves of pseudometric spaces](https://arxiv.org/abs/1805.08927),
  on consistency radii and filtrations.
- Jakob Hansen and Robert Ghrist, [Toward a Spectral Theory of Cellular Sheaves](https://arxiv.org/abs/1808.01513),
  on cellular coboundaries and Laplacians.
- Adam Ó Conghaile, [Cohomology in Constraint Satisfaction and Structure Isomorphism](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.MFCS.2022.75),
  on the connection between local constraints and global sections.
