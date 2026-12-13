# Halm library design

**December 2026 · HL01–HL17 implemented**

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
See the [working examples](../README.md) for the current API.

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
The [worked example](../README.md#explain-a-conflict-or-a-missing-input)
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

**Alternative search.** `problem.solve(backend="backjump")` breaks
smallest-domain ties in favor of cells with more incident covers.
For each narrowed domain it tracks which active decisions contributed.
When all values fail, it combines the reasons for their removal and
jumps to the latest contributing decision. A flow failure conservatively
keeps every current decision. Full projected enumeration still visits
each distinct answer. The extra bookkeeping can help when many choices
are irrelevant to a contradiction. It can cost more on easy instances.
The backend enters the replay record and configuration digest. Component
reuse requires the same backend. Omitting `backend` retains the original
search order.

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

### HL04 evidence and assumptions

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

### Diagnosing conflicts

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
For overlapping conflicts, [plan inspections](#hl15-least-cost-inspections)
across the whole problem.

### Replaying an analysis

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

### HL05 exact allocation

`halm.flow.Allocation(demands, capacities, eligible, unit=...)` describes
one bipartite graph. Give every demand and resource a distinct string ID
and supply each eligible `(demand, resource)` pair once. A solution fills
each demand exactly and stays within each resource's capacity. The caller
supplies quantities in one declared unit and handles any conversions.

- `mode="integer"` accepts whole units. A demand for several units may
  split across resources. `mode="rational"` accepts exact fractions too.
  Supply nonnegative integers or `fractions.Fraction` values. Halm rejects
  floats and booleans.
- `fixed` maps eligible arcs to exact commitments. Subtract each commitment
  at both endpoints and remove the arc from the remaining choices. A fixed
  zero forbids any use. Commitments exceeding a known endpoint quantity
  are invalid inputs and raise `ModelError`.
- `None` marks an unknown quantity. Use `evidence=[Coverage(...)]` with
  endpoint IDs to declare missing eligibility information or incomparable
  sources. A closed demand with no eligible resource can prove a shortage.
  If the options are missing, declare that gap explicitly.

Partition the declared eligibility graph before removing fixed arcs.
Every demand belongs to one component, including isolated demands.
Resources without any incident arc cannot affect a claim. A component
with missing quantities or open or incomparable sources reports
`undetermined` and retains its `missing` IDs and `coverage` records.
Independent closed components can still prove a shortage or an allocation.

For each closed component, send flow from a source to demand nodes, along
free eligible arcs to resources and then to a sink. The endpoint capacities
are the remaining quantities. Total remaining demand suffices as the bound
on each free arc. Augment along deterministic shortest residual paths until
all demand is served or the sink is unreachable.

**Feasible.** `result.witness` contains every eligible quantity, including
zeros. `allocation.verify(witness)` checks commitments, eligibility,
conservation and capacity directly. Omitted entries in a caller-supplied
witness count as zero. For each free arc, a change requires a residual
cycle. Test both directions with positive residual capacity, excluding
the direct reverse from the return path. Otherwise an immediate undo could
be mistaken for a second allocation. `forced` reports amounts shared by
every allocation, including forced zeros. `multiplicity` describes the
entire allocation.

**Infeasible.** Each entry in `result.cuts` names a deficient demand set
and all its free resource neighbors. `required` and `available` are sums
after commitments. Their difference bounds the shortage from below.
`cut.partial` includes the commitments and attains that bound across the
whole component. `allocation.verify_cut(cut)` checks both sides of this
proof without rerunning the solver. The cut proves an exact shortfall
even when plenty of unrelated capacity remains.

`solve(max_searches=10_000, cancelled=...)` shares a budget across all
components. Each breadth-first search for an augmenting path or a change
to an arc costs one search. Cancellation is cooperative during traversal.
Interruption before a decision leaves feasibility undetermined. Interruption
during the variation checks preserves the verified witness and any proven
ambiguity, withholding forced amounts for the unfinished component. A
global witness requires a verified allocation in every component.

### HL06 composed search

Pass `allocation=AllocationRelation(slots, when=conditions)` to `Problem`.
The [scheduling example](../README.md#combine-choices-with-capacity) uses
one graph of jobs and sites. Each entry maps an eligible arc to a finite
`(cell, value)` equality. Omitted arcs are unconditional. Multiple arcs may
depend on one cell. Use a finite relation to express more complex choices.
The caller supplies one graph in one unit, with one capacity per resource.
[Quantity tables](#hl16-conditional-quantities) can also link choices to
the amounts on either side of that graph.

`relation.bind(choices)` fixes disabled arcs to zero. A positive fixed
commitment requires its condition to hold, so the search also pins that
cell before propagation. Demand, capacity and coverage stay in scope even
when a choice disables an arc.

**Components.** Start from the original eligibility graph. Connect every
finite cell controlling arcs or quantities in the same capacity pool, then include all
the ordinary cover connections. Each pool is solved jointly, including
unconditional demands. A pool with no controlling cells still contributes
its own decision. Missing quantities, open sources and incomparable
sources withhold conclusions throughout the affected component. Inspect
`explain().missing` for endpoint IDs and `explain().gaps` for source records.

**Search.** After propagation, apply the conditions of singleton cells.
Leave all other arcs available for an optimistic capacity check. If even
that graph has a shortage, no further restriction can make the branch
feasible. A successful partial check only permits continued search.
At a complete finite assignment the same check uses every condition.
Reuse a verified flow while its positive arcs remain enabled and it
still fills every demand within the current capacities. When
checking for alternative answers, try changing several requested values
at once before falling back to their original values. The solver branches
over finite values and never enumerates the possible flows.

**Witnesses.** An `AllocatedSection` carries the finite values and one
joint `allocation`. `problem.verify(witness)` checks both, including the
arc conditions. `forced` and `multiplicity` describe the requested finite
cells. Multiple ways of distributing quantities for the same choices
yield one projected answer. Use `relation.bind(witness.values).solve()`
to investigate variation in the allocation for that particular section.

**Shortages.** `explain().cuts` contains up to `Limits.examples` conditional
shortages per component. Each `BoundCut` records the choices used in the
capacity check and the verified HL05 cut. `relation.verify_cut(failure)`
rechecks the shortage for those choices. With a partial binding the exact
shortfall in the relaxed graph is a lower bound for any completion. A
rejected branch can coexist with a feasible alternative. Only a complete
decision can rule out the entire component. Assumption deletion uses the
same joint checks with the structural allocation held fixed.

**Limits and replay.** `Limits` adds shared ceilings of 10,000 `flow_calls`
and 100,000 `flow_searches`. A call tests one pool under one binding.
Each breadth-first residual search counts against the second ceiling.
Interrupted checks leave the branch undecided. The `finite-flow/1` replay
backend records both counts, exact numerator and denominator pairs, cuts
and joint witnesses. Conditions and topology enter the model digest.
Quantities, commitments and coverage enter the evidence digest. Existing
`finite/1` records keep their encoding.

### HL07 worked examples and comparative benchmarks

The [benchmark report](benchmarks.md) compares two synthetic models with
independent arithmetic on the same inputs. Scheduling projects onto job
locations. Reconciliation projects onto the pack size for each invoice
line. Compare evidence, feasibility, multiplicity, forced values and
missing sources for each component and the whole query. A single missing
receipt can leave the global answer open while 99 other lines are settled.

Keep the examples in the source distribution. The wheel check runs the
packaged tests and examples against an isolated installation. Tests check
decisions and work counts without imposing machine-specific timing limits.

### HL08 comparing versions

Keep the original `Problem` and its `analysis.to_json()` together. A
correction creates a new problem. Either solve it independently or pass
`reuse=previous` to `solve`. The [worked example](../examples/corrections.py)
follows a missing receipt through a first count and a correction.

**Identity.** `analysis.version` is the SHA-256 hex digest of the canonical
replay record. It covers the four input digests, conclusions, examples and
logical work, including any early stop. Identical records share a version.
The caller supplies chronology, effective dates and storage. To recover
an older analysis, use the original problem's `replay` method. Replay
always recomputes the solve.

**Comparison.** `before.compare(after)` returns an immutable `AnalysisDiff`
with both version IDs. It works independently of how the analyses were
computed.

| Field | Meaning |
| --- | --- |
| `changed_inputs` | Which replay digests changed, in model, evidence, query and configuration order |
| `changed_claims` | Which global evidence, feasibility, multiplicity, computation or forced-value claims changed |
| `forced_changes` | Old and new values by field. `None` means that side makes no global forced claim for the field |
| `components` | Added, removed or changed groups, including local conclusions when the global answer is undetermined |
| `incomparable_reasons` | Changed model, query or configuration, non-closed evidence or incomplete computation |

`comparable` is true when the reasons are empty. The raw differences
remain visible in either case. For example, closing an evidence gap can
make many previously local conclusions available globally. A field
removed from the projection also loses its global forced claim. Neither
transition establishes that the underlying quantity changed. Even a
comparable pair can contain several simultaneous evidence changes.

**Component identity.** Match the exact sorted cell IDs and demand IDs
in separate namespaces. This distinguishes allocation pools with no
finite cells. A join or split removes the old groups and adds the new
ones. A `ComponentChange` has `before` and `after` results where available.
Its `changed_inputs` lists local changes to model, evidence and projected
membership for matched groups. It is `None` for an addition or removal.
An empty tuple can accompany a different result if an earlier component
consumed more of the shared budget.

**Reuse.** The solver partitions the new problem from scratch. It checks
stalks, ordered covers, maps, observations, citations, assumptions, coverage,
allocation topology, conditions, quantities and fixed arcs for the whole
group. Only an exact match with a completed local result and the same
local projection qualifies. Reordering the query changes the query digest
but leaves local membership unchanged. The solver rebuilds the global
answer in the new order and checks the newly assembled witnesses.

Use an analysis returned by `solve` or `replay`. No global cache or
chain of earlier analyses is retained. A different backend or limits, or
a cancellation callback on the new solve, disables reuse. This preserves
every cancellation poll. Completed groups from a partially finished run
can still qualify on a later solve.

`reused_indices` gives zero-based positions in the new `components` tuple
and stays outside equality and replay. Charge each reused group's full
logical work against all four search budgets in traversal order. If any
remaining budget is too small, run that group normally to reproduce the
exact cutoff. This keeps incremental and fresh records byte-identical.
Matching inputs and rebuilding witnesses still cost time. Reuse helps most
when the skipped search is expensive compared with those checks.

### HL09 next-observation ranking

Call `analysis.rank_questions(questions, max_answers=1024, limits=None,
cancelled=None)` on a solved or replayed analysis. Each candidate describes
an observation the caller could obtain. Every distinct projected answer
must predict exactly one outcome for each candidate.

**Questions.** `Question(name, fields, cost=0, outcomes=None)` accepts one
projected field ID or an ordered sequence of distinct projected IDs.
Names must be unique within the request. Direct observation of one field
returns its value. Observing several together returns a tuple in the
supplied order. An optional lookup table maps those values or tuples to
outcome labels. Use Halm's finite values for keys and labels. A missing
entry for a feasible key during scoring raises `ModelError`. A hidden
field could vary between completions of the same answer, so a question
cannot refer to it. Change the projection explicitly to include it.

**Scoring.** `QuestionScore.counts` gives the number of projected answers
consistent with each possible outcome. The largest count is `worst_case`.
Sort by increasing worst case, then increasing observation cost, a
nonnegative integer or `Fraction` in a common unit chosen by the caller.
Names give a deterministic display order. `Ranking.best` keeps every
question tied on both criteria. Constant questions appear in `scores`
but never in `best`. The method makes no probability assumptions.

**Counting.** A completed solve can prove ambiguity with only two
witnesses. Ranking therefore performs a separate bounded enumeration.
Reuse proven unique projections. In each ambiguous component, branch
on projected fields first, keeping the usual propagation, pins,
assumptions and allocation checks. After finding a full witness, skip
the remaining hidden choices for that projection. Alternative hidden
values and feasible flows contribute no extra weight. Combine component
answers by streaming their Cartesian product so questions can span groups.
An independent ambiguous group at least doubles the answer count. This
lower bound can rule out enumeration before the first search node.

**Limits and results.** Ranking receives fresh work budgets, defaulting
to the original `Limits`. `examples` bounds the solve's displayed
witnesses. `max_answers` bounds the number of distinct global projections
for ranking. An exact fit is allowed if the search proves exhaustion.
Cancellation is checked during search and while scoring the product.

| `Ranking.status` | `answer_count` | Result |
| --- | --- | --- |
| `complete` | Exact, at least two | All scores. `best` is empty if no question distinguishes answers |
| `unique` or `infeasible` | One or zero | No further disambiguation. For a conflict inspect `analysis.explain()` |
| `open` or `incomparable` | `None` | Inspect missing sources and coverage before collecting more observations |
| `limited` or `cancelled` | `None` | The original solve or the ranking search stopped early |
| `answer_limit` | `None` | The projected answer count exceeds `max_answers` |

Every incomplete result withholds all scores. The ranking records
`analysis_version`, its limits and its own node, revision and flow
counts. Ranking never changes the original replay record. Reproduce it
by supplying the same questions and budgets to the replayed analysis.
The [schedule example](../examples/questions.py) shows how the caller
can incorporate a real observation in a new problem and ask again.

### HL10 tank investigation

The [investigation](../examples/investigation.py) reconstructs the level
of a tank at one sampling instant. The level is an integer from 0 to 10 cm.
Each possible level `h` predicts a gauge code `(h + offset_cm) // 4`.
A float switch reads wet when the water reaches or exceeds its height.
The query projects onto the level and all three switches. Each level gives
one distinct projected answer.

The gauge packet is required. While its coverage is open, `explain()`
names the missing packet and `rank_questions()` withholds scores.
The switches are optional observations available from archived logs at
equal cost. The next table counts possible levels for each switch outcome
after gauge code 1 arrives.

| Gauge offset | Possible levels in cm | 4 cm dry / wet | 5 cm dry / wet | 6 cm dry / wet | Best switch |
| --- | --- | --- | --- | --- | --- |
| 0 cm | 4, 5, 6, 7 | 0 / 4 | 1 / 3 | 2 / 2 | 6 cm |
| +1 cm | 3, 4, 5, 6 | 1 / 3 | 2 / 2 | 3 / 1 | 5 cm |

The late packet changes the evidence and closes a gap. Recalibration
changes only the gauge restriction map. The packet and its citation stay
fixed. `compare()` flags the first transition for open evidence and the
second for a changed model. The earlier conclusion that the 4 cm switch
must be wet no longer follows. All readings still refer to the same instant.

With the corrected calibration, a wet 5 cm switch leaves 5 and 6 cm.
A dry 6 cm switch settles the level at 5 cm. Each reading creates a new
problem under the same model. The example compares the new answer count
with the predicted count for the observed outcome and verifies the final
section. Replaying the earlier record with its original problem and
ranking the same questions recovers the 6 cm recommendation.

### HL11 linear sheaves on graphs

Install `halm[linear]` for NumPy and SciPy. Import `Edge` and `LinearSheaf`
from `halm.linear`. The core package imports neither numerical dependency.
This module works in real double precision and produces numerical estimates.
The exact finite solver, evidence declarations and replay format are unchanged.

**Graph and coordinates.** `LinearSheaf(vertices, edges)` takes vertex
dimensions by ID and an iterable of `Edge(name, tail, head, tail_map, head_map)`
descriptions. Each map is a real two-dimensional dense or SciPy sparse
matrix. Columns match the vertex dimension. Both maps have the same number
of rows, the dimension of their edge space. The constructor checks finite
coefficients and copies them into one sparse operator. Vertex and edge IDs
are sorted independently. Use `vertex_slices`, `edge_slices` and `endpoints`
to recover the block layout. Parallel edges have distinct IDs. A loop
contributes the difference of its two maps at the same vertex.

For `e = (u, v)` with restrictions `T_e` and `H_e`, the edge residual is
`(δx)_e = H_e x_v − T_e x_u`. `coboundary()` returns a CSR copy of `δ`.
`laplacian()` computes the vertex operator `L = δᵀδ` for standard inner
products. `edge.reversed()` exchanges endpoints and maps. Reversal negates
the corresponding row block and preserves the Laplacian and the objective.
`LinearSheaf.constant(vertices, edges, dimension=1)` takes vertex IDs
and named endpoint pairs and gives every incidence an identity map.
On a connected graph its scalar sections are the constant functions.

**Section space.** `section_space(atol=0, rtol=1e-12, max_dimension=1024)`
uses a dense singular value decomposition of `δ`. It raises `ModelError`
before conversion if either dimension exceeds the caller's ceiling.
The numerical rank counts singular values strictly above
`max(atol, rtol × largest singular value)`. The columns of `basis` span
the remaining right singular directions, including the additional kernel
directions of a wide matrix. The result gives the dimension, tolerances,
effective threshold and Frobenius norm of `δ @ basis`. Near the threshold,
the reported dimension depends on precision and scaling.

**First cohomology.** `first_cohomology()` applies the same size check
and tolerances to the transpose. Its basis columns span the kernel of
`δᵀ` in edge coordinates. With the standard inner product these represent
the quotient of edge space by the image of `δ` on a graph. For an edge
signal `y`, compute `basis @ (basis.T @ y)` to extract the component
that changing vertex values cannot remove. See
[Hansen and Ghrist](https://arxiv.org/abs/1808.01513) for the Hodge interpretation.

**Hard anchors.** `least_squares(anchors)` fixes entire vertex vectors.
A scalar suffices for a one-dimensional vertex. With fixed coordinates
`a` and free coordinates `z`, solve
`min_z ‖δ_free z + δ_fixed a‖₂`. All residual coordinates contribute
equally. Use the [sensor example](../examples/linear.py) to see how three
scalar readings constrain a two-dimensional estimate.

The solver uses [SciPy LSMR](https://docs.scipy.org/doc/scipy/reference/generated/scipy.sparse.linalg.lsmr.html)
on the sparse free columns. It forms neither the Laplacian nor a dense
basis. Uniform powers of two bring the anchor vector, operator and right
side into working range. The solution is rescaled and residuals are
computed from the original operator. Defaults are `atol=1e-10`,
`btol=1e-10`, `conlim=1e8` and `maxiter=1000`. The fit reports those
settings, iterations, the raw stop code and a status of `converged`,
`condition_limit` or `iteration_limit`. Treat a limited iterate as provisional.

`Fit.anchors` preserves the observations separately from `values`, which
includes the fitted coordinates. `residuals` gives signed edge vectors.
`residual_norm` measures total disagreement, while `normal_residual_norm`
measures `‖δ_freeᵀ δx‖₂`, the first-order error on free coordinates.
Convergence proves neither uniqueness nor exact agreement. The zero-start
solver can return zero for unconstrained coordinates or an entire
unanchored component. Such values are estimates and provide no new evidence.

### HL12 metric assignments

`model.measure(observed, metrics, estimates=...)` returns a `MetricReport`
without running a search or fitting missing values. Supply one `Metric`
for all comparisons or a mapping with exactly one entry per comparison
target. The finite API uses `Assignment` for each set of inputs. The
optional linear API takes vertex IDs mapped to scalars or vectors.

**Local distances.** Each entry in `report.observed` gives the target,
contributing input IDs, metric, raw `distance` and `scaled_distance`.
Insufficient evidence gives `None` for both distances. Zero records
measured agreement.

* Finite targets are the keys of `check(observed).comparisons`. Halm
  retains the projected values and their citations. An observation
  arriving by two paths counts once. With two or more claims, the
  Euclidean distance is the diameter of their images in the target
  stalk. For integers this is the range. For equal-length tuples of
  integers it is the largest distance over all pairs, quadratic in
  the number of claims.
* Linear targets are edge IDs. Both endpoint readings must be present
  to measure the Euclidean norm of the edge's coboundary block. Reversing
  orientation changes the sign of the residual and preserves its norm.
* `kind="discrete"` scores agreement as zero and disagreement as one.
  This supports categorical finite values. On linear edges it tests
  whether the computed residual norm is zero.

**Units and thresholds.** The caller expresses projected values in the
target unit. `Metric("mm", scale=2)` allows 2 mm per step of tolerance.
`item.within(t)` tests `distance / scale <= t` in floating point with no
extra slack. It returns `None` for an unevaluated comparison. The scale
must be finite and positive, and each tolerance finite and nonnegative.
Local checks work with heterogeneous metrics. Both aggregate methods
raise `ModelError` if any target differs in unit, scale or distance kind,
including targets that lack readings. Halm performs no unit conversion.

**Fixed observations.** `largest_observed()` returns the first comparison
with the greatest measured distance, or `None` if none can be measured.
This maximum can describe partial evidence.

`model.consistency_radius(assignment, metric)` implements the finite
poset version of [Robinson's Definition 7](https://arxiv.org/pdf/1805.08927#page=6).
For every comparable pair, project the source reading all the way to
the target and measure its distance from the assigned target value.
Return the greatest distance in the common metric unit, before tolerance
scaling. This includes transitive restrictions. Two sensors reporting
0 and 10 at a target assigned 5 have radius 5 and local diameter 10.
Each cell needs a single assigned value. Missing observations give
`None`, conflicting readings at one cell raise `ModelError`, and an
assignment with no strict comparisons has radius zero.

`sweep(tolerances)` returns one check per supplied tolerance in input
order, retaining repeats. Each check lists targets `within`, `outside`
and `unevaluated`, together with the original `missing` cells or vertices.
Any measured violation gives status `outside`. Otherwise missing inputs,
unevaluated targets or an empty comparison set give `undetermined`.
The remaining case is `within`. Increasing the tolerance on a fixed
report can only shrink the set of violations. Passing a tolerance check
does not establish an exact section or feasibility.

**Estimates.** Supply at most one estimate per missing cell or vertex.
Only comparisons that use estimates appear in `report.estimated`, with
the contributing `estimated_cells` identified. Neither aggregate uses
these comparisons. For a linear fit, check the solver status and pass
`fit.anchors` as observations and `fit.estimates` separately. `fit.values`
combines both.

The [relay example](../examples/metric.py) shows why the finite model
checks the observations separately. Across a missing relay, the probe
and display differ by 8 mm. An estimated relay value splits the gap into
two local differences of 4 mm. The observed report keeps the 8 mm gap.
When the relay reading arrives, construct a new report to compare the
two sets of evidence.

### HL13 bounded evidence completions

Use `problem.completions(...)` when the caller can describe the possible
values of missing inputs. Ordinary `solve()` still leaves the affected
component open. The completion analysis is conditional on the supplied
alternatives being exhaustive.

**Inputs.** Each mapping supplies a finite collection of distinct values
per field. Use distinct field IDs across the three mappings.

| Argument | Meaning |
| --- | --- |
| `domains` | Possible observations of finite cells. Each value must belong to its stalk. Existing observations and assumptions stay fixed. |
| `quantities` | Nonnegative integer alternatives for unknown demand or capacity endpoints in the allocation. Each admissible binding must respect fixed commitments. |
| `observables` | Extra evidence fields such as the length of a time window and hours already booked. They exist only in the evidence model. |
| `relations` | Allowed tuples across evidence fields, for example a fixed total or a table linking booked hours and window length to free capacity. |
| `project` | Finite decision fields to compare. The default `()` asks only whether a solution exists. |

The evidence model is a separate finite sheaf. Its sections describe
admissible inputs **before** testing the decision. For example, a total
of four hours split as (1, 3), (2, 2) or (3, 1) permits a three-hour
show in the first and last cases. Testing just the endpoints would miss
the blocked middle case. Halm keeps each distinct input even when several
give the same net capacity. If two inputs differ only in extra observables,
they share one decision search. `decision_searches` counts those searches.
Both inputs still contribute to the answer limit and observation counts.

Each bound cell or endpoint supplies its value across all its open
coverage records for that hypothetical solve. Model independently varying
source values as separate fields. A missing bound on an open input leaves
the report `open`. An incomparable source always withholds comparison.
The original problem retains its evidence declarations.

**Conclusions.** A complete report contains one `Completion` for every
admissible input. Its `evidence` identifies that input, `problem` is the
hypothetical bound problem and `answers` contains every distinct projection
for it. A blocked completion has no answers. Use
`row.problem.verify(witness)` on its feasible examples or solve the bound
problem again to investigate a conflict. Alternative hidden values and
flows count once per projection.

| Result | Meaning |
| --- | --- |
| `feasibility` | `all`, `some` or `none` of the admissible inputs permit a solution. |
| `common_answers` | Intersection of whole projected answer sets, including empty sets. A single projected choice works throughout for each member. |
| `if_feasible` | Fields with the same value across every feasible answer. Empty when nothing fits. |
| `invariant` | Those fields when every input admits a solution. Empty otherwise. |

A projector can have a different valid setting for each input even when
all inputs work. In that case the intersection can be empty. Conversely,
a setting can always work while other settings remain possible. A common
answer need not be forced. For the empty projection a feasible answer is
the empty mapping.

**Bounds.** The evidence search and all decision searches share one
`Limits` budget for nodes, revisions, flow calls and residual searches.
Both use projected search, deciding requested fields before hidden ones.
The report keeps up to `limits.examples` full witnesses per input.
`max_completions` (default 1,024) caps admissible evidence assignments.
`max_answers` (default 4,096) caps the sum of distinct answer counts
across them. Exact fits require exhaustion. Supply finite inputs small
enough to materialize their domains and relation tables before search.
The number of possible assignments can grow exponentially.

Only `status == "complete"` yields conclusions. The status `empty` means
the bounds admit no evidence assignment, while `feasibility == "none"`
requires at least one admissible input. An empty evidence mapping with
no outstanding gaps describes one input. The other statuses are `open`,
`incomparable`, `limited`, `cancelled`, `completion_limit` and
`answer_limit`. All withhold rows and claims, including any successful
prefix. To reproduce the analysis, retain the original problem, evidence
domains, relations, projection and budgets.

### HL14 decision-specific observation ranking

Call `report.rank_for_decision(checks, target=None, cancelled=None)` on
a completion analysis. Each candidate is a [Question](#hl09-next-observation-ranking)
about the evidence fields. A target is a separate question about the
projected decision fields. Its outcome table can group several answers
into one decision. Only candidate costs enter scoring.

By default the possible decisions are `"feasible"` and `"infeasible"`.
For an explicit target, each feasible completion contributes every target
value predicted by its answers. Blocked completions contribute `None`,
which is distinct from every finite value. Each observed outcome retains
the union of these possibilities over the evidence assignments that predict it.

For each question, `counts` records how many evidence assignments predict
each outcome. `possibilities` records which decisions remain after that
outcome. Minimize the largest **number of remaining decisions** across
outcomes, then observation cost. Keep all ties in name order. Return no
recommendation when even the best check cannot guarantee a smaller set.
This is a one-step worst-case objective with no probability assumptions.

In the [broadcast example](../examples/broadcast.py), a live show needs
three hours in a single studio. The main studio has two, three or four
hours free. The loft has zero or two.

| Check | Calendars per outcome | Decisions after no | Decisions after yes | Worst case |
| --- | --- | --- | --- | ---: |
| Is the loft open? | 3 / 3 | Both | Both | 2 |
| Is the main studio free for three hours? | 2 / 4 | Infeasible | Feasible | 1 |

On the second date, maintenance leaves exactly one studio with three
hours. Feasibility is settled. With `target=Question("Where?", "studio")`,
both checks resolve the room and the cheaper check wins.

Ranking reads the complete answer sets without solving again. An
already determined target gives `settled`. An incomplete analysis
passes through its status. Cancellation during scoring discards every
score and recommendation. The ordinary [HL09](#hl09-next-observation-ranking)
ranking continues to count distinct answers to a closed problem.

### HL15 least-cost inspections

For a closed, infeasible analysis, call
`analysis.plan_inspections(inspections, max_candidates=1024, limits=None, cancelled=None)`.
Each `Inspection(name, assumptions, cost=...)` identifies a distinct check.
Supply one assumption name or a collection of names. The caller specifies
which assertions each check can review. Several checks may cover the same
assertion, and a single check can span independent components.

Use positive integers or exact `Fraction` costs in one common unit.
Omit unavailable checks. An offered check with `cost=None` has unknown
cost and blocks a price comparison. Inspection and assumption names
come from separate namespaces. The original assumptions retain their
source references.

**What a plan proves.** Temporarily set aside the union of the inspected
assumptions. Keep every other rule, observation, allocation and coverage
record fixed. A plan succeeds if the resulting problem admits a section.
Equivalently, it must touch every minimal conflict. Any untouched conflict
still rules out a section. Conversely, if the remaining problem is
infeasible, deleting redundant assumptions yields an untouched conflict.

The [exhibition](../examples/inspections.py) has two conflicts. The
reservation disagrees with the indoor requirement. Independently, the
two clearance measurements exclude both indoor rooms. Each calendar or
measurement check costs two units.

| Cost to review the indoor requirement | Minimum total | All minimum plans |
| ---: | ---: | --- |
| 3 | 3 | Review the loan terms |
| 4 | 4 | Review the terms, or check the calendar plus either measurement |

An `InspectionPlan` records its inspections, total cost, relaxed assumptions,
hypothetical problem and one checked witness. Use
`plan.problem.verify(plan.witness)` to check the section, including its
allocation where applicable. Inspections can confirm every source. The
objective prices the checks and makes no prediction about which source
is wrong or the cost of resolving the conflict.

**Search.** Visit distinct sets of inspections in increasing total cost,
then lexicographic order of their sorted names. Begin with the empty set
and reuse the original solve. For a known conflict that remains untouched,
branch on inspections that cover at least one of its assumptions. Every
successful extension must contain one of those checks. Each check is
charged once, regardless of how many conflicts it covers.

When all discovered conflicts are covered, solve the remaining problem
for feasibility. Failure yields further minimal conflicts via the same
component-local deletion trials as `explain()`. Success yields a witness
and establishes the optimum cost. Finish every pending set through that
cost to retain all ties, including sets of different sizes. Strictly
positive costs rule out further extensions at the optimum.

The report records the original `analysis_version`, sorted `inspections`
and the verified `conflicts` encountered. More minimal conflicts may
exist. For a small independent audit, enumerate inspection subsets up to
the reported cost. Each must either miss a recorded conflict or appear
among the winners. Verify the witness for each winner. To repeat planning,
replay the original analysis and supply the same inspections and budgets.

| Status | Meaning |
| --- | --- |
| `optimal` | `cost` and `plans` include all minimum-cost alternatives. |
| `already_feasible` | The original problem already has a section. |
| `fixed_conflict` | Even the fixed facts alone conflict in a component. |
| `uncovered` | At least one conflict has no available inspection. |
| `unpriced` | An offered inspection lacks a cost. |
| `open`, `incomparable` | Evidence prevents a whole-problem plan. |
| `limited`, `cancelled`, `candidate_limit` | The original solve or the planning search did not finish. |

Only `optimal` returns a cost and plans. An interruption after the first
winner withholds all winners. Completed conflict proofs remain available.
`candidates` counts visited sets, including the empty set. `solves` counts
fresh feasibility solves and `checks` counts completed deletion trials.
They share one fresh node, revision and flow budget, defaulting to the
original limits. The example limit never truncates ties. Candidate counts
can grow exponentially with the number of available checks.

### HL16 conditional quantities

`AllocationRelation(base, quantities=tables, when=conditions)` lets a
finite choice control a demand or capacity. Both mappings are optional.
Each quantity entry maps an endpoint ID to a pair of a cell ID and a
total lookup table. Use `None` at that endpoint in the base allocation.
A known base amount cannot also have a table. Halm copies the tables
and checks their keys against the full controlling stalk when constructing
the problem, before applying observations or assumptions.

The [print run](../examples/print_run.py) uses a common run length for
two designs. At two cards per sheet, 80 copies require 40 sheets per
design and 120 copies require 60. A second choice selects the size of
the gloss carton. The paper choice controls eligibility.

| Copies per design | Total sheets needed | Gloss, regular carton | Gloss, large carton | Recycled stock |
| ---: | ---: | --- | --- | --- |
| 80 | 80 | Fits in 90 | Fits in 120 | Fits in 90 |
| 120 | 120 | Short by 30 | Fits in 120 | Short by 30 |

Projecting onto copies and paper gives three distinct orders. Halm
counts the 80-copy gloss order once across both carton sizes. Asking
about copies and asking about paper each leave at most two orders.
The cheaper question wins. Confirming 120 copies forces gloss and the
large carton. All of these calculations use the same allocation relation.

**Units and binding.** Each entry is an absolute quantity in the base
unit. Use nonnegative whole amounts in integer mode and exact integers or
`Fraction` values in rational mode. For a conversion depending on several
fields, use a relation cell as the controller and its allowed tuples as
table keys. Several endpoints and arc conditions can share a controller.
This joins the affected finite components while each pool retains its own
resources. `bind(choices)` requires every control and produces a plain
allocation with the selected amounts and disabled arcs fixed to zero.

Fixed arc commitments apply in every branch. For each endpoint, sum
its commitments and exclude controller values whose amount is below
that sum. An explicit binding that violates a commitment raises
`ModelError`. A search with no compatible values is infeasible.

**Partial choices and cuts.** Use the exact amount when a controlling
cell has one possible value. Otherwise take the smallest demand and
largest capacity independently over each table, excluding entries
below the endpoint's commitments. These bounds use the full tables so
a partial `BoundCut` can be verified from its recorded choices alone.
An unresolved arc stays available. Every feasible completion could
satisfy this relaxation by reducing any excess free flow to the lower
demand. A shortage therefore rules out the branch. Success alone cannot
prove that the extrema can occur together. The final witness must pass
verification with its exact choices.

The search uses the [composed solver's budgets](#hl06-composed-search).
It can reject a whole branch in one flow check, but the number of
remaining choices can still grow exponentially. Reuse requires equality
at controlled demands, sufficient capacity at controlled resources and
continued eligibility on every used arc.

**Evidence and replay.** `relation.missing` contains relevant endpoints
that have neither a known amount nor a table. Explicit open and
incomparable coverage still applies. In a bounded completion, constrain
a controlling cell through `domains`. Reserve the completion method's
`quantities` argument for genuinely missing amounts. The control links
and table keys enter the model digest. The exact numeric entries enter
the evidence digest. A table change invalidates reuse of the affected
component. Records without quantity tables keep their original encoding.

### HL17 counterfactual comparisons

`before.counterfactuals(after)` asks what would happen if only some
evidence revisions were applied. Supply two analyses from `solve` or
`replay`. The caller selects the historical records, checks their scope
and decides which changes can vary independently. Intermediate rows
describe hypothetical combinations. They establish neither chronology
nor causation. The report retains the [ordinary comparison](#hl08-comparing-versions)
with both version IDs and any reasons for incomparability.

**Revisions.** Halm compares whole records under the following keys.
Additions, removals and changes to citations alone all count.

| Key | Records replaced together |
| --- | --- |
| `cell:<id>` | All observations, row citations and finite coverage on this cell |
| `assumption:<name>` | The named restriction, including its cell, allowed values and sources |
| `demand:<id>`, `capacity:<id>` | The endpoint amount or full conditional quantity table and endpoint coverage |
| `fixed:<demand>` | All fixed arc commitments for this demand |

By default each changed key is a separate revision. Pass `groups` to
rename a key or combine several. For example,
`groups={"delivery": ["capacity:hall", "fixed:class"]}` substitutes the
two changes as one. Remaining keys keep their own names. Each group needs
a nonempty name and one or more distinct changed keys. Overlap, unknown
or unchanged keys and names hiding an ungrouped key raise `ModelError`.
The report's `groups` maps each revision name to its keys. If two
independently revised readings enter a single total, model the readings
as separate observed cells and compute the total with a
[quantity table](#hl16-conditional-quantities). A revised total alone
cannot identify its individual contributions.

**Results.** A complete report contains one row for every subset of
revision names, ordered by subset size and then by name. Each row's
`changes` come from the later problem. All other records come from the
earlier problem. The first and last rows recover the endpoints. Identical
inputs give one row. The three `RevisionEffect` summaries compare
feasibility, the set of whole projected answers and the set of minimal
conflicts independently.

| Field | Meaning for the selected outcome |
| --- | --- |
| `changed` | Whether the endpoint outcomes differ |
| `minimal_sufficient` | When changed, every inclusion-minimal subset that yields the final outcome on its own |
| `necessary` | Names present in every sufficient subset, equivalently the intersection of the minimal ones |
| `offsets` | When unchanged, every inclusion-minimal subset that would disturb the outcome before all changes restore it |

Unused fields contain empty tuples. A sufficient subset can have an
insufficient superset. Halm checks all rows and tracks whether any proper
subset already qualifies. In the [workshop](../examples/workshop.py),
either repairing benches or opening the annex lets the class meet.
Only the combination provides both room choices. Inspect `report.feasibility`
for the first question and `report.answers` for the second. A feasible
empty projection has one answer, the empty mapping.

**Conflicts.** A blocked row lists every inclusion-minimal conflict
within each component. Halm starts with all its assumptions and uses
the same deletion test as `explain()`. Every other minimal conflict
must omit a member of the one just found. Search branches on those
omissions, skips repeated sets and stops a branch as soon as it fits.
An empty conflict means the fixed inputs alone are inconsistent.
Identity uses the component's cell and demand IDs and the assumption
names. Citations remain available on `row.problem`. This lets
`appeared_conflicts` and `resolved_conflicts` detect endpoint changes
even when the single explanation selected by `explain()` stays the same.

**Bounds.** With `k` groups, the `2**k` combinations include both
endpoints. Halm checks `max_combinations` (default 256) before any search.
`max_answers` (default 4096) counts distinct answers per row summed
across the table. Both caps must be positive integers. A fresh `Limits`
budget defaults to the earlier analysis's limits and covers all rows,
including the potentially exponential conflict search. Only retained
witnesses are capped by `limits.examples` per row.

Only `complete` returns rows, effects and conflict differences. Otherwise
rows are empty and those conclusions are `None`. Check
`comparison.incomparable_reasons` for `incomparable`. If mixing revisions
violates a model invariant, such as a fixed commitment exceeding a known
quantity, `invalid_combination` names the first offending subset. Review
which revisions belong together. Other stops are `combination_limit`,
`answer_limit`, `limited` and `cancelled`.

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

### Exact finite models

| Increment | Deliverable | Acceptance checks |
| --- | --- | --- |
| **HL01** | Package, immutable finite base, stalks and maps | Install a wheel offline in a clean environment. Reject duplicate IDs, cycles and invalid maps. Accept a commuting diamond and report both paths for a failing one. |
| **HL02** | Assignment checks, sections and the relation constructor | Compare the explicit and compiled scheduling models. Distinguish missing values from mismatches. Project two sensors into a shared unit with citations. |
| **HL03** | Bounded search, witnesses and projected answers | Compare small diagrams against exhaustive enumeration. Reject the two-color triangle. Verify a unique projection with several full sections. Stop after one witness without claiming uniqueness. |
| **HL04** | Evidence coverage, conflict diagnosis and replay | Cover the four scheduling cases, including missing capacity. Verify every minimal conflict by deletion. Reorder rows without changing the answer. Round-trip a result and verify its witness. |

The finite API covers the opening example, including the missing observation
in the last case.

### Composed constraints

| Increment | Deliverable | Acceptance checks |
| --- | --- | --- |
| **HL05** | Exact bipartite allocation | Test zero capacity, rational splits, integer units, fixed arcs and missing coverage. Verify conservation and cut certificates against small exhaustive cases. |
| **HL06** | Finite choices with implicit allocation relations | Reproduce the scheduling table without enumerating allocations. Remove the co-location rule and recover the mixed solution. Verify shared slots cannot be consumed twice. |
| **HL07** | Public examples and comparative benchmarks | Compare synthetic scheduling and business reconciliation cases with a direct calculation. Include conflicting rules and incomplete data. Report verdicts, work counts, latency and peak memory. Explain any differences. |

### Change and investigation

The [tank investigation](#hl10-tank-investigation) combines the comparison
API from HL08 with next-observation ranking from HL09.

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

See the [linear module contract](#hl11-linear-sheaves-on-graphs) for
orientation, numerical tolerances and residuals, and the
[metric contract](#hl12-metric-assignments) for distances and coverage.

### Bounded investigations

| Increment | Deliverable | Acceptance checks |
| --- | --- | --- |
| **HL13** | [Bounded completions](#hl13-bounded-evidence-completions) | Separate universal feasibility, common answers and conditional fields. Recheck correlated inputs and withhold incomplete reports. |
| **HL14** | [Decision-specific ranking](#hl14-decision-specific-observation-ranking) | Prefer the check that settles feasibility over a balanced split. Change the target, preserve ties and compare all binary decision tables with direct enumeration. |
| **HL15** | [Least-cost inspections](#hl15-least-cost-inspections) | Cover overlapping conflicts, charge shared checks once, verify all tied plans against exhaustive subsets and withhold interrupted optima. |
| **HL16** | [Conditional quantities](#hl16-conditional-quantities) | Combine eligibility, demand and capacity in one graph. Check exact conversions, partial cuts, replay and all two-by-two eligibility graphs against direct integer splits. |
| **HL17** | [Counterfactual comparisons](#hl17-counterfactual-comparisons) | Test joint, alternative and offsetting revisions against every three-input Boolean table. Compare all minimal conflicts with exhaustive assumption subsets and withhold partial results. |

## References

- [PySheaf](https://github.com/kb1dds/pysheaf) provides the original inspiration
  for working with cellular sheaves and assignments in Python.
- Michael Robinson, [Assignments to sheaves of pseudometric spaces](https://arxiv.org/abs/1805.08927),
  on consistency radii and filtrations.
- Jakob Hansen and Robert Ghrist, [Toward a Spectral Theory of Cellular Sheaves](https://arxiv.org/abs/1808.01513),
  on cellular coboundaries and Laplacians.
- Adam Ó Conghaile, [Cohomology in Constraint Satisfaction and Structure Isomorphism](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.MFCS.2022.75),
  on the connection between local constraints and global sections.
