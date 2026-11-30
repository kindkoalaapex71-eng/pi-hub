"""Coco's own check-ins ("pulses"): Coco puts a check on the calendar for itself, and looks again when it comes round
(the idea of a self-scheduling assistant from reeve-bot and letta-code, written from scratch here).

A pulse says when, what to check, why, who made it (Coco or Hari), how often it repeats, and where it stands.
Coco makes them by itself from what happens:
  ahead     something in "Ready for you" not opened 2 days after it was made
  deadline  a deadline coming up with no sign it was started (no notes or study material since), a few days before
  turnin    a turn-in that failed
  flow      a Research flow waiting for Hari's OK for a day
  ticket    a Factory ticket waiting on Hari for a day
and the assistant can say "I'll check Thursday" (the schedule_checkin tool), which really puts one on the list.

When a pulse comes due it runs a PLAIN CHECK first (still relevant? did the thing happen?). Resolved: it closes
quietly and the activity log says so. Still open: one alert goes on Lookout's list, with the reason. Pulses don't go
off in quiet hours (they wait for the morning). Every pulse is listed and can be cancelled or snoozed.
Nothing here sends anything to anyone.
"""

import asyncio
import datetime
import json
import time

from aiohttp import web

DAY = 86400
STATES = ("waiting", "closed", "raised", "cancelled")
REPEATS = {"": 0, "daily": DAY, "weekly": 7 * DAY}
LEAD_DAYS = 3                       # a deadline is checked this many days before it's due
MAX_WAITING = 200


class PulseError(Exception):
    pass


def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS pulses (id INTEGER PRIMARY KEY, at REAL NOT NULL, check_kind TEXT NOT NULL, ref TEXT DEFAULT '',
                 title TEXT NOT NULL, why TEXT DEFAULT '', made_by TEXT DEFAULT 'coco', repeat TEXT DEFAULT '', status TEXT DEFAULT 'waiting',
                 key TEXT UNIQUE, result TEXT DEFAULT '', created REAL, fired REAL)""")
    c.execute("CREATE INDEX IF NOT EXISTS pulses_due ON pulses (status, at)")


def _clip(text, n):
    return " ".join(str(text or "").split())[:n]


def _row(c, sql, *args):
    try:
        return c.execute(sql, args).fetchone()
    except Exception:
        return None


def _rows(c, sql, *args):
    try:
        return c.execute(sql, args).fetchall()
    except Exception:                      # a part of the hub that isn't set up yet
        return []


def when_words(ts, now=None):
    now = now or time.time()
    d, today = datetime.datetime.fromtimestamp(ts), datetime.date.fromtimestamp(now)
    clock = d.strftime("%I:%M %p").lstrip("0")
    if d.date() == today:
        return f"today at {clock}"
    if d.date() == today + datetime.timedelta(days=1):
        return f"tomorrow at {clock}"
    return d.strftime("%A %b ") + str(d.day) + f" at {clock}"


# ---------------- the plain checks: (resolved, words) ----------------

def check_ahead(c, p, now):
    r = _row(c, "SELECT status, opened, title FROM ahead_items WHERE id = ?", int(p["ref"] or 0))
    if not r or r["status"] in ("used", "dismissed", "skipped", "gave_up"):
        return True, "It was used or put away."
    if r["opened"]:
        return True, "You opened it."
    return False, f"{r['title']} is still waiting for you in Ready for you."


def check_deadline(c, p, now):
    r = _row(c, "SELECT project, title, due, done FROM deadlines WHERE id = ?", int(p["ref"] or 0))
    if not r:
        return True, "That deadline was removed."
    if r["done"]:
        return True, "It's marked done."
    if r["due"] and r["due"] < now:
        return True, "Its day has passed (Lookout flags late work on its own)."
    since = p["created"] or now - 7 * DAY
    for sql in ("SELECT COUNT(*) FROM notes WHERE project = ? AND created > ?", "SELECT COUNT(*) FROM study_items WHERE project = ? AND created > ?",
                "SELECT COUNT(*) FROM ahead_items WHERE project = ? AND status = 'used' AND answered > ?"):
        got = _row(c, sql, r["project"], since)
        if got and got[0]:
            return True, f"You've worked on {r['project']} since."
    days = max(0, round((r["due"] - now) / DAY))
    return False, f"{r['title']} is due in {days} day{'s' if days != 1 else ''} and nothing new has been saved for {r['project']} yet."


def check_turnin(c, p, now):
    r = _row(c, "SELECT item_id, title, status, created FROM submits WHERE id = ?", int(p["ref"] or 0))
    if not r:
        return True, "That turn-in is gone from the list."
    if r["status"] != "failed":
        return True, "It isn't failed any more."
    later = _row(c, "SELECT COUNT(*) FROM submits WHERE item_id = ? AND id != ? AND status IN ('sent', 'scheduled')", r["item_id"], int(p["ref"]))
    if later and later[0]:
        return True, "It was turned in again (or is scheduled)."
    return False, f"The turn-in for {r['title']} failed and hasn't been done again. Coco never re-sends it: open Turn it in when you're ready."


def check_flow(c, p, now):
    r = _row(c, "SELECT status, question FROM flows WHERE id = ?", p["ref"])
    if not r or r["status"] != "review":
        return True, "It isn't waiting for you any more."
    return False, f"Your research team is still waiting for your OK: {_clip(r['question'], 120)}"


def check_ticket(c, p, now):
    r = _row(c, "SELECT title, state, archived FROM factory_tickets WHERE id = ?", p["ref"])
    if not r or r["archived"] or r["state"] not in ("needs_you", "ready", "spec_check", "plan_check"):
        return True, "It isn't waiting on you any more."
    return False, f"The Factory ticket {_clip(r['title'], 100)} is still waiting on you."


def check_note(c, p, now):
    """A check-in with no rule behind it (from Hari or the assistant): it always comes up when it's due."""
    return False, p["why"] or p["title"]


