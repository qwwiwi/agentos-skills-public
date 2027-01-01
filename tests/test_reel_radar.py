"""reel-radar: API answers and the env file are data.

Scripts run under /bin/bash (3.2 on macOS) with a temporary HOME; `curl` is a stub and
nothing goes to the network.

Run: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / "skills" / "reel-radar"

# Writes the file named after -o, like a download would.
CURL_STUB = """#!/bin/sh
while [ $# -gt 0 ]; do
  [ "$1" = "-o" ] && printf video > "$2"
  shift
done
"""

# Stands in for `python3`: a fake Loore answers ig-download with a signed link.
PYTHON_STUB = """#!/bin/sh
[ "$1" = "-" ] || exec "{python}" -B "$@"
shift
exec "{python}" -B -c '
import sys, _loore
_loore.call = lambda *a, **k: {{"downloadUrl": "https://cdn.example/v.mp4"}}
sys.argv = ["-", *sys.argv[1:]]
exec(compile(sys.stdin.read(), "<stdin>", "exec"))
' "$@"
"""

BAD_LINKS = (
    "javascript:alert(1)",
    "JAVASCRIPT:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "http://www.instagram.com/reel/AbC/",
    "https://www.instagram.com.other.example/reel/AbC/",
    "https://www.instagram.com@other.example/reel/AbC/",
    "https://www.instagram.com\\@other.example/",
    "//www.instagram.com/reel/AbC/",
)
GOOD_LINK = "https://www.instagram.com/reel/AbC/"
NAME = '"><img src=x onerror=alert(1)>'


class Radar(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.out = self.tmp / "out"
        self.state = self.out / "state"
        self.state.mkdir(parents=True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.env = {
            "HOME": str(self.tmp),
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "PYTHONDONTWRITEBYTECODE": "1",
            "LOORE_API_BASE": "http://127.0.0.1:9",
        }

    def stub(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text(body)
        path.chmod(0o755)

    def write_state(self, name: str, data: object) -> None:
        (self.state / name).write_text(json.dumps(data), encoding="utf-8")


class DownloadNames(Radar):
    def download(self, reels: list[dict[str, str]]) -> subprocess.CompletedProcess[str]:
        self.stub("curl", CURL_STUB)
        self.stub("python3", PYTHON_STUB.format(python=sys.executable))
        self.env["LOORE_API_KEY"] = "test-key"
        self.write_state("reels-top25.json", reels)
        return subprocess.run(
            ["/bin/bash", str(SKILL / "scripts" / "5-download-videos.sh"), str(self.out)],
            env=self.env, cwd=self.tmp, capture_output=True, text=True, timeout=60, check=False,
        )

    def test_author_and_code_cannot_leave_the_videos_folder(self) -> None:
        # A folder that makes "1_<author>" resolvable, so "/.." walks out of videos.
        (self.out / "videos" / "1_x").mkdir(parents=True)
        (self.out / "videos" / "2_someone_").mkdir()
        result = self.download([
            {"author": "x/../../../escaped", "code": "AbC"},
            {"author": "someone", "code": "/../../../escaped2"},
        ])
        self.assertEqual(list(self.tmp.glob("escaped*")), [], result.stdout)
        self.assertEqual(list(self.out.rglob("*.mp4")), [])
        self.assertIn("SKIP", result.stdout)

    def test_usual_names_are_downloaded(self) -> None:
        result = self.download([{"author": "some.user_1", "code": "Ab-C_1"}, {"code": "XyZ"}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(p.name for p in (self.out / "videos").iterdir()),
                         ["1_some.user_1_Ab-C_1.mp4", "2_unknown_XyZ.mp4"])


class Html(Radar):
    def generate(self, script: str, state_file: str, url: str) -> None:
        reel = {"author": NAME, "url": url, "caption": "claude", "play_count": 10, "code": "AbC"}
        self.write_state(state_file, [reel])
        self.write_state("following.json", [])
        self.write_state("reels-relevant.json", [])
        subprocess.run([sys.executable, "-B", str(SKILL / "scripts" / script), str(self.out)],
                       env=self.env, check=True, capture_output=True, timeout=60)

    def test_dashboard(self) -> None:
        for url in BAD_LINKS:
            with self.subTest(url):
                self.generate("9-gen-dashboard.py", "reels-top25.json", url)
                page = (self.out / "dashboard.html").read_text(encoding="utf-8")
                self.assertNotIn("<img", page)
                self.assertNotIn("other.example", page)
                self.assertNotRegex(page, r'(?i)href="(javascript|data|http:|//www\.instagram)')
        self.generate("9-gen-dashboard.py", "reels-top25.json", GOOD_LINK)
        self.assertIn(f'href="{GOOD_LINK}"', (self.out / "dashboard.html").read_text(encoding="utf-8"))

    def test_brief(self) -> None:
        for url in BAD_LINKS:
            with self.subTest(url):
                self.generate("10-gen-tz.py", "reels-top15.json", url)
                page = (self.out / "tz-01.html").read_text(encoding="utf-8")
                self.assertNotIn("<img", page)
                self.assertNotIn("other.example", page)
                self.assertNotRegex(page, r'(?i)href="(javascript|data|http:|//www\.instagram)')
        self.generate("10-gen-tz.py", "reels-top15.json", GOOD_LINK)
        self.assertIn(f'href="{GOOD_LINK}"', (self.out / "tz-01.html").read_text(encoding="utf-8"))


class EnvFile(Radar):
    STEPS = ("following", "reels", "filter", "rank", "download", "transcribe",
             "own", "relevance", "dashboard", "tz")

    def run_radar(self, env_file: str, pending: str = "") -> subprocess.CompletedProcess[str]:
        """Resume a finished run, so that only the settings and `pending` are exercised."""
        # A copy of the skill: the default env file lives inside it.
        skill = self.tmp / "skill"
        if not skill.exists():
            shutil.copytree(SKILL, skill, ignore=shutil.ignore_patterns(".env", "__pycache__"))
        self.env["REEL_RADAR_ENV"] = str(self.tmp / "settings.env")
        (self.tmp / "settings.env").write_text(env_file, encoding="utf-8")
        self.write_state("progress.json", {
            f"step_{i}_{name}": "done" for i, name in enumerate(self.STEPS, 1) if name != pending})
        return subprocess.run(
            ["/bin/bash", str(skill / "scripts" / "run.sh"), "--resume", "--skip-telegram",
             "--out", str(self.out)],
            env=self.env, cwd=self.tmp, capture_output=True, text=True, timeout=60, check=False,
        )

    def test_the_file_is_not_executed(self) -> None:
        canary = self.tmp / "canary"
        result = self.run_radar(
            "LOORE_API_KEY=test-key\nGROQ_KEY=test-key\nTARGET_USER=someone\n"
            f'touch "{canary}"\n'
            f'X=$(touch "{canary}")\n'
            f'TELEGRAM_CHAT_ID=$(touch "{canary}")\n'
            f'FORCE_CTA_CODE="`touch {canary}`"\n'
            "PATH=/nonexistent\n"
        )
        self.assertFalse(canary.exists(), "the env file was executed")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_shell_forms_are_refused_aloud_not_misread(self) -> None:
        keys = "LOORE_API_KEY=test-key\nGROQ_KEY=test-key\nTARGET_USER=someone\n"
        for line in (
            "TELEGRAM_CHAT_ID=$OTHER",
            'TELEGRAM_CHAT_ID="${OTHER}"',
            "TELEGRAM_CHAT_ID=$(cat file)",
            "export TELEGRAM_CHAT_ID=1 TARGET_USER=other",
            'TELEGRAM_CHAT_ID="say \\"hi\\""',
            "TELEGRAM_CHAT_ID=with\\ space",
        ):
            with self.subTest(line):
                result = self.run_radar(keys + line + "\n")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("line 4", result.stderr)

    def test_export_with_extra_blanks(self) -> None:
        result = self.run_radar(
            "export  LOORE_API_KEY=test-key\nexport\tGROQ_KEY=test-key\nTARGET_USER=someone\n")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_documented_forms_reach_the_steps(self) -> None:
        (self.tmp / "words.json").write_text('[["WORD", "gift"]]', encoding="utf-8")
        self.write_state("reels-top15.json", [{"author": "someone", "url": GOOD_LINK}])
        result = self.run_radar(
            "# keys\r\n"
            'export LOORE_API_KEY="test-key"   # comment\r\n'
            "GROQ_API_KEY='test-key'\r\n"
            "TARGET_USER=someone # comment\r\n"
            'CODE_WORDS_FILE="$HOME/words.json"\r\n'
            "FORCE_CTA_BRIDGE_LEAD=Lead with spaces",
            pending="tz",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        page = (self.out / "tz-01.html").read_text(encoding="utf-8")
        self.assertIn("<b>WORD</b>", page)
        self.assertIn("Lead with spaces", page)


if __name__ == "__main__":
    unittest.main()
