"""Check a measurement before and after the relay reading arrives."""

from halm import Assignment, Metric, Observation, Sheaf


def relay() -> Sheaf:
    identity = {100: 100, 104: 104, 108: 108}
    return Sheaf.from_cells(
        {name: tuple(identity) for name in ("probe", "relay", "display")},
        {("probe", "relay"): identity, ("relay", "display"): identity},
    )


def main() -> None:
    model = relay()
    metric = Metric("mm", scale=2)
    observed = Assignment({"probe": 100, "display": 108})
    guess = Assignment({"relay": 104})
    report = model.measure(observed, metric, estimates=guess)

    print("Missing readings", report.missing)
    print(
        "Observed difference at the display (mm)", report.observed["display"].distance
    )
    print(
        "Differences using the estimate (mm)",
        {key: item.distance for key, item in report.estimated.items()},
    )
    for check in report.sweep([1, 2, 4]):
        print(
            "Tolerance",
            check.tolerance * metric.scale,
            "mm",
            check.status,
            "| over limit",
            check.outside,
            "| unevaluated",
            check.unevaluated,
        )

    # Receiving evidence is a separate change from widening the tolerance.
    received = Observation("relay", 104, sources=["relay-log-7"])
    updated = model.measure(Assignment((*observed.observations, received)), metric)
    print("After receipt, with 4 mm tolerance", updated.sweep([2])[0].status)


if __name__ == "__main__":
    main()
