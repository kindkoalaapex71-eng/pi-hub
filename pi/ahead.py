"""Ready for you: Coco does the prep work before Hari asks for it (the "sleep-time" idea from the ProAct paper and
letta-code, written from scratch here).

When the hub is idle (nobody has used it for a while, or it's night) a planner made of PLAIN RULES looks over what is
saved and lists jobs worth doing, each with a reason and a due time:
  study_guide  a quiz or test within 2 days and no study guide made this week  -> a study guide with practice questions
  outline      a piece of work due within 3 days and no outline yet             -> an outline and first-draft notes
  brief        a research project with notes but no brief                       -> a short brief
  next_steps   a research project that hasn't moved in 2 weeks                  -> suggested next steps from its notes
  morning      tonight, tomorrow's morning page worked out ahead                (no brain)
  week         Saturday evening / Sunday, the weekly review worked out ahead    (no brain)
  mistakes     3 or more mistakes due in one class                              -> a review set (no brain)
Each kind is one small registered pair of functions (find, make), so more are easy to add.

A worker runs queued jobs one at a time in the background. It never holds a lock or a database connection while a
brain answers. Jobs that need the PC's brain wait while the PC is off; the rest run on the Pi. A brain failure marks
the job failed with a plain reason and it is tried again later (15 min, then an hour), 3 tries at most.

Every finished item lands in the tray with what it is, why Coco made it, what it was built from and when, and four
buttons: Open, Use it (files it where it belongs, with an Undo), Not this time, Never do this kind.
A brain draft is checked against the notes it was built from (claimaudit.verify); unsupported claims are flagged,
never hidden. A draft is only made from saved material: with nothing to build from, nothing is prepared.

Nothing here sends, posts, submits or emails anything. Office notes never go to an online brain.
"""

import asyncio
import datetime
import json
import re
import time

from aiohttp import web

DAY = 86400
MAX_TRIES = 3
BACKOFF = (15 * 60, 60 * 60)                 # wait after the 1st and 2nd failed try
STUCK = 20 * 60                              # a job "working" this long was cut off (the app restarted): try again
SHOW = ("ready", "failed")
DONE = ("used", "dismissed", "skipped", "gave_up")
TEST_RE = re.compile(r"\b(test|exam|quiz|midterm|final)\b", re.I)
WORK_RE = re.compile(r"\b(essay|paper|project|lab|report|presentation|speech|poster|draft|write|writing|research|proposal)\b", re.I)
SOURCE_KINDS = ("source", "note", "photo", "email", "voice", "link", "reply", "agent")      # the same list study.py reads
DEFAULTS = {"on": True, "night_start": 22, "night_end": 6, "idle_min": 20, "max_day": 8, "max_night": 5,
            "brain_calls_day": 3, "brain": "cli:claude", "kinds": {}, "floor": 0.2, "floor_after": 6}
CLAIMS = ("\n\nAfter the draft, on its own line, write CLAIMS_JSON: and then JSON only, in this shape: "
          '{"claims":[{"claim":"one fact the draft states","verdict":"supported","quote":"the exact words from a source","source":"S1"}]} '
          "with up to 8 of the draft's key facts. Copy each quote word for word; if a fact has no quote, use verdict unsupported.")

KINDS = {}


class AheadError(Exception):
    pass


class Skip(Exception):
    """Nothing to build from any more: the job is skipped, not failed."""


def job_kind(name, label, brain, where=""):
    """Register a kind's planner rule. Its maker is added with @maker(name)."""
    def wrap(find):
        KINDS[name] = {"name": name, "label": label, "brain": brain, "where": where, "find": find, "make": None}
        return find
    return wrap


def maker(name):
    def wrap(fn):
        KINDS[name]["make"] = fn
        return fn
    return wrap


