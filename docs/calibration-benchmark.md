# Compare robust fits on sensor networks

**Measurements with Residopt 0.2.0.** A direct second-order cone program (SOCP)
was fastest in five of seven synthetic workloads. For a long
series of tiny updates to a network with many calibration directions,
retaining scenario cuts saved time. Residopt supplied that loop and
its numerical checks, but a specialized loop was faster.

## Results

Median wall time in milliseconds for a complete sequence of checked fits.
A dash means the method was outside that comparison.

| Case | Direct SDP | Direct SOCP | SOCP + Residopt verifier | Residopt default | Residopt cuts | Residopt hybrid | Manual cuts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| small | 7.6 | **7.2** | 8.1 | 10.1 | 121.7 | — | — |
| wide | 121.7 | **10.9** | 12.6 | 125.6 | 100.1 | — | — |
| local | 43.7 | **25.6** | 41.8 | 80.3 | 1089.1 | — | — |
| mixed | 324.0 | **28.9** | 39.9 | 335.1 | 1263.5 | 493.9 | — |
| startup | 2788.8 | **24.1** | — | 2751.8 | 48.3 | — | 27.3 |
| reuse | — | 265.0 | 313.0 | — | 158.1 | — | **70.9** |
| movement | — | 265.2 | 319.4 | — | 393.5 | — | **209.8** |

- **Solver choice.** Direct SOCP won on all five networks in each of
  the first five cases. In the startup case the direct semidefinite
  program (SDP) and Residopt's default both took over 2.7 seconds for
  two fits. Most of the difference from SOCP came from the formulation.
  We limited those two SDP methods to the first two fits on the largest
  calibration groups and timed the faster alternatives over 30 fits.
- **Cut reuse.** On tiny updates Residopt cuts started at 48.1 ms,
  then averaged 3.8 ms per subsequent fit. Direct SOCP started at 15.2 ms
  and averaged 8.6 ms later. The manual loop started at 28.4 ms and
  averaged 1.6 ms later. Both cut methods needed a median of 35 solver
  calls and 10 new cuts across 30 fits. The manual loop won all five
  networks. Increasing the step by a factor of 100 raised Residopt's
  median to 49 calls and 38 cuts. Manual cuts won four networks and
  direct SOCP won one.
- **Verification.** Replacing the direct SOCP checker with Residopt's
  oracle increased median sequence time by 13–64%. It supplies an
  adverse scenario and an upper bound without maintaining a separate
  trust-region solver. That convenience may justify using it in an
  experiment. The direct checker is specialized to unit balls and
  fixed matrices.

Across the 5,640 timed fits the largest spread between methods and trials
on the same input was `3.68e-6` in the squared objective, in the case
with 16 groups. No Residopt variant was fastest on any of the 35
case-and-seed combinations. The networks use one prescribed direction
of change. Other uncertainty models and workloads may favour different
strategies. The opt-in calibrated selector in Residopt v0.2.0 covers at
most eight decision coordinates. Even the smallest case has ten.

## Reproduce the comparison

Follow the [calibration example](calibration.md) to put Residopt v0.2.0
beside Halm. From the Halm checkout run the comparison and its checks.

```sh
PYTHONPATH=src uv run --no-project --python 3.13 --with ../residopt python -m examples.calibration_benchmark --repeat 3 --seeds 5
PYTHONPATH=src uv run --no-project --python 3.13 --with ../residopt python -m unittest -v tests.test_calibration_benchmark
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
  into a semidefinite constraint on these inputs.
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
This run used macOS arm64, CPython 3.13.1, NumPy 2.5.0, SciPy 1.18.0,
CVXPY 1.9.2, CLARABEL 0.11.1 and Residopt 0.2.0.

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
