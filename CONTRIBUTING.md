# Contributing to Halm

Use Python 3.12 or later and uv 0.13.13. From a checkout run

```sh
uv sync --locked --extra linear --group docs
.venv/bin/pytest -q
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/mypy
.venv/bin/pyright
.venv/bin/mkdocs build --strict
```

The development group includes Hypothesis, pandas, and SciPy type stubs.
The core has no runtime dependencies. Keep optional imports out of the
core import path. To include robust fitting and the calibration benchmark
in the test suite, use Python 3.13+ and run
`uv run --locked --python 3.13 --extra robust pytest -q`.

## Proposing a change

- Start with a small synthetic example and the outcome you expect.
  Remove private records, identifiers and credentials before sharing.
- Add a regression test. For solver changes compare small instances with
  independent enumeration, check witnesses and test a budget boundary.
  Measure work counts alongside timing when proposing a speedup.
- Keep existing replay records reproducible. If the traversal or wire
  contract must change, give it a distinct backend or format identifier.
- Update the relevant guide, runnable examples and [changelog](CHANGELOG.md).
  Submit each independently useful change with its tests.

## Checking distributions

`python3 scripts/verify_wheel.py` builds both archives offline, checks their
contents, installs the wheel in a clean environment and runs the packaged
tests. Add `--linear` to install the numerical extra. This option may fetch
packages. On Python 3.13+ use `--robust` to test the optional calibration
solver and its dependencies. Set `UV_OFFLINE=1` to use a populated cache.
CI tests core and linear on Python 3.12–3.14 and robust on 3.13–3.14.

## Releasing

Update the version in `pyproject.toml`, `src/halm/__init__.py` and the
lockfile together. Record the release in the changelog. Maintainers run
[Publish to PyPI](https://github.com/nahuaque/halm/actions/workflows/publish.yml)
on `main` with the full reviewed commit SHA and package version.
The workflow defaults to TestPyPI. It tests the same built archives
before uploading through the selected trusted publishing environment.
