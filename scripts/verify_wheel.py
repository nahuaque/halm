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
    with ZipFile(wheel) as package:
        members = set(package.namelist())
        if not {"halm/__init__.py", "halm/py.typed"} <= members:
            raise RuntimeError("Missing package or type marker in wheel")
        if any("private" in Path(name).parts for name in members):
            raise RuntimeError("Local notes in wheel")

    env = work / "venv"
    uv("venv", "--python", sys.executable, env)
    python = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    uv("pip", "install", "--no-index", "--python", python, wheel)
    subprocess.run(
        [python, "-IB", "-m", "unittest", "discover", "-s", ROOT / "tests", "-v"],
        cwd=work,
        check=True,
    )


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        verify(Path(directory))
