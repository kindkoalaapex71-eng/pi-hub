# Lookout: the hub keeps watch and speaks up before you have to go looking.
#
# Four parts, all feeding one list of alerts and one activity log:
#   1. Checks. Every few minutes plain rules look over deadlines, grades, to-dos, habits, turn-ins, goals and the
#      pages you watch, and flag clashes and mistakes (three things due one day, a test with no study time logged,
#      tonight's work not fitting before bedtime, a turn-in that failed). Instant and free.
#   2. The brain's second look. A few times a day the brain you picked reads the same picture and adds what rules
#      can't see. It only writes alerts; it never changes anything. Office notes never go to an online brain.
#   3. Rules you write: "when this happens, do that". They run by themselves. Steps are instant commands plus
#      show:, phone:, ask:, buzz, wake pc and send turn-in (which sends a turn-in you typed and scheduled yourself,
#      early). A rule can be set to ask first instead.
#   4. Night shift. Once a night the brain reads the day's notes, picks out details worth remembering, makes
#      flashcards for a class with a test coming, and writes a short brief for the morning.
# Plus a goal coach (a goal with a date, split into dated steps, with pace check-ins).
#
# Everything the hub does by itself is written to the activity log, with an undo where one is possible.
# Alerts are urgent (pops up and buzzes), heads-up (on the pill and the phone) or info (on the pill, quietly).

import datetime
import hashlib
import json
import re
import time

import assistant
import daily
import secretish
import planner
import sites
import study
import welcome

DAY = 86400
LEVELS = {"urgent": 0, "heads": 1, "info": 2}
URGENT_SECS = 3 * 3600
TEST_RE = re.compile(r"\b(test|exam|quiz|midterm|final)\b", re.I)
WORK_RE = re.compile(r"\b(test|exam|quiz|midterm|final|essay|paper|project|lab|report|presentation|homework|worksheet|assignment|due)\b", re.I)
KIND_WORDS = {"soon": "Due very soon", "late": "Late work", "pile": "Several things due one day", "clash": "Two tests on one day", "test": "A test with no study time",
              "wkend": "A deadline on a weekend", "dup": "The same deadline twice", "grade": "A grade changed", "fit": "Tonight's work doesn't fit", "page": "A watched page changed",
              "submit": "A turn-in failed", "going": "A turn-in about to go", "habit": "A streak about to end", "stale": "To-dos sitting for weeks", "cards": "Flashcards due",
              "goal": "Goal steps", "brain": "Things the brain noticed", "detail": "Details worth remembering", "night": "The night shift's report", "rule": "Things your rules say", "note": "Notes from rules", "pilot": "Things the assistant did by itself"}
WHENS = {"time": "At a time of day", "alert": "When the lookout flags something", "deadline": "When a new deadline appears", "grade": "When a grade changes",
         "page": "When a watched page changes", "due_in": "Some hours before something is due"}
MAX_STEPS, MAX_RULE_RUNS = 6, 20
REVIEW_HOURS = (7, 15, 19)


class WatchError(Exception):
    pass


