"""Which observation would narrow down the schedule most?"""

from dataclasses import replace
from itertools import product

from halm import Assignment, Limits, Question

from .scheduling import Schedule


def main() -> None:
    problem, jobs = Schedule((2, 2), team_size=1).build()
    first, second = jobs
    sites = problem.model.stalks[first]
    questions = [
        Question("First job site", first, cost=1),
        Question("Second job site", second, cost=1),
        Question(
            "Both jobs at site A?",
            jobs,
            outcomes={
                pair: "yes" if pair == ("A-000", "A-000") else "no"
                for pair in product(sites, repeat=2)
            },
            cost=1,
        ),
    ]

    initial = problem.solve(project=jobs, limits=Limits(examples=1))
    ranking = initial.rank_questions(questions)
    print("Displayed schedules", len(initial.answers))
    print("Distinct schedules", ranking.answer_count)
    for score in ranking.scores:
        print(score.question.name, dict(score.counts), "worst case", score.worst_case)
    print("Best choices", [s.question.name for s in ranking.best])

    # The caller obtains a reading and supplies it to a new problem.
    observed = replace(problem, observed=Assignment({first: "B-000"}))
    updated = observed.solve(project=jobs).rank_questions(questions)
    print("First job at B. Ask next", [s.question.name for s in updated.best])


if __name__ == "__main__":
    main()
