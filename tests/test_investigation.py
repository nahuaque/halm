from contextlib import redirect_stdout
from io import StringIO
from unittest import TestCase

from examples.investigation import QUESTIONS, gauge_history, main, read_switch
from halm import Coverage, ModelError, Observation


class InvestigationTests(TestCase):
    def test_required_packet_precedes_optional_questions(self):
        missing, late, _ = gauge_history()
        self.assertEqual(missing.feasibility, "undetermined")
        self.assertEqual(
            missing.explain().gaps, (Coverage("gauge", "gauge-17", "open"),)
        )
        ranking = missing.rank_questions(QUESTIONS)
        self.assertEqual(ranking.status, "open")
        self.assertIsNone(ranking.answer_count)
        self.assertFalse(ranking.scores)

        change = missing.compare(late)
        self.assertEqual(change.changed_inputs, ("evidence",))
        self.assertEqual(change.incomparable_reasons, ("evidence",))
        self.assertEqual(change.forced_changes, {"4 cm": (None, "wet")})
        self.assertEqual(late.evidence, "closed")
        self.assertEqual(late.multiplicity, "multiple")
        self.assertEqual(
            late.problem.observed.observations,
            (Observation("gauge", 1, ["gauge-17"]),),
        )

    def test_calibration_changes_the_model_while_the_packet_stays_fixed(self):
        _, late, calibrated = gauge_history()
        self.assertEqual(late.problem.observed, calibrated.problem.observed)
        self.assertEqual(late.problem.coverage, calibrated.problem.coverage)
        self.assertEqual(late.project, calibrated.project)
        change = late.compare(calibrated)
        self.assertEqual(change.changed_inputs, ("model",))
        self.assertEqual(change.incomparable_reasons, ("model",))
        self.assertEqual(change.forced_changes, {"4 cm": ("wet", None)})
        self.assertFalse(calibrated.reused_indices)

    def test_rankings_match_direct_counts_and_solves_for_every_switch_outcome(self):
        _, late, calibrated = gauge_history()
        for analysis, levels, choice in (
            (late, (4, 5, 6, 7), "6 cm"),
            (calibrated, (3, 4, 5, 6), "5 cm"),
        ):
            ranking = analysis.rank_questions(QUESTIONS)
            self.assertEqual(ranking.analysis_version, analysis.version)
            self.assertEqual(ranking.answer_count, len(levels))
            (best,) = ranking.best
            self.assertEqual(best.question.fields, (choice,))
            self.assertEqual(best.worst_case, 2)
            scores = {s.question.name: s for s in ranking.scores}
            self.assertEqual(set(scores), {"4 cm", "5 cm", "6 cm"})
            for threshold in (4, 5, 6):
                switch = f"{threshold} cm"
                wet = sum(h >= threshold for h in levels)
                for state, count in (("wet", wet), ("dry", len(levels) - wet)):
                    with self.subTest(choice=choice, switch=switch, state=state):
                        self.assertEqual(scores[switch].counts.get(state, 0), count)
                        result = read_switch(analysis, switch, state)
                        self.assertEqual(
                            result.rank_questions(QUESTIONS).answer_count, count
                        )
                        change = analysis.compare(result)
                        self.assertTrue(change.comparable)
                        self.assertEqual(change.changed_inputs, ("evidence",))

    def test_follow_both_branches_to_verified_levels_and_replay_history(self):
        history = gauge_history()
        records = [a.to_json() for a in history]
        missing, late, calibrated = history
        for height in range(3, 7):
            current = calibrated
            for expected, remaining in ((5, 2), (4 if height < 5 else 6, 1)):
                (best,) = current.rank_questions(QUESTIONS).best
                (switch,) = best.question.fields
                self.assertEqual(switch, f"{expected} cm")
                state = "wet" if height >= expected else "dry"
                current = read_switch(current, switch, state)
                self.assertEqual(best.counts[state], remaining)
                self.assertEqual(
                    current.rank_questions(QUESTIONS).answer_count, remaining
                )
                fresh = current.problem.solve(project=current.project)
                self.assertEqual(current.to_json(), fresh.to_json())
            self.assertEqual(current.forced["level"], height)
            (witness,) = current.witnesses
            self.assertTrue(current.problem.verify(witness))
            self.assertEqual(current.rank_questions(QUESTIONS).status, "unique")
            self.assertFalse(current.rank_questions(QUESTIONS).best)

        self.assertEqual(len({a.version for a in history}), 3)
        for analysis, record in zip(history, records, strict=True):
            self.assertEqual(analysis.to_json(), record)
            restored = analysis.problem.replay(record)
            self.assertEqual(restored.version, analysis.version)
            self.assertEqual(
                restored.rank_questions(QUESTIONS), analysis.rank_questions(QUESTIONS)
            )
        with self.assertRaises(ModelError):
            calibrated.problem.replay(late.to_json())
        with self.assertRaises(ModelError):
            late.problem.replay(missing.to_json())

    def test_run_the_investigation_from_the_source_distribution(self):
        output = StringIO()
        with redirect_stdout(output):
            main()
        text = output.getvalue()
        self.assertIn("Waiting for gauge-17", text)
        self.assertIn("First choice 6 cm", text)
        self.assertLess(text.index("Read 5 cm"), text.index("Read 6 cm"))
        self.assertIn("Verified level 5 cm", text)
        self.assertIn("Replayed choice under the original calibration 6 cm", text)