def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS alerts (id INTEGER PRIMARY KEY, key TEXT UNIQUE, kind TEXT, level TEXT, title TEXT, body TEXT DEFAULT '', act TEXT DEFAULT '{}',
                 src TEXT DEFAULT 'checks', created REAL, state TEXT DEFAULT 'new', snooze REAL DEFAULT 0, popped INTEGER DEFAULT 0)""")
    c.execute("CREATE TABLE IF NOT EXISTS alert_mutes (kind TEXT PRIMARY KEY, at REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS hub_log (id INTEGER PRIMARY KEY, ts REAL, who TEXT, what TEXT, detail TEXT DEFAULT '', undo TEXT DEFAULT '', undone REAL)")
    c.execute("""CREATE TABLE IF NOT EXISTS rules (id INTEGER PRIMARY KEY, name TEXT, when_kind TEXT, when_arg TEXT DEFAULT '', steps TEXT, ask_first INTEGER DEFAULT 0,
                 is_on INTEGER DEFAULT 1, runs INTEGER DEFAULT 0, last REAL, created REAL)""")
    c.execute("CREATE TABLE IF NOT EXISTS rule_fired (rule_id INTEGER, key TEXT, ts REAL, PRIMARY KEY (rule_id, key))")
    c.execute("CREATE TABLE IF NOT EXISTS lookout_state (key TEXT PRIMARY KEY, value TEXT, at REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS coach_goals (id INTEGER PRIMARY KEY, goal TEXT, project TEXT DEFAULT '', due REAL, steps TEXT, status TEXT DEFAULT 'active', made_by TEXT DEFAULT '', created REAL)")


def get(c, key, default=None):
    r = c.execute("SELECT value FROM lookout_state WHERE key = ?", (key,)).fetchone()
    return json.loads(r["value"]) if r else default


def put(c, key, value, now=None):
    c.execute("INSERT INTO lookout_state (key, value, at) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, at = excluded.at", (key, json.dumps(value), now or time.time()))


def is_on(cfg):
    return cfg.get("lookout_on", True) is not False


def brain_on(cfg):
    return cfg.get("lookout_brain", True) is not False and bool(assistant.brain_cfg(cfg)["url"])


def quiet(cfg, now=None):
    """No pop-ups or buzzes between bedtime and 7 in the morning."""
    d = datetime.datetime.fromtimestamp(now or time.time())
    bh, bm = daily.bedtime(cfg)
    return d.hour < 7 or (d.hour, d.minute) >= (bh, bm)


def _clip(text, n):
    return " ".join(str(text or "").split())[:n]


def _day(ts):
    return datetime.datetime.fromtimestamp(ts).date()


def _span(secs):
    m = max(1, int(secs // 60))
    return f"{m} min" if m < 60 else f"{m // 60} h" + (f" {m % 60} min" if m % 60 else "")


def _dayname(d, today):
    return "today" if d == today else "tomorrow" if d == today + datetime.timedelta(days=1) else d.strftime("%A")


# ---------------- the activity log ----------------

def log(c, who, what, detail="", undo=None, now=None):
    """who: checks, brain, rule, night, you."""
    c.execute("INSERT INTO hub_log (ts, who, what, detail, undo) VALUES (?,?,?,?,?)", (now or time.time(), who, _clip(what, 200), _clip(detail, 600), json.dumps(undo) if undo else ""))
    c.execute("DELETE FROM hub_log WHERE id < (SELECT MAX(id) FROM hub_log) - 2000")


def activity(c, limit=200):
    out = []
    for r in c.execute("SELECT * FROM hub_log ORDER BY id DESC LIMIT ?", (limit,)):
        d = dict(r)
        d["can_undo"] = bool(d.pop("undo")) and not d["undone"]
        out.append(d)
    return out


def undo(c, lid, now=None):
    r = c.execute("SELECT * FROM hub_log WHERE id = ?", (int(lid),)).fetchone()
    if not r or not r["undo"] or r["undone"]:
        raise WatchError("That one can't be undone")
    u = json.loads(r["undo"])
    if u["t"] == "memory":
        assistant.forget(c, u["id"])
    elif u["t"] == "deadline":
        c.execute("DELETE FROM deadlines WHERE id = ?", (int(u["id"]),))
    elif u["t"] == "cards":
        study.delete_item(c, int(u["id"]))
    elif u["t"] == "goal":
        c.execute("DELETE FROM coach_goals WHERE id = ?", (int(u["id"]),))
    elif u["t"] == "rows":                                   # whatever the assistant added in one step
        for table, rid in u["rows"]:
            if table in TRACKED:
                c.execute(f"DELETE FROM {table} WHERE id = ?", (int(rid),))
    else:
        raise WatchError("That one can't be undone")
    c.execute("UPDATE hub_log SET undone = ? WHERE id = ?", (now or time.time(), int(lid)))
    log(c, "you", "Undid: " + r["what"], now=now)


TRACKED = ("deadlines", "tasks", "assistant_reminders", "rules", "coach_goals", "macros", "page_watches", "assistant_memory")


def marks(c):
    """The newest row in each table the assistant can add to, so what one step added can be found and undone."""
    return {t: c.execute(f"SELECT COALESCE(MAX(id), 0) FROM {t}").fetchone()[0] for t in TRACKED}


def new_rows(c, before):
    return [[t, r["id"]] for t in TRACKED for r in c.execute(f"SELECT id FROM {t} WHERE id > ? ORDER BY id LIMIT 20", (before.get(t, 0),))]


# ---------------- the checks (plain rules) ----------------

def _percent(words):
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", str(words or ""))
    return float(m.group(1)) if m else None


def scan(c, cfg, now=None):
    """Everything worth flagging right now. -> [{key, kind, level, title, body, act}]"""
    now = now or time.time()
    d, today = datetime.datetime.fromtimestamp(now), _day(now)
    out = []
    add = lambda key, kind, level, title, body="", act=None: out.append({"key": key, "kind": kind, "level": level, "title": _clip(title, 160), "body": _clip(body, 400), "act": act or {}})
    items = assistant.due_list(c, 7, now=now)
    late = [x for x in items if x["late"]]
    ahead = [x for x in items if not x["late"]]
    testy = lambda x: x["kind"] in ("exam", "quiz", "test") or bool(TEST_RE.search(x["title"]))

    for x in ahead:
        left = x["due"] - now
        if left <= URGENT_SECS:
            add(f"soon:{x['title']}:{int(x['due'])}", "soon", "urgent", f"Due in {_span(left)}: {x['title']}", x["project"], {"cmd": f"focus on {x['title']}", "label": "Start on it"})
    if late:
        add(f"late:{today}", "late", "heads", f"{len(late)} thing{'' if len(late) == 1 else 's'} late", ", ".join(x["title"] for x in late[:3]), {"cmd": "late", "label": "Show them"})
    by_day = {}
    for x in ahead:
        by_day.setdefault(_day(x["due"]), []).append(x)
    for day, xs in sorted(by_day.items()):
        name = _dayname(day, today)
        tests = [x for x in xs if testy(x)]
        if len(tests) >= 2 and (day - today).days <= 3:
            add(f"clash:{day}", "clash", "urgent" if (day - today).days <= 1 else "heads", f"{len(tests)} tests {name}", " and ".join(x["title"] for x in tests[:3]), {"cmd": "plan tonight", "label": "Plan tonight"})
        elif len(xs) >= 3:
            add(f"pile:{day}", "pile", "heads", f"{len(xs)} things due {name}", ", ".join(x["title"] for x in xs[:4]), {"cmd": "plan tonight", "label": "Plan tonight"})
        for x in tests:
            if (day - today).days <= 2:
                studied = c.execute("SELECT 1 FROM focus_log WHERE at > ? AND title != '' AND (lower(title) LIKE ? OR lower(?) LIKE '%' || lower(title) || '%')",
                                    (now - 5 * DAY, f"%{x['title'].lower()}%", x["title"])).fetchone()
                if not studied:
                    add(f"test:{x['title']}:{day}", "test", "heads", f"{x['title']} is {name} and no study time is logged", x["project"], {"cmd": f"focus on {x['title']}", "label": "Study now"})

    own = [dict(r) for r in c.execute("SELECT * FROM deadlines WHERE done IS NULL AND due > ?", (now,))]
    for r in own:
        if r["created"] and r["created"] > now - 2 * DAY and _day(r["due"]).weekday() >= 5 and r["kind"] != "other":
            add(f"wkend:{r['id']}", "wkend", "info", f"{r['title']} is set for a {_day(r['due']).strftime('%A')}. Is that right?", r["project"], {"cmd": "week", "label": "Look at the week"})
    seen = {}
    for r in own:
        k = (r["project"], re.sub(r"\W+", "", r["title"].lower()))
        if k in seen:
            add(f"dup:{seen[k]}:{r['id']}", "dup", "info", f"{r['title']} is in your deadlines twice", r["project"], {"cmd": "due", "label": "Show what's due"})
        else:
            seen[k] = r["id"]

    if assistant._has(c, "grade_changes"):
        for g in sites.changes(c)[:6]:
            was, to = _percent(g["was"]), _percent(g["now"])
            if was is not None and to is not None and to <= was - 3:
                add(f"grade:{g['id']}", "grade", "heads", f"{g['course']} dropped from {g['was']} to {g['now']}", g["task"], {"cmd": "grades", "label": "See grades"})
            elif g["at"] > now - 2 * DAY:
                add(f"grade:{g['id']}", "grade", "info", f"{g['course']}: {g['was'] or 'no grade'} to {g['now']}", g["task"], {"cmd": "grades", "label": "See grades"})

    bh, _ = daily.bedtime(cfg)
    if 15 <= d.hour < bh:
        t = daily.tonight(c, cfg, now)
        if t["day"] == "tonight" and t["spill"]:
            over = sum(s["mins"] for s in t["spill"])
            add(f"fit:{today}", "fit", "heads", f"Tonight's work runs {_span(over * 60)} past bedtime", "Won't fit: " + ", ".join(s["title"] for s in t["spill"][:3]), {"cmd": "plan tonight", "label": "See the plan"})

    for r in c.execute("SELECT e.id, e.excerpt, e.checked, w.title, w.url FROM page_watch_events e JOIN page_watches w ON w.id = e.watch_id WHERE e.changed = 1 AND e.checked > ? ORDER BY e.id DESC LIMIT 6", (now - 3 * DAY,)):
        add(f"page:{r['id']}", "page", "heads", f"Changed: {r['title']}", r["excerpt"], {"url": r["url"], "label": "Open the page"})

    for r in c.execute("SELECT * FROM submits WHERE status = 'failed' AND COALESCE(when_at, created) > ?", (now - 2 * DAY,)):
        add(f"submit:{r['id']}", "submit", "urgent", f"Your turn-in didn't go: {r['title']}", r["result"], {"go": ["school"], "label": "Open School"})
    for r in c.execute("SELECT * FROM submits WHERE status = 'scheduled' AND when_at BETWEEN ? AND ?", (now, now + 1800)):
        add(f"going:{r['id']}", "going", "info", f"Turning in {r['title']} in {_span(r['when_at'] - now)}", "You scheduled this. Cancel it in School if it isn't ready.", {"go": ["school"], "label": "Open School"})

    if d.hour >= 20:
        for hb in planner.habits(c, today.isoformat()):
            if hb["streak"] >= 3 and not hb["done"]:
                add(f"habit:{hb['id']}:{today}", "habit", "info", f"Your {hb['streak']}-day streak for {hb['title']} ends tonight", "", {"cmd": "habits", "label": "Tick it off"})
    stale = c.execute("SELECT COUNT(*) FROM tasks WHERE col IN ('now', 'next') AND created < ?", (now - 14 * DAY,)).fetchone()[0]
    if stale >= 3:
        add(f"stale:{today.isocalendar()[0]}-{today.isocalendar()[1]}", "stale", "info", f"{stale} to-dos have sat for two weeks", "Do them, move them to later, or drop them.", {"cmd": "tasks", "label": "Show to-dos"})
    cards = sum(int(r.get("due") or 0) for r in study.review_everywhere(c, now))
    if cards >= 20:
        add(f"cards:{today}", "cards", "info", f"{cards} flashcards are due", "", {"cmd": "cards", "label": "Review them"})

    for g in goals(c, now):
        for i, s in enumerate(g["steps"]):
            if s["done"]:
                continue
            if s["by"] < now:
                add(f"goal:{g['id']}:{i}:late", "goal", "heads", f"Behind on {g['goal']}", f"This step was for {_day(s['by']).strftime('%d %b').lstrip('0')}: {s['text']}", {"app": "goals", "label": "Open goals"})
            elif s["by"] < now + 7 * DAY:
                add(f"goal:{g['id']}:{i}", "goal", "info", f"This week for {g['goal']}", s["text"], {"app": "goals", "label": "Open goals"})
            break
    return out


def muted(c):
    return {r["kind"] for r in c.execute("SELECT kind FROM alert_mutes")}


def raise_alert(c, a, src="checks", now=None):
    """Add one alert unless it's already known or its kind is switched off. -> the new row, or None."""
    now = now or time.time()
    if a["kind"] in muted(c) or c.execute("SELECT 1 FROM alerts WHERE key = ?", (a["key"],)).fetchone():
        return None
    aid = c.execute("INSERT INTO alerts (key, kind, level, title, body, act, src, created) VALUES (?,?,?,?,?,?,?,?)",
                    (a["key"], a["kind"], a["level"] if a["level"] in LEVELS else "info", _clip(a["title"], 160), _clip(a.get("body"), 400), json.dumps(a.get("act") or {}), src, now)).lastrowid
    log(c, src, "Flagged: " + a["title"], a.get("body") or "", now=now)
    c.execute("DELETE FROM alerts WHERE state != 'new' AND created < ?", (now - 30 * DAY,))
    return alert_row(c.execute("SELECT * FROM alerts WHERE id = ?", (aid,)).fetchone())


