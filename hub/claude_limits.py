# Research Hub - the real Claude plan allowance: how much of the 5-hour and 7-day windows is used, and when each
# resets. tools/claude_statusline.py (Claude Code's status line command) writes it to claude_limits.json next to this
# file every time Claude Code redraws its status line; this module only reads it.
#
# The snapshot holds numbers only: {"written": <unix s>, "five_hour": {"used_percentage", "resets_at"},
# "seven_day": {...}, "spend_limit": {...}}. No tokens, no prompt text, no login: Claude Code hands the status line
# these numbers itself, so nothing is asked of Anthropic and no credentials file is read.
#
# A window only counts while it's current: its reset is still ahead and the window had already started when the
# snapshot was written. Claude Code drops a window from its status line data once it resets, and the snapshot is
# only as new as the last Claude Code redraw, so an old snapshot simply has no current windows.
#
# GET /api/claude-limits -> {ok, written, age, windows: {five_hour: {used, resets_at}, ...}} (ok false when missing)
# GET /api/ai-limits     -> {claude: <the above>, codex: codex_limits.status()} (Codex from its own session logs)

import asyncio
import json
import os
import time
from pathlib import Path

from aiohttp import web

import codex_limits

FILE = Path(os.environ.get("PIHUB_CLAUDE_LIMITS") or Path(__file__).resolve().parent / "claude_limits.json")
LENGTH = {"five_hour": 5 * 3600, "seven_day": 7 * 86400}
NAMES = ("five_hour", "seven_day", "spend_limit")
MAX_AGE = 7 * 86400            # older than a week: nothing in it can still be current


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float("inf") else None


def clean(rate_limits):
    """Claude Code's rate_limits object -> just the numbers we keep. Anything else in it is dropped."""
    out = {}
    if not isinstance(rate_limits, dict):
        return out
    for name in NAMES:
        w = rate_limits.get(name)
        if not isinstance(w, dict):
            continue
        used, resets = _num(w.get("used_percentage")), _num(w.get("resets_at"))
        if used is None or resets is None or resets <= 0:
            continue
        out[name] = {"used_percentage": round(max(0.0, used), 1), "resets_at": int(resets)}
    return out


def current(snapshot, now=None):
    """The windows of a snapshot that still hold: {name: {"used", "resets_at"}}. {} when there are none."""
    now = now or time.time()
    if not isinstance(snapshot, dict):
        return {}
    written = _num(snapshot.get("written"))
    if written is None or written > now + 120 or now - written > MAX_AGE:
        return {}
    out = {}
    for name, w in clean(snapshot).items():
        if w["resets_at"] <= now:
            continue                                    # it has reset since: the % is from the old window
        length = LENGTH.get(name)
        if length and w["resets_at"] - length > written + 60:
            continue                                    # a window that started after the snapshot can't be in it
        out[name] = {"used": w["used_percentage"], "resets_at": w["resets_at"]}
    return out


def read(path=None):
    """The raw snapshot, or None when there isn't one yet or it can't be read."""
    try:
        data = json.loads(Path(path or FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def status(path=None, now=None):
    now = now or time.time()
    snap = read(path)
    if not snap:
        return {"ok": False, "error": "No allowance snapshot yet: register tools/claude_statusline.py as Claude Code's "
                                      "status line and use Claude Code once.", "windows": {}}
    written = _num(snap.get("written")) or 0
    return {"ok": True, "written": written, "age": round(max(0.0, now - written)), "windows": current(snap, now)}


async def api_limits(request):
    return web.json_response(status())


async def api_ai_limits(request):
    return web.json_response({"claude": status(), "codex": await asyncio.to_thread(codex_limits.status)})


def routes():
    return [web.get("/api/claude-limits", api_limits), web.get("/api/ai-limits", api_ai_limits)]
