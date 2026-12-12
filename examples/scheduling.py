"""Schedule simultaneous one-slot jobs at two sites per time window."""

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import batched, product

from halm import AllocationRelation, Problem, Sheaf, Value
from halm.finite import Relation
from halm.flow import Allocation, Arc


@dataclass(frozen=True)
class Schedule:
    slots: tuple[int | None, int | None]
    jobs: int = 2
    windows: int = 1
    team_size: int = 2

    def __post_init__(self) -> None:
        if self.team_size < 1 or self.jobs < 1 or self.jobs % self.team_size:
            raise ValueError("Each window needs a whole number of equal-sized teams")

    def groups(self) -> Iterator[tuple[tuple[str, ...], tuple[str, str]]]:
        for window in range(self.windows):
            jobs = tuple(f"job-{window:03d}-{j:03d}" for j in range(self.jobs))
            yield jobs, (f"A-{window:03d}", f"B-{window:03d}")

    def build(self) -> tuple[Problem, tuple[str, ...]]:
        domains: dict[str, tuple[str, str]] = {}
        relations = []
        capacities: dict[str, int | None] = {}
        arcs: list[Arc] = []
        for jobs, sites in self.groups():
            domains.update(dict.fromkeys(jobs, sites))
            capacities.update(zip(sites, self.slots, strict=True))
            arcs.extend(product(jobs, sites))
            if self.team_size > 1:
                for team in batched(jobs, self.team_size):
                    rows = [(site,) * len(team) for site in sites]
                    relations.append(Relation(f"together-{team[0]}", team, rows))

        model = Sheaf.from_relations(domains, relations)
        # One shared graph accounts for every slot exactly once.
        allocation = Allocation(
            dict.fromkeys(domains, 1), capacities, arcs, unit="slot"
        )
        conditions: dict[Arc, tuple[str, Value]] = {arc: arc for arc in arcs}
        link = AllocationRelation(allocation, when=conditions)
        return Problem(model, allocation=link), tuple(domains)


def main() -> None:
    for schedule in (
        Schedule((1, 1)),
        Schedule((2, 1)),
        Schedule((2, 2)),
        Schedule((1, None)),
        Schedule((1, 1), team_size=1),
        Schedule((3, 1), jobs=4, team_size=2),
    ):
        problem, jobs = schedule.build()
        result = problem.solve(project=jobs)
        policy = f"{schedule.jobs} jobs in teams of {schedule.team_size}"
        print(
            f"{schedule.slots}  {policy}  {result.feasibility}  {result.multiplicity}"
        )
        for answer in result.answers:
            print("  one schedule", dict(answer))
        explanation = result.explain()
        for failure in explanation.cuts:
            print(
                "  rejected",
                dict(failure.choices),
                "slots short",
                failure.cut.shortfall,
            )
        if explanation.missing:
            print("  request capacity for", *explanation.missing)


if __name__ == "__main__":
    main()
