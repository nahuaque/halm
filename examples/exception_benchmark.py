"""Checked HL23 vs HL24 comparisons on an order, invoice and receipt."""

import argparse
import gc
import platform
import tracemalloc
from dataclasses import dataclass, replace
from statistics import median
from time import perf_counter

from examples.cap_exceptions import expand, replay
from examples.charge_bands import plan
from examples.implicit_exceptions import solve
from examples.source_budgets import Offer, receipts
from halm.adaptive import Check, Overruns, Reply, plan_allocation

MAX_WORK = 50_000_000


def catalogue(n):
    """An order, an invoice and a receipt. Each archive has n service levels."""
    model, base, _ = receipts()
    model = replace(
        model,
        demands={**model.demands, "order-line": 1},
        capacities={**model.capacities, "order": 1},
        eligible=(*model.eligible, ("order-line", "order")),
    )
    checks = [base[0], Check("order", [Reply("found", ["order"])], cost=1)]
    rows = {"east": {"invoice": 1, "order": 1}, "west": {"invoice": 4, "order": 1}}
    for archive in base[1:]:
        for i in range(n):
            name = f"{archive.name}-{i:03}"
            checks.append(Check(name, archive.replies, cost=1 + i))
            surcharge = 2 * (n - 1 - i)
            rows["east"][name] = surcharge + (2 if archive.name == "B" else 0)
            rows["west"][name] = surcharge + (1 if archive.name == "B" else 0)
    changes = {s: dict.fromkeys(row, 1) for s, row in rows.items()}
    return (model, checks, Overruns(3, rows)), changes


@dataclass(frozen=True)
class Run:
    offer: Offer
    rows: int
    states: int
    work: int | None
    peak_entries: int | None


def reference(example, changes, budget, mode):
    if mode not in ("exact", "adaptive"):
        raise ValueError("Compare exact charges or adaptive two-band feedback")
    model, checks, risk = expand(*example, changes, budget)
    if mode == "exact":
        result = plan_allocation(
            model,
            checks,
            cases=risk.by_case,
            overruns=replace(risk, observable=True),
            max_work=MAX_WORK,
        )
        if result.status != "optimal":
            raise RuntimeError(result.status)
        offer = Offer(result.cost, result.retained, result.policy)
        return Run(offer, len(risk.by_case), result.states, result.work, None)
    stats = {}
    price, names, tree = plan(model, checks, risk, 2, stats=stats)
    if tree is None:
        raise RuntimeError("No reference policy")
    return Run(
        Offer(price, names, tree), len(risk.by_case), stats["states"], None, None
    )


def implicit(example, changes, budget, mode):
    result = solve(*example, changes, budget, mode=mode, max_work=MAX_WORK)
    if result.status != "optimal":
        raise RuntimeError(result.status)
    return Run(
        result.best,
        len(example[2].by_case),
        result.states,
        result.work,
        result.peak_entries,
    )


def benchmark(n, budget, mode, repeat):
    """Time planning only. Reprice every result in the original cases."""
    example, changes = catalogue(n)
    expected = None
    for runner in (reference, implicit):
        timings = []
        for i in range(repeat + 1):
            gc.collect()
            if i == repeat:
                # Trace a separate solve to avoid charging instrumentation
                # overhead to the reported wall time.
                tracemalloc.start()
                try:
                    run = runner(example, changes, budget, mode)
                    peak = tracemalloc.get_traced_memory()[1]
                finally:
                    tracemalloc.stop()
            else:
                start = perf_counter()
                run = runner(example, changes, budget, mode)
                timings.append(perf_counter() - start)
            audit = replay(*example, run.offer, changes, budget, mode=mode)
            if expected is None:
                expected = run.offer
            if run.offer != expected or audit.cost != run.offer.cost:
                raise RuntimeError("Price, retained names or replay disagree")
        yield run, median(timings), peak


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("Use a positive repeat count")
    print(
        platform.python_implementation(), platform.python_version(), platform.machine()
    )
    print(
        "mode tiers B method price names rows states work max_entries median_ms peak_KiB"
    )
    trials = [
        (4, 0, "exact"),
        *((n, 2, "exact") for n in (1, 4, 8, 12, 16)),
        (4, 2, "adaptive"),
        (8, 2, "adaptive"),
    ]
    for n, budget, mode in trials:
        for method, (run, seconds, peak) in zip(
            ("expanded", "implicit"),
            benchmark(n, budget, mode, args.repeat),
            strict=True,
        ):
            print(
                mode,
                n,
                budget,
                method,
                run.offer.cost,
                len(run.offer.retained),
                run.rows,
                run.states,
                run.work or "-",
                run.peak_entries or "-",
                round(1000 * seconds, 2),
                round(peak / 1024),
                flush=True,
            )


if __name__ == "__main__":
    main()
