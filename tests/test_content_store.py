"""content-engine: the store commands from local-store.md with several writers.

Run: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent / "skills" / "content-engine"


class Store(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.store = self.tmp / "store"
        self.store.mkdir()
        doc = (ENGINE / "references" / "local-store.md").read_text(encoding="utf-8")
        self.append, self.patch = re.findall(
            r"```bash\npython3 - [^\n]*<<'EOF'\n(.*?)\nEOF\n```", doc, flags=re.DOTALL)
        self.entry = self.tmp / "entry.json"
        self.entry.write_text(json.dumps({"status": "new"}), encoding="utf-8")
        self.ideas = self.store / "ideas.json"
        self.ideas.write_text(json.dumps({"old": {"status": "new"}}), encoding="utf-8")

    def start(self, code: str, *args: str) -> subprocess.Popen[str]:
        process = subprocess.Popen(
            [sys.executable, "-", *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, env={**os.environ, "CONTENT_STORE": str(self.store)},
        )
        process.stdin.write(code)
        process.stdin.close()
        self.addCleanup(process.stderr.close)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        return process

    def commands(self) -> dict[str, tuple[str, ...]]:
        return {"append": (self.append, "ideas", str(self.entry)),
                "patch": (self.patch, "ideas", "old", str(self.entry))}

    def test_writers_wait_for_the_lock(self) -> None:
        for name, command in self.commands().items():
            with self.subTest(name):
                before = self.ideas.read_text(encoding="utf-8")
                with (self.store / ".lock").open("a") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    process = self.start(*command)
                    time.sleep(1)
                    self.assertIsNone(process.poll(), "the writer did not wait")
                    self.assertEqual(self.ideas.read_text(encoding="utf-8"), before)
                self.assertEqual(process.wait(timeout=30), 0, process.stderr.read())

    def test_file_is_replaced_not_rewritten(self) -> None:
        for name, command in self.commands().items():
            with self.subTest(name):
                self.ideas.chmod(0o640)
                with self.ideas.open(encoding="utf-8") as reader:
                    old = self.ideas.read_text(encoding="utf-8")
                    self.assertEqual(self.start(*command).wait(timeout=30), 0)
                    self.assertEqual(reader.read(), old, "the file was rewritten in place")
                self.assertEqual(self.ideas.stat().st_mode & 0o777, 0o640)
                self.assertEqual(sorted(p.name for p in self.store.iterdir()), [".lock", "ideas.json"])

    def test_parallel_appends_are_all_kept(self) -> None:
        writers = [self.start(self.append, "ideas", str(self.entry)) for _ in range(20)]
        for writer in writers:
            self.assertEqual(writer.wait(timeout=60), 0, writer.stderr.read())
        self.assertEqual(len(json.loads(self.ideas.read_text(encoding="utf-8"))), 21)


class LibraryRule(unittest.TestCase):
    def test_both_places_name_the_same_commands(self) -> None:
        text = (ENGINE / "SKILL.md").read_text(encoding="utf-8")
        routing = next(line for line in text.splitlines()
                       if line.startswith("|") and "$STORE/library.json" in line and "Append" in line)
        rights = next(line for line in text.splitlines() if line.startswith("- **library**"))
        for line in (routing, rights):
            self.assertIn('"save as reference"', line)
            self.assertIn('"add to library"', line)


if __name__ == "__main__":
    unittest.main()