def sync(c, found, now=None):
    """Bring the alert list in line with what the checks found. -> the alerts that are new."""
    now = now or time.time()
    keys = {a["key"] for a in found}
    for r in c.execute("SELECT id, key FROM alerts WHERE src = 'checks' AND state = 'new'").fetchall():
        if r["key"] not in keys:                              # the problem went away by itself
            c.execute("UPDATE alerts SET state = 'gone' WHERE id = ?", (r["id"],))
    return [x for x in (raise_alert(c, a, "checks", now) for a in found) if x]


def alert_row(r):
    d = dict(r)
    d["act"] = json.loads(d["act"] or "{}")
    d["kind_words"] = KIND_WORDS.get(d["kind"], d["kind"])
    return d


def alerts(c, now=None, limit=30):
    now = now or time.time()
    rows = [alert_row(r) for r in c.execute("SELECT * FROM alerts WHERE state = 'new' AND snooze < ? ORDER BY created DESC LIMIT 100", (now,))]
    rows.sort(key=lambda a: (LEVELS.get(a["level"], 2), -a["created"]))
    return rows[:limit]


def answer(c, aid, what, mins=30, now=None):
    now = now or time.time()
    r = c.execute("SELECT * FROM alerts WHERE id = ?", (int(aid),)).fetchone()
    if not r:
        raise WatchError("That one is gone")
    if what == "done":
        c.execute("UPDATE alerts SET state = 'done' WHERE id = ?", (r["id"],))
    elif what == "later":
        c.execute("UPDATE alerts SET snooze = ?, popped = 1 WHERE id = ?", (now + max(5, min(int(mins or 30), 720)) * 60, r["id"]))
    elif what == "popped":
        c.execute("UPDATE alerts SET popped = 1 WHERE id = ?", (r["id"],))
    elif what == "stop":
        c.execute("INSERT OR REPLACE INTO alert_mutes (kind, at) VALUES (?,?)", (r["kind"], now))
        c.execute("UPDATE alerts SET state = 'done' WHERE kind = ? AND state = 'new'", (r["kind"],))
        log(c, "you", f"Switched off alerts about: {KIND_WORDS.get(r['kind'], r['kind']).lower()}", now=now)
    else:
        raise WatchError("Unknown answer")


def unmute(c, kind):
    c.execute("DELETE FROM alert_mutes WHERE kind = ?", (str(kind),))


def act(c, aid, now=None):
    """Do the part of an alert's button that changes something here (remembering a detail, adding a deadline)."""
    r = c.execute("SELECT * FROM alerts WHERE id = ? AND state = 'new'", (int(aid),)).fetchone()
    if not r:
        raise WatchError("That one is gone")
    a = json.loads(r["act"] or "{}")
    said = ""
    if a.get("remember"):
        mid = assistant.remember(c, a["remember"], a.get("project") or "")
        log(c, "you", "Remembered: " + a["remember"], undo={"t": "memory", "id": mid}, now=now)
        said = "Remembered."
    elif a.get("deadline"):
        dl = a["deadline"]
        did = planner.add_deadline(c, dl.get("project") or "General", dl["title"], dl["due"], dl.get("kind") or "assignment")
        log(c, "you", f"Added a deadline: {dl['title']}", assistant.day_words(dl["due"], now), undo={"t": "deadline", "id": did}, now=now)
        said = "Added to your deadlines."
    else:
        raise WatchError("There's nothing to do for that one")
    c.execute("UPDATE alerts SET state = 'done' WHERE id = ?", (r["id"],))
    return said


# ---------------- details worth keeping, picked out of what you write ----------------

