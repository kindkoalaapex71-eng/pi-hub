# Research Hub - Planner: the small everyday lists, kept on the Pi.
#
#   deadlines  what is due in each class (School)
#   tasks      the Office board: now / next / later / done
#   now        what needs you right now, for the Home screen
#   search     one search across everything saved
#   recap      the week in a few lines

import datetime
import time

DAY = 86400
COLS = ("now", "next", "later", "done")
KINDS = ("assignment", "exam", "project", "reading", "other")


class PlanError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS deadlines (id INTEGER PRIMARY KEY, project TEXT, title TEXT, kind TEXT, due REAL, done REAL, created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY, title TEXT, col TEXT, pos REAL, done REAL, created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS habits (id INTEGER PRIMARY KEY, title TEXT, created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS habit_days (habit_id INTEGER, day TEXT, PRIMARY KEY (habit_id, day))")


# ---------------- deadlines ----------------

def deadline_row(r, now=None):
    d, now = dict(r), now or time.time()
    d["days"] = int((d["due"] - (now - now % DAY)) // DAY) if d["due"] else None      # whole days from today
    d["late"] = bool(d["due"] and d["due"] < now and not d["done"])
    return d


def deadlines(c, project=None, include_done=False):
    q, args = "SELECT * FROM deadlines WHERE 1=1", []
    if project:
        q += " AND project = ?"; args.append(project)
    if not include_done:
        q += " AND done IS NULL"
    return [deadline_row(r) for r in c.execute(q + " ORDER BY due", args)]


def add_deadline(c, project, title, due, kind="assignment"):
    title = (title or "").strip()
    if not title:
        raise PlanError("Give it a title first")
    try:
        due = float(due)
    except (TypeError, ValueError):
        raise PlanError("Pick the day it's due")
    kind = kind if kind in KINDS else "assignment"
    c.execute("INSERT OR IGNORE INTO projects (name, kind) VALUES (?, 'school')", (project,))
    return c.execute("INSERT INTO deadlines (project, title, kind, due, created) VALUES (?,?,?,?,?)", (project, title[:120], kind, due, time.time())).lastrowid


# ---------------- tasks ----------------

def tasks(c):
    rows = [dict(r) for r in c.execute("SELECT * FROM tasks WHERE col != 'done' OR done > ? ORDER BY pos, id", (time.time() - 2 * DAY,))]
    return {col: [t for t in rows if t["col"] == col] for col in COLS}


def add_task(c, title, col="next"):
    title = (title or "").strip()
    if not title:
        raise PlanError("Type the task first")
    col = col if col in COLS else "next"
    return c.execute("INSERT INTO tasks (title, col, pos, created) VALUES (?,?,?,?)", (title[:160], col, time.time(), time.time())).lastrowid


def move_task(c, tid, col):
    if col not in COLS:
        raise PlanError("Unknown column")
    c.execute("UPDATE tasks SET col = ?, pos = ?, done = ? WHERE id = ?", (col, time.time(), time.time() if col == "done" else None, int(tid)))


# ---------------- habits: small things you tick off each day ----------------

def _day(day):
    """The screen sends its own local day, so 'today' is right in its time zone."""
    try:
        return datetime.date.fromisoformat(str(day or "")[:10])
    except ValueError:
        raise PlanError("That day isn't a date")


def habits(c, day):
    today = _day(day)
    out = []
    for h in c.execute("SELECT id, title FROM habits ORDER BY id").fetchall():
        done = {r["day"] for r in c.execute("SELECT day FROM habit_days WHERE habit_id = ?", (h["id"],))}
        d = today if today.isoformat() in done else today - datetime.timedelta(days=1)   # today not ticked yet doesn't break a streak
        streak = 0
        while d.isoformat() in done:
            streak, d = streak + 1, d - datetime.timedelta(days=1)
        week = [(today - datetime.timedelta(days=i)).isoformat() in done for i in range(6, -1, -1)]
        out.append({"id": h["id"], "title": h["title"], "done": today.isoformat() in done, "streak": streak, "week": week})
    return out


def add_habit(c, title):
    title = (title or "").strip()
    if not title:
        raise PlanError("Name the habit first")
    if c.execute("SELECT COUNT(*) FROM habits").fetchone()[0] >= 8:
        raise PlanError("Eight habits is plenty. Remove one first.")
    return c.execute("INSERT INTO habits (title, created) VALUES (?,?)", (title[:60], time.time())).lastrowid


def toggle_habit(c, hid, day):
    day = _day(day).isoformat()
    if c.execute("SELECT 1 FROM habit_days WHERE habit_id = ? AND day = ?", (int(hid), day)).fetchone():
        c.execute("DELETE FROM habit_days WHERE habit_id = ? AND day = ?", (int(hid), day))
        return False
    c.execute("INSERT INTO habit_days (habit_id, day) VALUES (?,?)", (int(hid), day))
    return True


def delete_habit(c, hid):
    c.execute("DELETE FROM habit_days WHERE habit_id = ?", (int(hid),))
    c.execute("DELETE FROM habits WHERE id = ?", (int(hid),))


# ---------------- home: what needs you now ----------------

def now_view(c, events):
    now = time.time()
    soon = [d for d in deadlines(c) if d["due"] <= now + 3 * DAY][:6]
    flows = [dict(r) for r in c.execute(
        "SELECT id, project, question, status, digest_state, error, updated, seen, archived FROM flows WHERE COALESCE(archived, 0) = 0 AND (status = 'review' OR status = 'running' "
        "OR (status IN ('done', 'failed') AND seen = 0)) ORDER BY updated DESC LIMIT 6")]
    import flows as flowmod            # each one says plainly: working, needs you, done or failed
    for f in flows:
        reps = [dict(r) for r in c.execute("SELECT sent, done FROM flow_replies WHERE flow_id = ?", (f["id"],))]
        f["state"], f["state_why"] = flowmod.flow_state(f, reps, now)
        f["label"] = {"needs_you": "Check and send" if f["status"] == "review" else "Needs you", "working": "Team is working",
                      "done": "Answers are in", "failed": "Didn't finish: needs you"}.get(f["state"], f["status"])
    inbox = c.execute("SELECT COUNT(*) FROM inbox WHERE status = 'new' AND NOT (COALESCE(ext_id, '') LIKE 'rss:%' OR COALESCE(ext_id, '') LIKE 'json:%')").fetchone()[0]
    todo = [dict(r) for r in c.execute("SELECT id, title FROM tasks WHERE col = 'now' ORDER BY pos LIMIT 3")]
    study = c.execute("SELECT COUNT(*) FROM study_jobs WHERE status IN ('working', 'waiting')").fetchone()[0]
    import factory                     # Coding > Factory tickets waiting on you (needs you / ready to merge)
    return {"deadlines": soon, "flows": flows, "inbox": inbox, "tasks": todo, "events": events, "study_working": study, "factory": factory.needs_you(c)}


# ---------------- search everything ----------------

def search(c, q, search_notes, limit=8):
    q = (q or "").strip()
    if len(q) < 2:
        return []
    like, out = f"%{q}%", []
    kinds = {r["name"]: (r["kind"] or "general") for r in c.execute("SELECT name, kind FROM projects")}
    realm = lambda p: {"school": "school", "research": "research"}.get(kinds.get(p, "general"), "office")
    for d in c.execute("SELECT * FROM deadlines WHERE title LIKE ? ORDER BY due DESC LIMIT ?", (like, limit)):
        out.append({"type": "Deadline", "title": d["title"], "sub": d["project"], "go": f"school/{d['project']}/due"})
    for f in c.execute("SELECT * FROM flows WHERE question LIKE ? OR digest LIKE ? ORDER BY id DESC LIMIT ?", (like, like, limit)):
        out.append({"type": "Research answer", "title": f["question"][:120], "sub": f["project"], "go": f"research/{f['project']}/ask/{f['id']}"})
    for s in c.execute("SELECT id, project, title, kind FROM study_items WHERE title LIKE ? OR content LIKE ? ORDER BY id DESC LIMIT ?", (like, like, limit)):
        out.append({"type": "Study " + s["kind"], "title": s["title"], "sub": s["project"], "go": f"school/{s['project']}/study"})
    for i in c.execute("SELECT id, project, title FROM ideas WHERE title LIKE ? OR text LIKE ? ORDER BY id DESC LIMIT ?", (like, like, limit)):
        out.append({"type": "Idea", "title": i["title"], "sub": i["project"], "go": "apps/ideas"})
    for t in c.execute("SELECT id, title, col FROM tasks WHERE title LIKE ? ORDER BY id DESC LIMIT ?", (like, limit)):
        out.append({"type": "Task", "title": t["title"], "sub": t["col"], "go": "office/tasks"})
    for n in search_notes(q, None, limit):
        p = n.get("project") or "General"
        page = {"school": "notes", "research": "memory"}.get(realm(p))
        out.append({"type": {"reply": "Chat reply", "photo": "Photo", "source": "Source"}.get(n.get("kind"), "Note"), "title": " ".join(str(n.get("text") or "").split())[:140],
                    "sub": p, "go": f"{realm(p)}/{p}/{page}" if page else "office/inbox"})
    return out[:40]


# ---------------- the week in a few lines ----------------

def recap(c):
    now = time.time(); since = now - 7 * DAY
    lines = []
    done = c.execute("SELECT COUNT(*) FROM deadlines WHERE done > ?", (since,)).fetchone()[0]
    if done:
        lines.append(f"You finished {done} deadline{'s' if done != 1 else ''}.")
    for r in c.execute("SELECT project, COUNT(*) AS n FROM flows WHERE status = 'done' AND updated > ? GROUP BY project", (since,)):
        lines.append(f"{r['project']}: {r['n']} research question{'s' if r['n'] != 1 else ''} answered.")
    for r in c.execute("SELECT project, COUNT(*) AS n FROM study_items WHERE created > ? GROUP BY project", (since,)):
        lines.append(f"{r['project']}: {r['n']} piece{'s' if r['n'] != 1 else ''} of study material made.")
    for r in c.execute("SELECT project, COUNT(*) AS n FROM notes WHERE created > ? AND kind IN ('note', 'photo', 'source') GROUP BY project ORDER BY n DESC LIMIT 5", (since,)):
        lines.append(f"{r['project']}: {r['n']} new note{'s' if r['n'] != 1 else ''} and sources.")
    tdone = c.execute("SELECT COUNT(*) FROM tasks WHERE done > ?", (since,)).fetchone()[0]
    if tdone:
        lines.append(f"Office: {tdone} task{'s' if tdone != 1 else ''} done.")
    ahead = [d for d in deadlines(c) if d["due"] <= now + 7 * DAY]
    return {"lines": lines or ["A quiet week: nothing new was saved."], "ahead": ahead[:8]}
