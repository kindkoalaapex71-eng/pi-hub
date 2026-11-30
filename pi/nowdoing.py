# Now doing: what Hari is working on right now, from the PC's activity sensor (hub/activity_pc.py).
#
# The PC stores merged spans (app, window title, start, end). The Pi copies recent spans every minute while the sensor
# is on, and matches each title against Hari's own saved things: project and class names, file names saved to a
# project, and the titles of links he saved to a project. Plain matching, on the Pi only. No brain ever sees a title.
#
# Uses:
#   facts_text()     "Hari has been on TARS for 50 minutes" for the assistant (and Lookout, see the note in smarts.py)
#   offer            when he starts on a project that has a mission tab group, offer to open it (one tap, never by itself)
#   patterns         a project worked on for 10+ minutes is logged through patterns.log, like opening it on the hub
#   idle_minutes()   for the work-ahead worker: how long the PC has had no input (None when unknown)
#   late nights      3 late nights in a row -> the morning page suggests a lighter day (a suggestion, nothing changes)
# Titles are kept 14 days at most here too, and never written to a log. Office projects are never named to a brain.

import datetime
import json
import os
import re
import time

DAY = 86400
KEEP_DAYS = 14
STREAK_GAP = 5 * 60          # breaks shorter than this don't end a stretch of work
PATTERN_MINS = 10
OFFER_WITHIN = 10 * 60       # offer tabs only near the start of a stretch
LAST_SEEN = 15 * 60          # the project must have been on screen this recently to still count
FRESH = 180                  # the PC's state counts as current for this long
STOP = {"the", "and", "for", "with", "new", "tab", "untitled", "document", "google", "home", "page", "class", "project", "notes"}


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS nowdoing_spans (id INTEGER PRIMARY KEY, pc_id INTEGER UNIQUE, app TEXT, title TEXT, start REAL, end REAL, project TEXT DEFAULT '')")
    c.execute("CREATE INDEX IF NOT EXISTS nowdoing_spans_end ON nowdoing_spans (end)")
    c.execute("CREATE TABLE IF NOT EXISTS nowdoing_offers (id INTEGER PRIMARY KEY, project TEXT, kind TEXT, key TEXT, created REAL, state TEXT DEFAULT 'new', UNIQUE (project, created))")
    c.execute("CREATE TABLE IF NOT EXISTS nowdoing_state (key TEXT PRIMARY KEY, value TEXT)")


def _get(c, key, default=None):
    r = c.execute("SELECT value FROM nowdoing_state WHERE key = ?", (key,)).fetchone()
    return json.loads(r[0]) if r else default


def _put(c, key, value):
    c.execute("INSERT OR REPLACE INTO nowdoing_state (key, value) VALUES (?,?)", (key, json.dumps(value)))


# ---------------- what counts as which project ----------------

def _has(c, table):
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?", (table,)).fetchone())


def office(c):
    """Projects that are office work: never named to an online brain."""
    out = set()
    if _has(c, "mystuff"):
        out |= {r[0] for r in c.execute("SELECT DISTINCT project FROM mystuff WHERE place = 'office'")}
    if _has(c, "projects") and "kind" in {r[1] for r in c.execute("PRAGMA table_info(projects)")}:
        out |= {r[0] for r in c.execute("SELECT name FROM projects WHERE kind = 'office'")}
    return out


def _words(s):
    return [w for w in re.findall(r"[a-z0-9]+", str(s or "").lower()) if len(w) > 2 and w not in STOP]


