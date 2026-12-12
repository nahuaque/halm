import io
import json
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from itertools import product
from unittest import TestCase
from unittest.mock import patch

from examples import benchmark, questions, reconciliation, scheduling
from examples.benchmark import CASES, differences, direct, solve
from examples.reconciliation import Invoice, Line
from examples.scheduling import Schedule


class WorkedExampleTests(TestCase):
    def test_schedule_questions_change_after_the_first_reading(self):
        output = io.StringIO()
        with redirect_stdout(output):
            questions.main()
        for text in (
            "Displayed schedules 1",
            "Distinct schedules 4",
            "Best choices ['First job site', 'Second job site']",
            "First job at B. Ask next ['Second job site']",
        ):
            self.assertIn(text, output.getvalue())

    def test_examples_name_the_missing_sources_and_conflicting_records(self):
        output = io.StringIO()
        with redirect_stdout(output):
            scheduling.main()
            reconciliation.main()
        for text in (
            "slots short 1",
            "request capacity for B-000",
            "order-black receipt-black",
            "Request receipt-mint",
            "pack-green",
        ):
            self.assertIn(text, output.getvalue())

    def test_fixed_cases_agree_including_local_results(self):
        expected = {
            "same-conflict": "zero",
            "same-forced": "one",
            "same-either": "multiple",
            "same-open": "undetermined",
            "split": "multiple",
            "two-teams": "zero",
            "shared-100": "multiple",
            "pairs-50": "multiple",
            "carton-match": "one",
            "carton-conflict": "zero",
            "carton-open": "undetermined",
            "cartons-100": "undetermined",
        }
        self.assertEqual(expected.keys(), CASES.keys())
        for name, case in CASES.items():
            with self.subTest(case=name):
                actual = solve(case)
                self.assertEqual(actual.overall.multiplicity, expected[name])
                self.assertEqual(differences(direct(case), actual), [])
        batch = solve(CASES["cartons-100"])
        self.assertFalse(batch.overall.forced)
        self.assertEqual(batch.overall.missing, ("receipt-0",))
        self.assertEqual(sum(bool(g.forced) for g in batch.groups), 99)

    def test_two_teams_have_enough_total_slots_but_cannot_split(self):
        case = CASES["two-teams"]
        problem, fields = case.build()
        result = problem.solve(project=fields)
        self.assertEqual(result.feasibility, "infeasible")
        self.assertTrue(result.explain().cuts)
        self.assertTrue(
            all(problem.allocation.verify_cut(c) for c in result.explain().cuts)
        )
        self.assertEqual(
            solve(Schedule((3, 1), jobs=4, team_size=1)).overall.feasibility, "feasible"
        )

    def test_compare_small_schedules_including_zero_and_missing_capacity(self):
        for slots in product((None, 0, 1, 2, 3, 4), repeat=2):
            for size in (1, 2, 4):
                case = Schedule(slots, jobs=4, team_size=size)
                with self.subTest(case=case):
                    self.assertEqual(differences(direct(case), solve(case)), [])

    def test_compare_small_invoices_including_unrecognized_receipt_totals(self):
        for cartons, order, receipt in product(
            (1, 2, 3), (None, 6, 12), (None, 0, 6, 12, 17, 18, 24, 36)
        ):
            case = Invoice((Line("one", cartons, order, receipt),))
            with self.subTest(case=case):
                self.assertEqual(differences(direct(case), solve(case)), [])
        mixed = Invoice((Line("first", 3, 6, 36), Line("second", 3, None, None)))
        self.assertEqual(differences(direct(mixed), solve(mixed)), [])
        problem, fields = mixed.build()
        result = problem.solve(project=fields)
        self.assertEqual((result.feasibility, result.evidence), ("infeasible", "open"))
        (conflict,) = result.explain().conflicts
        self.assertTrue(conflict.minimal)
        self.assertEqual(
            [a.name for a in conflict.assumptions], ["order-first", "receipt-first"]
        )


class BenchmarkTests(TestCase):
    def test_comparison_detects_a_local_disagreement_and_interruption(self):
        reference = direct(CASES["cartons-100"])
        groups = list(reference.groups)
        groups[1] = replace(groups[1], forced={})
        changed = replace(reference, groups=tuple(groups))
        self.assertTrue(differences(reference, changed))
        self.assertTrue(
            differences(reference, replace(reference, computation="limited"))
        )

    def test_json_contains_both_verdicts_work_and_measurements(self):
        output = io.StringIO()
        with redirect_stdout(output):
            status = benchmark.main(
                ["--case", "same-forced", "--repeat", "2", "--json"]
            )
        self.assertEqual(status, 0)
        data = json.loads(output.getvalue())
        (case,) = data["cases"]
        self.assertEqual(data["environment"]["repeat"], 2)
        self.assertFalse(case["differences"])
        self.assertEqual(case["direct"]["run"]["work"], {"candidate_tests": 2})
        self.assertGreater(case["halm"]["run"]["work"]["flow_calls"], 0)
        for engine in ("direct", "halm"):
            measurement = case[engine]
            self.assertGreaterEqual(measurement["p95_us"], measurement["p50_us"])
            self.assertGreater(measurement["peak_bytes"], 0)
            self.assertEqual(
                measurement["run"]["overall"]["forced"],
                {"job-000-000": "A-000", "job-000-001": "A-000"},
            )

    def test_cli_fails_on_disagreement(self):
        output = io.StringIO()
        with (
            patch.object(benchmark, "solve", return_value=direct(CASES["same-open"])),
            redirect_stdout(output),
        ):
            status = benchmark.main(["--case", "same-forced", "--repeat", "1"])
        self.assertEqual(status, 1)
        self.assertIn("1 of 1 cases differ", output.getvalue())

    def test_invalid_sample_count(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            benchmark.main(["--repeat", "0"])
        self.assertEqual(exc.exception.code, 2)
