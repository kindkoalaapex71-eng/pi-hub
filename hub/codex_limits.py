# Research Hub - Codex's plan allowance, read from Codex's own session logs on this PC.
#
# Codex writes a "token_count" event into its rollout log (~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl) on every
# turn, and that event carries the plan's rate limits: a primary and a secondary window, each with used_percent,
# window_minutes and a reset time. This reads those numbers and nothing else.
#
# Privacy, on purpose (the logs also hold prompts, replies, tool calls and file paths):
#   - Only the newest NEWEST_FILES rollouts from the last DAYS days, newest first, stopping at the first that has a
#     rate-limit event (short sessions can have none), and only the last TAIL_BYTES of each.
#   - Streamed line by line. A line that doesn't contain both "token_count" and "rate_limits" is dropped without
#     being parsed. A parsed line keeps only the numbers below and its timestamp; the rest is thrown away at once.
#   - No log text, file name, path, session id or plan name is stored, logged, cached or returned. Errors say only
#     that the logs couldn't be read.
#   - Nothing is sent anywhere, and no Codex login or auth file is read.
#
# A window is stale when the newest event is older than the window itself, or when its reset has already passed:
# the % shown would be from an old window. Stale windows are still returned (marked) but never used for decisions.

import datetime
import hashlib
import json
import os
import time
from pathlib import Path

NEWEST_FILES = 8          # newest first; it stops at the first one with a plan rate-limit event
DAYS = 8
TAIL_BYTES = 1 << 20
CACHE_SECONDS = 60
NAMES = {300: "five_hour", 7 * 24 * 60: "seven_day"}

_cache = {"at": 0.0, "key": None, "data": None}


def sessions_dir():
    if os.environ.get("PIHUB_CODEX_SESSIONS"):
        return Path(os.environ["PIHUB_CODEX_SESSIONS"])
    home = os.environ.get("CODEX_HOME") or str(Path.home() / ".codex")
    return Path(home) / "sessions"


SESSIONS = None          # tests point this at a folder of their own; None means sessions_dir()


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float("inf") else None


def _when(s):
    try:
        return datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def newest_files(root=None, now=None, n=NEWEST_FILES):
    """The n most recently written rollout files from the last DAYS day folders (newest first)."""
    root = Path(root or SESSIONS or sessions_dir())
    now = now or time.time()
    found = []
    for d in range(DAYS + 1):
        day = datetime.date.fromtimestamp(now) - datetime.timedelta(days=d)
        folder = root / f"{day:%Y}" / f"{day:%m}" / f"{day:%d}"
        try:
            for f in folder.glob("rollout-*.jsonl"):
                try:
                    found.append((f.stat().st_mtime, f))
                except OSError:
                    continue
        except OSError:
            continue
    found.sort(key=lambda x: x[0], reverse=True)
    return [f for _, f in found[:n]]


def _window(w, at):
    """One primary/secondary window -> {"minutes", "used", "resets_at"} or None. Numbers only."""
    if not isinstance(w, dict):
        return None
    used, minutes = _num(w.get("used_percent")), _num(w.get("window_minutes"))
    resets = _num(w.get("resets_at"))
    if resets is None and _num(w.get("resets_in_seconds")) is not None and at:
        resets = at + _num(w.get("resets_in_seconds"))          # older Codex versions
    if used is None or not minutes or minutes <= 0 or not resets:
        return None
    return {"minutes": int(minutes), "used": round(max(0.0, used), 1), "resets_at": int(resets)}


def event_of(line):
    """One log line -> {"at", "windows": [...]} for the plan's own rate limits, else None.
    Lines without the two marker words are never parsed."""
    if '"token_count"' not in line or '"rate_limits"' not in line:
        return None
    try:
        obj = json.loads(line)
    except ValueError:
        return None
    payload = obj.get("payload") if isinstance(obj, dict) else None
    if not isinstance(payload, dict) or payload.get("type") != "token_count":
        return None
    rl = payload.get("rate_limits")
    at = _when(obj.get("timestamp"))
    if not isinstance(rl, dict) or at is None:
        return None
    if rl.get("limit_id") not in (None, "", "codex"):         # a separate bucket (one model's), not the plan
        return None
    wins = [w for w in (_window(rl.get("primary"), at), _window(rl.get("secondary"), at)) if w]
    return {"at": at, "windows": wins} if wins else None


def newest_event(files):
    """The newest plan rate-limit event in the tails of these files (newest file first; stops at the first hit)."""
    best = None
    for f in files:
        if best:
            break
        try:
            with open(f, "rb") as fh:
                size = fh.seek(0, os.SEEK_END)
                fh.seek(max(0, size - TAIL_BYTES))
                if size > TAIL_BYTES:
                    fh.readline()                               # the first line is cut: skip it
                for raw in fh:
                    ev = event_of(raw.decode("utf-8", errors="replace"))
                    if ev and (best is None or ev["at"] >= best["at"]):
                        best = ev
        except OSError:
            continue
    return best


def status(now=None, root=None):
    """{ok, at, age, windows: {five_hour|seven_day|window_<min>: {used, resets_at, minutes, stale}}} or ok False."""
    now = now or time.time()
    root = Path(root or SESSIONS or sessions_dir())
    if not root.is_dir():
        return {"ok": False, "error": "Codex has no session logs on this PC.", "windows": {}}
    files = newest_files(root, now)
    if not files:
        return {"ok": False, "error": "No Codex sessions in the last week.", "windows": {}}
    try:
        # only a hash of which files and how big: no file name or path is kept
        key = hashlib.sha256(repr((str(root), [(str(f), f.stat().st_mtime, f.stat().st_size) for f in files])).encode()).hexdigest()
    except OSError:
        key = None
    if _cache["key"] == key and now - _cache["at"] < CACHE_SECONDS and _cache["data"]:
        ev = _cache["data"]
    else:
        ev = newest_event(files)
        _cache.update(at=now, key=key, data=ev)
    if not ev:
        return {"ok": False, "error": "Codex's recent sessions have no plan limits in them (an API key login reports none).",
                "windows": {}}
    windows = {}
    for w in ev["windows"]:
        name = NAMES.get(w["minutes"], f"window_{w['minutes']}")
        stale = now - ev["at"] > w["minutes"] * 60 or w["resets_at"] <= now
        windows[name] = {"used": w["used"], "resets_at": w["resets_at"], "minutes": w["minutes"], "stale": stale}
    return {"ok": True, "at": ev["at"], "age": round(max(0.0, now - ev["at"])), "windows": windows}


def current(st, now=None):
    """Only the windows that still hold, as {name: {"used", "resets_at"}}, the same shape as claude_limits.current."""
    now = now or time.time()
    if not isinstance(st, dict) or not st.get("ok"):
        return {}
    return {k: {"used": w["used"], "resets_at": w["resets_at"]} for k, w in (st.get("windows") or {}).items()
            if not w.get("stale") and w["resets_at"] > now}
