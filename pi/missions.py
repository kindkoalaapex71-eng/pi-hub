"""Project missions: goals, milestones, blockers and a durable activity trail."""

import time

STATUSES = ("active", "paused", "done")
ITEM_STATES = ("open", "blocked", "done")
ITEM_KINDS = ("task", "milestone")


class MissionError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS missions (project TEXT PRIMARY KEY, goal TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'active', created REAL NOT NULL, updated REAL NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS mission_items (id INTEGER PRIMARY KEY, project TEXT NOT NULL, title TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'task', status TEXT NOT NULL DEFAULT 'open', blocked_reason TEXT NOT NULL DEFAULT '', created REAL NOT NULL, updated REAL NOT NULL, done REAL)")
    c.execute("CREATE INDEX IF NOT EXISTS mission_items_project ON mission_items(project, id)")
    c.execute("CREATE TABLE IF NOT EXISTS mission_events (id INTEGER PRIMARY KEY, project TEXT NOT NULL, text TEXT NOT NULL, created REAL NOT NULL)")
    c.execute("CREATE INDEX IF NOT EXISTS mission_events_project ON mission_events(project, id)")


def _project(project):
    project = (project or "").strip()
    if not project:
        raise MissionError("Pick a project")
    return project


def record(c, project, text):
    c.execute("INSERT INTO mission_events (project, text, created) VALUES (?,?,?)", (project, str(text)[:500], time.time()))


def list_missions(c):
    out = []
    for m in c.execute("SELECT * FROM missions ORDER BY updated DESC, project"):
        d = dict(m)
        d["total"] = c.execute("SELECT COUNT(*) FROM mission_items WHERE project=? AND kind='milestone'", (m["project"],)).fetchone()[0]
        d["finished"] = c.execute("SELECT COUNT(*) FROM mission_items WHERE project=? AND kind='milestone' AND status='done'", (m["project"],)).fetchone()[0]
        d["blocked"] = c.execute("SELECT COUNT(*) FROM mission_items WHERE project=? AND status='blocked'", (m["project"],)).fetchone()[0]
        d["open"] = c.execute("SELECT COUNT(*) FROM mission_items WHERE project=? AND status='open'", (m["project"],)).fetchone()[0]
        last = c.execute("SELECT text, created FROM mission_events WHERE project=? ORDER BY id DESC LIMIT 1", (m["project"],)).fetchone()
        d["last_event"] = dict(last) if last else None
        out.append(d)
    return out


def get(c, project):
    project = _project(project)
    mission = c.execute("SELECT * FROM missions WHERE project=?", (project,)).fetchone()
    if not mission:
        raise MissionError("That mission doesn't exist")
    items = [dict(r) for r in c.execute("SELECT * FROM mission_items WHERE project=? ORDER BY CASE kind WHEN 'milestone' THEN 0 ELSE 1 END, CASE status WHEN 'blocked' THEN 0 WHEN 'open' THEN 1 ELSE 2 END, id", (project,))]
    events = [dict(r) for r in c.execute("SELECT * FROM mission_events WHERE project=? ORDER BY id DESC LIMIT 30", (project,))]
    return {"mission": dict(mission), "items": items, "events": events}


def create(c, project, goal=""):
    project = _project(project)
    if not c.execute("SELECT 1 FROM projects WHERE name=?", (project,)).fetchone():
        raise MissionError("Create the project first")
    now = time.time()
    c.execute("INSERT INTO missions(project, goal, created, updated) VALUES (?,?,?,?)", (project, str(goal or "").strip()[:500], now, now))
    record(c, project, "Mission started")


def update(c, project, goal=None, status=None):
    project = _project(project)
    if not c.execute("SELECT 1 FROM missions WHERE project=?", (project,)).fetchone():
        raise MissionError("That mission doesn't exist")
    changes = []
    if goal is not None:
        goal = str(goal).strip()[:500]
        c.execute("UPDATE missions SET goal=? WHERE project=?", (goal, project))
        changes.append("Goal updated")
    if status is not None:
        if status not in STATUSES:
            raise MissionError("Choose active, paused or done")
        c.execute("UPDATE missions SET status=? WHERE project=?", (status, project))
        changes.append("Mission marked " + status)
    if changes:
        c.execute("UPDATE missions SET updated=? WHERE project=?", (time.time(), project))
        for change in changes:
            record(c, project, change)


def add_item(c, project, title, kind="task"):
    project = _project(project)
    title = str(title or "").strip()
    if not c.execute("SELECT 1 FROM missions WHERE project=?", (project,)).fetchone():
        raise MissionError("That mission doesn't exist")
    if not title:
        raise MissionError("Give the milestone or task a name")
    if kind not in ITEM_KINDS:
        raise MissionError("Choose a task or milestone")
    now = time.time()
    item_id = c.execute("INSERT INTO mission_items(project,title,kind,created,updated) VALUES (?,?,?,?,?)", (project, title[:160], kind, now, now)).lastrowid
    c.execute("UPDATE missions SET updated=? WHERE project=?", (now, project))
    record(c, project, f"Added {kind}: {title[:130]}")
    return item_id


def update_item(c, item_id, status, reason=""):
    if status not in ITEM_STATES:
        raise MissionError("Choose open, blocked or done")
    row = c.execute("SELECT project,title FROM mission_items WHERE id=?", (int(item_id),)).fetchone()
    if not row:
        raise MissionError("That item doesn't exist")
    if status == "blocked" and not str(reason or "").strip():
        raise MissionError("Say what's blocking it")
    now = time.time()
    reason = str(reason or "").strip()[:300] if status == "blocked" else ""
    c.execute("UPDATE mission_items SET status=?, blocked_reason=?, updated=?, done=? WHERE id=?", (status, reason, now, now if status == "done" else None, int(item_id)))
    c.execute("UPDATE missions SET updated=? WHERE project=?", (now, row["project"]))
    detail = f" — {reason}" if reason else ""
    record(c, row["project"], f"{row['title']}: {status}{detail}")


def add_update(c, project, text):
    project = _project(project)
    text = str(text or "").strip()
    if not text:
        raise MissionError("Write an update first")
    if not c.execute("SELECT 1 FROM missions WHERE project=?", (project,)).fetchone():
        raise MissionError("That mission doesn't exist")
    now = time.time()
    c.execute("UPDATE missions SET updated=? WHERE project=?", (now, project))
    record(c, project, text)
