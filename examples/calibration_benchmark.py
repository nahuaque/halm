"""Compare checked robust fits on connected chains of three-sensor stations."""

import argparse
import gc
import itertools
import json
import platform
from dataclasses import dataclass
from importlib.metadata import version
from math import sqrt
from statistics import median
from time import perf_counter

import cvxpy as cp
import numpy as np
from residopt import ResidualCompiler, Strategy, StrategyDecision
from scipy import sparse
from scipy.optimize import brentq

from examples.robust_linear import drift_atom
from halm.linear import Edge, LinearSheaf

TOL = 1e-6
STANDARD = ("sdp", "socp", "oracle", "default", "cuts")
STREAM = ("socp", "oracle", "default", "cuts", "manual")


@dataclass(frozen=True)
class Case:
    stations: int  # per group
    widths: tuple[int, ...]
    methods: tuple[str, ...] = STANDARD
    fits: int = 6
    step: float = 0.02


CASES = {
    "small": Case(4, (2,)),
    "wide": Case(16, (24,)),
    "local": Case(4, (2,) * 16),
    "mixed": Case(8, (2, 4, 8, 24) * 2, STANDARD + ("hybrid",)),
    "startup": Case(
        32, (64, 64), ("sdp", "socp", "default", "cuts", "manual"), 2, 1e-5
    ),
    "reuse": Case(32, (64, 64), STREAM, 30, 1e-5),
    "movement": Case(32, (64, 64), STREAM, 30, 1e-3),
}


@dataclass
class Chain:
    A: sparse.csr_array
    c: np.ndarray
    groups: list[tuple[slice, np.ndarray]]


def chain(stations, widths, seed):
    """Each point sees three readings. Neighbour edges couple the groups."""
    rng = np.random.default_rng(seed)
    n = stations * len(widths)
    points = [f"p{i:04}" for i in range(n)]
    sensors = [f"s{i:04}" for i in range(n)]
    projection = np.array([[1, 0], [0, 1], [1, 1]])
    edges = [
        Edge(f"read{i:04}", s, p, np.eye(3), projection)
        for i, (s, p) in enumerate(zip(sensors, points))
    ]
    link = 0.4 * np.eye(2)
    edges.extend(
        Edge(f"link{i}", p, q, link, link)
        for i, (p, q) in enumerate(itertools.pairwise(points))
    )
    graph = LinearSheaf(dict.fromkeys(points, 2) | dict.fromkeys(sensors, 3), edges)
    delta = graph.coboundary()
    fixed = np.zeros(delta.shape[1])
    change = np.zeros_like(fixed)
    for i, s in enumerate(sensors):
        x, y = 2 + np.sin(i / 5), 3 + np.cos(i / 7)
        fixed[graph.vertex_slices[s]] = (x, y, x + y + rng.uniform(0.4, 1.2))
        change[graph.vertex_slices[s]] = (0, 0, np.cos(i / 3))

    # Pin the last column's coefficient to the update parameter. Residopt
    # can then reuse immutable atoms even as the total readings change.
    A = sparse.hstack([delta[:, : 2 * n], (delta @ change)[:, None]], format="csr")
    groups = []
    for i, d in enumerate(widths):
        first = i * stations
        start = graph.edge_slices[f"read{first:04}"].start
        rows = slice(start, start + 3 * stations)
        block = rng.normal(size=(3 * stations, d)) * (0.25 / sqrt(d))
        col = graph.vertex_slices[sensors[first]].start
        groups.append((rows, delta[rows, col : col + 3 * stations] @ block))
    return Chain(A, delta @ fixed, groups)


def direct_constraints(data, z, t, method, spectra):
    """Use a compact PSD block per group or diagonalize it into 3D cones."""
    lam = cp.Variable(len(data.groups), nonneg=True)
    constraints = []
    margins, linear, sums = [], [], []
    for i, (rows, B) in enumerate(data.groups):
        matrix, offset = B.T @ data.A[rows], B.T @ data.c[rows]
        if method == "sdp":
            gram = B.T @ B
            v = cp.reshape(matrix @ z + offset, (len(gram), 1), order="C")
            limit = cp.reshape(t[i] - lam[i], (1, 1), order="C")
            constraints.append(
                cp.bmat([[lam[i] * np.eye(len(gram)) - gram, v], [v.T, limit]]) >> 0
            )
        else:
            eigen, basis = spectra[i]
            margins.append(lam[i] - eigen)
            linear.append((basis.T @ matrix) @ z + basis.T @ offset)
            sums.append(sparse.csr_array(np.ones((1, len(eigen)))))
    if method == "socp":
        # (lambda - eigenvalue) * weight >= linear**2, even at zero margin.
        margin, v = cp.hstack(margins), cp.hstack(linear)
        weights = cp.Variable(v.size)
        constraints.extend(
            [
                cp.SOC(margin + weights, cp.vstack([2 * v, margin - weights]), axis=0),
                lam + sparse.block_diag(sums, format="csr") @ weights <= t,
            ]
        )
    return constraints