def catalog(c):
    """[(phrase, project, strength)] from Hari's saved things. strength: 3 file, 2 link title, 1 name."""
    out = []
    if not _has(c, "projects"):
        return out
    names = [r[0] for r in c.execute("SELECT name FROM projects") if r[0] and r[0] != "General"]
    for n in names:
        if len(n.strip()) >= 3:
            out.append((n.strip().lower(), n, 1))
    if _has(c, "mystuff"):
        for r in c.execute("SELECT key, project FROM mystuff"):
            base = re.split(r"[\\/]", str(r[0] or ""))[-1]
            stem = re.sub(r"\.[a-z0-9]{1,5}$", "", base, flags=re.I).strip().lower()
            if len(stem) >= 4 and r[1] in names:
                out.append((stem, r[1], 3))
    for table in ("vault_links", "workspace_links"):
        if not _has(c, table):
            continue
        col = "project" if table == "vault_links" else "key"
        for r in c.execute(f"SELECT title, {col} FROM {table}"):
            t = " ".join(str(r[0] or "").split()).lower()
            if len(t) >= 8 and r[1] in names:
                out.append((t, r[1], 2))
    return out


def classify(title, app, cat):
    """-> the project this window belongs to, or ''. Longest, strongest match wins; ties between projects -> ''."""
    t = " " + " ".join(re.findall(r"[a-z0-9]+", str(title or "").lower())) + " "
    if not t.strip():
        return ""
    best, best_key = "", (0, 0)
    tied = False
    for phrase, project, strength in cat:
        p = " ".join(re.findall(r"[a-z0-9]+", phrase))
        if not p or f" {p} " not in t:
            continue
        key = (strength, len(p))
        if key > best_key:
            best, best_key, tied = project, key, False
        elif key == best_key and project != best:
            tied = True
    return "" if tied else best


# ---------------- copying spans from the PC ----------------

