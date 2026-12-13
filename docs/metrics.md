# Measure disagreement

A probe and a display differ by 4 mm. If one step of tolerance allows
2 mm, how many steps cover that gap?

```python
from halm import Assignment, Metric, Sheaf

levels = Sheaf.from_cells(
    {"probe": [20, 24], "display": [20, 24]},
    {("probe", "display"): {20: 20, 24: 24}},
)
observed = Assignment({"probe": 20, "display": 24})
report = levels.measure(observed, Metric("mm", scale=2))
gap = report.observed["display"]
assert gap.distance == 4 and gap.scaled_distance == 2
tight, boundary = report.sweep([1, 2])
assert tight.outside == ("display",)
assert boundary.status == "within"
assert not levels.check(observed).is_section
```

The boundary is inclusive. A missing reading can leave the result
`undetermined` even when every measured distance is within tolerance.
The [relay example](https://github.com/nahuaque/halm/blob/main/examples/metric.py) shows how a proposed reading
can change the apparent gaps. Pass it via `estimates=` to keep those
comparisons separate. See the [metric contract](#distances-and-tolerance)
for vector distances, categorical data and comparisons with different units.

## Distances and tolerance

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

The [relay example](https://github.com/nahuaque/halm/blob/main/examples/metric.py) shows why the finite model
checks the observations separately. Across a missing relay, the probe
and display differ by 8 mm. An estimated relay value splits the gap into
two local differences of 4 mm. The observed report keeps the 8 mm gap.
When the relay reading arrives, construct a new report to compare the
two sets of evidence.
