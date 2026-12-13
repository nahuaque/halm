"""Verify the offline core wheel and optionally install and test its linear extra."""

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
if find_spec("numpy") or find_spec("scipy"):
    raise RuntimeError("Numerical dependencies in core environment")
try:
    import halm.linear
except ModuleNotFoundError as e:
    if "halm[linear]" not in str(e):
        raise
else:
    raise RuntimeError("Expected an optional dependency error")
"""


def verify(work: Path, *, linear: bool = False, dist: Path | None = None) -> None:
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
        if not {"halm/__init__.py", "halm/linear.py", "halm/py.typed"} <= members:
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
    if linear:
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
                f"halm[linear] @ {wheel.as_uri()}",
            ],
            cwd=work,
            check=True,
        )
        subprocess.run(
            [python, "-IB", "-c", "from halm.linear import LinearSheaf"],
            cwd=work,
            check=True,
        )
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
    parser.add_argument(
        "--linear", action="store_true", help="Install and test halm[linear]"
    )
    parser.add_argument(
        "--dist",
        type=Path,
        help="Verify an existing wheel and sdist without rebuilding",
    )
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        verify(Path(directory), linear=args.linear, dist=args.dist)
