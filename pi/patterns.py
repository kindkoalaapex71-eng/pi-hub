# Patterns: the hub notices what you usually do and when, and offers it just before you'd do it yourself.
#
# How it works, all of it plain counting on this Pi (no brain, and the log is never sent anywhere):
#   - A small log of what you do: which class or project you open, which commands you run, which macros you tap.
#   - A time pattern is the same thing done on at least 3 different days, around the same time of day, on at least
#     40% of the days you used the hub (weekdays and weekends are counted apart).
#   - A follow-on pattern is "after A you usually do B": B within 10 minutes of A, at least 3 times and at least
#     half the times you did A.
#   - Learned defaults: your usual focus length, when you usually start work, and how long each kind of assignment
#     really took you (from finished focus sessions on work you then handed in).
# Nothing it suggests happens by itself. Looking something up for you ahead of time is the only thing it does
# unasked; starting a timer, opening a page or running a macro is always one tap.
# The log is kept for 60 days. Patterns can be stopped one by one, the whole thing can be switched off, and
# "forget everything" deletes the log.

import datetime
import statistics
import time

DAY = 86400
KEEP_DAYS, LOOK_DAYS = 60, 28
MIN_DAYS, MIN_SHARE = 3, 0.4
WINDOW = 1.0                 # hours either side that still count as "around the same time"
FOLLOW_SECS, FOLLOW_MIN, FOLLOW_SHARE = 600, 3, 0.5

# commands worth learning: (what to type to do it again, how to say it, True if it only looks something up)
COMMANDS = {
    "due": ("due", "check what's due", True), "late": ("late", "check what's late", True), "week": ("week", "look at your week", True), "today": ("today", "check today", True),
    "next": ("next", "ask what to do first", True), "tasks": ("tasks", "look at your to-dos", True), "grades": ("grades", "check your grades", True), "habits": ("habits", "check your habits", True),
    "cards": ("cards", "check your flashcards", True), "reminders": ("reminders", "check your reminders", True), "inbox": ("inbox", "check your inbox", True), "classes": ("classes", "look over your classes", True),
    "timer": ("timer", "start a focus timer", False), "tonight": ("plan tonight", "plan your evening", False), "morning": ("morning", "open the morning page", False), "review": ("weekly review", "do your weekly review", False),
}
CHIP_WORDS = {"due": "What's due", "late": "What's late", "week": "My week", "today": "Today", "next": "What first?", "tasks": "To-dos", "grades": "Grades", "habits": "Habits", "cards": "Flashcards",
              "reminders": "Reminders", "inbox": "Inbox", "classes": "Classes"}
DEFAULT_CHIPS = ["next", "due", "today", "tasks"]


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS activity (id INTEGER PRIMARY KEY, ts REAL, kind TEXT, key TEXT)")
    c.execute("CREATE INDEX IF NOT EXISTS activity_ts ON activity (ts)")
    c.execute("CREATE TABLE IF NOT EXISTS pattern_feedback (pid TEXT PRIMARY KEY, answer TEXT, ts REAL)")


def is_on(cfg):
    return cfg.get("patterns_on", True) is not False


def log(c, kind, key, now=None, gap=1800):
    """Note that something was done. The same thing again within half an hour is one event, not two."""
    key = " ".join(str(key or "").split())[:120]
    if kind not in ("cmd", "open", "macro") or not key or (kind == "cmd" and key not in COMMANDS):
        return False
    now = now or time.time()
    if c.execute("SELECT 1 FROM activity WHERE kind = ? AND key = ? AND ts > ?", (kind, key, now - gap)).fetchone():
        return False
    c.execute("INSERT INTO activity (ts, kind, key) VALUES (?,?,?)", (now, kind, key))
    c.execute("DELETE FROM activity WHERE ts < ?", (now - KEEP_DAYS * DAY,))
    return True


def forget(c):
    c.execute("DELETE FROM activity")
    c.execute("DELETE FROM pattern_feedback")


# ---------------- finding the patterns ----------------

def _when(ts):
    d = datetime.datetime.fromtimestamp(ts)
    return d.date(), d.weekday() < 5, d.hour + d.minute / 60


def clock_words(hour):
    h, m = int(hour), int(round((hour - int(hour)) * 60 / 5) * 5)
    if m == 60:
        h, m = h + 1, 0
    return f"{(h - 1) % 12 + 1}{':%02d' % m if m else ''} {'am' if h % 24 < 12 else 'pm'}"


def say(kind, key):
    if kind == "open":
        return "open " + (key.split("/", 1)[1] if "/" in key else key.capitalize())
    if kind == "macro":
        return f"run {key}"
    return COMMANDS[key][1]


