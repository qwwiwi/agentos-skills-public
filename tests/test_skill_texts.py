"""Skill texts must not send students to calls and files that no longer exist.

Run: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parent.parent / "skills"


class BroadcastApi(unittest.TestCase):
    """ChatPlace sends a mailing only through mailings_send."""

    def setUp(self) -> None:
        self.text = (SKILLS / "chatplace-telegram-broadcast" / "SKILL.md").read_text(encoding="utf-8")

    def test_mailings_update_never_carries_a_send_time(self) -> None:
        calls = re.findall(r'call\("mailings_update".*?\)\n', self.text, flags=re.DOTALL)
        self.assertTrue(calls)
        for call in calls:
            self.assertNotIn("sentAt", call)

    def test_mailing_is_sent_with_mailings_send(self) -> None:
        self.assertIn('call("mailings_send"', self.text)


class ContentEngine(unittest.TestCase):
    ROOT = SKILLS / "content-engine"

    def test_every_referenced_file_exists(self) -> None:
        missing = []
        for source in sorted(self.ROOT.rglob("*.md")):
            text = source.read_text(encoding="utf-8")
            for ref in re.findall(r"skills/([\w.\-]+/[\w./\-]+\.(?:md|py|sh))", text):
                if not (SKILLS / ref).is_file():
                    missing.append(f"{source.name} -> skills/{ref}")
            for ref in re.findall(r"`(references/[\w.\-]+\.md)`", text):
                if not (self.ROOT / ref).is_file():
                    missing.append(f"{source.name} -> {ref}")
        self.assertEqual(missing, [])

    def test_store_commands_work_in_an_empty_folder(self) -> None:
        doc = (self.ROOT / "references" / "local-store.md").read_text(encoding="utf-8")
        snippets = re.findall(r"```bash\npython3 - [^\n]*<<'EOF'\n(.*?)\nEOF\n```", doc, flags=re.DOTALL)
        self.assertEqual(len(snippets), 2, "expected the append and the patch commands")
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "new-store"
            entry = Path(tmp) / "entry.json"

            def run(code: str, *args: str) -> str:
                return subprocess.run(
                    [sys.executable, "-", *args], input=code, text=True, check=True,
                    capture_output=True, env={**os.environ, "CONTENT_STORE": str(store)},
                ).stdout.strip()

            entry.write_text(json.dumps({"text": "it's \"quoted\"", "status": "new"}), encoding="utf-8")
            key = run(snippets[0], "ideas", str(entry))
            entry.write_text(json.dumps({"status": "published"}), encoding="utf-8")
            run(snippets[1], "ideas", key, str(entry))
            saved = json.loads((store / "ideas.json").read_text(encoding="utf-8"))[key]
            self.assertEqual((saved["text"], saved["status"]), ("it's \"quoted\"", "published"))


if __name__ == "__main__":
    unittest.main()
