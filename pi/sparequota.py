"""Spare allowance: use what is left of a subscription (Claude, Codex, Gemini on the PC) just before it resets.

A plan's allowance comes back at a set time. Whatever wasn't used by then is gone. So in the last 90 minutes before the
reset, the hub spends a few asks on jobs that were waiting:
  - your night list: things you queued ("turn my chem notes into a one page review"), each saved as a note in its class;
  - a study guide for a test in the next 7 days that has no guide yet.

What it can't do: the plans don't tell anyone how much is left, so the hub can't measure "leftover". The rule is the
honest version of it: you say when each plan resets and how many asks it may spend a night, it never spends more, it
skips a plan that already hit its limit, and it stops the moment a plan says it is at its limit.

Office things are never sent: these are online brains.

Real allowance: when Claude Code's status line runs tools/claude_statusline.py on the PC, the hub knows the plan's
5-hour and 7-day % used and when each resets; for Codex it reads the same numbers from Codex's own session logs
(GET /api/ai-limits). Then that brain's reset time comes from
there instead of the hand-entered one, and it only spends when there is something spare: the 5-hour window is under
SPARE_UNDER % and the week is under WEEK_KEEP % (spending a 5-hour leftover also uses up the week). It still spends
at most the plan's asks, once per DAY_GAP. With no snapshot, or an old one, the hand-entered time is used as before.
"""
import asyncio
import datetime
import json
import re
import time

from aiohttp import web

import assistant
import brainhealth
import study
import watcher

LEAD = 90 * 60            # how long before the reset the hub may start
MAX_ASKS = 10
EVERY = 600               # how often the loop looks
DAY = 86400

PLAN_ENGINES = {"cli:claude": "claude", "cli:codex": "codex"}   # brains whose real allowance the PC can see
SPARE_UNDER = 80             # % of the 5-hour window: at or above it there's nothing spare to spend
WEEK_KEEP = 90               # % of the week: at or above it, the rest of the week is kept for Hari
DAY_GAP = 20 * 3600          # with real 5-hour resets, still spend the plan's asks at most once a night
LIMITS_EVERY = 300           # how often the snapshot is fetched from the hub
LENGTH = {"five_hour": 5 * 3600, "seven_day": 7 * 86400}


def _length(name):
    """Seconds in a window: five_hour, seven_day, or window_<minutes> (Codex can have e.g. a 30-day window)."""
    if name in LENGTH:
        return LENGTH[name]
    if name.startswith("window_") and name[7:].isdigit():
        return int(name[7:]) * 60
    return None


def _label(name):
    if name == "seven_day":
        return "week"
    n = _length(name) or 0
    return f"{n / 86400:g}-day window" if n >= 86400 else f"{n / 3600:g}-hour window"
_limits = {"at": 0.0, "data": None}