def learn(c, now=None):
    """Every pattern the log supports right now, strongest first."""
    now = now or time.time()
    rows = c.execute("SELECT ts, kind, key FROM activity WHERE ts > ? ORDER BY ts", (now - LOOK_DAYS * DAY,)).fetchall()
    used = {True: set(), False: set()}                       # the days the hub was used at all, weekdays and weekends apart
    groups = {}
    for r in rows:
        date, weekday, hour = _when(r["ts"])
        used[weekday].add(date)
        groups.setdefault((r["kind"], r["key"], weekday), []).append((date, hour))
    out = []
    for (kind, key, weekday), events in groups.items():
        best = set()
        for _, centre in events:                              # the two-hour stretch that holds the most different days
            near = {d for d, h in events if abs(h - centre) <= WINDOW}
            if len(near) > len(best):
                best, mid = near, centre
        if len(best) < MIN_DAYS or len(best) / max(1, len(used[weekday])) < MIN_SHARE:
            continue
        hour = statistics.median(h for d, h in events if abs(h - mid) <= WINDOW)
        days = "weekdays" if weekday else "weekends"
        out.append({"id": f"time|{kind}|{key}|{'wd' if weekday else 'we'}", "type": "time", "kind": kind, "key": key, "weekday": weekday, "hour": hour, "days": len(best), "of": len(used[weekday]),
                    "text": f"You usually {say(kind, key)} around {clock_words(hour)} on {days}.", "why": f"On {len(best)} of the last {len(used[weekday])} {days} you used the hub."})
    count, pairs = {}, {}
    for i, a in enumerate(rows):
        ka = (a["kind"], a["key"])
        count[ka] = count.get(ka, 0) + 1
        for b in rows[i + 1:]:
            if b["ts"] - a["ts"] > FOLLOW_SECS:
                break
            kb = (b["kind"], b["key"])
            if kb != ka:
                pairs[(ka, kb)] = pairs.get((ka, kb), 0) + 1
                break                                         # only the very next different thing counts
    for (ka, kb), n in pairs.items():
        if n >= FOLLOW_MIN and n / count[ka] >= FOLLOW_SHARE:
            out.append({"id": f"then|{ka[0]}|{ka[1]}|{kb[0]}|{kb[1]}", "type": "then", "kind": kb[0], "key": kb[1], "after": list(ka), "days": n, "of": count[ka],
                        "text": f"After you {say(*ka)}, you usually {say(*kb)}.", "why": f"{n} of the last {count[ka]} times."})
    out.sort(key=lambda p: (-(p["days"] / max(1, p["of"])), -p["days"]))
    return out


def feedback(c, pid, answer, now=None):
    """Not now (quiet today), stop (for good) or suggest it again. It applies to the thing itself, so the same
    suggestion doesn't come straight back for a different reason."""
    if answer not in ("ok", "never", "later"):
        raise ValueError("unknown answer")
    now = now or time.time()
    found = learn(c, now)
    mine = next((p for p in found if p["id"] == pid), None)
    ids = {str(pid)[:300]} | ({p["id"] for p in found if action(p) == action(mine)} if mine else set())
    for i in ids:
        if answer == "ok":
            c.execute("DELETE FROM pattern_feedback WHERE pid = ?", (i,))
        else:
            c.execute("INSERT OR REPLACE INTO pattern_feedback (pid, answer, ts) VALUES (?,?,?)", (i, answer, now))


def _quiet(c, now):
    """Patterns you asked it to stop (for good) or not to bring up again today."""
    today = datetime.datetime.fromtimestamp(now).date()
    never, later = set(), set()
    for r in c.execute("SELECT pid, answer, ts FROM pattern_feedback"):
        if r["answer"] == "never":
            never.add(r["pid"])
        elif datetime.datetime.fromtimestamp(r["ts"]).date() == today:
            later.add(r["pid"])
    return never, later


def action(p, focus_mins=25):
    """What one tap would do."""
    if p["kind"] == "open" and p["key"].startswith("app/"):        # an app, opened by its name
        return {"app": p["key"][4:]}
    if p["kind"] == "open":
        return {"go": p["key"].split("/", 1)}
    if p["kind"] == "macro":
        return {"cmd": "run " + p["key"]}
    return {"cmd": f"timer {focus_mins}" if p["key"] == "timer" else COMMANDS[p["key"]][0]}


