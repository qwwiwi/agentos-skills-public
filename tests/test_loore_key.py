"""The Loore API key goes only to Loore.

Every test runs the real script or client with a fake transport put in front of urllib:
nothing is sent over the network, the fake answers by URL and records which requests
carried the key. Redirect handling stays the one of urllib.

Run: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SKILLS = Path(__file__).resolve().parent.parent / "skills"
IG = SKILLS / "instagram-superpower" / "scripts"
RADAR = SKILLS / "reel-radar" / "scripts"
BROKERS = SKILLS / "reels-analytics-for-brokers" / "scripts"
CLIENTS = {
    "reel-radar": (RADAR, "_loore"),
    "brokers": (BROKERS, "loore"),
    "transcript": (SKILLS / "transcript" / "scripts", "_loore"),
    "yt-research": (SKILLS / "yt-research" / "scripts", "_loore"),
}

API = "https://mcp.loore.ai"
OTHER = "https://other.example/collect"
FOREIGN_BASES = (
    "https://other.example",
    "http://mcp.loore.ai",
    "https://mcp.loore.ai.other.example",
    "https://otherloore.ai",
    "https://mcp.loore.ai@other.example",
    "https://mcp.loore.ai:8443",
)

# Stands in for `python3`: installs the fake transport, then runs `-`, `-c` or a file.
HARNESS = '''
import email.message, io, json, os, runpy, sys, urllib.request, urllib.response

ROUTES = json.loads(os.environ["FAKE_ROUTES"])

class Fake(urllib.request.HTTPSHandler, urllib.request.HTTPHandler):
    def _answer(self, req):
        with open(os.environ["FAKE_LOG"], "a") as log:
            log.write(json.dumps([req.full_url, req.get_header("Authorization")]) + "\\n")
        status, location, body = ROUTES.get(req.full_url, ROUTES.get("*"))
        headers = email.message.Message()
        headers["Content-Type"] = "video/mp4"
        if location:
            headers["Location"] = location
        response = urllib.response.addinfourl(io.BytesIO(body.encode()), headers, req.full_url, status)
        response.msg = "fake"
        return response

    https_open = http_open = _answer

urllib.request.install_opener(urllib.request.build_opener(Fake()))
mode, rest = sys.argv[1], sys.argv[2:]
if mode == "-":
    sys.argv = ["-", *rest]
    exec(compile(sys.stdin.read(), "<stdin>", "exec"), {"__name__": "__main__"})
elif mode == "-c":
    sys.argv = ["-c", *rest[1:]]
    sys.path.insert(0, "")
    exec(compile(rest[0], "<string>", "exec"), {"__name__": "__main__"})
else:
    sys.argv = [mode, *rest]
    sys.path.insert(0, os.path.dirname(os.path.abspath(mode)))
    runpy.run_path(mode, run_name="__main__")
'''


def ok(result: dict[str, Any]) -> list[Any]:
    return [200, None, json.dumps({"status": "ok", "result": result})]


def redirect(to: str) -> list[Any]:
    return [302, to, ""]


class FakeTransport(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        harness = self.tmp / "harness.py"
        harness.write_text(HARNESS)
        stub = bin_dir / "python3"
        stub.write_text(f'#!/bin/sh\nexec "{sys.executable}" -B "{harness}" "$@"\n')
        stub.chmod(0o755)
        self.log = self.tmp / "requests.log"
        self.env = {
            "HOME": str(self.tmp),
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "LOORE_API_KEY": "test-key",
            "DOWNLOAD_DIR": str(self.tmp / "downloads"),
            "FAKE_LOG": str(self.log),
        }

    def run_with(self, routes: dict[str, list[Any]], *command: str) -> subprocess.CompletedProcess[str]:
        self.log.unlink(missing_ok=True)
        self.env["FAKE_ROUTES"] = json.dumps(routes)
        return subprocess.run(command, env=self.env, cwd=self.tmp, capture_output=True,
                              text=True, timeout=60, check=False)

    def requests(self) -> list[tuple[str, str | None]]:
        if not self.log.exists():
            return []
        return [tuple(json.loads(line)) for line in self.log.read_text().splitlines()]

    def keyed(self) -> list[str]:
        return [url for url, auth in self.requests() if auth]

    def client_call(self, name: str, routes: dict[str, list[Any]]) -> subprocess.CompletedProcess[str]:
        folder, module = CLIENTS[name]
        code = (f"import sys; sys.path.insert(0, sys.argv[1]); import {module}; "
                f"print({module}.call('ig-profile', {{}}))")
        return self.run_with(routes, "python3", "-c", code, str(folder))

    def entry_points(self, routes: dict[str, list[Any]]) -> dict[str, subprocess.CompletedProcess[str]]:
        """Run everything that sends the key in its first request; check each one in a subTest."""
        runs = {
            "download.sh": lambda: self.run_with(routes, "bash", str(IG / "download.sh"),
                                                 "https://www.instagram.com/reel/AbC/"),
            "analyze.sh": lambda: self.run_with(routes, "bash", str(IG / "analyze.sh"), "someone"),
        }
        for name in CLIENTS:
            runs[name] = lambda name=name: self.client_call(name, routes)
        return runs


class Redirects(FakeTransport):
    def test_key_is_not_repeated_after_a_redirect(self) -> None:
        answer = {"downloadUrl": "https://cdn.example/file", "profile": {}}
        routes = {"*": redirect(OTHER), OTHER: ok(answer)}
        for name, run in self.entry_points(routes).items():
            with self.subTest(name):
                run()
                self.assertIn(OTHER, [url for url, _ in self.requests()], "the redirect was not reached")
                self.assertNotIn(OTHER, self.keyed())

    def _artifact_routes(self, artifact: str) -> dict[str, list[Any]]:
        return {
            f"{API}/v1/ig-download": ok({"artifact": {"url": artifact}}),
            f"{API}/file": redirect(OTHER),
            "*": [200, None, "video"],
        }

    def _radar_download(self, routes: dict[str, list[Any]]) -> subprocess.CompletedProcess[str]:
        state = self.tmp / "out" / "state"
        state.mkdir(parents=True, exist_ok=True)
        (state / "reels-top25.json").write_text(json.dumps([{"code": "AbC", "author": "someone"}]))
        return self.run_with(routes, "bash", str(RADAR / "5-download-videos.sh"), str(self.tmp / "out"))

    def _broker_download(self, routes: dict[str, list[Any]]) -> subprocess.CompletedProcess[str]:
        return self.run_with(routes, "python3", str(BROKERS / "loore_ig.py"),
                             "download", "AbC", str(self.tmp / "video.mp4"))

    def test_artifact_download_follows_a_redirect_without_the_key(self) -> None:
        routes = self._artifact_routes(f"{API}/file")
        for name, download, saved in (
            ("reel-radar", self._radar_download, self.tmp / "out" / "videos" / "1_someone_AbC.mp4"),
            ("brokers", self._broker_download, self.tmp / "video.mp4"),
        ):
            with self.subTest(name):
                result = download(routes)
                self.assertEqual(self.keyed(), [f"{API}/v1/ig-download", f"{API}/file"], result.stderr)
                self.assertEqual(saved.read_text(), "video")

    def test_artifact_on_another_host_gets_no_key(self) -> None:
        for artifact in (OTHER, "https://mcp.loore.ai@other.example/f", "http://mcp.loore.ai/f"):
            for name, download in (("reel-radar", self._radar_download), ("brokers", self._broker_download)):
                with self.subTest(name=name, artifact=artifact):
                    download(self._artifact_routes(artifact))
                    self.assertEqual(self.keyed(), [f"{API}/v1/ig-download"])


class ApiBase(FakeTransport):
    def test_default_base_gets_the_key(self) -> None:
        self.env["LOORE_API_KEY"] = "fake-live-key"
        answer = ok({"downloadUrl": "https://cdn.example/file", "profile": {}})
        for name, run in self.entry_points({"*": answer}).items():
            with self.subTest(name):
                run()
                self.assertTrue(self.keyed())
                self.assertTrue(all(url.startswith(f"{API}/v1/") for url in self.keyed()), self.keyed())

    def test_foreign_base_gets_no_key(self) -> None:
        for base in FOREIGN_BASES:
            self.env["LOORE_API_BASE"] = base
            for name, run in self.entry_points({"*": ok({})}).items():
                with self.subTest(name=name, base=base):
                    result = run()
                    self.assertEqual(self.keyed(), [])
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("LOORE_API_BASE", result.stdout + result.stderr)

    def test_localhost_is_only_for_a_fake_key(self) -> None:
        self.env["LOORE_API_BASE"] = "http://127.0.0.1:9"
        for key, expected in (("fake-live-key", []), ("test-key", ["http://127.0.0.1:9/v1/ig-profile"])):
            self.env["LOORE_API_KEY"] = key
            for name in CLIENTS:
                with self.subTest(name=name, key=key):
                    self.client_call(name, {"*": ok({})})
                    self.assertEqual(self.keyed(), expected)


if __name__ == "__main__":
    unittest.main()
