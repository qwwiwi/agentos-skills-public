#!/usr/bin/env python3
"""Funnel snapshot: which step every chat of the bot reached, counted from real messages.

Tags lie about progress: a referral link sets the event tag on the very first click,
before the person answered anything. This script reads the conversation of every chat
(`chats_messages`) and assigns a stage from facts:

    4. phone and email   the person shared a contact and sent an email address
    3. phone             the person shared a contact (Telegram sends it as `contact:+...`)
    2. pressed button    the person tapped the sign-up button, or the bot asked for a phone
    1. saw announcement  everything else

The button and prompt texts are yours, pass them as arguments:

    python3 funnel_stage.py --button "Записаться" --phone-prompt "Оставь телефон"
    python3 funnel_stage.py --limit 500 --tz 3 --csv stages.csv

Needs CHATPLACE_API_KEY (see cp_client.py). Read-only: sends nothing to anyone.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import logging
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cp_client import ChatPlaceError, call  # noqa: E402

log = logging.getLogger("funnel_stage")

STAGES = ("4. phone and email", "3. phone", "2. pressed button", "1. saw announcement")
EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}")


@dataclass
class Row:
    """One chat in the snapshot."""

    stage: str
    name: str
    last_at: str


def robust(tool: str, args: dict[str, Any], tries: int = 5) -> Any:
    """Call with retries: the API sometimes answers 500 with an empty body.

    Without retries a failed answer could be read as an empty list and the
    snapshot would silently show zeros.
    """
    last: ChatPlaceError | None = None
    for attempt in range(tries):
        try:
            return call(tool, args, timeout=180)
        except ChatPlaceError as exc:
            last = exc
            time.sleep(2 * (attempt + 1))
    raise ChatPlaceError(f"{tool}: failed {tries} times in a row: {last}")


def items(answer: Any) -> list[dict[str, Any]]:
    """Normalize a list answer that may come bare or wrapped in {"items": [...]}."""
    raw = answer if isinstance(answer, list) else (answer or {}).get("items", [])
    return [x for x in raw if isinstance(x, dict)]


def stage_of(msgs: list[dict[str, Any]], button: str, phone_prompt: str) -> str:
    """Return the funnel stage of one person from their conversation with the bot."""
    human = [str(m.get("message") or "") for m in msgs if m.get("side") == "client"]
    bot = " ".join(str(m.get("message") or "") for m in msgs if m.get("side") == "bot")
    phone = any(x.startswith("contact:") for x in human)
    mail = any(EMAIL_RE.search(x) for x in human)
    if phone and mail:
        return STAGES[0]
    if phone:
        return STAGES[1]
    pressed = bool(button) and any(button in x for x in human)
    asked = bool(phone_prompt) and phone_prompt in bot
    if pressed or asked:
        return STAGES[2]
    return STAGES[3]


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--limit", type=int, default=200, help="how many chats to read")
    ap.add_argument("--button", default="", help="text of the sign-up button")
    ap.add_argument("--phone-prompt", default="", help="text the bot sends when asking for a phone")
    ap.add_argument("--tz", type=float, default=0.0, help="UTC offset in hours for timestamps")
    ap.add_argument("--csv", type=Path, help="also write the rows to this CSV file")
    ns = ap.parse_args()

    tz = dt.timezone(dt.timedelta(hours=ns.tz))
    try:
        chats = items(robust("chats_list", {"limit": ns.limit}))
    except ChatPlaceError as exc:
        log.error("error: %s", exc)
        return 1

    rows: list[Row] = []
    skipped = 0
    for chat in chats:
        try:
            msgs = items(robust("chats_messages", {"chatId": chat["id"], "limit": 100}, tries=3))
        except (ChatPlaceError, KeyError):
            skipped += 1  # one broken chat must not break the whole snapshot
            continue
        last = max((int(m.get("createdAt") or 0) for m in msgs), default=0)
        when = dt.datetime.fromtimestamp(last, tz).strftime("%d.%m %H:%M") if last else "-"
        rows.append(Row(stage_of(msgs, ns.button, ns.phone_prompt),
                        str(chat.get("clientName") or "")[:24], when))

    rows.sort(key=lambda r: r.stage, reverse=True)
    for r in rows:
        print(f"{r.stage:22} {r.name:26} {r.last_at}")
    tail = f" (unreadable: {skipped})" if skipped else ""
    print(f"\nCHATS: {len(chats)}{tail}")
    for label in STAGES:
        n = sum(1 for r in rows if r.stage == label)
        if n:
            print(f"  {label}: {n}")

    if ns.csv:
        with ns.csv.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["stage", "name", "last_message"])
            w.writerows([r.stage, r.name, r.last_at] for r in rows)
        log.info("written: %s", ns.csv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
