# Compare robust fits on sensor networks

**Measurements with Residopt 0.3.0.** A direct second-order cone program (SOCP)
was fastest in five of seven synthetic workloads. For a long
series of tiny updates to a network with many calibration directions,
retaining scenario cuts saved time. Residopt supplied that loop and
its numerical checks, but a specialized loop was faster.

## Results

Median wall time in milliseconds for a complete sequence of checked fits.
A dash means the method was outside that comparison.

| Case | Direct SDP | Direct SOCP | SOCP + Residopt verifier | Residopt default | Residopt cuts | Residopt hybrid | Manual cuts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| small | 6.5 | **6.4** | 7.2 | 9.1 | 109.2 | — | — |
| wide | 102.5 | **10.0** | 11.1 | 13.4 | 87.6 | — | — |
| local | 39.1 | **23.3** | 37.2 | 40.9 | 1006.2 | — | — |
| mixed | 281.6 | **26.4** | 35.6 | 38.5 | 1171.6 | 320.7 | — |
| startup | 2645.1 | **22.9** | — | 35.0 | 47.6 | — | 26.6 |
| reuse | — | 250.4 | 296.0 | 395.9 | 141.1 | — | **65.1** |
| movement | — | 249.8 | 297.1 | 389.1 | 368.7 | — | **196.2** |

- **Solver choice.** Direct SOCP won on all five networks in each of
  the first five cases. On the startup network the direct semidefinite
  program (SDP) took 2.65 seconds for two fits. Residopt's spectral
  formulation took 35 ms with its own checks. The direct SOCP took 23 ms.
- **Cut reuse.** On tiny updates Residopt cuts started at 42.5 ms,
  then averaged 3.4 ms per subsequent fit. Direct SOCP started at 14.5 ms
  and averaged 8.1 ms later. The manual loop started at 24.4 ms and
  averaged 1.4 ms later. Both cut methods needed a median of 35 solver
  calls and 10 new cuts across 30 fits. The manual loop won all five
  networks. Increasing the step by a factor of 100 raised the median to
  49 calls and 38 cuts. Manual cuts won four networks and direct SOCP won one.
- **Verification.** Using Residopt to check the direct SOCP increased
  median sequence time by 11–60%. On the local and mixed cases, switching
  from that combination to the full Residopt compiler added about 10%
  and 8% respectively. The specialized direct checker assumes unit balls
  and fixed matrices. Residopt provides the adverse scenario, bound
  checks and alternative solve strategies through a common interface.

Across the 6,540 timed fits the largest spread between methods and trials
on the same input was `3.68e-6` in the squared objective, in the case
with 16 groups. Direct implementations won all 35 case-and-seed
combinations. These networks use one prescribed direction of change.
Other uncertainty models and workloads may favour different strategies.
The comparison uses fixed strategies. It excludes the opt-in selector
that requires local timing profiles for problems of this size.

## Reproduce the comparison

Use Python 3.13+ from a Halm checkout. The robust extra supplies the
solver dependencies.

```sh
uv run --locked --python 3.13 --extra robust python -m examples.calibration_benchmark --repeat 3 --seeds 5
uv run --locked --python 3.13 --extra robust python -m unittest -v tests.test_calibration_benchmark
```