def store(c, spans, cat=None, now=None):
    """Save spans from the PC (inserting new ones, extending ones already here) and classify them. -> new or changed count."""
    now = now or time.time()
    cat = catalog(c) if cat is None else cat
    n = 0
    for s in spans:
        try:
            pid, start, end = int(s["id"]), float(s["start"]), float(s["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if end < now - KEEP_DAYS * DAY:
            continue
        app, title = str(s.get("app") or "")[:60], str(s.get("title") or "")[:200]
        project = classify(title, app, cat)
        cur = c.execute("UPDATE nowdoing_spans SET end = ?, project = ? WHERE pc_id = ? AND (end != ? OR project != ?)", (end, project, pid, end, project))
        if cur.rowcount:
            n += 1
        elif not c.execute("SELECT 1 FROM nowdoing_spans WHERE pc_id = ?", (pid,)).fetchone():
            c.execute("INSERT INTO nowdoing_spans (pc_id, app, title, start, end, project) VALUES (?,?,?,?,?,?)", (pid, app, title, start, end, project))
            n += 1
    purge(c, now)
    return n


def purge(c, now=None):
    return c.execute("DELETE FROM nowdoing_spans WHERE end < ?", ((now or time.time()) - KEEP_DAYS * DAY,)).rowcount


def forget(c):
    c.execute("DELETE FROM nowdoing_spans")
    c.execute("DELETE FROM nowdoing_offers")


# ---------------- what it means ----------------

def streak(c, now=None):
    """The current stretch of work on one project: {project, start, minutes}, or None.
    Walks back from the newest span; other apps in between are fine as long as no gap is over 5 minutes
    and the newest classified span is recent."""
    now = now or time.time()
    rows = c.execute("SELECT start, end, project FROM nowdoing_spans WHERE end > ? ORDER BY end DESC LIMIT 400", (now - DAY,)).fetchall()
    if not rows or now - rows[0]["end"] > STREAK_GAP:
        return None
    project = next((r["project"] for r in rows if r["project"]), "")
    if not project:
        return None
    start, last_seen, edge = None, None, now
    for r in rows:
        if edge - r["end"] > STREAK_GAP:
            break
        if r["project"] and r["project"] != project:
            break
        if r["project"] == project:
            start, last_seen = r["start"], last_seen or r["end"]
        edge = r["start"]
    if start is None or now - last_seen > LAST_SEEN:
        return None
    return {"project": project, "start": start, "minutes": int((now - start) // 60)}


def today_summary(c, now=None):
    """Minutes today per project and per app (apps by name only)."""
    now = now or time.time()
    d = datetime.datetime.fromtimestamp(now)
    midnight = datetime.datetime(d.year, d.month, d.day).timestamp()
    per_p, per_a = {}, {}
    for r in c.execute("SELECT app, project, start, end FROM nowdoing_spans WHERE end >= ?", (midnight,)):
        secs = max(0.0, r["end"] - max(r["start"], midnight)) + 7.5
        per_a[r["app"]] = per_a.get(r["app"], 0) + secs
        per_p[r["project"] or "Not matched"] = per_p.get(r["project"] or "Not matched", 0) + secs
    fmt = lambda m: sorted(({"name": k, "minutes": round(v / 60)} for k, v in m.items() if v >= 60), key=lambda x: -x["minutes"])
    return {"projects": fmt(per_p), "apps": fmt(per_a)}


def facts_text(c, now=None, online=True):
    """Plain facts for a brain. Never a window title. Office projects are left out when online (always, to be safe)."""
    s = streak(c, now)
    if not s or s["minutes"] < 5 or s["project"] in office(c):
        return ""
    return f"[From the PC activity sensor: Hari has been working on {s['project']} for about {s['minutes']} minutes.]"


# ---------------- the PC's state (cached, so other parts can ask quickly) ----------------

def _box(app):
    """A plain dict made at setup time (a running aiohttp app shouldn't get new keys); tests may pass a dict as app."""
    return app["nowdoing_box"] if "nowdoing_box" in app else app


def remember_state(app, state, now=None):
    _box(app)["nowdoing_state"] = {"at": now or time.time(), **state} if state else None


def _state(app):
    try:
        return _box(app).get("nowdoing_state")
    except Exception:
        return None


def idle_minutes(app, now=None):
    """Minutes since the last key press or mouse move on the PC, or None when unknown (sensor off, PC unreachable, stale)."""
    st = _state(app)
    now = now or time.time()
    if not st or now - st.get("at", 0) > FRESH or st.get("idle_secs") is None:
        return None
    return round(float(st["idle_secs"]) / 60 + (now - st["at"]) / 60 * (1 if st.get("idle") else 0), 1)


def pc_view(app):
    st = _state(app)
    if not st:
        return {"known": False, "on": False, "watching": False}
    cur = st.get("current") or {}
    return {"known": True, "on": bool(st.get("on")), "watching": bool(st.get("watching")), "paused_until": st.get("paused_until") or 0,
            "idle": bool(st.get("idle")), "app": cur.get("app") or "", "block": st.get("block") or [], "source": st.get("source") or "", "at": st.get("at")}


# ---------------- offers and the patterns feed ----------------

def mission_for(c, project):
    return bool(_has(c, "missions") and c.execute("SELECT 1 FROM missions WHERE project = ? AND status = 'active'", (project,)).fetchone())


def maybe_offer(c, now=None, ask=None):
    """When a stretch on a project with a mission tab group has just begun, offer its tabs once.
    ask(kind, context) -> (answer, why) is welcome.should_show. -> the offer row or None."""
    now = now or time.time()
    s = streak(c, now)
    if not s or now - s["start"] > OFFER_WITHIN or not mission_for(c, s["project"]):
        return None
    if c.execute("SELECT 1 FROM nowdoing_offers WHERE project = ? AND created > ?", (s["project"], now - 8 * 3600)).fetchone():
        return None
    ans, why = ask("workspace", {}) if ask else ("yes", "")
    state = "new" if ans == "yes" else "held"
    oid = c.execute("INSERT OR IGNORE INTO nowdoing_offers (project, kind, key, created, state) VALUES (?,?,?,?,?)",
                    (s["project"], "mission", s["project"], now, state)).lastrowid
    return {"id": oid, "project": s["project"], "state": state, "why": why}


def offers(c, now=None):
    now = now or time.time()
    return [dict(r) for r in c.execute("SELECT * FROM nowdoing_offers WHERE state = 'new' AND created > ? ORDER BY id DESC LIMIT 3", (now - 2 * 3600,))]


def offer_answer(c, oid, answer):
    r = c.execute("SELECT * FROM nowdoing_offers WHERE id = ?", (int(oid),)).fetchone()
    if not r:
        raise ValueError("That offer is gone")
    c.execute("UPDATE nowdoing_offers SET state = ? WHERE id = ?", ("opened" if answer == "open" else "dismissed", r["id"]))
    return dict(r)


def feed_patterns(c, now=None, log=None):
    """A stretch of 10+ minutes on a class or project is logged like opening it on the hub. -> True if logged."""
    now = now or time.time()
    s = streak(c, now)
    if not s or s["minutes"] < PATTERN_MINS:
        return False
    kind = c.execute("SELECT kind FROM projects WHERE name = ?", (s["project"],)).fetchone()
    realm = {"school": "school", "research": "research", "office": "office"}.get(kind[0] if kind else "", "")
    if not realm:
        return False
    if log is None:
        import patterns
        log = patterns.log
    return bool(log(c, "open", f"{realm}/{s['project']}", now))


# ---------------- late nights ----------------

def late_nights(c, bedtime=(22, 0), now=None, nights=3):
    """The last few nights, each with when the PC was last used after bedtime + 30 minutes (until 5 am).
    -> {"late": True only if every one of the last `nights` nights was late, "nights": [{"day", "last"}]}"""
    now = now or time.time()
    today = datetime.datetime.fromtimestamp(now).date()
    out = []
    for i in range(1, nights + 1):
        d = today - datetime.timedelta(days=i)
        start = datetime.datetime(d.year, d.month, d.day, bedtime[0], bedtime[1]).timestamp() + 30 * 60
        end = datetime.datetime(d.year, d.month, d.day, 5, 0).timestamp() + DAY
        r = c.execute("SELECT MAX(end) FROM nowdoing_spans WHERE end > ? AND start < ?", (start, end)).fetchone()
        last = min(r[0], end) if r and r[0] else None
        out.append({"day": d.strftime("%a"), "last": datetime.datetime.fromtimestamp(last).strftime("%I:%M %p").lstrip("0").lower() if last else ""})
    return {"late": all(n["last"] for n in out), "nights": out}


def lighter_suggestion(c, bedtime=(22, 0), now=None):
    """For the morning page: a suggestion (never a change) when the last three nights were late. Cites the times seen."""
    got = late_nights(c, bedtime, now)
    if not got["late"]:
        return None
    seen = ", ".join(f"{n['day']} {n['last']}" for n in reversed(got["nights"]))
    return {"text": "Three late nights in a row. Maybe plan a lighter day today and an earlier night?",
            "evidence": f"PC last used at night: {seen} (your bedtime is set to {bedtime[0] % 12 or 12}:{bedtime[1]:02d} pm).",
            "key": datetime.datetime.fromtimestamp(now or time.time()).date().isoformat()}


# ---------------- the loop step (smarts.py calls this every minute) ----------------

async def poll(app, now=None):
    """Ask the PC for its state and new spans. Quiet when the PC is off or the sensor is off."""
    now = now or time.time()
    try:
        st = await app["hub_call"](app, "GET", "/api/activity/state", None, timeout=10)
    except Exception:
        remember_state(app, None)
        return 0
    remember_state(app, st, now)
    if not st.get("on"):
        return 0
    with app["db"]() as c:
        since = _get(c, "since", 0)
    got = await app["hub_call"](app, "GET", f"/api/activity/spans?since={max(0, since - 120)}", None, timeout=20)
    spans = got.get("spans") or []
    with app["db"]() as c:
        n = store(c, spans, now=now)
        if spans:
            _put(c, "since", max(float(s.get("end") or 0) for s in spans))
    return n
