"""Execute the public Python examples directly from the source distribution."""

import re
from importlib.util import find_spec
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]


class DocumentationTests(TestCase):
    def run_page(self, path, *, shared=False):
        text = path.read_text(encoding="utf-8")
        blocks = list(
            re.finditer(r"^```python *\n(.*?)^```$", text, re.MULTILINE | re.DOTALL)
        )
        self.assertTrue(blocks, f"No Python examples in {path}")
        scope = {}
        for block in blocks:
            line = text.count("\n", 0, block.start(1))
            source = block.group(1)
            with self.subTest(page=path.name, line=line + 1):
                if "halm.linear" in source and find_spec("scipy") is None:
                    self.skipTest("This example requires halm[linear]")
                code = compile("\n" * line + source, str(path), "exec")
                exec(code, scope if shared else {})  # noqa: S102 - checked-in examples

    def test_readme(self):
        self.run_page(ROOT / "README.md")

    def test_design_walkthrough(self):
        self.run_page(ROOT / "docs/design.md", shared=True)