def details_from(text, project="", now=None):
    """Sentences that name a piece of work and a day ("Calc test on Friday"). Rules only. -> [{title, due, kind, project}]"""
    now = now or time.time()
    out = []
    for s in re.split(r"(?<=[.!?])\s+|\n+", str(text or ""))[:60]:
        s = s.strip(" -*#\t")
        if not 8 <= len(s) <= 200 or not WORK_RE.search(s):
            continue
        try:
            got = assistant.when(s, now)
        except Exception:
            got = None
        if not got or not now < got[0] < now + 120 * DAY:
            continue
        title = re.sub(r"\b(is|are|will be|due|on|by|the|a|an|we have|there is|there's|have)\b\s*$", "", re.sub(r"\s+", " ", got[1]).strip(" ,.:;-"), flags=re.I).strip(" ,.:;-")
        title = re.sub(r"^(the|a|an|we have a|there is a|there's a)\s+", "", title, flags=re.I)[:100]
        if len(title) < 3:
            continue
        out.append({"title": title[0].upper() + title[1:], "due": got[0], "kind": "exam" if TEST_RE.search(s) else "assignment", "project": project})
    return out[:5]


def detail_alerts(c, text, project="", src="checks", now=None):
    """Offer each new detail as an alert with an Add button. Nothing is added until you tap."""
    now = now or time.time()
    new = []
    for x in details_from(text, project, now):
        day = _day(x["due"])
        have = [r["title"].lower() for r in c.execute("SELECT title FROM deadlines WHERE done IS NULL AND due BETWEEN ? AND ?", (x["due"] - DAY, x["due"] + DAY))]
        words = set(re.findall(r"\w{3,}", x["title"].lower()))
        if any(len(words & set(re.findall(r"\w{3,}", h))) >= max(1, len(words) // 2) for h in have):
            continue
        key = "detail:" + hashlib.sha1(f"{x['title'].lower()}|{day}".encode()).hexdigest()[:16]
        a = raise_alert(c, {"key": key, "kind": "detail", "level": "info", "title": f"You wrote: {x['title']}, {assistant.day_words(x['due'], now)}", "body": "Not in your deadlines yet." + (f" ({project})" if project and project != "General" else ""),
                            "act": {"deadline": x, "label": "Add the deadline"}}, src, now)
        if a:
            new.append(a)
    return new


def new_notes(c, now=None):
    """Notes written since the last look (never office ones), for the rule-based detail check."""
    last = get(c, "last_note")
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM notes").fetchone()[0]
    put(c, "last_note", top, now)
    if last is None:
        return []
    office = assistant.office_projects(c)
    return [dict(r) for r in c.execute("SELECT id, project, text FROM notes WHERE id > ? AND kind IN ('note', 'voice', 'photo') ORDER BY id LIMIT 20", (last,)) if r["project"] not in office]


# ---------------- rules: when this happens, do that ----------------

SPECIAL = (r"show\s*:\s*\S.*", r"phone\s*:\s*\S.*", r"ask\s*:\s*\S.*", r"buzz", r"wake pc", r"send turn-?in(?:\s+\S.*)?")


def step_ok(step, is_command):
    return any(re.fullmatch(p, step, re.I) for p in SPECIAL) or is_command(re.sub(r"\{\w+\}", "x", step))


def rule_clean(body, is_command):
    name = _clip(body.get("name"), 60)
    kind = str(body.get("when_kind") or "")
    arg = _clip(body.get("when_arg"), 60).lower()
    if not name:
        raise WatchError("Give the rule a name")
    if kind not in WHENS:
        raise WatchError("Pick when the rule should run")
    if kind == "time":
        m = re.fullmatch(r"(\d{1,2}):(\d{2})(?:\s+(daily|weekdays|weekends))?", arg)
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            raise WatchError("Write the time like 19:00, and optionally weekdays or weekends after it")
        arg = f"{int(m.group(1)):02d}:{m.group(2)} {m.group(3) or 'daily'}"
    elif kind == "due_in":
        if not re.fullmatch(r"\d{1,3}", arg) or not 1 <= int(arg) <= 168:
            raise WatchError("Write how many hours before, from 1 to 168")
    elif kind == "alert":
        if arg not in KIND_WORDS and arg != "any":
            raise WatchError("Pick which kind of alert")
    else:
        arg = ""
    raw = body.get("steps")
    steps = [_clip(s, 200) for s in (raw.split("\n") if isinstance(raw, str) else raw or []) if _clip(s, 200)]
    if not steps:
        raise WatchError("Add at least one step")
    if len(steps) > MAX_STEPS:
        raise WatchError(f"A rule can have up to {MAX_STEPS} steps")
    for s in steps:
        if not step_ok(s, is_command):
            raise WatchError(f'"{s}" isn\'t a step the hub knows. Use an instant command, or show:, phone:, ask:, buzz, wake pc, send turn-in.')
    return {"name": name, "when_kind": kind, "when_arg": arg, "steps": steps, "ask_first": 1 if body.get("ask_first") else 0}


def rule_row(r):
    d = dict(r)
    d["steps"] = json.loads(d["steps"] or "[]")
    arg = d["when_arg"]
    d["when_words"] = {"time": f"At {arg.split(' ')[0]}, {arg.split(' ')[-1]}" if arg else "", "alert": "When the lookout flags: " + ("anything" if arg == "any" else KIND_WORDS.get(arg, arg).lower()),
                       "due_in": f"{arg} hours before something is due"}.get(d["when_kind"], WHENS.get(d["when_kind"], ""))
    return d


def rules(c):
    return [rule_row(r) for r in c.execute("SELECT * FROM rules ORDER BY id DESC")]


def rule_save(c, body, is_command, now=None):
    r = rule_clean(body, is_command)
    if body.get("id"):
        c.execute("UPDATE rules SET name = ?, when_kind = ?, when_arg = ?, steps = ?, ask_first = ? WHERE id = ?", (r["name"], r["when_kind"], r["when_arg"], json.dumps(r["steps"]), r["ask_first"], int(body["id"])))
        return int(body["id"])
    if c.execute("SELECT COUNT(*) FROM rules").fetchone()[0] >= 40:
        raise WatchError("That's a lot of rules. Remove one first.")
    rid = c.execute("INSERT INTO rules (name, when_kind, when_arg, steps, ask_first, created) VALUES (?,?,?,?,?,?)", (r["name"], r["when_kind"], r["when_arg"], json.dumps(r["steps"]), r["ask_first"], now or time.time())).lastrowid
    log(c, "you", "Made a rule: " + r["name"], now=now)
    return rid


def rule_delete(c, rid):
    c.execute("DELETE FROM rules WHERE id = ?", (int(rid),))
    c.execute("DELETE FROM rule_fired WHERE rule_id = ?", (int(rid),))


def rule_switch(c, rid, on):
    c.execute("UPDATE rules SET is_on = ? WHERE id = ?", (1 if on else 0, int(rid)))


def happenings(c, now=None):
    """What happened since the last look that a rule might care about. The first look only sets the marks."""
    now = now or time.time()
    out = {"deadline": [], "grade": [], "page": []}
    marks = get(c, "marks")
    tops = {"d": c.execute("SELECT COALESCE(MAX(id), 0) FROM deadlines").fetchone()[0], "s": c.execute("SELECT COALESCE(MAX(id), 0) FROM school_items").fetchone()[0],
            "g": c.execute("SELECT COALESCE(MAX(id), 0) FROM grade_changes").fetchone()[0], "p": c.execute("SELECT COALESCE(MAX(id), 0) FROM page_watch_events").fetchone()[0]}
    put(c, "marks", tops, now)
    if not marks:
        return out
    for r in c.execute("SELECT * FROM deadlines WHERE id > ? AND done IS NULL ORDER BY id LIMIT 10", (marks.get("d", 0),)):
        out["deadline"].append({"key": f"d{r['id']}", "title": r["title"], "class": r["project"], "when": assistant.day_words(r["due"], now)})
    for r in c.execute("SELECT * FROM school_items WHERE id > ? AND kind = 'assignment' AND done = 0 AND due > ? ORDER BY id LIMIT 10", (marks.get("s", 0), now)):
        out["deadline"].append({"key": f"s{r['id']}", "title": r["title"], "class": r["course"] or "", "when": assistant.day_words(r["due"], now)})
    for r in c.execute("SELECT * FROM grade_changes WHERE id > ? ORDER BY id LIMIT 10", (marks.get("g", 0),)):
        out["grade"].append({"key": f"g{r['id']}", "title": f"{r['course']}: {r['was'] or 'no grade'} to {r['now']}", "class": r["course"], "when": "just now"})
    for r in c.execute("SELECT e.id, w.title FROM page_watch_events e JOIN page_watches w ON w.id = e.watch_id WHERE e.id > ? AND e.changed = 1 ORDER BY e.id LIMIT 10", (marks.get("p", 0),)):
        out["page"].append({"key": f"p{r['id']}", "title": r["title"], "class": "", "when": "just now"})
    return out


def due_rules(c, new_alerts, events, now=None):
    """Which rules should run now, each with what set it off. Each (rule, cause) pair runs once."""
    now = now or time.time()
    d = datetime.datetime.fromtimestamp(now)
    todo = []
    for r in rules(c):
        if not r["is_on"]:
            continue
        hits = []
        if r["when_kind"] == "time":
            hhmm, days = r["when_arg"].split(" ")
            at = d.replace(hour=int(hhmm[:2]), minute=int(hhmm[3:]), second=0, microsecond=0)
            okday = days == "daily" or (days == "weekdays") == (d.weekday() < 5)
            if okday and 0 <= (d - at).total_seconds() < 1800:
                hits.append({"key": str(d.date()), "title": r["name"], "class": "", "when": hhmm})
        elif r["when_kind"] == "alert":
            hits = [{"key": a["key"], "title": a["title"], "class": "", "when": "now"} for a in new_alerts if r["when_arg"] in ("any", a["kind"]) and a["src"] != "rule"]
        elif r["when_kind"] == "due_in":
            for x in assistant.due_list(c, 8, now=now):
                if 0 < x["due"] - now <= int(r["when_arg"]) * 3600:
                    hits.append({"key": f"{x['title']}:{int(x['due'])}", "title": x["title"], "class": x["project"], "when": x["when"]})
        else:
            hits = events.get(r["when_kind"], [])
        for h in hits[:5]:
            if c.execute("SELECT 1 FROM rule_fired WHERE rule_id = ? AND key = ?", (r["id"], h["key"])).fetchone():
                continue
            if c.execute("SELECT COUNT(*) FROM rule_fired WHERE rule_id = ? AND ts > ?", (r["id"], now - DAY)).fetchone()[0] >= MAX_RULE_RUNS:
                break
            c.execute("INSERT INTO rule_fired (rule_id, key, ts) VALUES (?,?,?)", (r["id"], h["key"], now))
            todo.append((r, h))
    c.execute("DELETE FROM rule_fired WHERE ts < ?", (now - 60 * DAY,))
    return todo


def fill_in(step, ctx):
    return re.sub(r"\{(title|class|when)\}", lambda m: str(ctx.get(m.group(1)) or ""), step)


async def run_rule(env, rule, ctx, by_hand=False):
    """Run a rule's steps. env carries what only the app can do: db, quick, wake, buzz, ask, send_turnins."""
    db, said = env["db"], []
    if rule["ask_first"] and not by_hand:
        with db() as c:
            raise_alert(c, {"key": f"rule:{rule['id']}:{ctx['key']}", "kind": "rule", "level": "heads", "title": f"Run your rule {rule['name']}?", "body": ctx.get("title") or "",
                            "act": {"rule": rule["id"], "ctx": ctx, "label": "Run it"}}, "rule")
        return ["Asked you first."]
    for raw in rule["steps"]:
        step = fill_in(raw, ctx)
        head, _, rest = step.partition(":")
        low = head.strip().lower()
        try:
            if low in ("show", "phone") and rest.strip():
                with db() as c:
                    raise_alert(c, {"key": f"note:{rule['id']}:{ctx['key']}:{len(said)}", "kind": "note", "level": "heads" if low == "phone" else "info", "title": rest.strip(), "body": f"From your rule {rule['name']}", "act": {}}, "rule")
                said.append(("Sent to your phone: " if low == "phone" else "Showed: ") + rest.strip())
            elif low == "ask" and rest.strip():
                text = await env["ask"](rest.strip())
                with db() as c:
                    raise_alert(c, {"key": f"note:{rule['id']}:{ctx['key']}:{len(said)}", "kind": "note", "level": "info", "title": rest.strip(), "body": text, "act": {}}, "rule")
                said.append("Asked the brain: " + rest.strip())
            elif re.fullmatch(r"buzz", step, re.I):
                env["buzz"]("heads")
                said.append("Buzzed.")
            elif re.fullmatch(r"wake pc", step, re.I):
                env["wake"]()
                said.append("Sent the wake signal to your PC.")
            elif re.match(r"send turn-?in", step, re.I):
                said.append(await env["send_turnins"](re.sub(r"^send turn-?in\s*", "", step, flags=re.I).strip()))
            else:
                r = env["quick"](step)
                said.append(f"{step}: {_clip(r['reply'], 160)}" if r else f"{step}: that isn't a command any more")
                if r and r.get("reply") and len(rule["steps"]) == 1:
                    with db() as c:
                        raise_alert(c, {"key": f"note:{rule['id']}:{ctx['key']}:0", "kind": "note", "level": "info", "title": rule["name"], "body": r["reply"], "act": {"cmd": step, "label": "Show it in full"}}, "rule")
        except Exception as e:
            said.append(f"{step}: didn't work ({_clip(e, 120)})")
    with db() as c:
        c.execute("UPDATE rules SET runs = runs + 1, last = ? WHERE id = ?", (time.time(), rule["id"]))
        log(c, "you" if by_hand else "rule", f"Ran your rule {rule['name']}" + (f" (set off by: {ctx['title']})" if ctx.get("title") and ctx["title"] != rule["name"] else ""), " | ".join(said))
    return said


def rule_from_words(text):
    """A plain sentence into a rule, by pattern. Good for the common shapes; the brain handles the rest."""
    t = " ".join(str(text or "").split())
    low = t.lower()
    m = re.match(r"(?:every ?day|daily|each day|on weekdays|weekdays|on weekends|weekends)?\s*at (\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?: on (weekdays|weekends))?[, ]+(?:then )?(.+)", low)
    if m:
        h = int(m.group(1)) % 12 + (12 if m.group(3) == "pm" else 0) if m.group(3) else int(m.group(1))
        days = m.group(4) or ("weekdays" if "weekday" in low[:14] else "weekends" if "weekend" in low[:14] else "daily")
        return {"name": _clip(t, 40), "when_kind": "time", "when_arg": f"{h:02d}:{m.group(2) or '00'} {days}", "steps": [m.group(5).strip()]}
    m = re.match(r"(\d{1,3}) hours? before (?:something|anything|it|a deadline|an assignment)(?: is)? ?(?:due)?[, ]+(?:then )?(.+)", low)
    if m:
        return {"name": _clip(t, 40), "when_kind": "due_in", "when_arg": m.group(1), "steps": [m.group(2).strip()]}
    for kind, pat in (("grade", r"when (?:a |my )?grades? (?:posts?|changes?|drops?|comes? in)"), ("deadline", r"when (?:a |an )?new (?:deadline|assignment|homework)(?: shows up| appears| is added| comes in)?"),
                      ("page", r"when (?:a |the )?(?:watched )?page changes")):
        m = re.match(pat + r"[, ]+(?:then )?(.+)", low)
        if m:
            return {"name": _clip(t, 40), "when_kind": kind, "when_arg": "", "steps": [m.group(1).strip()]}
    return None


def rule_prompt(text, commands):
    return [{"role": "system", "content": "You turn one sentence into a rule for a student's home hub. Reply with ONLY a JSON object, no other words: "
             '{"name": short name, "when_kind": one of time|alert|deadline|grade|page|due_in, "when_arg": string, "steps": [strings]}. '
             'when_arg: for time "HH:MM daily" or "HH:MM weekdays" or "HH:MM weekends" (24 hour); for due_in the number of hours; for alert one of '
             + ", ".join(KIND_WORDS) + ", any; otherwise empty. Each step is exactly one of these instant commands: " + ", ".join(commands)
             + '; or "show: words" (put words on the screen), "phone: words" (send words to the phone), "ask: question" (ask the brain), "buzz", "wake pc", "send turn-in". '
             "Steps may use {title}, {class} and {when} for the thing that set the rule off. At most 6 steps."},
            {"role": "user", "content": _clip(text, 500)}]


def pull_json(text):
    """The first JSON object or list in a brain's reply."""
    text = assistant.clean(text or "")
    for opener, closer in (("[", "]"), ("{", "}")) if text.lstrip().startswith("[") or ("[" in text and "{" in text and text.index("[") < text.index("{")) else (("{", "}"), ("[", "]")):
        a, b = text.find(opener), text.rfind(closer)
        if a >= 0 and b > a:
            try:
                return json.loads(text[a:b + 1])
            except ValueError:
                continue
    return None


# ---------------- the brain's second look ----------------

def picture(c, cfg, now=None, online=False):
    """What the brain is shown: deadlines, to-dos, grades, goals and what's already flagged. Office things are left out for an online brain."""
    now = now or time.time()
    office = assistant.office_projects(c) if online else set()
    due = [x for x in assistant.due_list(c, 10, now=now) if x["project"] not in office]
    tasks = planner.tasks(c)
    lines = ["Now: " + datetime.datetime.fromtimestamp(now).strftime("%A %d %B %Y, %H:%M"), f"Bedtime: {daily.bedtime(cfg)[0]}:{daily.bedtime(cfg)[1]:02d}", "", "Due in the next 10 days:"]
    lines += [f"- {x['title']} ({x['project'] or 'no class'}, {x['kind']}), {'LATE, was ' if x['late'] else ''}{x['when']}" for x in due[:40]] or ["- nothing"]
    lines += ["", "To-dos:"] + ([f"- [{col}] {t['title']}" for col in ("now", "next") for t in tasks[col][:12]] or ["- none"])
    g = sites.grades(c) if assistant._has(c, "grade_changes") else {}
    if g:
        lines += ["", "Grades:"] + [f"- {v['course']}: {v['words']}" for v in list(g.values())[:12]]
    gs = goals(c, now)
    if gs:
        lines += ["", "Goals:"] + [f"- {x['goal']} by {_day(x['due'])}: {x['done']} of {len(x['steps'])} steps done, {x['pace']}" for x in gs]
    mem = assistant.memory_block(c, budget=1200)
    if mem:
        lines += ["", "Things he asked you to remember:", mem]
    flagged = [a["title"] for a in alerts(c, now)]
    lines += ["", "Already flagged (do not repeat these):"] + ([f"- {t}" for t in flagged[:20]] or ["- nothing"])
    return "\n".join(lines)


def review_messages(c, cfg, now=None, online=False):
    return [{"role": "system", "content": "You are the lookout for a high school student's home hub. Read the picture and find up to 3 things he would want to know right now "
             "that are NOT already flagged: a risk, a clash, a forgotten step, a smarter order to do things in, something that needs starting today to be done in time. "
             "Be specific and use the real titles. Say nothing rather than pad: an empty list is a good answer. Do not invent facts that are not in the picture. "
             'Reply with ONLY a JSON list: [{"title": one short sentence, "why": one or two sentences, "level": "heads" or "info", "command": ""}]. '
             'command may be one of: due, late, week, plan tonight, tasks, grades, cards, or "focus on <title>"; otherwise leave it empty.'},
            {"role": "user", "content": picture(c, cfg, now, online)}]


def review_take(c, reply, is_command, now=None):
    """Turn the brain's reply into alerts. Anything malformed is dropped."""
    data = pull_json(reply)
    new = []
    for x in (data if isinstance(data, list) else [])[:3]:
        if not isinstance(x, dict) or not _clip(x.get("title"), 160):
            continue
        title = _clip(x["title"], 160)
        cmd = _clip(x.get("command"), 120)
        a = raise_alert(c, {"key": "brain:" + hashlib.sha1(re.sub(r"\W+", "", title.lower()).encode()).hexdigest()[:16], "kind": "brain", "level": "heads" if x.get("level") == "heads" else "info",
                            "title": title, "body": _clip(x.get("why"), 400), "act": {"cmd": cmd, "label": "Do that"} if cmd and is_command(cmd) else {}}, "brain", now)
        if a:
            new.append(a)
    return new


def review_due(c, cfg, now=None):
    """The slot (like '2026-11-25:15') the brain should look at now, or None."""
    now = now or time.time()
    d = datetime.datetime.fromtimestamp(now)
    if not brain_on(cfg):
        return None
    for hr in REVIEW_HOURS:
        slot = f"{d.date()}:{hr}"
        if hr <= d.hour < hr + 3 and get(c, "review") != slot:
            return slot
    return None


async def think(app, cfg, db, messages, max_tokens=900):
    """One quiet call to the brain, inside the daily limit, counted in today's use."""
    b = assistant.brain_cfg(cfg)
    cap = assistant.daily_cap(cfg)
    with db() as c:
        use = assistant.today_use(c)
    if not b["local"] and cap and use["tokens_in"] + use["tokens_out"] >= cap:
        raise assistant.AssistantError("Today's limit for the online brain is used up")
    msg, usage = await assistant.chat(app, cfg, messages, timeout=900 if b["local"] else 240, max_tokens=max_tokens)
    with db() as c:
        c.execute("INSERT INTO assistant_log (ts, brain, tokens_in, tokens_out) VALUES (?,?,?,?)", (time.time(), b["name"], int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)))
    return assistant.clean(msg.get("content") or "")


# ---------------- the goal coach ----------------

def goals(c, now=None):
    now = now or time.time()
    out = []
    for r in c.execute("SELECT * FROM coach_goals WHERE status = 'active' ORDER BY due"):
        d = dict(r)
        d["steps"] = json.loads(d["steps"] or "[]")
        d["done"] = sum(1 for s in d["steps"] if s["done"])
        should = sum(1 for s in d["steps"] if s["by"] < now)
        behind = should - d["done"]
        d["pace"] = "finished" if d["steps"] and d["done"] == len(d["steps"]) else "on pace" if behind <= 0 else f"{behind} step{'' if behind == 1 else 's'} behind"
        d["due_words"] = assistant.day_words(d["due"], now)
        out.append(d)
    return out


def even_steps(goal, due, now=None, texts=None):
    """Spread steps evenly from now to the date. With no steps given, one check-in per week."""
    now = now or time.time()
    if not texts:
        weeks = max(2, min(8, int((due - now) // (7 * DAY)) or 2))
        texts = [f"Week {i + 1} of {weeks}: put in a session and note what moved" for i in range(weeks - 1)] + ["Finish and check it against the goal"]
    n = len(texts)
    return [{"text": _clip(t, 200), "by": now + (due - now) * (i + 1) / n, "done": False} for i, t in enumerate(texts)]


def goal_prompt(goal, due, now=None):
    days = int((due - (now or time.time())) // DAY)
    return [{"role": "system", "content": "Break a student's goal into 3 to 8 concrete steps in the order to do them, each small enough to finish in about a week, each starting with a verb. "
             'Reply with ONLY a JSON list of strings.'}, {"role": "user", "content": f"Goal: {_clip(goal, 300)}\nDays until it must be done: {days}"}]


def goal_add(c, goal, due, texts=None, project="", made_by="", now=None):
    now = now or time.time()
    goal = _clip(goal, 200)
    if not goal:
        raise WatchError("Say what the goal is")
    if not due or due < now + DAY:
        raise WatchError("Pick a date at least a day away")
    texts = [_clip(t, 200) for t in (texts or []) if _clip(t, 200)][:10]
    gid = c.execute("INSERT INTO coach_goals (goal, project, due, steps, made_by, created) VALUES (?,?,?,?,?,?)", (goal, _clip(project, 80), float(due), json.dumps(even_steps(goal, due, now, texts)), made_by, now)).lastrowid
    log(c, "you", "Set a goal: " + goal, f"{len(texts) or 'weekly'} steps" + (f", split by {made_by}" if made_by else ""), undo={"t": "goal", "id": gid}, now=now)
    return gid


def goal_step(c, gid, idx, done):
    r = c.execute("SELECT steps FROM coach_goals WHERE id = ?", (int(gid),)).fetchone()
    if not r:
        raise WatchError("That goal is gone")
    steps = json.loads(r["steps"])
    if not 0 <= int(idx) < len(steps):
        raise WatchError("That step is gone")
    steps[int(idx)]["done"] = bool(done)
    c.execute("UPDATE coach_goals SET steps = ? WHERE id = ?", (json.dumps(steps), int(gid)))


def goal_delete(c, gid):
    c.execute("DELETE FROM coach_goals WHERE id = ?", (int(gid),))


# ---------------- the night shift ----------------

def night_at(cfg):
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(cfg.get("night_at") or "02:30"))
    h, mi = (int(m.group(1)), int(m.group(2))) if m else (2, 30)
    return (h, mi) if h <= 6 and mi < 60 else (2, 30)


def night_due(c, cfg, now=None):
    now = now or time.time()
    d = datetime.datetime.fromtimestamp(now)
    h, mi = night_at(cfg)
    return cfg.get("night_on", True) is not False and (h, mi) <= (d.hour, d.minute) and d.hour < 7 and get(c, "night") != str(d.date())


def night_notes(c, since, online):
    office = assistant.office_projects(c)
    rows = [dict(r) for r in c.execute("SELECT id, project, text FROM notes WHERE created > ? AND kind IN ('note', 'voice', 'photo', 'source') ORDER BY id DESC LIMIT 30", (since,))]
    return [r for r in rows if not (online and r["project"] in office)]


def facts_prompt(notes):
    body = "\n\n".join(f"[{n['project']}]\n{n['text'][:1500]}" for n in notes)[:9000]
    return [{"role": "system", "content": "These are notes a student wrote today. Pick out up to 5 facts worth remembering for weeks: a teacher's rule, how something is graded, "
             "what a test will cover, a room or time change, a promise he made. Not lesson content, and not dates of tests or assignments (those are handled elsewhere). "
             'Each fact is one plain sentence that makes sense alone. Reply with ONLY a JSON list: [{"text": sentence, "class": class name or ""}]. An empty list is fine.'},
            {"role": "user", "content": body}]


def brief_prompt(c, cfg, did, now=None, online=False):
    return [{"role": "system", "content": "Write the student's morning brief: 2 or 3 short plain sentences on what matters most today and what to start with. "
             "Use the real titles. No greeting, no list, no advice that isn't tied to something in the picture."},
            {"role": "user", "content": picture(c, cfg, now, online) + ("\n\nDone overnight: " + "; ".join(did) if did else "")}]


async def night(app, env, now=None):
    """The night's work. Every part is optional: with no brain it does the rule-based parts and says so."""
    cfg, db = env["cfg"], env["db"]
    now = now or time.time()
    b = assistant.brain_cfg(cfg)
    online, did, missed = not b["local"], [], []
    with db() as c:
        notes = night_notes(c, now - DAY, online)
        for n in notes:
            if detail_alerts(c, n["text"], n["project"], "night", now):
                did.append(f"found a date in your {n['project']} notes")
        tests = [x for x in assistant.due_list(c, 3, now=now) if not x["late"] and x["project"] and (x["kind"] in ("exam", "quiz", "test") or TEST_RE.search(x["title"]))]
        office = assistant.office_projects(c)
    if brain_on(cfg):
        if notes:
            try:
                data = pull_json(await think(app, cfg, db, facts_prompt(notes), 700))
                with db() as c:
                    for x in (data if isinstance(data, list) else [])[:5]:
                        text = _clip(x.get("text") if isinstance(x, dict) else "", 300)
                        if text and secretish.why_secret(text):                    # never offer to remember a password, key, card or SSN
                            did.append("left out a detail that looked like a secret")
                            continue
                        if text and raise_alert(c, {"key": "detail:" + hashlib.sha1(text.lower().encode()).hexdigest()[:16], "kind": "detail", "level": "info", "title": "Worth remembering? " + text,
                                                    "body": "From today's notes.", "act": {"remember": text, "project": _clip(x.get("class"), 80), "label": "Remember it"}}, "night", now):
                            did.append("picked out a detail to remember")
            except assistant.AssistantError as e:
                missed.append(f"reading today's notes ({e})")
        for x in tests[:2]:
            if online and x["project"] in office:
                continue
            with db() as c:
                recent = c.execute("SELECT 1 FROM study_items WHERE project = ? AND kind = 'flashcards' AND created > ?", (x["project"], now - 3 * DAY)).fetchone()
                sources = [] if recent else study.gather(c, x["project"], 6000)
            if recent or not sources:
                continue
            try:
                ins, material = study.prompt("flashcards", x["project"], sources, x["title"], small=b["own"])
                content = study.parse("flashcards", await think(app, cfg, db, [{"role": "system", "content": ins}, {"role": "user", "content": material}], 1800))
                with db() as c:
                    iid = study.save_item(c, x["project"], "flashcards", content, b["name"], x["title"])
                    log(c, "night", f"Made flashcards for {x['title']}", x["project"], undo={"t": "cards", "id": iid}, now=now)
                did.append(f"made flashcards for {x['title']}")
            except (assistant.AssistantError, study.StudyError) as e:
                missed.append(f"flashcards for {x['title']} ({e})")
        try:
            with db() as c:
                msgs = brief_prompt(c, cfg, did, now, online)
            brief = _clip(await think(app, cfg, db, msgs, 300), 500)
            if brief:
                with db() as c:
                    put(c, "brief", {"day": str(_day(now)), "text": brief, "by": b["name"]}, now)
                did.append("wrote your morning brief")
        except assistant.AssistantError as e:
            missed.append(f"the morning brief ({e})")
    else:
        missed.append("the parts that need a brain (none is set up, or the brain is switched off for the lookout)")
    with db() as c:
        put(c, "night", str(_day(now)), now)
        put(c, "night_report", {"at": now, "did": did, "missed": missed}, now)
        log(c, "night", "Night shift: " + (", ".join(did) if did else "nothing needed doing"), ("Skipped: " + "; ".join(missed)) if missed else "", now=now)
        if did:
            raise_alert(c, {"key": f"night:{_day(now)}", "kind": "night", "level": "info", "title": "While you slept: " + ", ".join(did[:4]), "body": "", "act": {"app": "night", "label": "See it"}}, "night", now)
    return {"did": did, "missed": missed}


# ---------------- one turn of the loop ----------------

async def tick(app, env, now=None, force_brain=False):
    """Checks, new details, the brain's look when it's time, rules, and the night shift. -> the alerts that are new."""
    cfg, db = env["cfg"], env["db"]
    now = now or time.time()
    if not is_on(cfg):
        return []
    with db() as c:
        top = c.execute("SELECT COALESCE(MAX(id), 0) FROM alerts").fetchone()[0]
        new = sync(c, scan(c, cfg, now), now)
        for n in new_notes(c, now):
            new += detail_alerts(c, n["text"], n["project"], "checks", now)
        slot = review_due(c, cfg, now) or ("forced" if force_brain and brain_on(cfg) else None)
        if slot:
            put(c, "review", slot, now)
            msgs = review_messages(c, cfg, now, online=not assistant.brain_cfg(cfg)["local"])
    if slot:
        try:
            reply = await think(app, cfg, db, msgs, 700)
            with db() as c:
                got = review_take(c, reply, env["is_command"], now)
                put(c, "review_said", {"at": now, "found": len(got), "error": ""}, now)
                if not got:
                    log(c, "brain", "The brain looked and had nothing to add", now=now)
            new += got
        except assistant.AssistantError as e:
            with db() as c:
                put(c, "review_said", {"at": now, "found": 0, "error": str(e)}, now)
        if env.get("autopilot") and cfg.get("autopilot_on", True) is not False:        # its own turn: it may do a few things, all logged
            try:
                await env["autopilot"](now)
            except assistant.AssistantError:
                pass
    with db() as c:
        todo = due_rules(c, new, happenings(c, now), now)
    for rule, ctx in todo:
        await run_rule(env, rule, ctx)
    with db() as c:
        run_night = night_due(c, cfg, now)
        put(c, "tick", now, now)
    if run_night:
        await night(app, env, now)
    with db() as c:                                           # everything raised this turn, including what rules and the night shift said
        new = [alert_row(r) for r in c.execute("SELECT * FROM alerts WHERE id > ? AND state = 'new' ORDER BY id", (top,))]
    loud = [a for a in new if a["level"] in ("urgent", "heads")]
    loud = welcome.gate_alerts(db, loud, now)                 # learned: hold low-value buzzes for the digest (urgent always buzzes; fails open)
    if loud and not quiet(cfg, now):
        env["buzz"]("urgent" if any(a["level"] == "urgent" for a in loud) else "heads")
    return new


def overview(c, cfg, now=None):
    now = now or time.time()
    b = assistant.brain_cfg(cfg)
    brief = get(c, "brief") or {}
    return {"on": is_on(cfg), "alerts": alerts(c, now), "muted": [{"kind": k, "words": KIND_WORDS.get(k, k)} for k in sorted(muted(c))],
            "brain": {"on": cfg.get("lookout_brain", True) is not False, "ready": bool(b["url"]), "name": b["name"], "local": b["local"], "times": [f"{h}:00" for h in REVIEW_HOURS], "said": get(c, "review_said")},
            "night": {"on": cfg.get("night_on", True) is not False, "at": "%02d:%02d" % night_at(cfg), "report": get(c, "night_report")},
            "brief": brief if brief.get("day") == str(_day(now)) else None, "quiet": quiet(cfg, now), "bedtime": "%d:%02d" % daily.bedtime(cfg), "last": get(c, "tick"),
            "kinds": KIND_WORDS, "whens": WHENS}


def now_view(c, cfg, now=None):
    """The small answer the screens ask for twice a minute."""
    now = now or time.time()
    if not is_on(cfg):
        return {"on": False, "alerts": [], "pop": [], "count": 0}
    rows = alerts(c, now)
    return {"on": True, "count": len(rows), "alerts": rows[:4], "pop": [] if quiet(cfg, now) else [a for a in rows if a["level"] == "urgent" and not a["popped"]][:1]}


def phone_feed(c, after, now=None):
    """What the phone page shows and buzzes for: urgent and heads-up alerts newer than the last one it saw."""
    rows = [a for a in alerts(c, now) if a["level"] in ("urgent", "heads")]
    return {"alerts": [{k: a[k] for k in ("id", "level", "title", "body")} for a in rows], "new": [a["id"] for a in rows if a["id"] > int(after or 0)], "last": max([a["id"] for a in rows] + [int(after or 0)])}
