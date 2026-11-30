"""Heartbeat: a short checklist Hari can edit (one thing per line). Every 30 minutes while the hub is idle, Coco goes
down it (the idea of OpenClaw's HEARTBEAT.md, written from scratch here).

Each line that matches a plain rule is checked by that rule: free, instant, no brain.
  deadlines        due in the next 24 hours and not done (skipping ones Lookout already flagged)
  turn-ins         turn-ins that failed
  brains           the PC's subscription brains: flagged only when none of them can answer
  extension        the Relay extension connected in Chrome on the PC
  pi / disk / temperature   the Pi's free disk space and temperature
  waiting          Research flows, Factory tickets and prepared things waiting on Hari
A line no rule matches goes to the brain ONLY when what it would be shown has changed since the last beat (the
inputs are hashed) and only within a small daily budget. OpenClaw once burned 300M tokens a day re-asking the same
question; here an unchanged picture means zero brain calls (tests/test_heartbeat.py proves it).

Nothing that matters -> silence. Something that matters -> ONE combined alert on Lookout's list, not one per line.
Every beat is logged: when, what was checked, what it found, and how many brain calls and characters it cost.
Office notes never go to an online brain. Nothing here sends anything to anyone.
"""

import asyncio
import datetime
import hashlib
import json
import re
import shutil
import time
from pathlib import Path

from aiohttp import web

DAY = 86400
EVERY = 30 * 60
DEFAULT = "\n".join(("Deadlines in the next day", "Turn-ins that failed", "PC brains reachable", "Browser extension connected",
                     "Pi disk space and temperature", "Things waiting on me"))
MAX_LINES, MAX_LINE = 20, 160
BRAIN_CALLS_DAY = 4
DISK_LOW_GB, HOT_C = 2.0, 75.0


class BeatError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS heartbeat_state (key TEXT PRIMARY KEY, value TEXT, at REAL)")
    c.execute("""CREATE TABLE IF NOT EXISTS heartbeat_log (id INTEGER PRIMARY KEY, ts REAL, checked TEXT, found TEXT, brain_calls INTEGER DEFAULT 0,
                 chars INTEGER DEFAULT 0, note TEXT DEFAULT '')""")


def _get(c, key, default=None):
    r = c.execute("SELECT value FROM heartbeat_state WHERE key = ?", (key,)).fetchone()
    return json.loads(r["value"]) if r else default


def _put(c, key, value, now=None):
    c.execute("INSERT OR REPLACE INTO heartbeat_state (key, value, at) VALUES (?,?,?)", (key, json.dumps(value), now or time.time()))


def _rows(c, sql, *args):
    try:
        return c.execute(sql, args).fetchall()
    except Exception:
        return []


def _clip(text, n):
    return " ".join(str(text or "").split())[:n]


# ---------------- the list ----------------

def checklist(c):
    return _get(c, "list", DEFAULT)


def save_list(c, text):
    lines = [_clip(x.lstrip("-*• ").strip(), MAX_LINE) for x in str(text or "").splitlines()]
    lines = [x for x in lines if x][:MAX_LINES]
    _put(c, "list", "\n".join(lines))
    return "\n".join(lines)


def lines(c):
    return [x for x in checklist(c).splitlines() if x.strip()]


# ---------------- plain rule checks: fn(c, ctx, now) -> [finding words] ----------------

def _flagged(c):
    return " ".join(r["title"].lower() for r in _rows(c, "SELECT title FROM alerts WHERE state = 'new'"))


def r_deadlines(c, ctx, now):
    seen = _flagged(c)
    out = []
    for r in _rows(c, "SELECT title, project, due FROM deadlines WHERE done IS NULL AND due BETWEEN ? AND ? ORDER BY due", now, now + DAY):
        if r["title"].lower() not in seen:
            out.append(f"{r['title']} ({r['project'] or 'no class'}) is due within a day")
    return out[:4]


def r_turnins(c, ctx, now):
    return [f"The turn-in for {r['title']} failed" for r in _rows(c, "SELECT title FROM submits WHERE status = 'failed' AND created > ?", now - 7 * DAY)][:3]


