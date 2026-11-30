"""Answer cards: the assistant picks a card from a fixed list and the hub fills it in.

The brain never writes the card. It only names one ("due", "grades", ...) and maybe a class or project. The hub then
looks the data up itself and draws it. That buys three things:
  - a small, slow brain only has to write a few words instead of a whole list;
  - the brain can't draw anything the hub doesn't know (no HTML, no made-up rows);
  - what is on the card never goes to the brain at all, so an online brain can put office things on the screen
    without ever seeing them.
The idea is Google's A2UI ("the agent sends which component to show, the app draws it"), done the hub's own small way.
"""
import time

import extras
import planner
import sites
import study

KINDS = {
    "due": "deadlines and school work due soon",
    "grades": "the newest grade in each class",
    "flashcards": "flashcards waiting for review",
    "goals": "goals and their steps",
    "tasks": "the task list",
    "notes": "the newest notes in one class or project (needs project)",
}
ROWS = 8

TOOL = {"type": "function", "function": {
    "name": "show_card",
    "description": ("Put a ready-made card on the user's screen. The hub fills it in from what is saved, so you do NOT get the "
                    "contents back and must not list them yourself. Use it when the user wants to see a list: "
                    + "; ".join(f"{k} = {v}" for k, v in KINDS.items())
                    + ". After it, say one short line. If you need the facts to answer a question, use the lookup tools instead."),
    "parameters": {"type": "object", "properties": {"card": {"type": "string", "enum": list(KINDS)}, "project": {"type": "string"},
                                                     "days": {"type": "integer", "description": "For due: how many days ahead (default 7)"}},
                   "required": ["card"]}}}


class CardError(Exception):
    pass


def _row(text, sub="", tone="", act=None):
    """act: {"what": "task" or "deadline", "id"} puts a Done button on the row (your own things only, never school pages)."""
    out = {"text": " ".join(str(text).split())[:140], "sub": " ".join(str(sub).split())[:140], "tone": tone}
    if act:
        out["act"] = act
    return out


def _real_project(c, name):
    r = c.execute("SELECT name, kind FROM projects WHERE lower(name) = lower(?)", (str(name or "").strip(),)).fetchone()
    return (r["name"], r["kind"]) if r else ("", "")