The [runner](https://github.com/nahuaque/halm/blob/main/examples/calibration_benchmark.py)
accepts repeated `--case` options and `--json` for timings by seed.
For a quick check use `--case small --seeds 1`.
It stops on an unverified fit or a disagreement. The [tests](https://github.com/nahuaque/halm/blob/main/tests/test_calibration_benchmark.py)
include a four-station reference that writes out the sensor equations
and enumerates all four corners of two independent scalar error intervals.

## What varies

Each station estimates a point from three sensors measuring its two
coordinates and their sum. An edge between neighbouring points penalizes
their difference with a factor of 0.4 before squaring. These edges cross
group boundaries, so the groups must agree on one fit for the chain.

Each group of adjacent stations has its own calibration matrix and an
independent error vector in a unit ball. The objective is the worst
**sum of squared edge residuals**. With the estimates fixed, the errors
affect disjoint blocks of rows. We can therefore add each group's worst
increase to the nominal objective. Overlapping perturbations can introduce
cross terms and require a separate analysis.

| Case | Stations | Calibration dimensions by group | Fits | Update step |
| --- | ---: | --- | ---: | ---: |
| small | 4 | 2 | 6 | 0.02 |
| wide | 16 | 24 | 6 | 0.02 |
| local | 64 | 16 groups of 2 | 6 | 0.02 |
| mixed | 64 | 2, 4, 8, 24 twice | 6 | 0.02 |
| startup | 64 | 64, 64 | 2 | 0.00001 |
| reuse | 64 | 64, 64 | 30 | 0.00001 |
| movement | 64 | 64, 64 | 30 | 0.001 |

Fit zero uses the original readings. At fit `k` station `i` adds
`k × step × cos(i/3)` to its total. The last three cases use the same
networks. All methods reuse their model within a sequence.
A scalar parameter fixes the coefficient of the update column,
so changing readings preserves the validity of retained cuts.

## Methods

For a group with nominal residual `r` and error matrix `B`, every method
bounds the same increase `2 rᵀ B u + uᵀ Bᵀ B u` by `t` for all `‖u‖ ≤ 1`.

- **sdp** writes one compact semidefinite constraint per group in CVXPY.
  Its diagonal blocks are `λI − BᵀB` and `t − λ`, with off-diagonal
  vector `Bᵀr` and `λ ≥ 0`.
- **socp** diagonalizes the fixed `BᵀB` once. For eigenvalues `dᵢ` and
  rotated vector `v` it uses three-dimensional second-order cones enforcing
  `(λ − dᵢ) wᵢ ≥ vᵢ²` with both factors nonnegative, and
  `λ + Σ wᵢ ≤ t`. This also covers zero margins, where `vᵢ` must vanish.
- **oracle** solves that same SOCP and uses Residopt to check the original
  uncertain constraints. This isolates the cost of choosing its verifier.
- **default** lets Residopt select the strategy. It compiles each group
  into a spectral SOCP on these inputs except for the single
  two-dimensional group in the small case, which uses an SDP.
  Compatible spectral constraints are batched.
- **cuts** forces Residopt to add constraints for violating scenarios
  and keep them for subsequent fits. **hybrid** compiles dimensions up
  to eight and separates the larger groups in the mixed case.
  The benchmark selects by uncertainty dimension. The old cone score
  limit of 730 would compile every group with Residopt 0.3.0's spectral
  formulation, making this comparison identical to the default.
- **manual** uses a short, problem-specific scenario loop. It retains
  all cuts and checks the same uncertainty set as Residopt. It serves
  as a control for startup and the two long sequences.

## Measurement and checks

Each method pays for model construction, parameter updates, solves and
verification. Graph construction and imports are common and excluded.
The first fit includes setup. Later time is the mean over the remaining
fits. Each sequence starts fresh after a small warmup. The runner rotates
method order, takes the median of three trials per seed and then takes
the median across seeds 100 through 104. Total times are measured per
sequence, so the first and later medians need not reproduce the median total.
This run used macOS arm64, CPython 3.13.1, NumPy 2.5.5, SciPy 1.18.1,
CVXPY 1.9.4, CLARABEL 0.11.1 and Residopt 0.3.0.

The direct checker uses the eigenvalues and a scalar root search to
recover a feasible calibration error and a numerical upper bound.
It requires their squared increases to agree within `1e-7` and the bound
to respect each group's allowance within `1e-6`. The direct methods
include this check in their timing. Residopt methods pay for their own
verification and undergo the same independent check outside the timer.
The runner compares the resulting upper bounds on the **whole** squared
objective at every update, allowing a spread of `2e-6` per group.
All methods use CLARABEL and require optimal solver status. These checks
are numerical and timings depend on the machine and solver versions.
