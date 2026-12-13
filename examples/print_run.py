"""Can a print shop run two card designs from the same paper stock?"""

from itertools import product

from halm import (
    AllocatedSection,
    AllocationRelation,
    Assignment,
    Problem,
    Question,
    Sheaf,
)
from halm.flow import Allocation

DESIGNS = ("map", "ticket")
PAPERS = ("gloss", "recycled")
COPIES = (80, 120)
CARTON = ("regular", "large")


def print_run() -> Problem:
    """Each design prints two cards per sheet. Both use the same paper."""
    choices = Sheaf.from_cells(
        {"copies": COPIES, "paper": PAPERS, "carton": CARTON}, {}
    )
    stock = Allocation(
        demands=dict.fromkeys(DESIGNS),
        capacities={"gloss": None, "recycled": 90},
        eligible=product(DESIGNS, PAPERS),
        unit="sheet",
    )
    sheets = {n: n // 2 for n in COPIES}
    relation = AllocationRelation(
        stock,
        when={arc: ("paper", arc[1]) for arc in stock.eligible},
        quantities={
            "map": ("copies", sheets),
            "ticket": ("copies", sheets),
            "gloss": ("carton", {"regular": 90, "large": 120}),
        },
    )
    return Problem(choices, allocation=relation)


def main() -> None:
    problem = print_run()
    result = problem.solve(project=["copies", "paper"])
    ranking = result.rank_questions(
        [
            Question("Copies", "copies", cost=1),
            Question("Paper", "paper", cost=2),
        ]
    )
    print("Distinct orders", ranking.answer_count)
    print("Ask first", ranking.best[0].question.name, dict(ranking.best[0].counts))

    # The customer confirms the longer run. Now the carton matters.
    order = Problem(
        problem.model, Assignment({"copies": 120}), allocation=problem.allocation
    )
    confirmed = order.solve(project=["paper", "carton"])
    print("Long run requires", dict(confirmed.forced))
    (witness,) = confirmed.witnesses
    assert isinstance(witness, AllocatedSection) and order.verify(witness)
    print("Sheets used", sum(witness.allocation.values()))

    # Recheck the smaller carton independently of the search's example limit.
    assert problem.allocation is not None
    small = problem.allocation.bind(
        {"copies": 120, "paper": "gloss", "carton": "regular"}
    )
    (cut,) = small.solve().cuts
    assert small.verify_cut(cut)
    print("Regular carton short by", cut.shortfall, "sheets")


if __name__ == "__main__":
    main()
