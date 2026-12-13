"""Verify the offline core wheel and optionally test a numerical extra."""

import argparse
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]

_CHECK_CORE = """
from importlib.metadata import version
from importlib.util import find_spec
from halm import __version__

if __version__ != version("halm"):
    raise RuntimeError("Replay version differs from the wheel version")
if any(find_spec(name) for name in ("numpy", "scipy", "cvxpy", "residopt")):
    raise RuntimeError("Numerical dependencies in core environment")
for name in ("linear", "robust"):
    try:
        __import__(f"halm.{name}")
    except ModuleNotFoundError as e:
        if f"halm[{name}]" not in str(e):
            raise
    else:
        raise RuntimeError("Expected an optional dependency error")
"""

_CHECK_LINEAR = """
import sys
from halm.linear import LinearSheaf

if "residopt" in sys.modules or "cvxpy" in sys.modules:
    raise RuntimeError("Ordinary linear fits must not import robust optimizers")
"""

_CHECK_LINEAR_ONLY = (
    _CHECK_LINEAR
    + """
from importlib.util import find_spec
if find_spec("residopt") or find_spec("cvxpy"):
    raise RuntimeError("Robust dependencies in linear-only environment")
"""
)

_CHECK_ROBUST = _CHECK_LINEAR + "from halm.robust import compare_fits"


def verify(work: Path, *, extra: str | None = None, dist: Path | None = None) -> None:
    def uv(*args: str | Path) -> None:
        subprocess.run(
            ["uv", "--offline", "--cache-dir", work / "cache", *args],
            cwd=ROOT,
            check=True,
        )

    if dist is None:
        dist = work / "dist"
        uv("build", "--python", sys.executable, "--out-dir", dist)
    else:
        dist = dist.resolve()
    (wheel,) = dist.glob("*.whl")
    (source,) = dist.glob("*.tar.gz")
    with tarfile.open(source) as archive:
        if any("private" in Path(name).parts for name in archive.getnames()):
            raise RuntimeError("Local notes in source distribution")
        archive.extractall(work / "source", filter="data")
    (checkout,) = (work / "source").iterdir()
    for guide in (ROOT / "docs").glob("*.md"):
        if not (checkout / "docs" / guide.name).is_file():
            raise RuntimeError(f"Missing {guide.name} in source distribution")
    for folder in ("examples", "tests"):
        for module in (ROOT / folder).glob("*.py"):
            path = module.relative_to(ROOT)
            if not (checkout / path).is_file():
                raise RuntimeError(f"Missing {path} in source distribution")
    with ZipFile(wheel) as package:
        members = set(package.namelist())
        required = {
            "halm/__init__.py",
            "halm/linear.py",
            "halm/robust.py",
            "halm/py.typed",
        }
        if not required <= members:
            raise RuntimeError("Missing package or type marker in wheel")
        if any("private" in Path(name).parts for name in members):
            raise RuntimeError("Local notes in wheel")
        if any(name.startswith("examples/") for name in members):
            raise RuntimeError("Examples belong in the source distribution only")

    env = work / "venv"
    uv("venv", "--python", sys.executable, env)
    python = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    uv("pip", "install", "--no-index", "--python", python, wheel)
    subprocess.run([python, "-IB", "-c", _CHECK_CORE], cwd=work, check=True)
    if extra:
        # Resolve the extra from the built metadata. Honor UV_OFFLINE and
        # UV_CACHE_DIR so this can also run from a populated offline cache.
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--only-binary",
                ":all:",
                "--python",
                python,
                f"halm[{extra}] @ {wheel.as_uri()}",
            ],
            cwd=work,
            check=True,
        )
        check = _CHECK_ROBUST if extra == "robust" else _CHECK_LINEAR_ONLY
        subprocess.run([python, "-IB", "-c", check], cwd=work, check=True)
    subprocess.run(
        [
            python,
            "-IB",
            "-m",
            "unittest",
            "discover",
            "-s",
            checkout / "tests",
            "-t",
            checkout,
            "-v",
        ],
        cwd=work,
        check=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    extras = parser.add_mutually_exclusive_group()
    for name in ("linear", "robust"):
        extras.add_argument(
            f"--{name}",
            dest="extra",
            action="store_const",
            const=name,
            help=f"Install and test halm[{name}]",
        )
    parser.add_argument(
        "--dist",
        type=Path,
        help="Verify an existing wheel and sdist without rebuilding",
    )
    args = parser.parse_args()
    if args.extra == "robust" and sys.version_info < (3, 13):
        parser.error("halm[robust] requires Python 3.13 or later")
    with TemporaryDirectory() as directory:
        verify(Path(directory), extra=args.extra, dist=args.dist)