def r_brains(c, ctx, now):
    if ctx.get("hub") is None:
        return [] if ctx.get("night") else ["The PC isn't answering, so its brains can't be reached"]
    try:
        import brainhealth
        rows = brainhealth.health(c, now)
    except Exception:
        return []
    if rows and all(r["state"] != "ok" for r in rows):
        return ["None of the PC's brains can answer right now (" + "; ".join(f"{r['name']}: {r['label'].lower()}" for r in rows) + ")"]
    return []


def r_extension(c, ctx, now):
    st = ctx.get("hub")
    if st is None:
        return []                                          # the PC being off is the brains line's job
    if not (st.get("versions") or {}):
        return ["The Relay extension isn't connected in Chrome on the PC"]
    return []


def r_pi(c, ctx, now):
    out, p = [], ctx.get("pi") or {}
    if p.get("disk_free_gb") is not None and p["disk_free_gb"] < DISK_LOW_GB:
        out.append(f"The Pi has only {p['disk_free_gb']} GB of disk left")
    if p.get("temp_c") is not None and p["temp_c"] >= HOT_C:
        out.append(f"The Pi is running hot ({p['temp_c']} °C)")
    return out


def r_waiting(c, ctx, now):
    out = []
    n = len(_rows(c, "SELECT id FROM flows WHERE status = 'review' AND updated < ?", now - 6 * 3600))
    if n:
        out.append(f"{n} research flow{'s are' if n != 1 else ' is'} waiting for your OK")
    n = len(_rows(c, "SELECT id FROM factory_tickets WHERE archived IS NULL AND state IN ('needs_you', 'spec_check', 'plan_check') AND updated < ?", now - 6 * 3600))
    if n:
        out.append(f"{n} Factory ticket{'s are' if n != 1 else ' is'} waiting on you")
    n = len(_rows(c, "SELECT id FROM ahead_items WHERE status = 'ready' AND finished < ?", now - DAY))
    if n:
        out.append(f"{n} prepared thing{'s are' if n != 1 else ' is'} waiting in Ready for you")
    return out


RULES = [(re.compile(r"deadline|due\b|homework|assignment", re.I), "deadlines", r_deadlines),
         (re.compile(r"turn[- ]?ins?|submi", re.I), "turn-ins", r_turnins),
         (re.compile(r"brain|claude|gemini|codex|\bpc\b|computer", re.I), "brains", r_brains),
         (re.compile(r"extension|relay|chrome", re.I), "extension", r_extension),
         (re.compile(r"\bpi\b|disk|temperature|\btemp\b|storage", re.I), "pi", r_pi),
         (re.compile(r"waiting|needs? me|needs? you|on me\b|tickets?|flows?", re.I), "waiting", r_waiting)]


def rule_for(line):
    return next(((name, fn) for rx, name, fn in RULES if rx.search(line)), (None, None))


def pi_stats():
    """The Pi's temperature and free disk (empty on a computer that isn't a Pi)."""
    out = {}
    try:
        out["temp_c"] = round(int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000, 1)
    except (OSError, ValueError):
        pass
    try:
        out["disk_free_gb"] = round(shutil.disk_usage(Path(__file__).resolve().parent).free / 1e9, 1)
    except OSError:
        pass
    return out


# ---------------- the lines no rule covers: the brain, only when something changed ----------------

