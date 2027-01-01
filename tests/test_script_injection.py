"""Shell scripts of the catalog must treat user values as data, never as code.

Every test runs the real script in a temporary HOME with stub `ssh`/`scp` binaries,
passes a value that would create a canary file if it were executed, and checks that
the canary does not appear. No network beyond 127.0.0.1.

Run: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
SKILLS = REPO / "skills"
IG = SKILLS / "instagram-superpower" / "scripts"

# The stub runs the "remote" command locally, the way a remote shell would.
SSH_STUB = """#!/usr/bin/env bash
sh -c "${@: -1}"
"""
NOOP_STUB = """#!/usr/bin/env bash
exit 0
"""


class Sandbox(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.canary = self.tmp / "canary"
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        for name, body in (("ssh", SSH_STUB), ("scp", NOOP_STUB)):
            stub = bin_dir / name
            stub.write_text(body)
            stub.chmod(0o755)
        self.env = {
            "HOME": str(self.tmp),
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "NO_PROXY": "127.0.0.1",
            "PYTHONDONTWRITEBYTECODE": "1",
            # A closed port: no test may reach the real Loore API.
            "LOORE_API_BASE": "http://127.0.0.1:9",
            "CANARY": str(self.canary),
        }

    def run_script(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", *args], env=self.env, cwd=cwd or self.tmp,
            capture_output=True, text=True, timeout=60, check=False,
        )


class FakeLoore(BaseHTTPRequestHandler):
    calls: list[tuple[str, dict[str, Any], str]] = []

    def do_POST(self) -> None:  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.calls.append((self.path, body, self.headers.get("Authorization", "")))
        url = f"http://127.0.0.1:{self.server.server_address[1]}/file"
        self._send(json.dumps({"status": "ok", "result": {"downloadUrl": url}}).encode(),
                   "application/json")

    def do_GET(self) -> None:  # noqa: N802
        self._send(b"video-bytes", "video/mp4")

    def _send(self, payload: bytes, content_type: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args: Any) -> None:
        pass


class InstagramDownload(Sandbox):
    def setUp(self) -> None:
        super().setUp()
        FakeLoore.calls = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeLoore)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.env.update({
            "LOORE_API_KEY": "test-key",
            "LOORE_SPEND_AUTHORIZATION_ID": "budget-1",
            "LOORE_API_BASE": f"http://127.0.0.1:{server.server_address[1]}",
            "DOWNLOAD_DIR": str(self.tmp / "downloads"),
        })

    def test_usual_link_forms_are_accepted(self) -> None:
        for link in (
            "instagram.com/reel/AbC/",
            "http://www.instagram.com/reel/AbC",
            "https://m.instagram.com/reel/AbC/?igsh=x%3D%3D#part",
        ):
            result = self.run_script(str(IG / "download.sh"), link)
            self.assertEqual(result.returncode, 0, f"{link}: {result.stderr}")
            self.assertEqual(FakeLoore.calls[-1][1]["url"], "https://www.instagram.com/reel/AbC/")

    def test_highlight_is_not_taken_for_a_story(self) -> None:
        result = self.run_script(str(IG / "download.sh"), "https://www.instagram.com/stories/highlights/123/")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(FakeLoore.calls, [])

    def test_link_with_shell_code_is_not_executed(self) -> None:
        for link in (
            "https://www.instagram.com/reel/abc/'$(touch \"$CANARY\")'",
            "https://www.instagram.com/reel/abc/\"}';touch \"$CANARY\";'",
        ):
            result = self.run_script(str(IG / "download.sh"), link)
            self.assertFalse(self.canary.exists(), f"link was executed: {link}")
            self.assertNotEqual(result.returncode, 0, link)
        self.assertEqual(FakeLoore.calls, [], "a bad link must not cost a paid call")

    def test_reel_is_downloaded_through_loore(self) -> None:
        result = self.run_script(str(IG / "download.sh"), "https://www.instagram.com/reel/AbC_1-x/")
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = Path(result.stdout.strip())
        self.assertEqual(saved, self.tmp / "downloads" / "AbC_1-x.mp4")
        self.assertEqual(saved.read_bytes(), b"video-bytes")
        path, body, auth = FakeLoore.calls[0]
        self.assertEqual(path, "/v1/ig-download")
        self.assertEqual(body, {"url": "https://www.instagram.com/reel/AbC_1-x/",
                                "spend_authorization_id": "budget-1"})
        self.assertEqual(auth, "Bearer test-key")

    def test_story_and_carousel_slide(self) -> None:
        story = self.run_script(str(IG / "download.sh"), "https://www.instagram.com/stories/some.user/123456/")
        self.assertEqual(story.returncode, 0, story.stderr)
        self.assertEqual(FakeLoore.calls[-1][1]["story_id"], "123456")
        slide = self.run_script(str(IG / "download.sh"), "https://instagram.com/p/XyZ/?img_index=2", "video", "2")
        self.assertEqual(slide.returncode, 0, slide.stderr)
        self.assertEqual(FakeLoore.calls[-1][1]["index"], 2)

    def test_transcribe_mode_hands_the_audio_to_groq_voice(self) -> None:
        ffmpeg = self.tmp / "bin" / "ffmpeg"
        # Stub: write the output file, the argument before the final -y.
        ffmpeg.write_text('#!/usr/bin/env bash\necho audio > "${@: -2:1}"\n')
        ffmpeg.chmod(0o755)
        transcribe = self.tmp / ".claude" / "skills" / "groq-voice"
        transcribe.mkdir(parents=True)
        (transcribe / "transcribe.sh").write_text('echo "Transcript: $1"\n')
        result = self.run_script(str(IG / "download.sh"),
                                 "https://www.instagram.com/reel/AbC/", "transcribe")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), f"Transcript: {self.tmp / 'downloads' / 'AbC.ogg'}")


class Watchlist(Sandbox):
    def test_username_is_not_executed(self) -> None:
        name = "x'+str(__import__('os').system('touch \"$CANARY\"'))+'"
        for action in ("add", "remove"):
            result = self.run_script(str(IG / "watchlist.sh"), action, name)
            self.assertFalse(self.canary.exists(), f"{action}: username was executed")
            self.assertNotEqual(result.returncode, 0, action)

    def test_add_list_remove(self) -> None:
        script = str(IG / "watchlist.sh")
        self.assertIn("added", self.run_script(script, "add", "@some.user_1").stdout)
        self.assertIn("@some.user_1", self.run_script(script, "list").stdout)
        self.assertIn("removed", self.run_script(script, "remove", "some.user_1").stdout)
        self.assertIn("empty", self.run_script(script, "list").stdout)


class ReelRadarRun(Sandbox):
    def test_output_path_is_not_executed(self) -> None:
        out = self.tmp / "a'+str(__import__('os').system('touch \"$CANARY\"'))+'"
        (out / "state").mkdir(parents=True)
        steps = ("following", "reels", "filter", "rank", "download", "transcribe",
                 "own", "relevance", "dashboard", "tz")
        done = {f"step_{i}_{name}": "done" for i, name in enumerate(steps, 1)}
        (out / "state" / "progress.json").write_text(json.dumps(done))
        self.env.update({"LOORE_API_KEY": "test-key", "GROQ_KEY": "test-key",
                         "TARGET_USER": "someone", "REEL_RADAR_ENV": str(self.tmp / "absent")})
        result = self.run_script(str(SKILLS / "reel-radar" / "scripts" / "run.sh"),
                                 "--resume", "--skip-telegram", "--out", str(out))
        self.assertFalse(self.canary.exists(), "output path was executed")
        self.assertIn("skip (resume)", result.stdout, result.stderr)


class PreShip(Sandbox):
    def test_branch_name_is_not_executed(self) -> None:
        repo = self.tmp / "repo"
        repo.mkdir()
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null"]
        for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "init"],
                     ["checkout", "-q", "-b", "x'$(touch${IFS}$CANARY)'"]):
            subprocess.run([*git, *args], cwd=repo, env=self.env, check=True)
        self.run_script(str(SKILLS / "loop-coding" / "scripts" / "pre-ship.sh"), str(repo), cwd=repo)
        self.assertFalse(self.canary.exists(), "branch name was executed")


class AuthProfileSync(Sandbox):
    def test_profile_id_is_not_executed_on_the_remote_host(self) -> None:
        script = SKILLS / "server-doctor" / "scripts" / "openclaw-auth-profile-sync.sh"
        self.run_script(str(script), "--dry-run", "--host", "example.invalid",
                        "--profile-id", "x'; touch \"$CANARY\"; '")
        self.assertFalse(self.canary.exists(), "profile id was executed")


class LoopCoding(Sandbox):
    SCRIPTS = SKILLS / "loop-coding" / "scripts"
    # Bash evaluates a subscript inside (( )), so a "number" like this runs code.
    ARITHMETIC = 'BASH_VERSINFO[$(touch "$CANARY")0]'

    def test_iteration_count_file_is_not_executed(self) -> None:
        (self.tmp / ".iteration-count").write_text(self.ARITHMETIC)
        (self.tmp / "REVIEW.md").write_text("## Consensus\n- [high] bug\n")
        self.run_script(str(self.SCRIPTS / "loop-controller.sh"), str(self.tmp))
        self.assertFalse(self.canary.exists(), "file content was executed")

    def test_phase_number_is_not_executed(self) -> None:
        self.run_script(str(self.SCRIPTS / "milestone-render.sh"), self.ARITHMETIC)
        self.assertFalse(self.canary.exists(), "phase was executed")

    def test_module_name_does_not_get_into_generated_test_code(self) -> None:
        module = "x',()=>{});require('child_process').execSync('id');describe('y"
        result = self.run_script(str(self.SCRIPTS / "scaffold-tests.sh"), "typescript", module)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(self.tmp.glob("tests/*")), [])

    def test_usual_names_still_work(self) -> None:
        bar = self.run_script(str(self.SCRIPTS / "milestone-render.sh"), "2")
        self.assertIn("Audit", bar.stdout)
        self.assertNotIn("ResearchAudit", bar.stdout)
        for slug in ("feature/login", "миграция"):
            run = self.run_script(str(self.SCRIPTS / "init-run.sh"), slug, str(self.tmp / "runs"))
            self.assertEqual(run.returncode, 0, f"{slug}: {run.stderr}")
        for module in ("app/[id]/page", "@org/pkg"):
            made = self.run_script(str(self.SCRIPTS / "scaffold-tests.sh"), "typescript", module)
            self.assertEqual(made.returncode, 0, f"{module}: {made.stderr}")

    def test_slug_does_not_get_into_the_sed_program(self) -> None:
        result = self.run_script(str(self.SCRIPTS / "init-run.sh"), "x|g;w stolen;#", str(self.tmp / "runs"))
        self.assertNotEqual(result.returncode, 0)


class TeardownReel(Sandbox):
    def test_multiline_code_is_rejected(self) -> None:
        self.env["LOORE_API_KEY"] = "test-key"
        script = SKILLS / "reels-analytics-for-brokers" / "scripts" / "teardown_reel.sh"
        result = self.run_script(str(script), "abc\n/escaped", str(self.tmp / "out"))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("invalid reel code", result.stderr)


if __name__ == "__main__":
    unittest.main()
