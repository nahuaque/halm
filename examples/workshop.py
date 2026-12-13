"""Which revisions let a class fit in a single workshop room?"""

from halm import AllocationRelation, Analysis, Assumption, Problem, Sheaf
from halm.flow import Allocation


def workshop(pupils: int, benches: int, *, annex: bool = False) -> Analysis:
    rooms = ("studio", "annex")
    seats = Allocation(
        {"class": pupils},
        {"studio": benches, "annex": 20},
        [("class", room) for room in rooms],
        unit="seat",
    )
    problem = Problem(
        Sheaf.from_cells({"room": rooms}, {}),
        assumptions=[Assumption("booking", "room", rooms if annex else ("studio",))],
        allocation=AllocationRelation(
            seats, when={("class", room): ("room", room) for room in rooms}
        ),
    )
    return problem.solve(project=["room"])


def main() -> None:
    before = workshop(12, 10)
    # One pupil withdraws and one bench is repaired. Both changes are needed.
    together = before.counterfactuals(workshop(11, 11))
    assert together.feasibility and together.feasibility.changed
    print("Both needed", together.feasibility.necessary)

    # A different proposal makes a second room available.
    either = before.counterfactuals(workshop(12, 12, annex=True))
    assert either.feasibility and either.answers
    print("Enough for a class", either.feasibility.minimal_sufficient)
    print("Enough for both options", either.answers.minimal_sufficient)

    # The repaired benches would also fit the original class on their own.
    # An additional pupil leaves both versions blocked.
    offset = before.counterfactuals(workshop(13, 12))
    assert offset.feasibility and not offset.feasibility.changed
    print("Would have worked on its own", offset.feasibility.offsets)
    for row in offset.rows:
        for witness in row.witnesses:
            assert row.problem.verify(witness)
        print(row.changes, [a["room"] for a in row.answers] or "blocked")


if __name__ == "__main__":
    main()