def picture(c, now):
    """What the brain is shown for free-text lines. No clock time in it (so an unchanged hub hashes the same), and no
    office projects (the brain is online)."""
    try:
        import ahead
        office = ahead.office(c)
    except Exception:
        office = set()
    due = [f"- {r['title']} ({r['project'] or 'no class'}), due {datetime.date.fromtimestamp(r['due']).isoformat()}"
           for r in _rows(c, "SELECT title, project, due FROM deadlines WHERE done IS NULL AND due BETWEEN ? AND ? ORDER BY due", now - 3 * DAY, now + 7 * DAY)
           if r["project"] not in office]
    tasks = [f"- {r['title']}" for r in _rows(c, "SELECT title FROM tasks WHERE col IN ('now', 'next') ORDER BY pos LIMIT 15")]
    flagged = [f"- {r['title']}" for r in _rows(c, "SELECT title FROM alerts WHERE state = 'new' ORDER BY created DESC LIMIT 15")]
    habits = [f"- {r['title']}" for r in _rows(c, "SELECT title FROM habits ORDER BY id LIMIT 10")]
    return "\n".join(["Today: " + datetime.date.fromtimestamp(now).isoformat(), "Due soon:"] + (due or ["- nothing"]) + ["To-dos:"] + (tasks or ["- none"]) +
                     ["Habits:"] + (habits or ["- none"]) + ["Already flagged (don't repeat):"] + (flagged or ["- nothing"]))


def brain_prompt(free, pic):
    return ("You are checking a high school student's hub against his own checklist. For each checklist line, say something ONLY if the "
            "picture shows it needs his attention now. Use only the picture; never invent facts. An empty list is the best answer when nothing matters. "
            'Reply with JSON only: {"notes": ["one short sentence each"]}\n\nChecklist lines:\n' + "\n".join(f"- {x}" for x in free) + "\n\nThe picture:\n" + pic)


def calls_today(c, now):
    start = datetime.datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    r = c.execute("SELECT COALESCE(SUM(brain_calls), 0) FROM heartbeat_log WHERE ts >= ?", (start,)).fetchone()
    return r[0] or 0


# ---------------- one beat ----------------

async def beat(app, now=None, ask=None):
    """Go down the list once. ask(prompt) -> text is the brain (default: the PC's brain through ahead.ask).
    -> {"found", "checked", "brain_calls", "alert"}"""
    db, now = app["db"], now or time.time()
    with db() as c:
        ls = lines(c)
        night = False
        try:
            import ahead
            night = ahead.at_night(ahead.settings(c), now)
        except Exception:
            pass
    matched = [(x,) + rule_for(x) for x in ls]
    needs_hub = any(name in ("brains", "extension") for _, name, _ in matched) or (ask is None and any(not name for _, name, _ in matched))
    ctx = {"night": night, "pi": pi_stats(), "hub": None}
    if needs_hub:
        try:
            ctx["hub"] = await app["hub_call"](app, "GET", "/api/state", timeout=6)
        except Exception:
            ctx["hub"] = None
    found, checked = [], []
    with db() as c:
        for line, name, fn in matched:
            if fn:
                got = fn(c, ctx, now)
                checked.append({"line": line, "by": name, "found": got})
                found += got
        free = [line for line, name, _ in matched if not name]
        pic = picture(c, now) if free else ""
        h = hashlib.sha256(json.dumps([free, pic]).encode()).hexdigest()[:24] if free else ""
        last_h = _get(c, "brain_hash", "")
        used = calls_today(c, now)
        limit = int(app["cfg"].get("heartbeat_brain_calls", BRAIN_CALLS_DAY))
    calls, chars, note = 0, 0, ""
    if free and h == last_h:
        note = "Nothing changed since the last look, so the brain wasn't asked."
        for line in free:
            checked.append({"line": line, "by": "brain (skipped: unchanged)", "found": []})
    elif free and used >= limit:
        note = "Today's brain budget for the heartbeat is used up."
    elif free and ask is None and ctx["hub"] is None:
        note = "The PC is off, so the free-text lines wait."
    elif free:
        prompt = brain_prompt(free, pic)
        calls, chars = 1, len(prompt)
        try:
            text = await (ask(prompt) if ask else _ask(app, prompt))
            import brain
            data = brain.parse_json(text)
            notes = [_clip(x, 200) for x in (data.get("notes") if isinstance(data, dict) else []) or [] if _clip(x, 200)][:4]
            found += notes
            checked += [{"line": line, "by": "brain", "found": []} for line in free]
            with db() as c:
                _put(c, "brain_hash", h, now)                 # only a good answer counts as "seen"
            note = "Asked the brain about the free-text lines."
        except Exception as e:
            note = f"The brain couldn't answer ({_clip(str(e), 120)})."
    alert = None
    with db() as c:
        if found:
            import watcher
            key = "beat:" + hashlib.sha1("|".join(sorted(found)).encode()).hexdigest()[:16]
            alert = watcher.raise_alert(c, {"key": key, "kind": "beat", "level": "heads", "title": f"Heartbeat: {len(found)} thing{'s' if len(found) != 1 else ''} to look at",
                                            "body": "; ".join(found)[:400], "act": {}}, "coco", now)
        c.execute("INSERT INTO heartbeat_log (ts, checked, found, brain_calls, chars, note) VALUES (?,?,?,?,?,?)",
                  (now, json.dumps(checked), json.dumps(found), calls, chars, note))
        c.execute("DELETE FROM heartbeat_log WHERE id < (SELECT MAX(id) FROM heartbeat_log) - 500")
        _put(c, "last", now, now)
    return {"found": found, "checked": checked, "brain_calls": calls, "alert": bool(alert), "note": note}