def build(c, kind, project="", days=7, now=None):
    """One filled card: {kind, title, rows, more, empty, route}. rows are {text, sub, tone}; tone is '', 'late' or 'good'."""
    import assistant                                  # late: assistant.py imports this file
    kind = str(kind or "").strip().lower()
    if kind not in KINDS:
        raise CardError("There is no card called that. The cards are: " + ", ".join(KINDS))
    now = now or time.time()
    proj, pkind = _real_project(c, project)
    if project and not proj and kind in ("notes", "due", "goals"):
        raise CardError(f'There is no class or project called "{str(project).strip()[:60]}"')
    realm = {"school": "school", "research": "research"}.get(pkind, "")
    rows, title, empty, route = [], "", "", []
    if kind == "due":
        try:
            days = max(1, min(int(days or 7), 60))
        except (TypeError, ValueError):
            days = 7
        title = f"Due in the next {days} days" + (f": {proj}" if proj else "")
        mine = {(d["title"].lower(), d["project"]): d["id"] for d in planner.deadlines(c, proj or None)}     # work found on school pages has no Done here
        rows = [_row(x["title"], " · ".join(b for b in (x.get("project"), x.get("when")) if b), "late" if x.get("late") else "",
                     None if x.get("found") or (x["title"].lower(), x.get("project")) not in mine else {"what": "deadline", "id": mine[(x["title"].lower(), x.get("project"))]})
                for x in assistant.due_list(c, days, proj or None, now)]
        empty, route = f"Nothing is due in the next {days} days.", ([realm, proj, "deadlines"] if realm == "school" else [])
    elif kind == "grades":
        title = "Grades"
        rows = [_row(g["course"], g["words"]) for g in sites.grades(c)]
        empty, route = "No grades have been read yet. School pages need to be connected and checked first.", ["school"]
    elif kind == "flashcards":
        title = "Flashcards to review"
        rows = [_row(x["project"], f'{x["due"]} due') for x in study.review_everywhere(c, now)]
        empty, route = "No flashcards are due.", ["school"]
    elif kind == "goals":
        title = "Goals" + (f": {proj}" if proj else "")
        for g in extras.goals(c, proj or None):
            steps = g.get("steps", [])
            done = sum(1 for s in steps if s.get("state") == "done")
            rows.append(_row(g.get("goal") or "", (f"{done} of {len(steps)} steps done" if steps else "No steps yet")
                             + (f" · {g['project']}" if g.get("project") and not proj else ""), "good" if steps and done == len(steps) else ""))
        empty = "No goals are saved yet."
    elif kind == "tasks":
        title = "Tasks"
        t = planner.tasks(c)
        rows = [_row(x["title"], {"now": "Now", "next": "Next", "later": "Later"}[col], "", {"what": "task", "id": x["id"]}) for col in ("now", "next", "later") for x in t[col]]
        empty = "The task list is empty."
    elif kind == "notes":
        if not proj:
            raise CardError("The notes card needs a class or project name")
        title = f"Newest notes: {proj}"
        for n in c.execute("SELECT text, kind, created FROM notes WHERE project = ? ORDER BY id DESC LIMIT ?", (proj, ROWS + 1)):
            rows.append(_row(n["text"], time.strftime("%b %d", time.localtime(n["created"] or now)) + (f" · {n['kind']}" if n["kind"] not in ("note", None, "") else "")))
        empty, route = "No notes are saved there yet.", ([realm, proj, "notes"] if realm == "school" else [realm, proj] if realm else [])
    return {"kind": kind, "title": title, "rows": rows[:ROWS], "more": max(0, len(rows) - ROWS), "empty": "" if rows else empty, "route": route}


def from_assistant(c, args, project, state):
    """The show_card tool. The card goes to the screen; the brain is told only that it was shown."""
    try:
        card = build(c, args.get("card"), args.get("project") or "", args.get("days"))
    except CardError as e:
        return {"error": str(e)}
    cards = state.setdefault("cards", [])
    if not any(x["kind"] == card["kind"] and x["title"] == card["title"] for x in cards) and len(cards) < 3:
        cards.append(card)
    return {"shown": True, "rows_on_screen": len(card["rows"]) + card["more"],
            "note": "The user can see it. Do not repeat what is on it." if card["rows"] else "The card is empty: " + card["empty"]}


def act(c, what, rid, undo=None, now=None):
    """The Done button on a card row, and its Undo. Returns {"said", "undo"}: undo is what to send back to take it back."""
    now = now or time.time()
    try:
        rid = int(rid)
    except (TypeError, ValueError):
        raise CardError("That row is gone")
    if what == "task":
        r = c.execute("SELECT title, col FROM tasks WHERE id = ?", (rid,)).fetchone()
        if not r:
            raise CardError("That task is gone")
        if undo is not None:
            planner.move_task(c, rid, undo if undo in ("now", "next", "later") else "next")
            return {"said": f'Put back: {r["title"]}', "undo": None}
        planner.move_task(c, rid, "done")
        return {"said": f'Done: {r["title"]}', "undo": r["col"]}
    if what == "deadline":
        r = c.execute("SELECT title FROM deadlines WHERE id = ?", (rid,)).fetchone()
        if not r:
            raise CardError("That deadline is gone")
        c.execute("UPDATE deadlines SET done = ? WHERE id = ?", (None if undo is not None else now, rid))
        return {"said": ("Put back: " if undo is not None else "Done: ") + r["title"], "undo": None if undo is not None else "x"}
    raise CardError("That row has no button")