class SpareError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS spare_set (engine TEXT PRIMARY KEY, is_on INTEGER, resets TEXT, asks INTEGER, ran_for REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS spare_jobs (id INTEGER PRIMARY KEY, project TEXT, ask TEXT, state TEXT, said TEXT, made_by TEXT, note_id INTEGER, created REAL, done_at REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS spare_runs (id INTEGER PRIMARY KEY, at REAL, engine TEXT, did TEXT, missed TEXT)")


def parse_clock(value):
    """'05:00' or '5:00' -> (5, 0). Blank -> None. Anything else raises SpareError."""
    s = str(value or "").strip()
    if not s:
        return None
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", s)
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise SpareError("Write the reset time like 05:00")
    return int(m.group(1)), int(m.group(2))


def next_reset(resets, now=None):
    """The next time the plan resets, as a timestamp, or None if no time is set."""
    now = now or time.time()
    try:
        hm = parse_clock(resets)
    except SpareError:
        return None
    if not hm:
        return None
    d = datetime.datetime.fromtimestamp(now)
    at = d.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
    if at.timestamp() <= now:
        at += datetime.timedelta(days=1)
    return at.timestamp()


def _pct(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def plan_windows(now=None, data=None, tool="claude"):
    """One tool's current windows from the last answer the hub gave: {"five_hour": {"used", "resets_at"}, ...}.
    tool is "claude" (status line snapshot) or "codex" (its session logs). A window counts only while its reset is
    still ahead and the hub hasn't marked it stale. {} when there's nothing (the old hand-entered way)."""
    now = now or time.time()
    data = _limits["data"] if data is None else data
    if isinstance(data, dict) and "ok" in data and tool == "claude":
        pass                                            # an old hub's /api/claude-limits answer
    elif isinstance(data, dict):
        data = data.get(tool)
    if not isinstance(data, dict) or not data.get("ok"):
        return {}
    out = {}
    for name, w in (data.get("windows") or {}).items():
        length = _length(name)
        if not length or not isinstance(w, dict) or w.get("stale"):
            continue
        used, resets = _pct(w.get("used")), _pct(w.get("resets_at"))
        if used is not None and resets and now < resets <= now + length + 60:
            out[name] = {"used": used, "resets_at": resets}
    return out


def plan_hold(windows, ran_for, reset):
    """Why the real allowance says not to spend now, or "" when it's fine."""
    five = windows.get("five_hour")
    if five and five["used"] >= SPARE_UNDER:
        return f"Nothing spare: the 5-hour allowance is {five['used']:g}% used"
    for name, w in sorted(windows.items(), key=lambda x: -(_length(x[0]) or 0)):
        if name != "five_hour" and w["used"] >= 100:
            return f"At its plan limit: the {_label(name)} is used up"
        if name != "five_hour" and w["used"] >= WEEK_KEEP:
            return f"Keeping the rest of the {_label(name)}: it's {w['used']:g}% used"
    if ran_for and reset and reset - ran_for < DAY_GAP:
        return "Already used spare allowance tonight"
    return ""


async def refresh_limits(app, force=False):
    """Fetch Claude's and Codex's allowance from the hub (GET /api/ai-limits; an older hub only has
    /api/claude-limits), at most every LIMITS_EVERY seconds. The PC being off just leaves the last answer in place;
    its windows lapse on their own once they reset."""
    if not force and time.time() - _limits["at"] < LIMITS_EVERY:
        return _limits["data"]
    _limits["at"] = time.time()
    try:
        got = await app["hub_call"](app, "GET", "/api/ai-limits", timeout=10)
    except Exception:
        try:
            got = {"claude": await app["hub_call"](app, "GET", "/api/claude-limits", timeout=10)}
        except Exception:
            return _limits["data"]
    if isinstance(got, dict):
        _limits["data"] = got
    return _limits["data"]


def settings(c, now=None):
    now = now or time.time()
    rows = {r["engine"]: dict(r) for r in c.execute("SELECT * FROM spare_set")}
    out = []
    for engine in brainhealth.DEFAULT_ORDER:
        r = rows.get(engine, {})
        reset, source, hold, plan = next_reset(r.get("resets"), now), "hand", "", None
        if engine in PLAN_ENGINES:
            windows = plan_windows(now, tool=PLAN_ENGINES[engine])
            if windows.get("five_hour"):
                reset, source = windows["five_hour"]["resets_at"], "plan"
            if windows:         # with only the week known, the hand time stays, but a nearly used week still holds
                hold = plan_hold(windows, r.get("ran_for"), reset)
                plan = {k: {"used": v["used"], "resets_at": v["resets_at"]} for k, v in windows.items()}
        bad = brainhealth.out(c, engine, now)
        out.append({"engine": engine, "name": brainhealth.name(engine), "on": bool(r.get("is_on")), "resets": r.get("resets") or "", "asks": int(r.get("asks") or 3),
                    "next_reset": reset, "starts": reset - LEAD if reset else None, "ran_for": r.get("ran_for"),
                    "state": brainhealth.LABEL.get(bad["state"], "Ready") if bad else "Ready", "why": brainhealth.why(bad, now) if bad else "",
                    "source": source, "hold": hold, "plan": plan})
    return out


def save(c, engine, on=None, resets=None, asks=None):
    if engine not in brainhealth.DEFAULT_ORDER:
        raise SpareError("There is no brain called that")
    r = c.execute("SELECT * FROM spare_set WHERE engine = ?", (engine,)).fetchone()
    cur = dict(r) if r else {"is_on": 0, "resets": "", "asks": 3, "ran_for": None}
    if resets is not None:
        hm = parse_clock(resets)
        cur["resets"] = f"{hm[0]:02d}:{hm[1]:02d}" if hm else ""
    if asks is not None:
        try:
            cur["asks"] = max(1, min(int(asks), MAX_ASKS))
        except (TypeError, ValueError):
            raise SpareError("Asks is a number from 1 to 10")
    if on is not None:
        cur["is_on"] = 1 if on else 0
    if cur["is_on"] and not cur["resets"]:
        raise SpareError("Set the time this plan resets first")
    c.execute("INSERT OR REPLACE INTO spare_set (engine, is_on, resets, asks, ran_for) VALUES (?,?,?,?,?)", (engine, cur["is_on"], cur["resets"], cur["asks"], cur["ran_for"]))


def add_job(c, project, ask, now=None):
    ask, project = " ".join(str(ask or "").split())[:600], (str(project or "").strip() or "General")[:80]
    if len(ask) < 4:
        raise SpareError("Say what the job is")
    if project in assistant.office_projects(c):
        raise SpareError("Office things are never sent to an online brain, so this can't go on the night list")
    if c.execute("SELECT COUNT(*) FROM spare_jobs WHERE state = 'waiting'").fetchone()[0] >= 30:
        raise SpareError("The night list is full. Remove one first.")
    return c.execute("INSERT INTO spare_jobs (project, ask, state, said, created) VALUES (?,?,'waiting','',?)", (project, ask, now or time.time())).lastrowid


def jobs(c):
    rows = [dict(r) for r in c.execute("SELECT * FROM spare_jobs ORDER BY (state = 'waiting') DESC, COALESCE(done_at, created) DESC LIMIT 40")]
    return [r for r in rows if r["state"] == "waiting"] + [r for r in rows if r["state"] != "waiting"][:12]


def guide_jobs(c, now=None):
    """Tests in the next 7 days, in a class that has notes and no study guide from the last week."""
    now = now or time.time()
    office, out, seen = assistant.office_projects(c), [], set()
    for x in assistant.due_list(c, 7, now=now):
        p = x.get("project")
        if x.get("late") or not p or p in office or p in seen or not (x.get("kind") in ("exam", "quiz", "test") or watcher.TEST_RE.search(x["title"])):
            continue
        seen.add(p)
        if c.execute("SELECT 1 FROM study_items WHERE project = ? AND kind = 'guide' AND created > ?", (p, now - 7 * DAY)).fetchone():
            continue
        if study.gather(c, p, 2000):
            out.append({"project": p, "topic": x["title"]})
    return out


def due(c, now=None):
    """The brains whose reset is close enough to start, that are on, fine to ask, and haven't run for this reset yet."""
    now = now or time.time()
    return [s for s in settings(c, now) if s["on"] and s["next_reset"] and now >= s["starts"] and s["ran_for"] != s["next_reset"] and s["state"] == "Ready"
            and not s["hold"]]


def job_prompt(c, job):
    sources = study.gather(c, job["project"], study.LOGIN_BUDGET) if job["project"] != "General" else []
    material = study.block(sources)
    return ("You are helping a high school student. Do this job and reply with only the finished result, in plain text with short headings. "
            "Use only what is in the notes below for facts about the class. If the notes don't cover it, say what is missing instead of guessing.\n\n"
            f"The job: {job['ask']}\n\n" + (f"Notes from {job['project']}:\n{material}" if material else "(There are no saved notes for this one.)"))


async def _ask(app, engine, prompt):
    got = await app["hub_call"](app, "POST", "/api/brains/ask", {"brain": engine, "prompt": prompt}, timeout=420)
    text = (got.get("text") or "").strip()
    if not text:
        raise SpareError("it sent back nothing")
    return text


async def run_engine(app, engine, asks, now=None, reset=None):
    """Spend up to `asks` asks of one brain on the waiting jobs. -> {"did": [...], "missed": [...]}"""
    db, now = app["db"], now or time.time()
    name, did, missed, left = brainhealth.name(engine), [], [], int(asks)
    with db() as c:
        if reset:
            c.execute("UPDATE spare_set SET ran_for = ? WHERE engine = ?", (reset, engine))      # marked first: a crash can't make it spend twice
        queue = [dict(r) for r in c.execute("SELECT * FROM spare_jobs WHERE state = 'waiting' ORDER BY id")]
        guides = guide_jobs(c, now)
        office = assistant.office_projects(c)
    work = [("job", j) for j in queue] + [("guide", g) for g in guides]
    for what, j in work:
        if left <= 0:
            break
        if j["project"] in office:                      # it became an office project after it was queued
            if what == "job":
                with db() as c:
                    c.execute("UPDATE spare_jobs SET state = 'skipped', said = ?, done_at = ? WHERE id = ?", ("Office things are never sent to an online brain.", now, j["id"]))
            continue
        try:
            with db() as c:
                if what == "job":
                    prompt = job_prompt(c, j)
                else:
                    ins, material = study.prompt("guide", j["project"], study.gather(c, j["project"], study.LOGIN_BUDGET), j["topic"])
                    prompt = ins + "\n\n" + material
            left -= 1
            text = await _ask(app, engine, prompt)
            nid = None
            if what == "job" and app.get("add_note"):           # add_note opens its own connection, so it runs before ours
                nid = app["add_note"](j["project"], "note", f"{j['ask']}\n\n{text}\n\n(Written overnight by {name} with spare allowance.)")
            with db() as c:
                brainhealth.mark_ok(c, engine)
                if what == "job":
                    c.execute("UPDATE spare_jobs SET state = 'done', said = ?, made_by = ?, note_id = ?, done_at = ? WHERE id = ?", (text[:400], name, nid, now, j["id"]))
                    did.append(f"{j['ask'][:70]} ({j['project']})")
                else:
                    iid = study.save_item(c, j["project"], "guide", study.parse("guide", text), name, j["topic"])
                    watcher.log(c, "night", f"Made a study guide for {j['topic']}", j["project"], undo={"t": "cards", "id": iid}, now=now)
                    did.append(f"a study guide for {j['topic']}")
        except Exception as e:                          # the PC is off, the brain is at its limit, or the reply was unusable
            err = str(e)[:200] or type(e).__name__
            with db() as c:
                state = brainhealth.mark_bad(c, engine, err, now)
            missed.append(f"{(j.get('ask') or j.get('topic'))[:70]} ({err})")
            if state or "isn't answering" in err or "token" in err.lower():
                missed.append(f"stopped: {name} can't be asked right now" if state != "limit" else f"stopped: {name} is at its limit, so there was nothing spare")
                break
    with db() as c:
        c.execute("INSERT INTO spare_runs (at, engine, did, missed) VALUES (?,?,?,?)", (now, engine, json.dumps(did), json.dumps(missed)))
        c.execute("DELETE FROM spare_runs WHERE id NOT IN (SELECT id FROM spare_runs ORDER BY id DESC LIMIT 30)")
        if did:
            watcher.log(c, "night", f"Spare allowance ({name}): " + ", ".join(did)[:300], ("Skipped: " + "; ".join(missed))[:300] if missed else "", now=now)
    return {"did": did, "missed": missed}


async def run(app, now=None):
    now = now or time.time()
    with app["db"]() as c:
        todo = due(c, now)
    return [{"engine": s["engine"], **(await run_engine(app, s["engine"], s["asks"], now, s["next_reset"]))} for s in todo]


def view(c, now=None):
    runs = [{"at": r["at"], "name": brainhealth.name(r["engine"]), "did": json.loads(r["did"] or "[]"), "missed": json.loads(r["missed"] or "[]")}
            for r in c.execute("SELECT * FROM spare_runs ORDER BY id DESC LIMIT 8")]
    return {"brains": settings(c, now), "jobs": jobs(c), "guides": guide_jobs(c, now), "runs": runs, "lead_minutes": LEAD // 60, "now": now or time.time()}


# ---------------- routes ----------------

async def _body(request):
    try:
        b = await request.json()
    except Exception:
        b = {}
    return b if isinstance(b, dict) else {}


def _answer(request, fn):
    try:
        with request.app["db"]() as c:
            fn(c)
            return web.json_response(view(c))
    except SpareError as e:
        return web.json_response({"error": str(e)}, status=400)


async def api_view(request):
    await refresh_limits(request.app)
    with request.app["db"]() as c:
        return web.json_response(view(c))


async def api_set(request):
    b = await _body(request)
    return _answer(request, lambda c: save(c, b.get("engine"), b.get("on"), b.get("resets"), b.get("asks")))


async def api_add(request):
    b = await _body(request)
    return _answer(request, lambda c: add_job(c, b.get("project"), b.get("ask")))


async def api_remove(request):
    return _answer(request, lambda c: c.execute("DELETE FROM spare_jobs WHERE id = ?", (int(request.match_info["id"]),)))


async def api_run(request):
    """Run now for one brain, whatever the time. It still spends no more than its asks."""
    b = await _body(request)
    await refresh_limits(request.app)
    with request.app["db"]() as c:
        s = next((x for x in settings(c) if x["engine"] == b.get("engine")), None)
    if not s:
        return web.json_response({"error": "There is no brain called that"}, status=400)
    if s["state"] != "Ready":
        return web.json_response({"error": f"{s['name']} can't be asked right now: {s['why'] or s['state']}"}, status=400)
    out = await run_engine(request.app, s["engine"], s["asks"])
    with request.app["db"]() as c:
        return web.json_response({**view(c), "ran": out})


async def loop(app):
    await asyncio.sleep(float(app["cfg"].get("spare_start", 180)))
    while True:
        try:
            await refresh_limits(app)
            await run(app)
        except Exception as e:
            print(f"[spare] problem: {type(e).__name__}: {e}")
        await asyncio.sleep(EVERY)


async def _start(app):
    app["spare_loop"] = asyncio.create_task(loop(app))


async def _stop(app):
    t = app.get("spare_loop")
    if t:
        t.cancel()


def setup(app, db, add_note=None):
    with db() as c:
        init(c)
    app["add_note"] = add_note
    app.add_routes([
        web.get("/api/spare", api_view),
        web.post("/api/spare/set", api_set),
        web.post("/api/spare/jobs", api_add),
        web.post("/api/spare/jobs/{id}/delete", api_remove),
        web.post("/api/spare/run", api_run),
    ])
    app.on_startup.append(_start)
    app.on_cleanup.append(_stop)
