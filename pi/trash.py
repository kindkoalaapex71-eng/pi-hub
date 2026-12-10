# Research Hub - Recycle bin: nothing you made is erased by one tap.
#
# Every delete of a project, note, source, task, deadline, flashcard set, lesson, idea, flow, habit, drawing, team
# member, paper or goal is caught by the database itself (a trigger on each table) and a full copy of the row is kept
# here first. That covers every delete button and every module, including ones added later to PROTECTED.
# Restore puts the row back exactly (same id when it is still free, otherwise as a new row).
# The bin keeps the newest KEEP copies; only "Empty the bin" (tapped twice) removes them sooner.

import json
import time

from aiohttp import web

KEEP = 5000
PROTECTED = ("projects", "notes", "tasks", "deadlines", "study_items", "lessons", "ideas", "flows", "flow_replies",
             "habits", "ink_docs", "members", "goals", "papers", "block_pins", "kit_rows")
LABEL_COLUMNS = ("title", "name", "goal", "text", "question")
NICE = {"projects": "Project", "notes": "Note", "tasks": "Task", "deadlines": "Deadline", "study_items": "Study set",
        "lessons": "Lesson", "ideas": "Idea", "flows": "Flow", "flow_replies": "Flow reply", "habits": "Habit",
        "ink_docs": "Drawing", "members": "Team member", "goals": "Goal", "papers": "Paper", "block_pins": "Pinned answer", "kit_rows": "Tool row"}


def _q(name):
    return '"' + name.replace('"', '""') + '"'


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS trash (id INTEGER PRIMARY KEY, tbl TEXT, label TEXT, project TEXT, row TEXT, at REAL)")
    c.execute("CREATE INDEX IF NOT EXISTS trash_at ON trash (at)")
    for table in PROTECTED:
        cols = [r[1] for r in c.execute(f"PRAGMA table_info({_q(table)})")]
        if not cols:
            continue                                   # that module isn't set up on this Pi
        pairs = ", ".join(f"'{col}', old.{_q(col)}" for col in cols)
        label_col = next((x for x in LABEL_COLUMNS if x in cols), None)
        label = f"substr(CAST(old.{_q(label_col)} AS TEXT), 1, 120)" if label_col else "''"
        project = "old.project" if "project" in cols else ("old.name" if table == "projects" else "NULL")
        # Rebuilt each start so a table that gained a column is copied whole.
        c.execute(f"DROP TRIGGER IF EXISTS trash_keep_{table}")
        c.execute(f"CREATE TRIGGER trash_keep_{table} BEFORE DELETE ON {_q(table)} BEGIN "
                  f"INSERT INTO trash (tbl, label, project, row, at) VALUES ('{table}', {label}, {project}, json_object({pairs}), "
                  f"(julianday('now') - 2440587.5) * 86400.0); END")


def listing(c, limit=200, table=None):
    sql, args = "SELECT id, tbl, label, project, at FROM trash", []
    if table:
        sql, args = sql + " WHERE tbl = ?", [table]
    rows = c.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, int(limit))).fetchall()
    return [{"id": r["id"], "kind": NICE.get(r["tbl"], r["tbl"]), "table": r["tbl"], "label": r["label"] or "(untitled)",
             "project": r["project"] or "", "at": r["at"]} for r in rows]


def restore(c, tid):
    r = c.execute("SELECT * FROM trash WHERE id = ?", (int(tid),)).fetchone()
    if not r:
        raise LookupError("That's not in the bin any more")
    if r["tbl"] not in PROTECTED:
        raise LookupError("That kind of thing can't be restored")
    row = json.loads(r["row"])
    live = {x[1] for x in c.execute(f"PRAGMA table_info({_q(r['tbl'])})")}
    row = {k: v for k, v in row.items() if k in live}
    if r["tbl"] == "projects":
        c.execute("INSERT OR IGNORE INTO projects (name) VALUES (?)", (row.get("name"),))
    else:
        cols = list(row)
        taken = "id" in row and c.execute(f"SELECT 1 FROM {_q(r['tbl'])} WHERE id = ?", (row["id"],)).fetchone()
        if taken:
            cols = [k for k in cols if k != "id"]       # its old id was reused: come back as a new row
        c.execute(f"INSERT INTO {_q(r['tbl'])} ({', '.join(_q(k) for k in cols)}) VALUES ({', '.join('?' for _ in cols)})",
                  [row[k] for k in cols])
    c.execute("DELETE FROM trash WHERE id = ?", (int(tid),))
    return {"ok": True, "kind": NICE.get(r["tbl"], r["tbl"]), "label": r["label"] or ""}


def prune(c):
    cut = c.execute("SELECT id FROM trash ORDER BY id DESC LIMIT 1 OFFSET ?", (KEEP,)).fetchone()
    if cut:
        c.execute("DELETE FROM trash WHERE id <= ?", (cut["id"],))


def setup(app, db):
    async def api_list(request):
        with db() as c:
            prune(c)
            return web.json_response({"items": listing(c, int(request.query.get("limit") or 200), request.query.get("table") or None),
                                      "count": c.execute("SELECT COUNT(*) FROM trash").fetchone()[0]})

    async def api_restore(request):
        try:
            with db() as c:
                return web.json_response(restore(c, request.match_info["id"]))
        except LookupError as e:
            return web.json_response({"error": str(e)}, status=404)

    async def api_empty(request):
        body = await request.json()
        if body.get("sure") is not True:
            return web.json_response({"error": "Tap twice to empty the bin"}, status=400)
        with db() as c:
            n = c.execute("DELETE FROM trash").rowcount
        return web.json_response({"ok": True, "removed": n})

    app.add_routes([web.get("/api/trash", api_list), web.post("/api/trash/{id}/restore", api_restore), web.post("/api/trash/empty", api_empty)])
