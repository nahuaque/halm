"""Find a tank's water level from delayed records of one sampling instant."""

from dataclasses import replace

from halm import Analysis, Assignment, Coverage, Observation, Problem, Question, Sheaf

LEVELS = range(11)  # Integer centimetres
SWITCHES = {"4 cm": 4, "5 cm": 5, "6 cm": 6}
QUESTIONS = tuple(Question(name, name, cost=1) for name in SWITCHES)
PROJECT = ("level", *SWITCHES)
PACKET = "gauge-17"


def network(offset_cm: int) -> Sheaf:
    """Each level predicts a coarse gauge code and three float switch states."""
    return Sheaf.from_cells(
        {
            "level": LEVELS,
            "gauge": (0, 1, 2),
            **{name: ("dry", "wet") for name in SWITCHES},
        },
        {
            ("level", "gauge"): {h: (h + offset_cm) // 4 for h in LEVELS},
            **{
                ("level", name): {h: "wet" if h >= height else "dry" for h in LEVELS}
                for name, height in SWITCHES.items()
            },
        },
    )


def gauge_history() -> tuple[Analysis, Analysis, Analysis]:
    # The gauge packet is required. The switches are optional follow-up checks.
    pending = Problem(network(0), evidence=[Coverage("gauge", PACKET, "open")])
    missing = pending.solve(project=PROJECT)

    received = replace(
        pending,
        observed=Assignment([Observation("gauge", 1, sources=[PACKET])]),
        evidence=(Coverage("gauge", PACKET, "closed"),),
    )
    late = received.solve(project=PROJECT, reuse=missing)

    # A calibration check shows that the gauge adds 1 cm before quantizing.
    # Preserve the raw code, its citation and the original interpretation.
    corrected = replace(received, model=network(1))
    calibrated = corrected.solve(project=PROJECT, reuse=late)
    return missing, late, calibrated


def read_switch(previous: Analysis, switch: str, state: str) -> Analysis:
    """Add one archived observation to the evidence for the same sample."""
    reading = Observation(switch, state, sources=[f"switch-log-17/{switch}"])
    observations = (*previous.problem.observed.observations, reading)
    updated = replace(previous.problem, observed=Assignment(observations))
    return updated.solve(project=previous.project, reuse=previous)


def show_change(event: str, before: Analysis, after: Analysis) -> None:
    change = before.compare(after)
    print(event, "| changed", *change.changed_inputs)
    if not change.comparable:
        print("  Comparison limited by", *change.incomparable_reasons)
    for field, (old, new) in change.forced_changes.items():
        left = "undetermined" if old is None else old
        right = "undetermined" if new is None else new
        print("  Conclusion for", field, left, "->", right)


def main() -> None:
    missing, late, calibrated = gauge_history()
    (gap,) = missing.explain().gaps
    print(
        "Waiting for", gap.source, "| ranking", missing.rank_questions(QUESTIONS).status
    )

    show_change("Gauge code 1 arrived", missing, late)
    record = late.to_json()
    first = late.rank_questions(QUESTIONS)
    (initial,) = first.best
    print("  Possible levels", first.answer_count)
    print("  First choice", initial.question.name, dict(initial.counts))

    show_change("Gauge offset corrected", late, calibrated)
    # Consult only the recommended switch at each step. These synthetic logs
    # are independent of the solver's example witnesses.
    logs = {"4 cm": "wet", "5 cm": "wet", "6 cm": "dry"}
    current = calibrated
    ranking = current.rank_questions(QUESTIONS)
    while ranking.best:
        (best,) = ranking.best
        (switch,) = best.question.fields
        state = logs[switch]
        print("  Read", switch, dict(best.counts), "| found", state)
        updated = read_switch(current, switch, state)
        show_change("Switch log received", current, updated)
        current = updated
        ranking = current.rank_questions(QUESTIONS)
        if ranking.answer_count != best.counts[state]:
            raise RuntimeError("The reading did not reproduce the predicted count")
        print("  Remaining levels", ranking.answer_count)

    if ranking.status != "unique":
        raise RuntimeError("The switch logs did not determine the level")
    (witness,) = current.witnesses
    if not current.problem.verify(witness):
        raise RuntimeError("The section failed verification")
    print("Verified level", current.forced["level"], "cm")

    # Rankings are recomputed from the retained problem and the same questions.
    replayed = late.problem.replay(record)
    (original,) = replayed.rank_questions(QUESTIONS).best
    if replayed.version != late.version or original != initial:
        raise RuntimeError("Replay did not reproduce the original decision")
    print("Replayed choice under the original calibration", original.question.name)


if __name__ == "__main__":
    main()
