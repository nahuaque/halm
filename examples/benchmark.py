"""Compare the two worked examples with calculations specific to their rules."""

import argparse
import gc
import json
import platform
import statistics
import tracemalloc
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from math import ceil
from time import perf_counter_ns

from halm import Value, __version__

from .reconciliation import PACK_SIZES, Invoice, Line
from .scheduling import Schedule

type Case = Schedule | Invoice

CASES: dict[str, Case] = {
    "same-conflict": Schedule((1, 1)),
    "same-forced": Schedule((2, 1)),
    "same-either": Schedule((2, 2)),
    "same-open": Schedule((1, None)),
    "split": Schedule((1, 1), team_size=1),
    "two-teams": Schedule((3, 1), jobs=4, team_size=2),
    "shared-100": Schedule((50, 50), jobs=100, team_size=1),
    "pairs-50": Schedule((1, 1), windows=50, team_size=1),
    "carton-match": Invoice((Line("green", 3, None, 36),)),
    "carton-conflict": Invoice((Line("black", 3, 6, 36),)),
    "carton-open": Invoice((Line("mint", 4, 12, None),)),
    "cartons-100": Invoice(
        tuple(Line(str(i), 3, None, 36 if i else None) for i in range(100))
    ),
}


@dataclass(frozen=True)
class Decision:
    fields: tuple[str, ...]
    evidence: str
    feasibility: str
    multiplicity: str
    forced: dict[str, Value]
    missing: tuple[str, ...] = ()


@dataclass(frozen=True)
class Run:
    overall: Decision
    groups: tuple[Decision, ...]
    computation: str
    work: dict[str, int]


def _group(
    fields: tuple[str, ...], choices: Sequence[Value], missing: tuple[str, ...]
) -> Decision:
    # Each field in these symmetric groups has the same possible values.
    if missing:
        return Decision(fields, "open", "undetermined", "undetermined", {}, missing)
    if not choices:
        return Decision(fields, "closed", "infeasible", "zero", {})
    if len(choices) == 1:
        return Decision(
            fields, "closed", "feasible", "one", dict.fromkeys(fields, choices[0])
        )
    return Decision(fields, "closed", "feasible", "multiple", {})


def direct(case: Case) -> Run:
    """Use only capacity arithmetic or pack multiplication on the raw inputs."""
    groups = []
    tests = 0
    if isinstance(case, Schedule):
        for jobs, sites in case.groups():
            slots = dict(zip(sites, case.slots, strict=True))
            gaps = tuple(site for site, n in slots.items() if n is None)
            options = []
            if not gaps:
                # All teams can use either site. Count whole teams per site
                # before pooling capacity. Stranded slots cannot be combined.
                places = {
                    s: n // case.team_size for s, n in slots.items() if n is not None
                }
                enough = sum(places.values()) >= len(jobs) // case.team_size
                for site, n in places.items():
                    tests += 1
                    if n and enough:
                        options.append(site)
            groups.append(_group(jobs, options, gaps))
    else:
        for line in case.lines:
            sizes = []
            if line.received is not None:
                for size in PACK_SIZES:
                    tests += 1
                    if (
                        line.ordered_pack in (None, size)
                        and line.cartons * size == line.received
                    ):
                        sizes.append(size)
            missing = (line.receipt,) if line.received is None else ()
            groups.append(_group((line.pack,), sizes, missing))

    groups.sort(key=lambda g: g.fields)
    fields = tuple(sorted(c for g in groups for c in g.fields))
    gaps = tuple(sorted(c for g in groups for c in g.missing))
    if any(g.feasibility == "infeasible" for g in groups):
        overall = Decision(
            fields, "open" if gaps else "closed", "infeasible", "zero", {}, gaps
        )
    elif gaps:
        overall = Decision(fields, "open", "undetermined", "undetermined", {}, gaps)
    else:
        forced = {k: v for g in groups for k, v in g.forced.items()}
        overall = Decision(
            fields,
            "closed",
            "feasible",
            "one" if len(forced) == len(fields) else "multiple",
            forced,
        )
    return Run(overall, tuple(groups), "complete", {"candidate_tests": tests})


