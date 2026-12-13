from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from halm import Assignment, Coverage, Problem, Sheaf
from halm.__main__ import main


class CliTests(TestCase):
    def test_check_and_replay_with_extra_observations(self):
        model = Sheaf.from_cells({"x": [1, (2,)]}, {})
        with TemporaryDirectory() as work:
            snapshot, extra, result = [
                Path(work) / name for name in ("model", "extra", "result")
            ]
            snapshot.write_text(Problem(model).to_json())
            extra.write_text('{"x":[2]}')
            with redirect_stdout(out := StringIO()):
                self.assertEqual(
                    main(["check", str(snapshot), str(extra), "--json"]), 0
                )
            result.write_text(out.getvalue())
            with redirect_stdout(StringIO()):
                self.assertEqual(
                    main(
                        [
                            "replay",
                            str(snapshot),
                            str(result),
                            "--observations",
                            str(extra),
                        ]
                    ),
                    0,
                )
                snapshot.write_text(Problem(model, Assignment({"x": 1})).to_json())
                self.assertEqual(main(["check", str(snapshot), str(extra)]), 1)
                snapshot.write_text(
                    Problem(model, evidence=[Coverage("x", "src", "open")]).to_json()
                )
                self.assertEqual(main(["check", str(snapshot)]), 3)
            for raw in ('{"x":1,"x":1}', "[]", '{"x":true}', '{"unknown":1}'):
                extra.write_text(raw)
                with (
                    redirect_stderr(StringIO()),
                    self.assertRaises(SystemExit) as caught,
                ):
                    main(["check", str(snapshot), str(extra)])
                self.assertEqual(caught.exception.code, 2)
