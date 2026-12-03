"""Claude Code status line for Pi Hub: prints one short line, and keeps a snapshot of the plan allowance.

Claude Code runs this whenever it redraws its status line and passes the session's JSON on stdin
(https://code.claude.com/docs/en/statusline). This prints, for example:

    Opus | ctx 34% | 5h 23% (resets 18:40) | 7d 41%

and writes the numbers under "rate_limits" (5-hour and 7-day % used, and when each resets) to a small JSON file that
the Research Hub serves to the Pi (hub/claude_limits.py). Only those numbers and the time are written: never tokens,
prompt text, file paths, the session id, or anything about a login. Nothing is sent anywhere and no credentials are
read. rate_limits is only there for Pro/Max plans, and only after the session's first reply; until then the snapshot
is left as it was.

The snapshot goes to ../hub/claude_limits.json next to this file, or to PIHUB_CLAUDE_LIMITS if that is set. It is
written to a temporary file first and then swapped in, so a reader never sees half a file.

Standard library only. It never fails loudly: a bad input still prints a line, and Claude Code keeps working.
"""
import datetime
import json
import os
import sys
import tempfile
import time
from pathlib import Path

DEFAULT_FILE = Path(__file__).resolve().parent.parent / "hub" / "claude_limits.json"
WINDOWS = ("five_hour", "seven_day", "spend_limit")
REWRITE_AFTER = 60          # seconds: an unchanged snapshot is only rewritten this often


def snapshot_path():
    return Path(os.environ.get("PIHUB_CLAUDE_LIMITS") or DEFAULT_FILE)


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float("inf") else None


def limits_of(data):
    """Just the rate_limits numbers: {window: {"used_percentage": float, "resets_at": int}}. Everything else is dropped."""
    rl = data.get("rate_limits") if isinstance(data, dict) else None
    out = {}
    if not isinstance(rl, dict):
        return out
    for name in WINDOWS:
        w = rl.get(name)
        if not isinstance(w, dict):
            continue
        used, resets = _num(w.get("used_percentage")), _num(w.get("resets_at"))
        if used is None or resets is None or resets <= 0:
            continue
        out[name] = {"used_percentage": round(max(0.0, used), 1), "resets_at": int(resets)}
    return out


def save(windows, path=None, now=None):
    """Write {"written": now, **windows} atomically. Skipped when nothing changed in the last REWRITE_AFTER seconds.
    Returns True when it wrote."""
    if not windows:
        return False
    path, now = Path(path or snapshot_path()), now or time.time()
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
        if {k: v for k, v in old.items() if k != "written"} == windows and now - float(old.get("written", 0)) < REWRITE_AFTER:
            return False
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".claude_limits.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"written": int(now), **windows}, f)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False
    return True


def _pct(x):
    return f"{int(round(x))}%"


def line(data, windows, now=None):
    data = data if isinstance(data, dict) else {}
    model = data.get("model") if isinstance(data.get("model"), dict) else {}
    parts = [str(model.get("display_name") or model.get("id") or "Claude")[:24]]
    ctx = data.get("context_window") if isinstance(data.get("context_window"), dict) else {}
    used = _num(ctx.get("used_percentage"))
    if used is not None:
        parts.append(f"ctx {_pct(used)}")
    five, week = windows.get("five_hour"), windows.get("seven_day")
    if five:
        at = datetime.datetime.fromtimestamp(five["resets_at"]).strftime("%H:%M")
        parts.append(f"5h {_pct(five['used_percentage'])} (resets {at})")
    if week:
        parts.append(f"7d {_pct(week['used_percentage'])}")
    return " | ".join(parts)


def main(stdin=None, stdout=None):
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    try:
        data = json.loads(stdin.read() or "{}")
    except (ValueError, OSError):
        data = {}
    windows = limits_of(data)
    try:
        save(windows)
    except Exception:                       # the status line must never break Claude Code
        pass
    stdout.write(line(data, windows) + "\n")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    raise SystemExit(main())