def solve(case: Case) -> Run:
    """Build and solve through the public Halm API, including witness checks."""
    problem, fields = case.build()
    result = problem.solve(project=fields)
    groups = []
    for part in result.components:
        missing = [c.source for c in part.coverage if c.status == "open"]
        groups.append(
            Decision(
                part.project,
                part.evidence,
                part.feasibility,
                part.multiplicity,
                dict(part.forced),
                tuple(sorted([*part.missing, *missing])),
            )
        )
    groups.sort(key=lambda g: g.fields)
    overall = Decision(
        tuple(sorted(result.project)),
        result.evidence,
        result.feasibility,
        result.multiplicity,
        dict(result.forced),
        tuple(sorted(c for g in groups for c in g.missing)),
    )
    work = {
        "nodes": result.nodes,
        "revisions": result.revisions,
        "flow_calls": result.flow_calls,
        "flow_searches": result.flow_searches,
    }
    return Run(overall, tuple(groups), result.computation, work)


def differences(reference: Run, actual: Run) -> list[str]:
    """Compare conclusions independently of witness ordering and work units."""
    errors = []
    if actual.computation != "complete":
        errors.append(f"Halm stopped with computation={actual.computation}")
    if actual.overall != reference.overall:
        errors.append(f"overall: direct={reference.overall!r}, Halm={actual.overall!r}")
    if len(reference.groups) != len(actual.groups):
        errors.append(
            f"component count: direct={len(reference.groups)}, Halm={len(actual.groups)}"
        )
    for first, second in zip(reference.groups, actual.groups, strict=False):
        if first != second:
            errors.append(f"component: direct={first!r}, Halm={second!r}")
    return errors


@dataclass(frozen=True)
class Measurement:
    run: Run
    p50_us: float
    p95_us: float
    peak_bytes: int


def measure(engine: Callable[[Case], Run], case: Case, repeat: int) -> Measurement:
    """Keep tracing out of latency samples and retain the result until peak capture."""
    if repeat < 1:
        raise ValueError("repeat must be positive")
    if tracemalloc.is_tracing():
        raise RuntimeError("Run without an existing tracemalloc session")
    expected = engine(case)
    samples = []
    gc.collect()
    for _ in range(repeat):
        start = perf_counter_ns()
        result = engine(case)
        samples.append(perf_counter_ns() - start)
        if result != expected:
            raise RuntimeError("Repeated run changed decisions or work counts")
        del result
    gc.collect()
    tracemalloc.start()
    try:
        result = engine(case)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    if result != expected:
        raise RuntimeError("Traced run changed decisions or work counts")
    samples.sort()
    return Measurement(
        expected,
        statistics.median(samples) / 1000,
        samples[ceil(0.95 * repeat) - 1] / 1000,
        peak,
    )


@dataclass(frozen=True)
class Comparison:
    name: str
    direct: Measurement
    halm: Measurement
    differences: list[str]


def compare(name: str, repeat: int) -> Comparison:
    case = CASES[name]
    baseline = measure(direct, case, repeat)
    actual = measure(solve, case, repeat)
    return Comparison(name, baseline, actual, differences(baseline.run, actual.run))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, help="Run just one case")
    parser.add_argument(
        "--repeat", type=int, default=20, help="Latency samples per engine (default 20)"
    )
    parser.add_argument(
        "--json", action="store_true", help="Include every component decision"
    )
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    names = [args.case] if args.case else list(CASES)
    rows = [compare(name, args.repeat) for name in names]
    metadata = {
        "python": f"{platform.python_implementation()} {platform.python_version()}",
        "platform": f"{platform.system()} {platform.machine()}",
        "halm": __version__,
        "repeat": args.repeat,
    }
    if args.json:
        print(
            json.dumps(
                {"environment": metadata, "cases": [asdict(row) for row in rows]},
                sort_keys=True,
            )
        )
    else:
        print("  ".join(f"{key}={value}" for key, value in metadata.items()))
        print(
            "Case             Engine   Feasibility  Answers       Evidence  Groups  Local fixed   p50 us   p95 us   Peak KiB  Work"
        )
        for row in rows:
            for label, metric in (("direct", row.direct), ("halm", row.halm)):
                run = metric.run
                d = run.overall
                work = " ".join(f"{key}={n}" for key, n in run.work.items())
                local = sum(len(g.forced) for g in run.groups)
                print(
                    f"{row.name:16} {label:8} {d.feasibility:12} {d.multiplicity:13} {d.evidence:8} "
                    f"{len(run.groups):6} {local:12} {metric.p50_us:8.1f} {metric.p95_us:8.1f} {metric.peak_bytes / 1024:10.1f}  {work}"
                )
            for error in row.differences:
                print(f"  {error}")
        print(
            f"{sum(bool(row.differences) for row in rows)} of {len(rows)} cases differ"
        )
    return int(any(row.differences for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
