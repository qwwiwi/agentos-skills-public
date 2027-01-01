"""server-doctor: the macOS remediation runs on the stock bash 3.2.

Everything it calls is a stub inside a temporary HOME; no real service is touched.

Run: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parent.parent / "skills" / "server-doctor" / "scripts"
          / "macos-single-openclaw-runtime.sh")


class SingleRuntime(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.bin = self.home / "bin"
        self.bin.mkdir()
        for name, body in (("node", "echo 22"), ("openclaw", "echo stub"),
                           ("uname", "echo Darwin"), ("launchctl", "echo 'program = stub'")):
            self.stub(self.bin / name, body)
        self.entry = self.home / "entry.js"
        self.entry.write_text("")

    def stub(self, path: Path, body: str) -> None:
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)

    def nvm_copy(self, version: str) -> Path:
        root = self.home / ".nvm" / "versions" / "node" / version
        (root / "bin").mkdir(parents=True)
        package = root / "lib" / "node_modules" / "openclaw"
        (package / "dist").mkdir(parents=True)
        (package / "dist" / "index.js").write_text("")
        self.stub(root / "bin" / "node", "echo 20")
        self.stub(root / "bin" / "npm", "exit 0")
        return package

    def apply(self) -> subprocess.CompletedProcess[str]:
        path = f"{self.bin}:/usr/bin:/bin"
        return subprocess.run(
            ["/bin/bash", str(SCRIPT), "--apply",
             "--canonical-node", str(self.bin / "node"),
             "--canonical-openclaw", str(self.bin / "openclaw"),
             "--canonical-entry", str(self.entry),
             "--canonical-path", path],
            env={"HOME": str(self.home), "PATH": path}, cwd=self.home,
            capture_output=True, text=True, timeout=60, check=False,
        )

    def test_apply_removes_every_nvm_copy(self) -> None:
        copies = [self.nvm_copy("v20.0.0"), self.nvm_copy("v21.0.0")]
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([copy for copy in copies if copy.exists()], [])

    def test_apply_without_nvm_copies(self) -> None:
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
