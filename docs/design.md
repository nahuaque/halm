# Halm library design

See the [implementation history](roadmap.md) for milestones and acceptance checks.

Halm asks when local descriptions of a system can fit together. A sensor
reports a temperature. A scheduling rule constrains two jobs. A transaction
appears in several records. In each case, the sources describe different
things in different terms, but some of what they say must agree.

Halm gives these problems two entry points. Start with **relations** over
shared fields, or construct a **sheaf** directly from cells, stalks and
restriction maps. Both produce the same inspectable model.

The first release targets exact reasoning over finite sets. Finite choices
can also constrain a shared allocation. Halm compares immutable analyses
and reuses independent results across corrections. It can test which
evidence revisions suffice to reproduce a later result. With finite bounds
on missing inputs, Halm can test which conclusions survive every admissible
completion and rank observations for a particular decision. The optional linear
module fits real-valued graph models independently of the finite solver.
Both model families can measure disagreement at a range of tolerances.
See the [working examples](index.md) for the current API.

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
conflict, = result.explain().conflicts
assert conflict.assumptions == ()
```

The search asks whether **any** pair works,
so it uses the original model without pinning job 1. To ask whether the
observation extends to a section, pass `observed=observed` to `Problem`.
Both searches fail for the one-slot example.

Here both tables are fixed, so the conflict needs no removable assumptions.
The [worked example](conflicts.md)
expresses the same constraints as three named assumptions and checks the
effect of a missing capacity observation.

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

```text
together ── first  ──▶ job_1 ◀── first  ── slots
         └─ second ──▶ job_2 ◀── second ─┘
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
  Offer numerical methods through `halm[linear]` and shared calibration
  fits through `halm[robust]` on Python 3.13+.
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

## References

- [PySheaf](https://github.com/kb1dds/pysheaf) provides the original inspiration
  for working with cellular sheaves and assignments in Python.
- Michael Robinson, [Assignments to sheaves of pseudometric spaces](https://arxiv.org/abs/1805.08927),
  on consistency radii and filtrations.
- Jakob Hansen and Robert Ghrist, [Toward a Spectral Theory of Cellular Sheaves](https://arxiv.org/abs/1808.01513),
  on cellular coboundaries and Laplacians.
- Adam Ó Conghaile, [Cohomology in Constraint Satisfaction and Structure Isomorphism](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.MFCS.2022.75),
  on the connection between local constraints and global sections.
