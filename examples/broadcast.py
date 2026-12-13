"""Which studio check will settle whether a live broadcast can go ahead?"""

from halm import AllocationRelation, Coverage, Problem, Question, Relation, Sheaf
from halm.flow import Allocation


def broadcast() -> Problem:
    """A three-hour live show must stay in one studio throughout."""
    rooms = ("main", "loft")
    model = Sheaf.from_cells({"studio": rooms}, {})
    hours = Allocation(
        {"show": 3},
        dict.fromkeys(rooms),
        [("show", room) for room in rooms],
        unit="hour",
        evidence=[Coverage(room, f"{room}-calendar", "open") for room in rooms],
    )
    return Problem(
        model,
        allocation=AllocationRelation(
            hours, when={("show", room): ("studio", room) for room in rooms}
        ),
    )


def main() -> None:
    problem = broadcast()
    bounds = {"main": (2, 3, 4), "loft": (0, 2)}
    questions = [
        Question("Loft open?", "loft", outcomes={0: "no", 2: "yes"}),
        Question(
            "Main free for three hours?", "main", outcomes={2: "no", 3: "yes", 4: "yes"}
        ),
    ]
    report = problem.completions(quantities=bounds, project=["studio"])
    assert report.status == "complete"
    print(
        "Feasible in",
        sum(c.feasible for c in report.completions),
        "of",
        len(report.completions),
    )
    print("Studio if feasible", report.if_feasible["studio"])
    # The calendars alone have six distinct states. A balanced split of
    # those states can leave the booking undecided on both branches.
    calendars = Problem(report.evidence_model).solve(project=report.fields)
    print(
        "Fewest remaining calendars",
        calendars.rank_questions(questions).best[0].question.name,
    )
    ranking = report.rank_for_decision(questions)
    print("Settle the booking", ranking.best[0].question.name)
    for score in ranking.scores:
        print(score.question.name)
        for outcome, values in score.possibilities.items():
            print(
                f"  {outcome} ({score.counts[outcome]} calendars) -> {', '.join(sorted(map(str, values)))}"
            )

    # On a second date maintenance leaves exactly one studio available.
    swap = Relation("maintenance", ("main", "loft"), [(0, 3), (3, 0)])
    second = problem.completions(
        quantities={"main": (0, 3), "loft": (0, 3)},
        relations=[swap],
        project=["studio"],
    )
    assert second.feasibility == "all" and not second.common_answers
    checks = [
        Question("Call main", "main", cost=2),
        Question("Call loft", "loft", cost=1),
    ]
    assert second.rank_for_decision(checks).status == "settled"
    location = second.rank_for_decision(checks, target=Question("Where?", "studio"))
    print("Second date always fits. To choose a studio", location.best[0].question.name)


if __name__ == "__main__":
    main()