async def _ask(app, prompt):
    import ahead
    text, _ = await ahead.ask(app, str(app["cfg"].get("heartbeat_brain") or "cli:claude"), prompt)
    return text


def due(c, cfg, now=None):
    """Time for a beat: 30 minutes since the last one, and the hub is idle."""
    now = now or time.time()
    if cfg.get("heartbeat_on", True) is False or now - (_get(c, "last", 0) or 0) < float(cfg.get("heartbeat_every", EVERY)):
        return False
    try:
        import ahead
        return ahead.idle(c, ahead.settings(c), now)
    except Exception:
        return True


def history(c, limit=30):
    out = []
    for r in c.execute("SELECT * FROM heartbeat_log ORDER BY id DESC LIMIT ?", (limit,)):
        d = dict(r)
        d["checked"], d["found"] = json.loads(d["checked"] or "[]"), json.loads(d["found"] or "[]")
        out.append(d)
    return out


# ---------------- routes and the loop ----------------

def _err(fn):
    async def wrapped(request):
        try:
            return web.json_response(await fn(request))
        except BeatError as e:
            return web.json_response({"error": str(e)}, status=400)
    return wrapped


def view(c):
    return {"list": checklist(c), "default": DEFAULT, "rules": [{"line": x, "by": rule_for(x)[0] or "brain (only when something changed)"} for x in lines(c)],
            "log": history(c), "calls_today": calls_today(c, time.time())}


async def api_get(request):
    with request.app["db"]() as c:
        return view(c)


async def api_save(request):
    b = await request.json() if request.can_read_body else {}
    with request.app["db"]() as c:
        save_list(c, b.get("list") if b.get("list") is not None else DEFAULT)
        return view(c)


async def api_run(request):
    r = await beat(request.app)
    with request.app["db"]() as c:
        return {**view(c), "beat": r}


async def loop(app):
    await asyncio.sleep(float(app["cfg"].get("heartbeat_start", 120)))
    while True:
        try:
            with app["db"]() as c:
                go = due(c, app["cfg"])
            if go:
                await beat(app)
        except Exception as e:
            print(f"[heartbeat] problem: {type(e).__name__}: {e}")
        await asyncio.sleep(60)


async def _start(app):
    app["heartbeat_loop"] = asyncio.create_task(loop(app))


async def _stop(app):
    t = app.get("heartbeat_loop")
    if t:
        t.cancel()


def setup(app, db):
    with db() as c:
        init(c)
    try:
        import watcher
        watcher.KIND_WORDS.setdefault("beat", "The heartbeat checklist")
    except Exception:
        pass
    app.add_routes([web.get("/api/heartbeat", _err(api_get)), web.post("/api/heartbeat", _err(api_save)), web.post("/api/heartbeat/run", _err(api_run))])
    app.on_startup.append(_start)
    app.on_cleanup.append(_stop)