CHECKS = {"ahead": check_ahead, "deadline": check_deadline, "turnin": check_turnin, "flow": check_flow, "ticket": check_ticket, "note": check_note}


# ---------------- making them ----------------

def add(c, at, check_kind, title, why="", ref="", made_by="coco", repeat="", key=None, now=None):
    """-> the new id, or None when that key already has a pulse."""
    now = now or time.time()
    if check_kind not in CHECKS:
        raise PulseError("Unknown kind of check")
    if repeat not in REPEATS:
        raise PulseError("Repeat is daily, weekly or nothing")
    if not _clip(title, 160):
        raise PulseError("Say what to check")
    if c.execute("SELECT COUNT(*) FROM pulses WHERE status = 'waiting'").fetchone()[0] >= MAX_WAITING:
        raise PulseError("There are too many check-ins waiting. Cancel some first.")
    cur = c.execute("INSERT OR IGNORE INTO pulses (at, check_kind, ref, title, why, made_by, repeat, key, created) VALUES (?,?,?,?,?,?,?,?,?)",
                    (float(at), check_kind, str(ref or ""), _clip(title, 160), _clip(why, 400), made_by if made_by in ("coco", "hari") else "coco", repeat, key, now))
    return cur.lastrowid if cur.rowcount else None


def scan(c, now=None, lead=LEAD_DAYS):
    """Coco's own check-ins, made from what happened. Each thing gets one pulse (by its key). -> how many new."""
    now = now or time.time()
    new = 0
    def put(at, kind, title, why, ref, key):
        nonlocal new
        if add(c, max(at, now), kind, title, why, ref, "coco", "", key, now):
            new += 1
    for r in _rows(c, "SELECT id, title, finished FROM ahead_items WHERE status = 'ready' AND opened IS NULL AND finished IS NOT NULL"):
        put(r["finished"] + 2 * DAY, "ahead", f"Did you look at: {r['title']}?", "Coco prepared it and it hasn't been opened.", r["id"], f"ahead:{r['id']}")
    for r in _rows(c, "SELECT id, project, title, due FROM deadlines WHERE done IS NULL AND due BETWEEN ? AND ?", now, now + 14 * DAY):
        put(r["due"] - lead * DAY, "deadline", f"Started on {r['title']}?", f"It's due {when_words(r['due'], now)}.", r["id"], f"deadline:{r['id']}")
    for r in _rows(c, "SELECT id, title, created FROM submits WHERE status = 'failed'"):
        put(now + 3600, "turnin", f"The turn-in for {r['title']} failed", "A failed turn-in is easy to forget.", r["id"], f"submit:{r['id']}")
    for r in _rows(c, "SELECT id, question, updated FROM flows WHERE status = 'review'"):
        put((r["updated"] or now) + DAY, "flow", "A research flow is waiting for your OK", _clip(r["question"], 200), r["id"], f"flow:{r['id']}")
    for r in _rows(c, "SELECT id, title, updated FROM factory_tickets WHERE archived IS NULL AND state IN ('needs_you', 'ready', 'spec_check', 'plan_check')"):
        put((r["updated"] or now) + DAY, "ticket", f"Factory ticket waiting on you: {_clip(r['title'], 100)}", "Tickets stall until you look.", r["id"], f"ticket:{r['id']}")
    return new