def through_eight(description, context):
    """Keep the hybrid split independent of the chosen cone formulation."""
    cost = description.oracle_cost
    return StrategyDecision(
        Strategy.COMPILE if cost.dimension <= 8 else Strategy.ORACLE,
        "compile calibration groups through dimension eight",
        description.cost.cone_score,
        cost.score,
    )


def build(data, method, spectra):
    if method not in (*STANDARD, "manual", "hybrid"):
        raise ValueError(f"Unknown calibration method {method!r}")
    m = len(data.groups)
    x = cp.Variable(data.A.shape[1] + m)
    z, t = x[:-m], x[-m:]
    shift = cp.Parameter()
    base = [z[-1] == shift, t >= 0]
    objective = cp.sum_squares(data.A @ z + data.c) + cp.sum(t)
    atoms = []
    if method not in ("sdp", "socp", "manual"):
        atoms = [
            drift_atom(f"group{i}", data.A[rows], data.c[rows], B, m, i)
            for i, (rows, B) in enumerate(data.groups)
        ]
    if method in ("sdp", "socp", "oracle", "manual"):
        if method != "manual":
            base += direct_constraints(
                data, z, t, "socp" if method == "oracle" else method, spectra
            )
        model = cp.Problem(cp.Minimize(objective), base)
    else:
        model = ResidualCompiler(
            max_cone_score=0 if method == "cuts" else None,
            strategy_selector=through_eight if method == "hybrid" else None,
        ).compile_problem(objective=objective, x=x, atoms=atoms, base_constraints=base)
    return model, shift, x, atoms


def bounds(B, spectrum, residual):
    """Bracket the worst increase via a feasible error and a scalar dual."""
    eigen, basis = spectrum
    v = basis.T @ (B.T @ residual)
    gaps = eigen[-1] - eigen

    # Work in distance above the largest eigenvalue to avoid cancellation.
    def excess(distance):
        return np.linalg.norm(v / (gaps + distance)) - 1

    distance = 1e-13
    singular = excess(distance) <= 0
    if not singular:
        # A near-singular maximizer may be only 1e-12 above the largest
        # eigenvalue. An absolute stopping error of 1e-16 can spoil its norm.
        distance = brentq(excess, distance, 1 + np.linalg.norm(v), xtol=1e-28)
    direction = v / (gaps + distance)
    upper = eigen[-1] + distance + v @ direction
    # In the singular case put the unused length in the top eigenspace.
    if singular:
        direction[-1] = np.copysign(
            sqrt(max(0, 1 - direction[:-1] @ direction[:-1])), v[-1]
        )
    u = basis @ direction
    u /= max(1.0, np.linalg.norm(u))
    error = B @ u
    lower = error @ (2 * residual + error)
    return float(lower), float(upper), error


def decision(value, shift, m):
    z, t = value[:-m].copy(), value[-m:]
    if not np.isfinite(value).all() or abs(z[-1] - shift) > TOL or min(t) < -TOL:
        raise RuntimeError("Invalid master decision")
    z[-1] = shift
    return z, t


def check(data, spectra, value, shift, *, separate=False):
    """Independently check the original grouped residuals at the requested update."""
    z, t = decision(value, shift, len(data.groups))
    r = data.A @ z + data.c
    total = r @ r
    violations = []
    for i, (rows, B) in enumerate(data.groups):
        low, high, error = bounds(B, spectra[i], r[rows])
        if not -1e-9 <= high - low <= 1e-7:
            raise RuntimeError(f"Unresolved scenario in group {i}")
        if separate and low > t[i] + TOL:
            violations.append((i, rows, error))
        elif high > t[i] + TOL:
            raise RuntimeError(f"Unverified group {i} ({low}, {high}, {t[i]})")
        total += high
    return float(total), violations


def direct_solve(data, spectra, model, shift, x, separate):
    """Include a small hand-written cut loop to isolate the value of the compiler."""
    m = len(data.groups)
    cuts = 0
    for iteration in range(1, 101):
        model.solve(solver="CLARABEL")
        if model.status != cp.OPTIMAL:
            raise RuntimeError(model.status)
        score, violations = check(data, spectra, x.value, shift, separate=separate)
        if not violations:
            return model, score, iteration, cuts
        constraints = list(model.constraints)
        for i, rows, error in violations:
            slope = 2 * error @ data.A[rows]
            offset = error @ (2 * data.c[rows] + error)
            constraints.append(slope @ x[:-m] + offset <= x[-m + i])
            cuts += 1
        model = cp.Problem(model.objective, constraints)
    raise RuntimeError("Manual separation exhausted 100 rounds")


