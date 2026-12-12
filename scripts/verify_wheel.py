"""Build offline and run the test suite against a clean wheel installation."""

import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def verify(work: Path) -> None:
    def uv(*args: str | Path) -> None:
        subprocess.run(
            ["uv", "--offline", "--cache-dir", work / "cache", *args],
            cwd=ROOT,
            check=True,
        )

    dist = work / "dist"
    uv("build", "--python", sys.executable, "--out-dir", dist)
    (wheel,) = dist.glob("*.whl")
    (source,) = dist.glob("*.tar.gz")
    with tarfile.open(source) as archive:
        if any("private" in Path(name).parts for name in archive.getnames()):
            raise RuntimeError("Local notes in source distribution")
        archive.extractall(work / "source", filter="data")
    (checkout,) = (work / "source").iterdir()
    if not (checkout / "docs" / "benchmarks.md").is_file():
        raise RuntimeError("Missing benchmark report in source distribution")
    for folder in ("examples", "tests"):
        for module in (ROOT / folder).glob("*.py"):
            path = module.relative_to(ROOT)
            if not (checkout / path).is_file():
                raise RuntimeError(f"Missing {path} in source distribution")
    with ZipFile(wheel) as package:
        members = set(package.namelist())
        if not {"halm/__init__.py", "halm/py.typed"} <= members:
            raise RuntimeError("Missing package or type marker in wheel")
        if any("private" in Path(name).parts for name in members):
            raise RuntimeError("Local notes in wheel")
        if any(name.startswith("examples/") for name in members):
            raise RuntimeError("Examples belong in the source distribution only")

    env = work / "venv"
    uv("venv", "--python", sys.executable, env)
    python = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    uv("pip", "install", "--no-index", "--python", python, wheel)
    subprocess.run(
        [
            python,
            "-IB",
            "-c",
            (
                "from importlib.metadata import version\n"
                "from halm import __version__\n"
                "if __version__ != version('halm'):\n"
                "    raise RuntimeError('Replay version differs from the wheel version')"
            ),
        ],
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
    with TemporaryDirectory() as directory:
        verify(Path(directory))
