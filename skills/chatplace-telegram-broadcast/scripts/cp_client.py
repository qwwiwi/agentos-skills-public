#!/usr/bin/env python3
"""Minimal ChatPlace MCP client (stdlib + curl).

ChatPlace exposes its API as an MCP server over HTTP: every operation is a JSON-RPC
`tools/call` to https://mcp.chatplace.io/mcp with `Authorization: Bearer <key>`.

The key is read from the environment variable CHATPLACE_API_KEY. If it is not set, the
client reads the file named by CHATPLACE_ENV_FILE (dotenv lines, `KEY=value` or
`export KEY=value`) and takes CHATPLACE_API_KEY from it. The key never goes to argv
(it is passed to curl on stdin) and is never printed.

curl is used instead of urllib because plain urllib requests can be rejected by the
Cloudflare front of the API with HTTP 403.

Library use:

    import sys; sys.path.insert(0, "<skill dir>/scripts")
    from cp_client import call
    tags = call("tags_list", {})

CLI use:

    python3 cp_client.py tools                      # list tools available to your key
    python3 cp_client.py call tags_list '{}'        # one call, JSON result to stdout
    python3 cp_client.py call automations_get_detail '{"automationId": "<uuid>"}'
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

ENDPOINT = os.environ.get("CHATPLACE_MCP_URL", "https://mcp.chatplace.io/mcp")
KEY_VAR = "CHATPLACE_API_KEY"
FILE_VAR = "CHATPLACE_ENV_FILE"

log = logging.getLogger("cp_client")


class ChatPlaceError(RuntimeError):
    """Raised when the API call fails or the tool answers with an error."""


def _read_key() -> str:
    """Return the API key from the environment or from the user's env file.

    Returns:
        The API key string.

    Raises:
        ChatPlaceError: if the key is not configured.
    """
    key = os.environ.get(KEY_VAR, "").strip()
    if key:
        return key
    env_file = os.environ.get(FILE_VAR, "").strip()
    if env_file:
        path = Path(env_file).expanduser()
        if not path.is_file():
            raise ChatPlaceError(f"{FILE_VAR} points to a missing file: {path}")
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line.startswith("export "):
                line = line[len("export "):].strip()
            if line.startswith(f"{KEY_VAR}="):
                value = line.split("=", 1)[1].strip().strip('"').strip("'")
                if value:
                    return value
    raise ChatPlaceError(
        f"API key not found: export {KEY_VAR}=... or set {FILE_VAR} to your env file"
    )


def _post(body: dict[str, Any], timeout: int) -> str:
    """POST a JSON-RPC body to the MCP endpoint via curl and return the raw answer."""
    if shutil.which("curl") is None:
        raise ChatPlaceError("curl is required but not found in PATH")
    header = f"Authorization: Bearer {_read_key()}\n"
    # The body goes through a private temp file, the auth header through stdin,
    # so neither the key nor the payload appears in the process list.
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
        json.dump(body, fh, ensure_ascii=False)
        body_path = Path(fh.name)
    try:
        proc = subprocess.run(
            [
                "curl", "-sS", "--max-time", str(timeout),
                "-H", "@-",
                "-H", "Content-Type: application/json",
                "-H", "Accept: application/json, text/event-stream",
                "-X", "POST", "--data-binary", f"@{body_path}",
                "-w", "\n%{http_code}",
                ENDPOINT,
            ],
            input=header.encode(),
            capture_output=True,
            timeout=timeout + 20,
            check=False,
        )
    finally:
        body_path.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise ChatPlaceError(f"curl failed (exit {proc.returncode}): {proc.stderr.decode()[:300]}")
    out, _, status = proc.stdout.decode("utf-8", "replace").rpartition("\n")
    if not status.startswith("2"):
        raise ChatPlaceError(f"HTTP {status}: {out[:300]}")
    return out


def _parse(raw: str) -> dict[str, Any]:
    """Parse a plain JSON or a server-sent-events answer into the JSON-RPC envelope."""
    for line in raw.splitlines():
        if line.startswith("data: "):
            raw = line[len("data: "):]
            break
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ChatPlaceError(f"not a JSON answer: {raw[:300]}") from exc
    if not isinstance(data, dict):
        raise ChatPlaceError(f"unexpected answer: {raw[:300]}")
    if "error" in data:
        raise ChatPlaceError(f"JSON-RPC error: {json.dumps(data['error'], ensure_ascii=False)[:300]}")
    return data


def _rpc(method: str, params: dict[str, Any], timeout: int) -> dict[str, Any]:
    body = {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": method, "params": params}
    return _parse(_post(body, timeout))


def call(tool: str, args: dict[str, Any], timeout: int = 120) -> Any:
    """Call one ChatPlace tool and return its decoded result.

    Args:
        tool: tool name, e.g. "mailings_create".
        args: tool arguments.
        timeout: request timeout in seconds.

    Returns:
        The tool result: parsed JSON if the tool answered with JSON text, else the text.

    Raises:
        ChatPlaceError: on transport errors, JSON-RPC errors or a tool-level error.
    """
    data = _rpc("tools/call", {"name": tool, "arguments": args}, timeout)
    result = data.get("result") or {}
    content = result.get("content") or []
    text = ""
    if content and isinstance(content[0], dict) and content[0].get("type") == "text":
        text = str(content[0].get("text", ""))
    if result.get("isError"):
        raise ChatPlaceError(f"{tool}: {text[:500]}")
    if not text:
        return result
    try:
        decoded: Any = json.loads(text)
    except json.JSONDecodeError:
        return text
    # ChatPlace reports some failures as a normal answer of shape {"type": "error", ...}.
    if isinstance(decoded, dict) and decoded.get("type") == "error":
        raise ChatPlaceError(f"{tool}: {json.dumps(decoded, ensure_ascii=False)[:500]}")
    return decoded


def list_tools(timeout: int = 60) -> list[dict[str, Any]]:
    """Return the tools available to this API key (MCP tools/list)."""
    data = _rpc("tools/list", {}, timeout)
    tools = (data.get("result") or {}).get("tools") or []
    return [t for t in tools if isinstance(t, dict)]


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description="ChatPlace MCP client")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tools", help="list available tools")
    c = sub.add_parser("call", help="call one tool")
    c.add_argument("tool")
    c.add_argument("args", nargs="?", default="{}", help="JSON object with arguments")
    c.add_argument("--timeout", type=int, default=120)
    ns = ap.parse_args()
    try:
        if ns.cmd == "tools":
            for t in list_tools():
                desc = str(t.get("description", "")).splitlines()[0:1]
                print(f"{t.get('name')}\t{desc[0][:100] if desc else ''}")
            return 0
        args = json.loads(ns.args)
        if not isinstance(args, dict):
            raise ChatPlaceError("args must be a JSON object")
        print(json.dumps(call(ns.tool, args, ns.timeout), ensure_ascii=False, indent=2))
        return 0
    except (ChatPlaceError, json.JSONDecodeError) as exc:
        log.error("error: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
