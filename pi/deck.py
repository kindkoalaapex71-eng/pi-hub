# The command deck's extras: macros (one tap, several steps) and progress (XP, level, streak).
#
# Macros: a named list of steps. A step is one of the assistant's instant commands ("next", "timer 25",
#   "done: water"), or at most one "ask: ..." step, which is a question for the brain. Instant steps run on the Pi by
#   rules. The ask step is handed to the screen, which sends it to the brain like any typed question; a tag tap
#   skips it, so a tap can never spend anything.
# Progress: nothing is stored. XP is worked out from things that really happened and are already saved: a deadline
#   handed in, a to-do ticked, a habit day, a finished focus timer, hours clocked, a note written. Delete the thing
#   and its XP goes with it.

import datetime
import json
import math
import re
import time

MAX_STEPS = 8
XP = {"deadline": 25, "task": 8, "habit": 5, "note": 2, "focus_per_min": 0.4, "clock_per_hour": 10}


class DeckError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS macros (id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE, steps TEXT, runs INTEGER DEFAULT 0, last REAL, created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS focus_log (id INTEGER PRIMARY KEY, at REAL, mins REAL)")
    if "title" not in {r[1] for r in c.execute("PRAGMA table_info(focus_log)")}:
        c.execute("ALTER TABLE focus_log ADD COLUMN title TEXT DEFAULT ''")      # what the session was on, so the hub can learn how long things take


# ---------------- macros ----------------

def macro_row(r):
    d = dict(r)
    d["steps"] = json.loads(d["steps"] or "[]")
    return d


def macros(c):
    return [macro_row(r) for r in c.execute("SELECT * FROM macros ORDER BY name COLLATE NOCASE")]


def clean_steps(raw, is_command):
    steps = [" ".join(str(s).split()) for s in (raw.splitlines() if isinstance(raw, str) else raw or [])]
    steps = [s for s in steps if s]
    if not steps:
        raise DeckError("Add at least one step")
    if len(steps) > MAX_STEPS:
        raise DeckError(f"{MAX_STEPS} steps is the most a macro can have")
    asks = 0
    for s in steps:
        if re.match(r"ask\s*:", s, re.I):
            asks += 1
            if not s.split(":", 1)[1].strip():
                raise DeckError("An ask step needs a question after ask:")
        elif re.match(r"(run|macro)\b", s, re.I):
            raise DeckError("A macro can't run another macro")
        elif not is_command(s):
            raise DeckError(f'"{s[:60]}" isn\'t an instant command. Use one from the / list, or start the line with ask: to send it to the brain.')
    if asks > 1:
        raise DeckError("Only one ask step per macro")
    return steps


def save_macro(c, body, is_command):
    name = " ".join(str(body.get("name") or "").split())[:40]
    if not name:
        raise DeckError("Give the macro a name")
    steps = clean_steps(body.get("steps"), is_command)
    mid = body.get("id")
    clash = c.execute("SELECT id FROM macros WHERE name = ? AND id IS NOT ?", (name, mid)).fetchone()
    if clash:
        raise DeckError(f'There is already a macro called "{name}"')
    if mid:
        if not c.execute("UPDATE macros SET name = ?, steps = ? WHERE id = ?", (name, json.dumps(steps), int(mid))).rowcount:
            raise DeckError("That macro is gone")
        return int(mid)
    return c.execute("INSERT INTO macros (name, steps, created) VALUES (?,?,?)", (name, json.dumps(steps), time.time())).lastrowid


def delete_macro(c, mid):
    c.execute("DELETE FROM macros WHERE id = ?", (int(mid),))


def find_macro(c, words):
    words = " ".join(str(words or "").split()).strip(" .?!")
    r = c.execute("SELECT * FROM macros WHERE name = ?", (words,)).fetchone()
    if r:
        return macro_row(r)
    want = re.findall(r"\w+", words.lower())
    hits = [m for m in macros(c) if want and all(w in m["name"].lower() for w in want)]
    if not hits:
        raise DeckError(f'There is no macro called "{words}"')
    if len(hits) > 1:
        raise DeckError("More than one macro matches: " + ", ".join(m["name"] for m in hits[:6]))
    return hits[0]


def ran(c, mid, now=None):
    c.execute("UPDATE macros SET runs = runs + 1, last = ? WHERE id = ?", (now or time.time(), int(mid)))


def merge(name, parts, ask=""):
    """One answer from the answers of each step."""
    out = {"reply": "\n\n".join(f"{step}\n{r['reply']}" for step, r in parts) if len(parts) > 1 else (parts[0][1]["reply"] if parts else ""),
           "proposals": [], "go": [], "remembered": [], "sources": [], "left_out": "", "prepared": False, "brain": "instant", "instant": True, "macro": name}
    for _, r in parts:
        for k in ("proposals", "go", "remembered", "sources"):
            out[k] += r.get(k) or []
        for k in ("timer", "quiz", "open", "reminders"):
            if r.get(k) and not out.get(k):
                out[k] = r[k]
    if ask:
        out["ask"] = ask
        out["reply"] = (out["reply"] + "\n\n" if out["reply"] else "") + "Now asking the brain: " + ask
    return out


# ---------------- progress: XP, level and streak, worked out from what really happened ----------------

def _events(c):
    """(seconds, xp, words) for everything that earns XP."""
    out = []
    for r in c.execute("SELECT title, done FROM deadlines WHERE done IS NOT NULL"):
        out.append((r["done"], XP["deadline"], f"Handed in {r['title']}"))
    for r in c.execute("SELECT title, done FROM tasks WHERE done IS NOT NULL"):
        out.append((r["done"], XP["task"], f"Ticked off {r['title']}"))
    for r in c.execute("SELECT d.day, h.title FROM habit_days d JOIN habits h ON h.id = d.habit_id"):
        try:
            day = datetime.date.fromisoformat(r["day"])
        except ValueError:
            continue
        out.append((datetime.datetime(day.year, day.month, day.day, 12).timestamp(), XP["habit"], f"Habit: {r['title']}"))
    for r in c.execute("SELECT at, mins FROM focus_log"):
        out.append((r["at"], max(1, round(r["mins"] * XP["focus_per_min"])), f"Focused for {int(r['mins'])} min"))
    for r in c.execute("SELECT label, start, stop FROM nfc_sessions WHERE stop IS NOT NULL"):
        hours = (r["stop"] - r["start"]) / 3600
        if hours >= 0.1:
            out.append((r["stop"], max(1, round(min(hours, 8) * XP["clock_per_hour"])), f"Clocked {r['label']}"))
    for r in c.execute("SELECT created, project FROM notes WHERE kind IN ('note', 'photo', 'voice')"):
        out.append((r["created"], XP["note"], f"Note in {r['project']}"))
    return out


def level_of(xp):
    """Level 1 starts at 0 XP; each level takes 100 more than the one before (100, 200, 300, ...)."""
    level = int((1 + math.sqrt(1 + 8 * xp / 100)) / 2)
    floor = 100 * level * (level - 1) // 2
    return level, xp - floor, 100 * level


def progress(c, now=None):
    now = now or time.time()
    today = datetime.datetime.fromtimestamp(now).date()
    ev = _events(c)
    total = sum(x for _, x, _ in ev)
    by_day = {}
    for ts, x, _ in ev:
        d = datetime.datetime.fromtimestamp(ts).date()
        by_day[d] = by_day.get(d, 0) + x
    d = today if today in by_day else today - datetime.timedelta(days=1)      # nothing yet today doesn't break a streak
    streak = 0
    while d in by_day:
        streak, d = streak + 1, d - datetime.timedelta(days=1)
    level, into, need = level_of(total)
    week = [{"day": (today - datetime.timedelta(days=i)).strftime("%a"), "xp": by_day.get(today - datetime.timedelta(days=i), 0)} for i in range(6, -1, -1)]
    recent = [{"text": w, "xp": x, "at": ts} for ts, x, w in sorted(ev, key=lambda e: -e[0])[:10]]
    return {"xp": total, "level": level, "into": into, "need": need, "streak": streak, "today": by_day.get(today, 0), "week": week, "recent": recent,
            "earns": [["Hand in a deadline", XP["deadline"]], ["Tick off a to-do", XP["task"]], ["Tick a habit", XP["habit"]], ["Finish a 25 minute focus timer", round(25 * XP["focus_per_min"])],
                      ["Clock an hour at a tag", XP["clock_per_hour"]], ["Write a note or take a photo note", XP["note"]]]}


def log_focus(c, mins, now=None, title=""):
    try:
        mins = float(mins)
    except (TypeError, ValueError):
        raise DeckError("How many minutes?")
    if not 1 <= mins <= 180:
        raise DeckError("A focus session is between 1 and 180 minutes")
    now = now or time.time()
    last = c.execute("SELECT MAX(at) FROM focus_log").fetchone()[0]
    if last and now - last < mins * 60 * 0.9:                # a session can't finish sooner than it lasts, so XP can't be farmed by tapping
        raise DeckError("That session overlaps the last one")
    c.execute("INSERT INTO focus_log (at, mins, title) VALUES (?,?,?)", (now, mins, " ".join(str(title or "").split())[:160]))
