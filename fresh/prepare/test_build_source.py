"""Check repository selection at the two boundaries of the fresh runner."""
from pathlib import Path
import unittest


class BuildSourceTests(unittest.TestCase):
    def test_checkout_is_pinned_only_after_upstream_archive(self):
        entry = Path(__file__).resolve().parents[2] / "full.sh"
        lines = entry.read_text(encoding="utf-8").splitlines()
        build = next(i for i, line in enumerate(lines) if line.startswith("step build "))
        pin = next(i for i, line in enumerate(lines) if line.startswith("export GIT_DIR="))
        capture = next(i for i, line in enumerate(lines) if line.startswith("py build-identity "))
        self.assertLess(build, pin, "GIT_DIR would override the upstream git archive")
        self.assertLess(pin, capture, "copied stages need the artifact checkout identity")