def suggest(c, now=None, limit=2):
    """What you'd probably do next, right now. Things you already did today, or asked it to stop, are left out."""
    now = now or time.time()
    date, weekday, hour = _when(now)
    never, later = _quiet(c, now)
    start_of_day = datetime.datetime.combine(date, datetime.time()).timestamp()
    done_today = {(r["kind"], r["key"]): r["ts"] for r in c.execute("SELECT kind, key, MAX(ts) AS ts FROM activity WHERE ts >= ? GROUP BY kind, key", (start_of_day,))}
    last = c.execute("SELECT ts, kind, key FROM activity ORDER BY ts DESC LIMIT 1").fetchone()
    focus_mins = focus_default(c)
    out = []
    for p in learn(c, now):
        if p["id"] in never or p["id"] in later:
            continue
        key = (p["kind"], p["key"])
        if p["type"] == "then":
            if not last or [last["kind"], last["key"]] != p["after"] or now - last["ts"] > 240:
                continue                                      # only right after the first thing
            lead = f"You usually {say(*key)} next."
        else:
            if p["weekday"] != weekday or not -0.5 <= hour - p["hour"] <= 0.75:
                continue                                      # from half an hour before your usual time to 45 minutes after
            if key in done_today and _when(done_today[key])[2] > p["hour"] - 1.5:
                continue                                      # already done today
            lead = f"You usually {say(*key)} about now."
        cmd = COMMANDS.get(p["key"]) if p["kind"] == "cmd" else None
        out.append({"id": p["id"], "text": lead, "why": p["why"], "label": {"open": "Open it", "macro": "Run it"}.get(p["kind"], "Show me" if cmd and cmd[2] else "Do it"),
                    "act": action(p, focus_mins), "lookup": bool(cmd and cmd[2]), "first": p["type"] == "then"})
    out.sort(key=lambda s: not s["first"])
    once, seen = [], set()
    for s in out:                                             # the same thing for two reasons is still one suggestion
        what = repr(s["act"])
        if what not in seen:
            seen.add(what); once.append(s)
    return once[:limit]


def chips(c, now=None):
    """The quick buttons under the pill: the lookups you actually use most, or the standard four."""
    now = now or time.time()
    rows = c.execute("SELECT key, COUNT(*) AS n FROM activity WHERE kind = 'cmd' AND ts > ? GROUP BY key HAVING n >= 2 ORDER BY n DESC", (now - LOOK_DAYS * DAY,)).fetchall()
    mine = [r["key"] for r in rows if r["key"] in CHIP_WORDS]
    keys = (mine + [k for k in DEFAULT_CHIPS if k not in mine])[:4]
    return [[COMMANDS[k][0], CHIP_WORDS[k]] for k in keys]


# ---------------- learned defaults ----------------

def _five(x, low, high):
    return int(max(low, min(high, round(x / 5) * 5)))


def focus_default(c):
    """Your usual focus length: the middle of your last 20 finished sessions, once there are 3."""
    mins = [r["mins"] for r in c.execute("SELECT mins FROM focus_log ORDER BY at DESC LIMIT 20")]
    return _five(statistics.median(mins), 10, 90) if len(mins) >= 3 else 25


def usual_start(c, now=None):
    """When you usually start working on a school day: the middle of each day's first focus session. None until 3 days."""
    now = now or time.time()
    first = {}
    for r in c.execute("SELECT at, mins FROM focus_log WHERE at > ? ORDER BY at", (now - LOOK_DAYS * DAY,)):
        date, weekday, hour = _when(r["at"] - r["mins"] * 60)
        if weekday and hour >= 12:
            first.setdefault(date, hour)
    return statistics.median(first.values()) if len(first) >= 3 else None


def learned_estimates(c):
    """How long each kind of work really took: focus minutes logged against deadlines you then handed in. A kind needs 3."""
    done = c.execute("SELECT title, kind FROM deadlines WHERE done IS NOT NULL").fetchall()
    logs = [(str(r["title"] or "").lower(), r["mins"]) for r in c.execute("SELECT title, mins FROM focus_log WHERE title IS NOT NULL AND title != ''")]
    by_kind = {}
    for d in done:
        t = d["title"].lower()
        spent = sum(m for title, m in logs if title == t or title.startswith(t + " (part"))
        if spent >= 5:
            by_kind.setdefault(d["kind"], []).append(spent)
    return {k: _five(statistics.median(v), 10, 180) for k, v in by_kind.items() if len(v) >= 3}


def overview(c, cfg, now=None):
    now = now or time.time()
    never, _ = _quiet(c, now)
    pats = [{"id": p["id"], "text": p["text"], "why": p["why"], "stopped": p["id"] in never} for p in learn(c, now)]
    n, first = c.execute("SELECT COUNT(*), MIN(ts) FROM activity").fetchone()
    start = usual_start(c, now)
    return {"on": is_on(cfg), "patterns": pats, "events": n, "since": datetime.datetime.fromtimestamp(first).strftime("%d %b").lstrip("0") if first else "",
            "days": len({_when(r["ts"])[0] for r in c.execute("SELECT ts FROM activity")}),
            "learned": {"focus": focus_default(c), "focus_known": c.execute("SELECT COUNT(*) FROM focus_log").fetchone()[0] >= 3,
                        "start": clock_words(start) if start is not None else "", "estimates": learned_estimates(c)},
            "rules": {"days": MIN_DAYS, "share": int(MIN_SHARE * 100), "keep": KEEP_DAYS}}
