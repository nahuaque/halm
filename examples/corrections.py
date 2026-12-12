"""Receive a missing count, then correct it on one of 100 invoice lines."""

from halm import Problem

from .reconciliation import Invoice, Line


def invoice(received: int | None) -> tuple[Problem, tuple[str, ...]]:
    other = tuple(Line(str(i), 3, None, 36) for i in range(1, 100))
    return Invoice((Line("green", 3, None, received), *other)).build()


def main() -> None:
    pending, fields = invoice(None)
    first = pending.solve(project=fields)
    counted, _ = invoice(18)
    second = counted.solve(project=fields, reuse=first)
    record = second.to_json()
    print("Receipt arrived", first.feasibility, "->", second.feasibility)
    print("Earlier gap", first.explain().gaps[0].source)

    corrected, _ = invoice(36)
    third = corrected.solve(project=fields, reuse=second)
    # Replay the earlier result against the retained 18-tin problem.
    earlier = counted.replay(record)
    diff = earlier.compare(third)
    print("Changed inputs", *diff.changed_inputs)
    print("Comparable", diff.comparable)
    print("Pack sizes before and after", dict(diff.forced_changes))
    print("Reused", len(third.reused_indices), "of", len(third.components), "lines")
    assert third.to_json() == corrected.solve(project=fields).to_json()
    assert earlier.version == second.version


if __name__ == "__main__":
    main()
