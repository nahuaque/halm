"""Check exported problems and replay recorded decisions from the shell."""

import argparse
import json
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from ._assignment import Assignment, Observation
from ._base import ModelError
from ._replay import _unique
from ._search import Problem
from ._serialization import value


def main(args: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="halm", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="Solve a saved problem")
    check.add_argument("problem", type=Path)
    check.add_argument("observations", type=Path, nargs="?")
    check.add_argument("--json", action="store_true", help="Print a replay record")
    replay = commands.add_parser("replay", help="Verify a saved result")
    replay.add_argument("problem", type=Path)
    replay.add_argument("record", type=Path)
    replay.add_argument("--observations", type=Path)
    replay.add_argument("--strict-version", action="store_true")
    options = parser.parse_args(args)
    try:
        problem = Problem.from_json(options.problem.read_text(encoding="utf-8"))
        if options.observations:
            extra = json.loads(
                options.observations.read_text(encoding="utf-8"),
                object_pairs_hook=_unique,
            )
            if not isinstance(extra, dict):
                raise ModelError("Expected an object mapping cells to observations")
            added = [Observation(k, value(v)) for k, v in extra.items()]
            problem = replace(
                problem, observed=Assignment((*problem.observed.observations, *added))
            )
        if options.command == "replay":
            result = problem.replay(
                options.record.read_text(encoding="utf-8"),
                strict_version=options.strict_version,
            )
        else:
            result = problem.solve()
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))
    print(result.to_json() if options.command == "check" and options.json else result)
    if result.computation != "complete" or result.feasibility == "undetermined":
        return 3
    return 0 if result.feasibility == "feasible" else 1


if __name__ == "__main__":
    raise SystemExit(main())