def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS ahead_items (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, key TEXT UNIQUE NOT NULL,
                 title TEXT NOT NULL, why TEXT DEFAULT '', project TEXT DEFAULT '', due REAL, ref TEXT DEFAULT '{}',
                 status TEXT DEFAULT 'queued', tries INTEGER DEFAULT 0, next_try REAL DEFAULT 0, error TEXT DEFAULT '',
                 content TEXT DEFAULT '', used TEXT DEFAULT '[]', audit TEXT DEFAULT '{}', made_by TEXT DEFAULT '',
                 filed TEXT DEFAULT '', created REAL, started REAL, finished REAL, opened REAL, answered REAL)""")
    c.execute("CREATE INDEX IF NOT EXISTS ahead_items_status ON ahead_items (status, next_try)")
    c.execute("CREATE TABLE IF NOT EXISTS ahead_runs (id INTEGER PRIMARY KEY, ts REAL, kind TEXT, item_id INTEGER, brain INTEGER, ok INTEGER)")
    c.execute("CREATE TABLE IF NOT EXISTS ahead_never (kind TEXT PRIMARY KEY, at REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS ahead_stats (kind TEXT PRIMARY KEY, used INTEGER DEFAULT 0, dismissed INTEGER DEFAULT 0)")
    c.execute("CREATE TABLE IF NOT EXISTS ahead_settings (key TEXT PRIMARY KEY, value TEXT)")


# ---------------- small helpers ----------------

def _clip(text, n):
    return " ".join(str(text or "").split())[:n]


def _has(c, table):
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?", (table,)).fetchone())


def _count(c, sql, *args):
    try:
        return c.execute(sql, args).fetchone()[0] or 0
    except Exception:                                 # a table another part of the hub hasn't made yet
        return 0


def _day_words(ts, now):
    d, today = datetime.date.fromtimestamp(ts), datetime.date.fromtimestamp(now)
    if d == today:
        return "today"
    if d == today + datetime.timedelta(days=1):
        return "tomorrow"
    return datetime.datetime.fromtimestamp(ts).strftime("on %A")


def office(c):
    """Kind Koalas office projects: their notes never go to an online brain (the same rule as Lookout)."""
    try:
        return {r[0] for r in c.execute("SELECT DISTINCT project FROM mystuff WHERE place = 'office'")}
    except Exception:
        return set()


def online(engine):
    return str(engine or "") != "local"


def sources(c, project, budget=12000):
    """The project's own saved material, numbered S1, S2..., newest first (the same rows study.py reads)."""
    marks = ",".join("?" * len(SOURCE_KINDS))
    try:
        rows = c.execute(f"SELECT id, kind, text FROM notes WHERE project = ? AND kind IN ({marks}) ORDER BY (kind = 'source') DESC, created DESC LIMIT 40",
                         (project, *SOURCE_KINDS)).fetchall()
    except Exception:
        return []
    out, used = [], 0
    for r in rows:
        room = budget - used
        if room < 200:
            break
        text = re.sub(r"\n{3,}", "\n\n", str(r["text"] or "").strip())[:min(room, max(1500, budget // 3))]
        if len(text) < 20:
            continue
        out.append({"n": len(out) + 1, "id": r["id"], "kind": r["kind"], "text": text})
        used += len(text)
    return out


def _source_count(c, project):
    marks = ",".join("?" * len(SOURCE_KINDS))
    return _count(c, f"SELECT COUNT(*) FROM notes WHERE project = ? AND kind IN ({marks}) AND LENGTH(text) >= 20", project, *SOURCE_KINDS)


# ---------------- settings ----------------

def settings(c):
    s = json.loads(json.dumps(DEFAULTS))
    for r in c.execute("SELECT key, value FROM ahead_settings"):
        try:
            s[r["key"]] = json.loads(r["value"])
        except ValueError:
            pass
    return s


def save_settings(c, changes):
    """Only known keys, each kept in a sensible range."""
    ints = {"night_start": (0, 23), "night_end": (0, 23), "idle_min": (5, 240), "max_day": (0, 30), "max_night": (0, 30), "brain_calls_day": (0, 20), "floor_after": (2, 50)}
    for k, v in (changes or {}).items():
        if k == "on":
            v = v is not False
        elif k in ints:
            try:
                v = max(ints[k][0], min(ints[k][1], int(v)))
            except (TypeError, ValueError):
                continue
        elif k == "floor":
            try:
                v = max(0.0, min(0.9, float(v)))
            except (TypeError, ValueError):
                continue
        elif k == "brain":
            v = str(v) if str(v) in ("local", "cli:claude", "cli:gemini", "cli:codex") else DEFAULTS["brain"]
        elif k == "kinds":
            v = {n: x is not False for n, x in (v or {}).items() if n in KINDS}
            v = {**settings(c)["kinds"], **v}
        else:
            continue
        c.execute("INSERT OR REPLACE INTO ahead_settings (key, value) VALUES (?, ?)", (k, json.dumps(v)))
    return settings(c)


def kind_on(s, name):
    return s["kinds"].get(name, True) is not False


def at_night(s, now):
    h = datetime.datetime.fromtimestamp(now).hour
    a, b = int(s["night_start"]), int(s["night_end"])
    return (a <= h or h < b) if a > b else (a <= h < b)


def last_activity(c):
    """When Hari last used the hub: a screen tap (patterns), a question to the assistant, or something he did in Lookout."""
    seen = [0]
    for sql in ("SELECT MAX(ts) FROM activity", "SELECT MAX(ts) FROM assistant_log", "SELECT MAX(ts) FROM hub_log WHERE who = 'you'"):
        seen.append(_count(c, sql))
    return max(seen)


def idle(c, s, now):
    return at_night(s, now) or now - last_activity(c) >= int(s["idle_min"]) * 60


# ---------------- what Hari thinks of each kind ----------------

def stats(c):
    return {r["kind"]: {"used": r["used"], "dismissed": r["dismissed"]} for r in c.execute("SELECT * FROM ahead_stats")}


def count_answer(c, kind, used):
    c.execute("INSERT OR IGNORE INTO ahead_stats (kind) VALUES (?)", (kind,))
    c.execute(f"UPDATE ahead_stats SET {'used' if used else 'dismissed'} = {'used' if used else 'dismissed'} + 1 WHERE kind = ?", (kind,))


def resting(c, s):
    """Kinds Hari rarely uses: after enough answers, fewer than `floor` of them were used. The planner skips them."""
    out = {}
    for k, v in stats(c).items():
        n = v["used"] + v["dismissed"]
        if n >= int(s["floor_after"]) and v["used"] / n < float(s["floor"]):
            out[k] = f"You used {v['used']} of the last {n}, so Coco stopped making these. Switch it back on to try again."
    return out


def never(c):
    return {r["kind"] for r in c.execute("SELECT kind FROM ahead_never")}


# ---------------- the planner: plain rules over what is saved ----------------

def _deadlines(c, now, days):
    try:
        return [dict(r) for r in c.execute("SELECT id, project, title, kind, due FROM deadlines WHERE done IS NULL AND due BETWEEN ? AND ? ORDER BY due",
                                           (now, now + days * DAY))]
    except Exception:
        return []


@job_kind("study_guide", "Study guide", brain=True, where="saved to the class's Study page")
def find_study_guide(c, now, ctx):
    out = []
    for d in _deadlines(c, now, 2):
        if not (d["kind"] == "exam" or TEST_RE.search(d["title"] or "")) or not d["project"]:
            continue
        if _count(c, "SELECT COUNT(*) FROM study_items WHERE project = ? AND kind = 'guide' AND created > ?", d["project"], now - 7 * DAY):
            continue
        n = _source_count(c, d["project"])
        if not n:
            continue                                      # nothing saved to build it from
        out.append({"key": f"study_guide:deadline:{d['id']}", "title": f"Study guide: {d['title']}", "project": d["project"], "due": d["due"] - 12 * 3600,
                    "why": f"{d['title']} is {_day_words(d['due'], now)} and you had no study guide.", "ref": {"deadline": d["id"], "topic": d["title"]}})
    return out


@job_kind("outline", "Outline and first draft", brain=True, where="saved as a note in the class or project")
def find_outline(c, now, ctx):
    out = []
    for d in _deadlines(c, now, 3):
        if d["kind"] == "exam" or TEST_RE.search(d["title"] or "") or not d["project"]:
            continue
        if not (d["kind"] == "project" or WORK_RE.search(d["title"] or "")):
            continue
        if _count(c, "SELECT COUNT(*) FROM notes WHERE project = ? AND kind = 'note' AND text LIKE ?", d["project"], f"Outline%{d['title'][:40]}%"):
            continue
        if not _source_count(c, d["project"]):
            continue
        out.append({"key": f"outline:deadline:{d['id']}", "title": f"Outline: {d['title']}", "project": d["project"], "due": d["due"] - DAY,
                    "why": f"{d['title']} is due {_day_words(d['due'], now)} and there's no outline for it yet.", "ref": {"deadline": d["id"], "topic": d["title"]}})
    return out


def _research(c):
    try:
        return [r[0] for r in c.execute("SELECT name FROM projects WHERE kind = 'research' ORDER BY name")]
    except Exception:
        return []


@job_kind("brief", "Project brief", brain=True, where="saved as the project's brief")
def find_brief(c, now, ctx):
    out = []
    for name in _research(c):
        n = _source_count(c, name)
        if n < 2 or _count(c, "SELECT COUNT(*) FROM docs WHERE project = ? AND kind = 'brief' AND LENGTH(text) > 40", name):
            continue
        out.append({"key": f"brief:{name}", "title": f"Brief: {name}", "project": name, "due": now + DAY,
                    "why": f"{name} has {n} saved notes and files but no brief yet.", "ref": {}})
    return out[:2]


@job_kind("next_steps", "Next steps", brain=True, where="saved as a note in the project")
def find_next_steps(c, now, ctx):
    out = []
    month = time.strftime("%Y-%m", time.localtime(now))
    for name in _research(c):
        last = _count(c, "SELECT MAX(created) FROM notes WHERE project = ?", name)
        if not last or last >= now - 14 * DAY or _source_count(c, name) < 2:
            continue
        if _count(c, "SELECT COUNT(*) FROM next_answers WHERE key = ? AND answer != 'later'", f"stale:{name}:{month}"):
            continue                                      # Hari already answered "what's the next step" this month
        out.append({"key": f"next_steps:{name}:{month}", "title": f"Next steps for {name}", "project": name, "due": now + DAY,
                    "why": f"{name} hasn't moved in {round((now - last) / DAY)} days.", "ref": {}})
    return out[:1]


@job_kind("morning", "Tomorrow's morning page", brain=False, where="shown on the morning page")
def find_morning(c, now, ctx):
    d = datetime.datetime.fromtimestamp(now)
    if not ctx["night"]:
        return []
    day = d.date() + datetime.timedelta(days=1) if d.hour >= 12 else d.date()
    at = datetime.datetime.combine(day, datetime.time(7, 0)).timestamp()
    return [{"key": f"morning:{day.isoformat()}", "title": f"Morning page for {day.strftime('%A')}", "project": "", "due": at,
             "why": "Worked out overnight so it's ready when you wake up.", "ref": {"at": at}}]


@job_kind("week", "Weekly review", brain=False, where="shown on the weekly review")
def find_week(c, now, ctx):
    d = datetime.datetime.fromtimestamp(now)
    if not ((d.weekday() == 5 and d.hour >= 17) or d.weekday() == 6):
        return []
    y, w, _ = (d.date() + datetime.timedelta(days=1 if d.weekday() == 5 else 0)).isocalendar()
    return [{"key": f"week:{y}-{w:02d}", "title": "Your weekly review", "project": "", "due": now + 12 * 3600,
             "why": "It's the weekend: last week and a plan for the next one, worked out ahead.", "ref": {}}]


@job_kind("mistakes", "Mistakes review set", brain=False, where="opens the Mistakes notebook")
def find_mistakes(c, now, ctx):
    out = []
    day = datetime.date.fromtimestamp(now).isoformat()
    try:
        rows = c.execute("SELECT project, COUNT(*) AS n FROM study_mistakes WHERE resolved = 0 AND due <= ? GROUP BY project HAVING n >= 3 ORDER BY n DESC LIMIT 3", (now,)).fetchall()
    except Exception:
        return []
    for r in rows:
        out.append({"key": f"mistakes:{r['project']}:{day}", "title": f"Mistakes to review: {r['project']}", "project": r["project"], "due": now + 6 * 3600,
                    "why": f"{r['n']} of your {r['project']} mistakes are due for another try.", "ref": {}})
    return out


def candidates(c, s, now):
    """Every job the rules would do right now, before dedupe (for tests and the settings screen)."""
    ctx = {"night": at_night(s, now), "office": office(c)}
    stop, rest = never(c), resting(c, s)
    out = []
    for name, k in KINDS.items():
        if name in stop or name in rest or not kind_on(s, name):
            continue
        for job in k["find"](c, now, ctx):
            if k["brain"] and online(s["brain"]) and job["project"] in ctx["office"]:
                continue                                  # office notes never go to an online brain
            out.append({**job, "kind": name})
    return out


def plan(c, s, now):
    """Queue new jobs. A key already used (made, dismissed, failed for good) is never queued again. -> how many new."""
    new = 0
    for job in candidates(c, s, now):
        cur = c.execute("INSERT OR IGNORE INTO ahead_items (kind, key, title, why, project, due, ref, created) VALUES (?,?,?,?,?,?,?,?)",
                        (job["kind"], job["key"], _clip(job["title"], 160), _clip(job["why"], 300), job["project"] or "", job["due"], json.dumps(job.get("ref") or {}), now))
        new += cur.rowcount
    return new


# ---------------- the budget ----------------

def _night_start(s, now):
    d = datetime.datetime.fromtimestamp(now)
    start = d.replace(hour=int(s["night_start"]), minute=0, second=0, microsecond=0)
    if start.timestamp() > now:
        start -= datetime.timedelta(days=1)
    return start.timestamp()


def budget(c, s, now):
    """What's left today and tonight."""
    today = datetime.datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    runs = lambda since, brain=None: _count(c, "SELECT COUNT(*) FROM ahead_runs WHERE ts >= ?" + (" AND brain = 1" if brain else ""), since)
    night = at_night(s, now)
    return {"day_left": max(0, int(s["max_day"]) - runs(today)), "night_left": max(0, int(s["max_night"]) - runs(_night_start(s, now))) if night else None,
            "brain_left": max(0, int(s["brain_calls_day"]) - runs(today, True)), "night": night}


def room(b, needs_brain):
    """(can run, why not)."""
    if b["day_left"] <= 0:
        return False, "Today's limit of prepared things is used up."
    if b["night"] and b["night_left"] is not None and b["night_left"] <= 0:
        return False, "Tonight's limit of prepared things is used up."
    if needs_brain and b["brain_left"] <= 0:
        return False, "Today's limit of brain calls for prepared things is used up."
    return True, ""


# ---------------- the worker ----------------

def unstick(c, now):
    """A job left 'working' by a restart goes back in the queue (that try counts)."""
    for r in c.execute("SELECT id, tries FROM ahead_items WHERE status = 'working' AND started < ?", (now - STUCK,)).fetchall():
        _failed(c, r["id"], r["tries"], "It was cut off part way (the hub restarted).", now)


def _failed(c, iid, tries, why, now):
    if tries >= MAX_TRIES:
        c.execute("UPDATE ahead_items SET status = 'gave_up', error = ?, finished = ? WHERE id = ?", (_clip(why, 300), now, iid))
    else:
        c.execute("UPDATE ahead_items SET status = 'failed', error = ?, next_try = ? WHERE id = ?", (_clip(why, 300), now + BACKOFF[min(tries, len(BACKOFF)) - 1], iid))


def waiting(c, now):
    return [dict(r) for r in c.execute("SELECT * FROM ahead_items WHERE status IN ('queued', 'failed') AND next_try <= ? ORDER BY due, id LIMIT 20", (now,))]


async def pc_up(app):
    try:
        return bool(await app["hub_call"](app, "GET", "/api/state", timeout=6))
    except Exception:
        return False


async def tick(app, now=None, force=False):
    """One turn: queue what the rules find, then (when idle) run at most one job. Never holds the database or a lock
    while a brain is answering. -> {"queued", "ran", "why"}"""
    db = app["db"]
    now = now or time.time()
    with db() as c:
        s = settings(c)
        if not s["on"]:
            return {"queued": 0, "ran": None, "why": "Ready for you is switched off."}
        unstick(c, now)
        new = plan(c, s, now)
        if not force and not idle(c, s, now):
            return {"queued": new, "ran": None, "why": "You're using the hub: Coco waits until it's quiet."}
        jobs, b, stop = waiting(c, now), budget(c, s, now), never(c)
    pc = None
    job, why = None, "Nothing is waiting."
    for j in jobs:
        k = KINDS.get(j["kind"])
        if not k or j["kind"] in stop or not kind_on(s, j["kind"]):
            with db() as c:
                c.execute("UPDATE ahead_items SET status = 'skipped', finished = ? WHERE id = ?", (now, j["id"]))
            continue
        ok, why = room(b, k["brain"])
        if not ok:
            continue
        if k["brain"] and online(s["brain"]):
            pc = await pc_up(app) if pc is None else pc
            if not pc:
                why = "Your PC is off, so jobs that need its brain wait."
                continue
        job = j
        break
    if not job:
        return {"queued": new, "ran": None, "why": why}
    k = KINDS[job["kind"]]
    with db() as c:
        claimed = c.execute("UPDATE ahead_items SET status = 'working', started = ?, tries = tries + 1 WHERE id = ? AND status IN ('queued', 'failed')", (now, job["id"])).rowcount
        if not claimed:
            return {"queued": new, "ran": None, "why": "Another turn took it."}
        c.execute("INSERT INTO ahead_runs (ts, kind, item_id, brain, ok) VALUES (?,?,?,?,0)", (now, job["kind"], job["id"], 1 if k["brain"] else 0))
        run_id = c.execute("SELECT MAX(id) FROM ahead_runs").fetchone()[0]
    job["tries"] += 1
    job["ref"] = json.loads(job["ref"] or "{}")
    try:
        out = await k["make"](app, job, s)                # slow part: no connection, no lock
    except Skip as e:
        with db() as c:
            c.execute("UPDATE ahead_items SET status = 'skipped', error = ?, finished = ? WHERE id = ?", (_clip(str(e), 300), max(now, time.time()), job["id"]))
        return {"queued": new, "ran": job["id"], "why": str(e)}
    except Exception as e:
        with db() as c:
            _failed(c, job["id"], job["tries"], plain_error(e), max(now, time.time()))
        return {"queued": new, "ran": job["id"], "why": plain_error(e)}
    with db() as c:
        c.execute("UPDATE ahead_items SET status = 'ready', content = ?, used = ?, audit = ?, made_by = ?, error = '', finished = ? WHERE id = ?",
                  (json.dumps(out["content"]), json.dumps(out.get("used") or []), json.dumps(out.get("audit") or {}), out.get("by") or "", max(now, time.time()), job["id"]))
        c.execute("UPDATE ahead_runs SET ok = 1 WHERE id = ?", (run_id,))
        _log(c, f"Prepared: {job['title']}", job["why"])
    return {"queued": new, "ran": job["id"], "why": "Done."}


def plain_error(e):
    words = str(e) or type(e).__name__
    if re.search(r"reach|connect|timeout|timed out|hub error", words, re.I):
        return "Couldn't reach the brain on your PC. It will try again later."
    return _clip(words, 240)


def _log(c, what, detail=""):
    try:
        import watcher
        watcher.log(c, "coco", what, detail)
    except Exception:
        pass


def _welcome(c, r, outcome, now=None):
    """Tell welcome.py (the other builder's "when is help welcome" counter, family "tray") how this item ended.
    Fails open: a problem there never stops the tray."""
    try:
        import welcome
        welcome.init(c)
        welcome.record(c, "tray." + r["kind"], r["key"], outcome, {"shown_at": r["finished"] or now or time.time(), "source": "ahead"}, now)
    except Exception:
        pass


# ---------------- talking to a brain (the same stand-in rules as Research flows) ----------------

async def ask(app, engine, prompt, project=""):
    """One brain turn. A brain that is out (usage limit, not signed in) hands over to the next one in the project's
    order. -> (text, the brain that answered). Raises AheadError in plain words."""
    if engine == "local":
        import brain
        text = await brain.organizer(app, app["cfg"], prompt, "", as_json=False)
        if not text:
            raise AheadError("The Pi's own model isn't running right now.")
        return str(text), "local"
    import brainhealth
    tried, used, last = [], engine, ""
    with app["db"]() as c:
        if brainhealth.out(c, engine):
            tried.append(engine)
            used = brainhealth.next_engine(c, project or "General", tried) or engine
    while used:
        try:
            r = await app["hub_call"](app, "POST", "/api/brains/ask", {"brain": used, "prompt": prompt}, timeout=480)
            text = str((r or {}).get("text") or "").strip()
            if not text:
                raise AheadError((r or {}).get("error") or "It came back empty")
            with app["db"]() as c:
                brainhealth.mark_ok(c, used)
            return text, used
        except Exception as e:
            last = str(e)[:300] or "It couldn't answer"
            tried.append(used)
            with app["db"]() as c:
                if not brainhealth.mark_bad(c, used, last):
                    break
                used = brainhealth.next_engine(c, project or "General", tried)
    raise AheadError(last or "No brain could answer")


def ground(draft_and_claims, srcs):
    """Split the draft from its claims list and check every quote against the sources (claimaudit.verify).
    -> (draft, audit). A draft with unsupported claims is flagged, never hidden."""
    import claimaudit
    import brain
    text = str(draft_and_claims or "")
    draft, _, tail = text.partition("CLAIMS_JSON:")
    draft = draft.strip()
    labelled = [(f"S{s['n']}", s["text"]) for s in srcs]
    data = brain.parse_json(tail) if tail.strip() else None
    bad_refs = sorted({m for m in re.findall(r"\[S(\d+)\]", draft) if not 1 <= int(m) <= len(srcs)}, key=int)
    if not isinstance(data, dict) or not isinstance(data.get("claims"), list):
        audit = {"state": "not_checked", "flag": True, "words": "Coco couldn't check this one against your notes. Read it with care."}
    else:
        claims = claimaudit.verify(data["claims"], labelled)
        counts = claimaudit.summary(claims)
        weak = counts.get("unsupported", 0) + counts.get("contradicted", 0)
        audit = {"state": "checked", "claims": claims, "counts": counts, "flag": bool(weak),
                 "words": (f"{weak} of {counts['total']} key facts aren't backed by your notes. They're marked below." if weak
                           else f"All {counts['total']} key facts were found in your notes.")}
    if bad_refs:
        audit["flag"] = True
        audit["words"] += f" It points to source{'s' if len(bad_refs) > 1 else ''} {', '.join('S' + m for m in bad_refs)}, which {'don' if len(bad_refs) > 1 else 'doesn'}'t exist."
    if len(draft) < 40:
        raise AheadError("The brain's reply was too short to use")
    return draft, audit


async def _brain_draft(app, job, s, ask_for):
    """Build one draft from the project's saved notes. Nothing saved -> skipped."""
    import study
    with app["db"]() as c:
        if online(s["brain"]) and job["project"] in office(c):
            raise Skip("This project's notes are office notes, so they stay off an online brain.")
        srcs = sources(c, job["project"])
    if not srcs:
        raise Skip("There's nothing saved to build it from.")
    material = "\n\n".join(f"[S{x['n']}] ({x['kind']})\n{x['text']}" for x in srcs)
    prompt = f"{ask_for}\n\n{study.RULES}{CLAIMS}\n\nProject: {job['project']}\n\nSources:\n{material}"
    text, by = await ask(app, s["brain"], prompt, job["project"])
    draft, audit = ground(text, srcs)
    used = [f"{len(srcs)} saved note{'s' if len(srcs) != 1 else ''} from {job['project']}"] + [f"S{x['n']}: {_clip(x['text'], 70)}" for x in srcs[:6]]
    return {"content": {"text": draft}, "used": used, "audit": audit, "by": by}


@maker("study_guide")
async def make_study_guide(app, job, s):
    topic = job["ref"].get("topic") or job["title"]
    out = await _brain_draft(app, job, s, "Write a study guide for a student preparing for: " + topic + ". Sections: Big picture (3 sentences), Key ideas (bullets), "
                             "Important terms with plain definitions, Common mistakes, and 8 practice questions with short answers.")
    out["used"].insert(0, f"The deadline: {topic}")
    return out


@maker("outline")
async def make_outline(app, job, s):
    topic = job["ref"].get("topic") or job["title"]
    out = await _brain_draft(app, job, s, f"Make an outline and first-draft notes for this piece of work: {topic}. Give a working title, the main points in order "
                             "with the evidence for each from the sources, and a short first paragraph. Mark anything the sources don't cover as TODO.")
    out["used"].insert(0, f"The deadline: {topic}")
    return out


@maker("brief")
async def make_brief(app, job, s):
    return await _brain_draft(app, job, s, "Write a short brief of this research project: what it is about, what has been found so far, "
                              "the open questions, and the next 3 steps. Under 300 words.")


@maker("next_steps")
async def make_next_steps(app, job, s):
    return await _brain_draft(app, job, s, "This project has stalled. From the sources only, list where it got to and 3 to 5 concrete next steps, "
                              "each tied to something in the sources.")


@maker("morning")
async def make_morning(app, job, s):
    import daily
    with app["db"]() as c:
        page = daily.morning(c, now=job["ref"].get("at"))
    n = len(page.get("late") or []) + len(page.get("today") or [])
    return {"content": {"page": page}, "used": ["Your deadlines, reminders, habits and calendar as saved tonight"], "by": "rules",
            "audit": {"state": "rules", "flag": False, "words": f"Plain rules over what's saved: {n} thing{'s' if n != 1 else ''} due or late."}}


@maker("week")
async def make_week(app, job, s):
    import daily
    with app["db"]() as c:
        w = daily.week(c)
    return {"content": {"week": w}, "used": ["The last seven days of deadlines, to-dos, habits and notes"], "by": "rules",
            "audit": {"state": "rules", "flag": False, "words": "Plain rules over what's saved."}}


@maker("mistakes")
async def make_mistakes(app, job, s):
    now = time.time()
    with app["db"]() as c:
        rows = [dict(r) for r in c.execute("SELECT id, question, right_answer, what_went_wrong, count FROM study_mistakes WHERE project = ? AND resolved = 0 AND due <= ? "
                                           "ORDER BY count DESC, due LIMIT 15", (job["project"], now))]
    if not rows:
        raise Skip("Those mistakes were already reviewed.")
    return {"content": {"mistakes": rows}, "used": [f"{len(rows)} entries from your {job['project']} mistakes notebook"], "by": "rules",
            "audit": {"state": "rules", "flag": False, "words": "Copied from your mistakes notebook; nothing new was written."}}


# ---------------- the tray ----------------

def item_view(r, now=None):
    d = dict(r)
    for k, empty in (("content", {}), ("used", []), ("audit", {}), ("ref", {})):
        try:
            d[k] = json.loads(d[k]) if d[k] else empty
        except ValueError:
            d[k] = empty
    k = KINDS.get(d["kind"], {})
    d["label"], d["where"], d["needs_brain"] = k.get("label", d["kind"]), k.get("where", ""), bool(k.get("brain"))
    d["can_undo"] = bool(d.pop("filed"))  and d["status"] == "used"
    return d


def tray(c, now=None):
    rows = [item_view(r) for r in c.execute("SELECT * FROM ahead_items WHERE status IN ('ready', 'failed', 'gave_up', 'working', 'queued') OR "
                                             "(status = 'used' AND answered > ?) ORDER BY (status = 'ready') DESC, finished DESC, id DESC LIMIT 60",
                                             ((now or time.time()) - 2 * DAY,))]
    return rows


def ready_count(c):
    return _count(c, "SELECT COUNT(*) FROM ahead_items WHERE status = 'ready'")


def _get(c, iid):
    r = c.execute("SELECT * FROM ahead_items WHERE id = ?", (int(iid),)).fetchone()
    if not r:
        raise AheadError("That one is gone")
    return r


def open_item(c, iid, now=None):
    r = _get(c, iid)
    c.execute("UPDATE ahead_items SET opened = COALESCE(opened, ?) WHERE id = ?", (now or time.time(), r["id"]))
    if not r["opened"]:
        _welcome(c, r, "opened", now)
    return item_view(_get(c, iid))


def use(c, iid, now=None):
    """Use it: file the draft where it belongs. Nothing is sent anywhere. -> (item, what was done)."""
    now = now or time.time()
    r = _get(c, iid)
    if r["status"] != "ready":
        raise AheadError("That one isn't ready to use")
    d = item_view(r)
    text = (d["content"] or {}).get("text") or ""
    note = f"\n\n(Prepared by Coco from your saved notes. {d['audit'].get('words', '')})"
    filed, said = None, "Marked as used."
    if d["kind"] == "study_guide":
        import study
        sid = study.save_item(c, d["project"], "guide", text + note, "Coco (prepared ahead)", d["ref"].get("topic") or "")
        filed, said = {"t": "study_item", "id": sid}, f"Saved to {d['project']}'s Study page."
    elif d["kind"] in ("outline", "next_steps"):
        head = "Outline: " + (d["ref"].get("topic") or d["title"]) if d["kind"] == "outline" else d["title"]
        nid = c.execute("INSERT INTO notes (project, kind, text, created) VALUES (?, 'note', ?, ?)", (d["project"], f"{head}\n\n{text}{note}", now)).lastrowid
        filed, said = {"t": "note", "id": nid}, f"Saved as a note in {d['project']}."
    elif d["kind"] == "brief":
        old = c.execute("SELECT text FROM docs WHERE project = ? AND kind = 'brief'", (d["project"],)).fetchone()
        c.execute("INSERT OR REPLACE INTO docs (project, kind, text, updated) VALUES (?, 'brief', ?, ?)", (d["project"], text, now))
        filed, said = {"t": "brief", "project": d["project"], "old": old["text"] if old else None}, f"Saved as {d['project']}'s brief."
    c.execute("UPDATE ahead_items SET status = 'used', answered = ?, opened = COALESCE(opened, ?), filed = ? WHERE id = ?",
              (now, now, json.dumps(filed) if filed else "", r["id"]))
    count_answer(c, d["kind"], True)
    _welcome(c, r, "acted", now)
    _log(c, f"You used: {d['title']}", said)
    return item_view(_get(c, iid)), said


def undo_use(c, iid, now=None):
    """Take back a Use it: removes what was filed and puts the item back in the tray."""
    r = _get(c, iid)
    if r["status"] != "used" or not r["filed"]:
        raise AheadError("There's nothing to undo for that one")
    f = json.loads(r["filed"])
    if f["t"] == "study_item":
        import study
        study.delete_item(c, int(f["id"]))
    elif f["t"] == "note":
        c.execute("DELETE FROM notes WHERE id = ?", (int(f["id"]),))
    elif f["t"] == "brief":
        if f.get("old") is None:
            c.execute("DELETE FROM docs WHERE project = ? AND kind = 'brief'", (f["project"],))
        else:
            c.execute("INSERT OR REPLACE INTO docs (project, kind, text, updated) VALUES (?, 'brief', ?, ?)", (f["project"], f["old"], now or time.time()))
    c.execute("UPDATE ahead_items SET status = 'ready', filed = '', answered = NULL WHERE id = ?", (r["id"],))
    c.execute("UPDATE ahead_stats SET used = MAX(0, used - 1) WHERE kind = ?", (r["kind"],))
    _log(c, f"Undid using: {r['title']}")
    return item_view(_get(c, iid))


def dismiss(c, iid, forever=False, now=None):
    """Not this time, or Never do this kind (that one sticks, and drops the rest of that kind still waiting)."""
    now = now or time.time()
    r = _get(c, iid)
    c.execute("UPDATE ahead_items SET status = 'dismissed', answered = ? WHERE id = ?", (now, r["id"]))
    count_answer(c, r["kind"], False)
    _welcome(c, r, "dismissed", now)
    if forever:
        c.execute("INSERT OR REPLACE INTO ahead_never (kind, at) VALUES (?, ?)", (r["kind"], now))
        c.execute("UPDATE ahead_items SET status = 'skipped', finished = ? WHERE kind = ? AND status IN ('queued', 'failed', 'ready')", (now, r["kind"]))
        _log(c, f"Coco won't prepare this kind again: {KINDS.get(r['kind'], {}).get('label', r['kind'])}")


def allow_kind(c, kind):
    c.execute("DELETE FROM ahead_never WHERE kind = ?", (kind,))
    c.execute("DELETE FROM ahead_stats WHERE kind = ?", (kind,))


def retry(c, iid):
    c.execute("UPDATE ahead_items SET status = 'queued', tries = 0, next_try = 0, error = '' WHERE id = ? AND status IN ('failed', 'gave_up')", (int(iid),))


def away(c, now=None):
    """What Coco did while you were away: since the last time the hub was used."""
    now = now or time.time()
    since = last_activity(c) or now - DAY
    made = [r["title"] for r in c.execute("SELECT title FROM ahead_items WHERE status = 'ready' AND finished > ? ORDER BY finished DESC LIMIT 8", (since,))]
    out = {"since": since, "made": made, "closed": [], "raised": [], "beats": 0}
    try:
        out["closed"] = [r["title"] for r in c.execute("SELECT title FROM pulses WHERE status = 'closed' AND fired > ? LIMIT 8", (since,))]
        out["raised"] = [r["title"] for r in c.execute("SELECT title FROM pulses WHERE fired > ? AND status IN ('raised', 'waiting') AND result != '' LIMIT 8", (since,))]
    except Exception:
        pass
    out["beats"] = _count(c, "SELECT COUNT(*) FROM heartbeat_log WHERE ts > ?", since)
    return out


def overview(c, now=None):
    now = now or time.time()
    s = settings(c)
    return {"items": tray(c, now), "ready": ready_count(c), "settings": s, "budget": budget(c, s, now), "idle": idle(c, s, now),
            "kinds": [{"name": k["name"], "label": k["label"], "brain": k["brain"], "where": k["where"], "on": kind_on(s, k["name"])} for k in KINDS.values()],
            "never": sorted(never(c)), "resting": resting(c, s), "stats": stats(c), "away": away(c, now)}


# ---------------- routes and the loop ----------------

def _err(fn):
    async def wrapped(request):
        try:
            return web.json_response(await fn(request))
        except AheadError as e:
            return web.json_response({"error": str(e)}, status=400)
    return wrapped


async def _body(request):
    return await request.json() if request.can_read_body else {}


async def api_get(request):
    with request.app["db"]() as c:
        return overview(c)


async def api_count(request):
    with request.app["db"]() as c:
        return {"ready": ready_count(c)}


async def api_open(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return {"item": open_item(c, b.get("id"))}


async def api_use(request):
    b = await _body(request)
    with request.app["db"]() as c:
        it, said = use(c, b.get("id"))
        return {"item": it, "said": said}


async def api_undo(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return {"item": undo_use(c, b.get("id")), "said": "Undone. It's back in the tray."}


async def api_dismiss(request):
    b = await _body(request)
    with request.app["db"]() as c:
        dismiss(c, b.get("id"), forever=b.get("never") is True)
        return overview(c)


async def api_settings(request):
    b = await _body(request)
    with request.app["db"]() as c:
        save_settings(c, b)
        for k in b.get("allow") or []:
            allow_kind(c, str(k))
        return overview(c)


async def api_retry(request):
    b = await _body(request)
    with request.app["db"]() as c:
        retry(c, b.get("id"))
        return overview(c)


async def api_run(request):
    """Run one turn now, even if the hub isn't idle (the budget still applies)."""
    r = await tick(request.app, force=True)
    with request.app["db"]() as c:
        return {**overview(c), "turn": r}


async def loop(app):
    await asyncio.sleep(float(app["cfg"].get("ahead_start", 90)))
    while True:
        try:
            await tick(app)
        except Exception as e:
            print(f"[ahead] problem: {type(e).__name__}: {e}")
        await asyncio.sleep(float(app["cfg"].get("ahead_tick", 120)))


async def _start(app):
    app["ahead_loop"] = asyncio.create_task(loop(app))


async def _stop(app):
    t = app.get("ahead_loop")
    if t:
        t.cancel()


def setup(app, db):
    """Called once from app.make_app: tables, routes and the background loop."""
    with db() as c:
        init(c)
    try:
        import watcher
        watcher.KIND_WORDS.setdefault("ahead", "Things Coco prepared")
    except Exception:
        pass
    a = "/api/ahead"
    app.add_routes([web.get(a, _err(api_get)), web.get(a + "/count", _err(api_count)), web.post(a + "/open", _err(api_open)),
                    web.post(a + "/use", _err(api_use)), web.post(a + "/undo", _err(api_undo)), web.post(a + "/dismiss", _err(api_dismiss)),
                    web.post(a + "/settings", _err(api_settings)), web.post(a + "/retry", _err(api_retry)), web.post(a + "/run", _err(api_run))])
    app.on_startup.append(_start)
    app.on_cleanup.append(_stop)
