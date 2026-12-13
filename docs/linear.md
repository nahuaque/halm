# Fit a linear sheaf on a graph

Two endpoints of a path have fixed readings of 2 and 8. Which reading at
the middle vertex minimizes the sum of squared differences on the edges?
This example requires the `linear` extra.

```python
from math import isclose, sqrt

from halm import Metric
from halm.linear import LinearSheaf

path = LinearSheaf.constant(
    ["left", "middle", "right"],
    {"first": ("left", "middle"), "second": ("middle", "right")},
)
assert path.coboundary().shape == (2, 3)
assert path.laplacian().shape == (3, 3)
assert path.section_space().dimension == 1
assert path.first_cohomology().dimension == 0

fit = path.least_squares({"left": 2, "right": 8})
assert fit.status == "converged"
assert isclose(fit.values["middle"][0], 5.0)
assert isclose(fit.residual_norm, sqrt(18))

gaps = path.measure(fit.anchors, Metric("mm"), estimates=fit.estimates)
assert gaps.largest_observed() is None
assert gaps.estimated["first"].estimated_cells == ("middle",)
```

The endpoints stay fixed. Even the best fit leaves a difference of three
on each edge. `fit.anchors` records the supplied readings and `fit.residuals`
shows each signed difference. Both edges need the estimated middle reading,
so neither contributes to the largest observed distance.

For vector-valued vertices and rectangular maps, run
`python3 -m examples.linear` after installing the extra. The
[sensor example](https://github.com/nahuaque/halm/blob/main/examples/linear.py) estimates a point from three
inconsistent readings. The operators and fitting algorithm are sparse.
The optional [full section basis](#operators-and-numerical-limits)
uses a size-limited dense calculation.

If several readings can drift together, try the optional
[shared calibration experiment](calibration.md). It compares the
ordinary fit with one estimate chosen to limit worst-case disagreement.

## Operators and numerical limits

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
equally. Use the [sensor example](https://github.com/nahuaque/halm/blob/main/examples/linear.py) to see how three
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
