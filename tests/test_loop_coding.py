"""loop-coding scripts: names are data, and the usual calls work on macOS bash 3.2.

The scripts run under /bin/bash (3.2 on macOS) with a temporary HOME.

Run: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "loop-coding" / "scripts"


class Scripts(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.home = self.tmp / "home"
        self.cwd = self.tmp / "project"
        self.home.mkdir()
        self.cwd.mkdir()

    def run_script(self, name: str, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["/bin/bash", str(SCRIPTS / name), *args], cwd=self.cwd, capture_output=True,
            text=True, timeout=60, check=False,
            env={"HOME": str(self.home), "PATH": os.environ["PATH"]},
        )


class ScaffoldTests(Scripts):
    def test_line_separators_do_not_end_a_line_of_generated_code(self) -> None:
        for lang, suffix in (("typescript", "ts"), ("python", "py"), ("bash", "bats")):
            for separator in ("\u2028", "\u2029"):
                with self.subTest(lang=lang, separator=hex(ord(separator))):
                    module = f"pay{separator}process.exit(1)//"
                    result = self.run_script("scaffold-tests.sh", lang, module)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    (made,) = self.cwd.glob(f"tests/*{suffix}")
                    text = made.read_text(encoding="utf-8")
                    made.unlink()
                    if lang == "typescript":
                        # JavaScript ends a line at U+2028 and U+2029 too.
                        self.assertNotIn(separator, text)
                        self.assertIn(f"describe('pay\\u{ord(separator):04x}process.exit(1)//'", text)
                    self.assertFalse([line for line in text.split("\n") if line.startswith("process")])

    def test_typescript_name_is_only_a_string_literal(self) -> None:
        result = self.run_script("scaffold-tests.sh", "typescript", "app/[id]/page")
        self.assertEqual(result.returncode, 0, result.stderr)
        text = (self.cwd / "tests" / "appidpage.test.ts").read_text(encoding="utf-8")
        self.assertEqual(text.count("app/[id]/page"), 1)
        self.assertIn("describe('app/[id]/page'", text)


class InitRun(Scripts):
    def test_parent_component_in_slug_is_refused(self) -> None:
        base = self.tmp / "a" / "runs"
        for slug in ("x/../../../escaped", "../x", "x/..", ".."):
            with self.subTest(slug):
                result = self.run_script("init-run.sh", slug, str(base))
                self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.tmp / "escaped").exists())
        self.assertFalse(base.exists())

    def test_dots_inside_a_name_are_fine(self) -> None:
        result = self.run_script("init-run.sh", "v1..v2", str(self.tmp / "runs"))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_one_argument_run_uses_home_and_the_skill_templates(self) -> None:
        result = self.run_script("init-run.sh", "login")
        self.assertEqual(result.returncode, 0, result.stderr)
        run_dir = Path(result.stdout.strip())
        self.assertEqual(run_dir.parent, self.home / ".claude" / "loop-coding-runs")
        self.assertFalse((self.cwd / "~").exists(), "a folder literally named ~ was created")
        template = (SCRIPTS.parent / "templates" / "PLAN.md").read_text(encoding="utf-8")
        plan = (run_dir / "PLAN.md").read_text(encoding="utf-8")
        first_line = template.splitlines()[0].replace("{{TASK_SLUG}}", "login")
        self.assertEqual(plan.splitlines()[0], first_line)
        self.assertEqual(len(plan.splitlines()), len(template.splitlines()))
        self.assertIsNone(re.search(r"\{\{(TASK_SLUG|DATE_UTC|ITERATION)\}\}", plan))
        self.assertTrue((self.home / ".claude" / "skills" / "loop-coding" / "sub-skills").is_dir())


class MilestoneRender(Scripts):
    def test_leading_zeros_are_decimal(self) -> None:
        for args, bar in (
            (("2", "07"), "▰▰▱▱▱▱▱ 28% · Audit"),
            (("07",), "▰▰▰▰▰▰▰ 100% · Ship"),
            (("08", "10"), "▰▰▰▰▰▰▰▰▱▱ 80% · Phase 8"),
            (("09", "09"), "▰▰▰▰▰▰▰▰▰ 100% · Phase 9"),
        ):
            with self.subTest(args):
                result = self.run_script("milestone-render.sh", *args)
                self.assertEqual((result.returncode, result.stdout.strip()), (0, bar), result.stderr)

    def test_out_of_range_is_refused(self) -> None:
        for args in (("1", "0"), ("1", "00"), ("08", "07"), ("-1",)):
            with self.subTest(args):
                self.assertNotEqual(self.run_script("milestone-render.sh", *args).returncode, 0)


if __name__ == "__main__":
    unittest.main()