# ---------------- going off ----------------

def fire(c, now=None, quiet=False):
    """Run every pulse that's due. -> {"closed": [...], "raised": [...]}"""
    import watcher
    now = now or time.time()
    out = {"closed": [], "raised": []}
    if quiet:
        return out
    for p in [dict(r) for r in c.execute("SELECT * FROM pulses WHERE status = 'waiting' AND at <= ? ORDER BY at LIMIT 20", (now,))]:
        try:
            done, words = CHECKS[p["check_kind"]](c, p, now)
        except Exception as e:                       # a broken check never takes the loop down
            done, words = False, f"Coco couldn't check this one ({type(e).__name__})."
        if done:
            c.execute("UPDATE pulses SET status = 'closed', result = ?, fired = ? WHERE id = ?", (_clip(words, 300), now, p["id"]))
            watcher.log(c, "coco", f"Check-in closed by itself: {p['title']}", words, now=now)
            out["closed"].append(p["id"])
            continue
        watcher.raise_alert(c, {"key": f"pulse:{p['id']}:{int(p['at'])}", "kind": "pulse", "level": "heads", "title": p["title"],
                                "body": _clip(words + (f" Why Coco checked: {p['why']}" if p["why"] and p["why"] != words else ""), 400),
                                "act": {"cmd": "due", "label": "Show what's due"} if p["check_kind"] == "deadline" else {}}, "coco", now)
        step = REPEATS.get(p["repeat"] or "", 0)
        if step:
            c.execute("UPDATE pulses SET at = ?, result = ?, fired = ? WHERE id = ?", (max(p["at"] + step, now + 60), _clip(words, 300), now, p["id"]))
        else:
            c.execute("UPDATE pulses SET status = 'raised', result = ?, fired = ? WHERE id = ?", (_clip(words, 300), now, p["id"]))
        out["raised"].append(p["id"])
    return out


def listing(c, now=None):
    now = now or time.time()
    rows = [dict(r) for r in c.execute("SELECT * FROM pulses WHERE status = 'waiting' OR fired > ? ORDER BY (status = 'waiting') DESC, at LIMIT 120", (now - 7 * DAY,))]
    for r in rows:
        r["when"] = when_words(r["at"], now)
    return rows


def cancel(c, pid):
    if not c.execute("UPDATE pulses SET status = 'cancelled', fired = ? WHERE id = ? AND status = 'waiting'", (time.time(), int(pid))).rowcount:
        raise PulseError("That check-in isn't waiting any more")


def snooze(c, pid, hours=24, now=None):
    now = now or time.time()
    hours = max(1, min(int(hours or 24), 24 * 14))
    if not c.execute("UPDATE pulses SET at = ?, status = 'waiting' WHERE id = ? AND status IN ('waiting', 'raised')", (now + hours * 3600, int(pid))).rowcount:
        raise PulseError("That check-in is gone")


def parse_when(text, now=None):
    """'Thursday', 'tomorrow at 5pm', 'in 2 days', '2026-11-27 16:00' -> a time. Uses the assistant's own parser."""
    import assistant
    try:
        at = assistant.any_due(str(text or ""), now=now, default_hour=16)
    except Exception:
        at = None
    if not at:
        raise PulseError("Say when, like 'Thursday' or 'tomorrow at 5pm'")
    return float(at)


