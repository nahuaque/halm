"""Which exhibition records should we check together?"""

from halm import Assumption, Inspection, Problem, Sheaf

ROOMS = ("north", "south", "courtyard")


def exhibition() -> Problem:
    """The two indoor galleries each fail a different clearance check."""
    return Problem(
        Sheaf.from_cells({"room": ROOMS}, {}),
        assumptions=[
            Assumption(
                "ceiling", "room", ["south", "courtyard"], sources=["height-survey"]
            ),
            Assumption("door", "room", ["north", "courtyard"], sources=["door-survey"]),
            Assumption("indoors", "room", ["north", "south"], sources=["loan-terms"]),
            Assumption("reservation", "room", ["courtyard"], sources=["calendar"]),
        ],
    )


def checks(loan_cost: int) -> list[Inspection]:
    return [
        Inspection("Measure ceiling", "ceiling", cost=2),
        Inspection("Measure door", "door", cost=2),
        Inspection("Read loan terms", "indoors", cost=loan_cost),
        Inspection("Check calendar", "reservation", cost=2),
    ]


def main() -> None:
    result = exhibition().solve()
    for price in (3, 4):
        report = result.plan_inspections(checks(price))
        assert report.status == "optimal"
        print(f"Loan review costs {price}. Minimum total cost {report.cost}.")
        for conflict in report.conflicts:
            print("  Conflict among", ", ".join(r.name for r in conflict.assumptions))
        for plan in report.plans:
            assert plan.problem.verify(plan.witness)
            print("  Inspect", " + ".join(item.name for item in plan.inspections))
            print(
                "    Possible room with those rules set aside",
                plan.witness.values["room"],
            )
    print("The original records still conflict. Every inspection could confirm them.")


if __name__ == "__main__":
    main()
