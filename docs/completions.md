# Bound missing evidence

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
