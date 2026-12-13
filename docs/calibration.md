# Fit one point under shared calibration error

The [three sensors](linear.md) read 2 horizontally, 3 vertically and 6
for their sum. Suppose we must choose a point **before** we learn which
readings have drifted. Can we keep the joint residual norm below 1 for
every allowed error?

With the synthetic shared drift below, ordinary least squares can reach
1.084. One fixed robust estimate keeps the norm below 0.986. The tradeoff
is a larger residual on the original readings, up from 0.577 to 0.732.
The threshold of 1 applies to the Euclidean norm across all three edges.

## Run the experiment

Use a checkout of [Residopt v0.2.0](https://github.com/nahuaque/residopt/tree/v0.2.0)
next to Halm. From the Halm checkout or unpacked source distribution, run
the [example](https://github.com/nahuaque/halm/blob/main/examples/robust_linear.py)
and its [checks](https://github.com/nahuaque/halm/blob/main/tests/test_robust_linear.py)
in an isolated Python 3.13 environment.

```sh
PYTHONPATH=src uv run --no-project --python 3.13 --with ../residopt python -m examples.robust_linear
PYTHONPATH=src uv run --no-project --python 3.13 --with ../residopt python -m unittest -v tests.test_robust_linear
```

The adapter lives in the example. The Halm wheel and the `linear` extra
keep their existing dependencies. The optional tests skip when Residopt
is absent.

## Which errors matter?

Pick a single pair `(u, v)` with `u² + v² ≤ 1`. The shared calibration
model adds `0.6u` to the horizontal reading, `0.1u + 0.2v` to the vertical
reading and `0.1v` to the total. The same pair applies on every edge.
Choosing each sensor's worst error independently could combine readings
that cannot occur together.

Each entry below is a worst-case residual norm. The first two columns
hold the estimate fixed. The last column lets us learn the error and fit
a different point for each scenario.

| Calibration | Least squares | Robust fit | Refit after learning the error |
| --- | ---: | ---: | ---: |
| None | 0.577350 | 0.577350 | 0.577350 |
| Total drifts by the sum of both coordinate errors | 1.106742 | 1.106742 | 0.577350 |
| Shared drift | 1.084029 | 0.985599 | 0.985599 |
| All shared drift coefficients doubled | 1.661003 | 1.445640 | 1.393847 |

When the total drifts by `0.7u + 0.2v`, the inconsistency between the
readings stays constant. Possible best-fit points move symmetrically
around the ordinary estimate, so moving that estimate cannot help.
Learning the drift would help. With the original shared drift, one
fixed point already attains the refit bound to numerical precision.

The refit column has a simple independent calculation. Write `g` for the
total reading minus the other two. For any one scenario, least squares
distributes this gap equally in magnitude over three edges, leaving
norm `|g| / √3`. Under shared drift, `g = 1 − 0.7u − 0.1v`. Its largest
magnitude is `1 + √0.5`. Any fixed point must do at least as badly as
the best possible refit in that scenario.

## Inspect a scenario

With shared drift, the robust estimate is approximately `(1.9751, 3.4418)`.
One adverse scenario has horizontal reading 1.40602, vertical reading
2.87274 and total 5.98587. The distances on the `x`, `y` and `sum` edges
are about 0.569 each. These distances all come from that one scenario.
The example preserves the supplied readings separately.

To try a different small graph, pass a `LinearSheaf`, anchors and a
mapping of calibration matrices to `compare_fits(graph, anchors, drift)`.
Each matrix has one row per coordinate of its anchored vertex and one
column per shared error direction. Omitted anchors stay fixed. Use fixed
restriction maps, common units and at least one free coordinate and one
residual coordinate. The adapter builds dense calibration blocks.

## How the check works

The coboundary gives the residual `A z + c + B u` for free coordinates
`z`, nominal anchor contribution `c` and shared error vector `u` in the
unit ball. Write `r = A z + c`. Residopt's `QuadraticEllipsoidAtom` bounds
the increase `2 rᵀ B u + uᵀ Bᵀ B u` by `t` for every allowed error.
CVXPY minimizes `‖r‖² + t` with CLARABEL.

For **both** estimates, the example asks Residopt for an adverse error
and a numerical upper bound. Halm recomputes the scenario norm from
`LinearSheaf.measure()`, marking hypothetical readings as estimates.
The printed `Scenario` and `Upper` columns bracket the worst norm up to
rounding. The robust solve checks feasibility at tolerance `1e-6` in
squared units. A stopped cut loop raises an error. All bounds here use
floating point.

The tests compare the compiled semidefinite constraint and the iterative
scenario cuts with a direct CVXPY formulation using the full residual.
They also evaluate both estimates at 100,000 points on the unit circle
and check a vector-valued path by hand. The direct formulation reaches
the same objective. Residopt supplies the two solution strategies, adverse
scenario and bound checks. See the [network benchmark](calibration-benchmark.md)
for the cost of those checks and the effect of reusing scenarios.