def run(data, method, shifts):
    """Time fresh setup and successive updates. Audit every returned decision."""
    start = perf_counter()
    spectra = [np.linalg.eigh(B.T @ B) for _, B in data.groups]
    # Direct models use the spectra for the rewrite or its verification.
    # For Residopt the independent audit is additional, outside its timer.
    if method in ("default", "cuts", "hybrid"):
        start = perf_counter()
    model, shift, x, atoms = build(data, method, spectra)
    direct = not atoms
    setup = perf_counter() - start
    times, scores = [], []
    rounds = cuts = 0
    for update in shifts:
        start = perf_counter()
        shift.value = update
        if direct:
            model, score, iterations, added = direct_solve(
                data, spectra, model, update, x, method == "manual"
            )
            rounds += iterations
            cuts += added
        elif method == "oracle":
            model.solve(solver="CLARABEL")
            if model.status != cp.OPTIMAL:
                raise RuntimeError(model.status)
            point = np.concatenate(decision(x.value, update, len(atoms)))
            if any(
                atom.oracle(point, tolerance=TOL / 10).upper_bound > TOL
                for atom in atoms
            ):
                raise RuntimeError("Unverified SOCP solution")
            rounds += 1
        else:
            model.solve(solver="CLARABEL", robust_tolerance=TOL)
            report = model.solve_report
            if not report.robust_feasible or report.master_status != cp.OPTIMAL:
                raise RuntimeError(report.status)
            rounds += report.rounds
            cuts += report.cuts_added
        times.append(perf_counter() - start)
        if not direct:
            score, _ = check(data, spectra, x.value, update)
        scores.append(score)
    times[0] += setup
    return {
        "first_ms": 1000 * times[0],
        "later_ms": 1000 * sum(times[1:]) / (len(times) - 1),
        "total_ms": 1000 * sum(times),
        "rounds": rounds,
        "cuts": cuts,
        "scores": scores,
    }


def benchmark(case, seeds, repeat):
    """Rotate methods, require matched scores, then aggregate by network."""
    records = {method: [] for method in case.methods}
    largest_gap = 0.0
    shifts = np.arange(case.fits) * case.step
    for seed in range(100, 100 + seeds):
        data = chain(case.stations, case.widths, seed)
        samples = {method: [] for method in case.methods}
        for trial in range(repeat):
            rotation = (seed + trial) % len(case.methods)
            for method in case.methods[rotation:] + case.methods[:rotation]:
                gc.collect()
                try:
                    row = run(data, method, shifts)
                except RuntimeError as exc:
                    raise RuntimeError(f"Seed {seed}, {method} failed") from exc
                samples[method].append(row)
        scores = [row["scores"] for runs in samples.values() for row in runs]
        gap = float(np.ptp(scores, axis=0).max())
        if not gap <= 2 * len(case.widths) * TOL:
            raise RuntimeError(f"Seed {seed} disagreed on squared objective by {gap}")
        largest_gap = max(largest_gap, gap)
        for method, runs in samples.items():
            records[method].append(
                {
                    key: median(r[key] for r in runs)
                    for key in ("first_ms", "later_ms", "total_ms", "rounds", "cuts")
                }
            )
    summary = {}
    for method, rows in records.items():
        summary[method] = {key: median(r[key] for r in rows) for key in rows[0]}
        summary[method]["wins"] = sum(
            r["total_ms"] == min(v[i]["total_ms"] for v in records.values())
            for i, r in enumerate(rows)
        )
    return {"max_gap": largest_gap, "summary": summary, "by_seed": records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, action="append")
    parser.add_argument("--seeds", type=int, default=5)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.repeat < 1 or args.seeds < 1:
        parser.error("Use positive seed and repeat counts")
    versions = {
        k: version(k) for k in ("numpy", "scipy", "cvxpy", "clarabel", "residopt")
    }
    versions.update(python=platform.python_version(), platform=platform.platform())
    if not args.json:
        print(versions)
        print("Case       Method    First ms  Later ms  Total ms  Rounds  Cuts  Wins")
    warm = chain(2, (2,), 0)
    for method in dict.fromkeys(STANDARD + STREAM + ("hybrid",)):
        run(warm, method, [0, 0.01])
    results = {}
    for name in args.case or CASES:
        result = benchmark(CASES[name], args.seeds, args.repeat)
        results[name] = result
        if not args.json:
            for method, row in result["summary"].items():
                print(
                    f"{name:10} {method:8} {row['first_ms']:9.2f} {row['later_ms']:9.2f}"
                    f" {row['total_ms']:9.2f} {row['rounds']:7g} {row['cuts']:5g}"
                    f" {row['wins']:5d}"
                )
            print(f"Maximum squared objective difference {result['max_gap']:.3g}")
    if args.json:
        print(
            json.dumps(
                {"environment": versions, "settings": vars(args), "cases": results}
            )
        )


if __name__ == "__main__":
    main()
