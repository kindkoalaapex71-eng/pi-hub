# Research Hub - how each subscription brain on the PC is doing, and who stands in when one can't answer.
#
# A subscription brain (Claude Code, Codex, Gemini CLI) can be out for a while: its plan hit a usage limit,
# it isn't signed in, or it isn't installed. When that happens during a flow, the turn is retried on the next
# brain in the project's fallback order (default Claude, then Gemini, then Codex), skipping the one that failed
# and any that failed recently. If the error says when to try again ("try again at Dec 20th, 2026 9:56 PM"),
# the brain is left out until then. A chat tab teammate is never swapped: only subscription brains stand in.
#
# Nothing here calls the PC; flows.ask_brain reports what happened and this file remembers it.

import json
import re
import time
from datetime import datetime, timedelta

DEFAULT_ORDER = ["cli:claude", "cli:gemini", "cli:codex"]
NAMES = {"cli:claude": "Claude", "cli:codex": "Codex", "cli:gemini": "Gemini"}
OUT_FOR = {"limit": 60 * 60, "login": 15 * 60, "missing": 60 * 60}     # how long a brain is skipped when the error names no time
MAX_OUT = 31 * 86400
LABEL = {"ok": "Ready", "limit": "At its usage limit", "login": "Not signed in", "missing": "Not installed on the PC"}
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS brain_health (engine TEXT PRIMARY KEY, state TEXT, until REAL, error TEXT, at REAL)")


def name(engine):
    return NAMES.get(engine, engine)


def classify(err):
    """Which kind of 'can't answer right now' this is, or None for any other failure (no stand-in for those)."""
    low = (err or "").lower()
    if "usage limit" in low or "rate limit" in low or "quota" in low or "hit your limit" in low:
        return "limit"
    if "not installed" in low or "isn't installed" in low or "unknown brain" in low:
        return "missing"
    if "signed in" in low or "sign in" in low or "log in" in low or "login" in low or "not authenticated" in low:
        return "login"
    return None


def _hour(h, ampm):
    if ampm:
        h = h % 12 + (12 if ampm.lower() == "pm" else 0)
    return h


def parse_until(text, now=None):
    """The moment an error says to try again, as a timestamp in this machine's time, or None.
    Understands 'try again at Dec 20th, 2026 9:56 PM', 'try again at 9:56 PM' and 'try again in 3 hours 20 minutes'."""
    now = now or time.time()
    low = (text or "").lower()
    i = low.find("try again")
    if i < 0:
        i = low.find("resets")
    if i < 0:
        return None
    tail = low[i:i + 120]
    base = datetime.fromtimestamp(now)
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s*(\d{4})?,?\s*(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*([ap]\.?m\.?)?", tail)
    when = None
    if m:
        mon, day, year = MONTHS[m.group(1)], int(m.group(2)), int(m.group(3) or base.year)
        ampm = (m.group(6) or "").replace(".", "")
        try:
            when = datetime(year, mon, day, _hour(int(m.group(4)), ampm), int(m.group(5) or 0))
        except ValueError:
            when = None
        if when and not m.group(3) and when < base:
            when = when.replace(year=year + 1)
    if when is None:
        m = re.search(r"\b(?:at|after)\s+(\d{1,2}):(\d{2})\s*([ap]\.?m\.?)?", tail)
        if m:
            try:
                when = base.replace(hour=_hour(int(m.group(1)), (m.group(3) or "").replace(".", "")), minute=int(m.group(2)), second=0, microsecond=0)
            except ValueError:
                when = None
            if when and when <= base:
                when += timedelta(days=1)
    if when is None:
        parts = re.findall(r"(\d+)\s*(day|hour|hr|minute|min|second|sec)s?\b", tail)
        if parts and re.search(r"\bin\s+\d", tail):
            secs = sum(int(n) * {"day": 86400, "hour": 3600, "hr": 3600, "minute": 60, "min": 60, "second": 1, "sec": 1}[u] for n, u in parts)
            return now + secs if 0 < secs <= MAX_OUT else None
    if when is None:
        return None
    ts = when.timestamp()
    return ts if now < ts <= now + MAX_OUT else None


def mark_bad(c, engine, err, now=None):
    """Remember that a brain couldn't answer. Returns its state ('limit', 'login', 'missing') or None if it was another kind of failure."""
    now = now or time.time()
    state = classify(err)
    if not state:
        return None
    until = (parse_until(err, now) if state == "limit" else None) or now + OUT_FOR[state]
    c.execute("INSERT OR REPLACE INTO brain_health (engine, state, until, error, at) VALUES (?,?,?,?,?)", (engine, state, until, (err or "")[:300], now))
    return state


def mark_ok(c, engine):
    c.execute("DELETE FROM brain_health WHERE engine = ?", (engine,))


def out(c, engine, now=None):
    """The reason a brain is being skipped right now, or None if it is fine to ask."""
    now = now or time.time()
    r = c.execute("SELECT * FROM brain_health WHERE engine = ? AND until > ?", (engine, now)).fetchone()
    return dict(r) if r else None


def until_words(ts, now=None):
    now = now or time.time()
    d, today = datetime.fromtimestamp(ts), datetime.fromtimestamp(now)
    clock = d.strftime("%I:%M %p").lstrip("0")
    if d.date() == today.date():
        return f"until {clock}"
    if d.date() == (today + timedelta(days=1)).date():
        return f"until tomorrow {clock}"
    return f"until {d.strftime('%b')} {d.day}, {clock}"


def why(row, now=None):
    """'Codex: at its usage limit until Dec 20, 9:56 PM' and the like."""
    return f"{name(row['engine'])}: {LABEL.get(row['state'], row['state']).lower()} {until_words(row['until'], now)}".strip()


def health(c, now=None):
    """One line per subscription brain: ok, or what is wrong and until when."""
    now = now or time.time()
    out_rows = {r["engine"]: dict(r) for r in c.execute("SELECT * FROM brain_health WHERE until > ?", (now,))}
    rows = []
    for engine in DEFAULT_ORDER:
        r = out_rows.get(engine)
        if r:
            rows.append({"engine": engine, "name": name(engine), "state": r["state"], "label": LABEL.get(r["state"], r["state"]),
                         "until": r["until"], "until_words": until_words(r["until"], now), "error": r["error"], "since": r["at"]})
        else:
            rows.append({"engine": engine, "name": name(engine), "state": "ok", "label": LABEL["ok"], "until": None, "until_words": "", "error": "", "since": None})
    return rows


def settings(c, project):
    """The project's fallback order and whether stand-ins are allowed at all."""
    r = c.execute("SELECT text FROM docs WHERE project = ? AND kind = 'brain_fallback'", (project,)).fetchone()
    try:
        got = json.loads(r["text"]) if r else {}
    except (ValueError, TypeError):
        got = {}
    order = [e for e in got.get("order") or [] if e in NAMES]
    order += [e for e in DEFAULT_ORDER if e not in order]
    return {"on": got.get("on", True) is not False, "order": order}


def save_settings(c, project, order=None, on=True):
    order = [e for e in (order or []) if e in NAMES]
    order += [e for e in DEFAULT_ORDER if e not in order]
    c.execute("INSERT OR REPLACE INTO docs VALUES (?, 'brain_fallback', ?, ?)", (project, json.dumps({"order": order, "on": bool(on)}), time.time()))
    return settings(c, project)


def next_engine(c, project, tried, now=None):
    """The first brain in the project's order that hasn't been tried for this turn and isn't known to be out."""
    s = settings(c, project)
    if not s["on"]:
        return None
    return next((e for e in s["order"] if e not in tried and not out(c, e, now)), None)