# ---------------- the assistant's tool ----------------

TOOL = {"type": "function", "function": {"name": "schedule_checkin", "description":
        "When you tell the user you'll check on something later ('I'll check Thursday'), call this so it really happens. "
        "when is plain words or a date: 'Thursday', 'tomorrow at 5pm', '2026-11-27 16:00'. what is the thing to check; why is one sentence. "
        "At that time the hub checks whether it's still open and raises a reminder if it is. It never sends anything.",
        "parameters": {"type": "object", "properties": {"when": {"type": "string"}, "what": {"type": "string"}, "why": {"type": "string"}},
                       "required": ["when", "what"]}}}


def from_assistant(c, args, state=None, now=None):
    """schedule_checkin(when, what, why): put a check-in on the list. A 'what' that names an open deadline is checked
    against that deadline (so it closes by itself once the work is started or done)."""
    now = now or time.time()
    at = parse_when(args.get("when"), now)
    what = _clip(args.get("what"), 160)
    if not what:
        raise PulseError("Say what to check")
    kind, ref = "note", ""
    low = what.lower()
    for r in _rows(c, "SELECT id, title FROM deadlines WHERE done IS NULL AND due > ?", now):
        if r["title"] and r["title"].lower() in low:
            kind, ref = "deadline", r["id"]
            break
    pid = add(c, at, kind, what, _clip(args.get("why"), 400), ref, "coco", "", None, now)
    if state is not None:
        state.setdefault("did", []).append(f"put a check-in on the list for {when_words(at, now)}: {what[:80]}")
    return {"check_in_set_for": when_words(at, now), "id": pid}


# ---------------- routes and the loop ----------------

def _err(fn):
    async def wrapped(request):
        try:
            return web.json_response(await fn(request))
        except PulseError as e:
            return web.json_response({"error": str(e)}, status=400)
    return wrapped


async def _body(request):
    return await request.json() if request.can_read_body else {}


async def api_list(request):
    with request.app["db"]() as c:
        return {"pulses": listing(c)}


async def api_add(request):
    b = await _body(request)
    with request.app["db"]() as c:
        at = parse_when(b.get("when"))
        add(c, at, "note", b.get("what"), b.get("why") or "", "", "hari", str(b.get("repeat") or ""))
        return {"pulses": listing(c)}


async def api_cancel(request):
    b = await _body(request)
    with request.app["db"]() as c:
        cancel(c, b.get("id"))
        return {"pulses": listing(c)}


async def api_snooze(request):
    b = await _body(request)
    with request.app["db"]() as c:
        snooze(c, b.get("id"), b.get("hours") or 24)
        return {"pulses": listing(c)}


def _quiet(cfg, now):
    try:
        import watcher
        return watcher.quiet(cfg, now)
    except Exception:
        h = datetime.datetime.fromtimestamp(now).hour
        return h < 7 or h >= 22


def tick(app, now=None):
    now = now or time.time()
    with app["db"]() as c:
        new = scan(c, now)
        return {"new": new, **fire(c, now, quiet=_quiet(app["cfg"], now))}


async def loop(app):
    await asyncio.sleep(float(app["cfg"].get("pulses_start", 60)))
    while True:
        try:
            tick(app)
        except Exception as e:
            print(f"[pulses] problem: {type(e).__name__}: {e}")
        await asyncio.sleep(float(app["cfg"].get("pulses_tick", 300)))


async def _start(app):
    app["pulses_loop"] = asyncio.create_task(loop(app))


async def _stop(app):
    t = app.get("pulses_loop")
    if t:
        t.cancel()


def setup(app, db):
    with db() as c:
        init(c)
    try:
        import watcher
        watcher.KIND_WORDS.setdefault("pulse", "Coco's check-ins")
    except Exception:
        pass
    p = "/api/pulses"
    app.add_routes([web.get(p, _err(api_list)), web.post(p, _err(api_add)), web.post(p + "/cancel", _err(api_cancel)), web.post(p + "/snooze", _err(api_snooze))])
    app.on_startup.append(_start)
    app.on_cleanup.append(_stop)
