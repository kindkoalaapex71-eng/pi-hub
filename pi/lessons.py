# Pi Hub - Lessons: a topic becomes a short lesson you play step by step, with a "predict first" question before
# some reveals; a path of topics for a class; and pin-by-pin wiring walkthroughs for hardware builds.
#
#   lessons        one lesson: title and 4-8 steps (JSON), where you stopped, your answers, done and last score
#   lesson_jobs    the brain's work in the background (a lesson, a path, a wiring draft); the UI polls it
#   lesson_paths   a class's path: ordered topics, each linked to its lesson once there is one
#   wiring_guides  a wiring guide: steps of {part, from, to, note}; brain drafts are marked "not checked"
#
# The brain only picks from a fixed set of things the hub can draw (text, list, code, math, table, compare) and a
# predict question; everything else is dropped by the checker below, and the UI draws it all as plain text.
# Privacy: notes and deadlines from an office project never go to an online brain.
# Nothing here sends anything anywhere except the question to the brain you picked.

import asyncio
import json
import re
import time
import uuid

from aiohttp import web

import assistant
import brain
import lessonplay

SHOW_KINDS = ("text", "list", "code", "math", "table", "compare", "graph", "recap")
MIN_STEPS, MAX_STEPS = 3, 10
MAX_WIRE_STEPS = 40
ROWS, COLS = 30, "abcdefghij"
RAILS = ("+", "-", "T+", "T-", "B+", "B-")
NOTE_COUNT, NOTE_CLIP, NOTE_BUDGET = 4, 700, 2400
CHECK_LINE = "Check this against each part's datasheet before you power it. A brain can get wiring wrong."


class LessonError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS lessons (id INTEGER PRIMARY KEY, project TEXT DEFAULT '', topic TEXT, title TEXT, steps TEXT, "
              "made_by TEXT DEFAULT '', pos INTEGER DEFAULT 0, answers TEXT DEFAULT '{}', done REAL, score INTEGER, total INTEGER, "
              "plays INTEGER DEFAULT 0, noted INTEGER, created REAL, updated REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS lesson_jobs (id TEXT PRIMARY KEY, kind TEXT, project TEXT DEFAULT '', topic TEXT, node INTEGER, "
              "status TEXT, result INTEGER, said TEXT DEFAULT '', error TEXT DEFAULT '', created REAL, updated REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS lesson_paths (id INTEGER PRIMARY KEY, project TEXT, title TEXT, pos INTEGER, lesson_id INTEGER, created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS wiring_guides (id INTEGER PRIMARY KEY, project TEXT DEFAULT '', title TEXT, steps TEXT, "
              "drafted_by TEXT DEFAULT '', ask TEXT DEFAULT '', created REAL, updated REAL)")
    lessonplay.init(c)


# ---------------- small helpers ----------------

def _clip(text, n):
    text = re.sub(r"\s+", " ", str(text if text is not None else "")).strip()
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def _lines(text, n_lines, n_chars):
    """Keep line breaks (code, math), cap the size."""
    rows = str(text if text is not None else "").replace("\r\n", "\n").replace("\t", "    ").split("\n")
    rows = [r.rstrip()[:n_chars] for r in rows]
    while rows and not rows[0].strip():
        rows.pop(0)
    while rows and not rows[-1].strip():
        rows.pop()
    return rows[:n_lines]


def _str_list(v, n_items, n_chars):
    if isinstance(v, str):
        v = [x for x in re.split(r"\n+", v)]
    if not isinstance(v, list):
        return []
    out = []
    for x in v:
        if isinstance(x, (dict, list)) or x is None:
            continue
        s = _clip(x, n_chars)
        if s:
            out.append(s)
    return out[:n_items]


def _int(v, what="that"):
    try:
        return int(v)
    except (TypeError, ValueError):
        raise LessonError(f"Couldn't find {what}.")


# ---------------- checking what the brain sent ----------------

def clean_show(s):
    """One `show` block, or None if it isn't something the hub can draw."""
    if not isinstance(s, dict):
        return None
    kind = str(s.get("kind") or s.get("type") or "").strip().lower()
    if kind not in SHOW_KINDS:
        return None
    if kind == "graph":
        return lessonplay.clean_graph(s)
    if kind == "recap":
        items = _str_list(s.get("items"), 3, 160)
        return {"kind": "recap", "items": items} if items else None
    if kind == "text":
        t = _clip(s.get("text") or s.get("body") or "", 600)
        return {"kind": "text", "text": t} if t else None
    if kind == "list":
        items = _str_list(s.get("items"), 8, 160)
        return {"kind": "list", "items": items} if items else None
    if kind == "code":
        rows = _lines(s.get("text") or s.get("code") or "", 30, 120)
        return {"kind": "code", "text": "\n".join(rows)} if rows else None
    if kind == "math":
        v = s.get("lines") if s.get("lines") is not None else s.get("text")
        rows = [_clip(x, 120) for x in (_lines(v, 10, 200) if isinstance(v, str) else _str_list(v, 10, 120))]
        rows = [r for r in rows if r]
        return {"kind": "math", "lines": rows} if rows else None
    if kind == "table":
        rows = s.get("rows")
        if not isinstance(rows, list):
            return None
        out = []
        for r in rows:
            if not isinstance(r, list):
                continue
            cells = [_clip(x, 60) if not isinstance(x, (dict, list)) and x is not None else "" for x in r][:5]
            if any(cells):
                out.append(cells)
        out = out[:8]
        if len(out) < 2:
            return None
        width = max(len(r) for r in out)
        return {"kind": "table", "rows": [r + [""] * (width - len(r)) for r in out]}
    # compare: two columns, each a title and a few points
    sides = []
    for key, alt in (("left", "a"), ("right", "b")):
        side = s.get(key) if s.get(key) is not None else s.get(alt)
        if isinstance(side, dict):
            title, items = _clip(side.get("title") or "", 40), _str_list(side.get("items"), 6, 120)
        else:
            title, items = "", _str_list(side, 6, 120)
        sides.append({"title": title, "items": items})
    if not (sides[0]["items"] or sides[0]["title"]) or not (sides[1]["items"] or sides[1]["title"]):
        return None
    return {"kind": "compare", "left": sides[0], "right": sides[1]}


def clean_predict(p):
    if not isinstance(p, dict):
        return None
    ask = _clip(p.get("ask") or p.get("question") or "", 200)
    raw = p.get("choices") if isinstance(p.get("choices"), list) else []
    choices, seen = [], set()
    for x in raw:
        if isinstance(x, (dict, list)) or x is None:
            continue
        t = _clip(x, 120)
        if t and t.lower() not in seen:
            seen.add(t.lower()); choices.append(t)
    if not ask or not (2 <= len(choices) <= 4):
        return None
    ans = p.get("answer")
    if isinstance(ans, str) and not ans.strip().lstrip("-").isdigit():
        low = [c.lower() for c in choices]                     # the right choice written out instead of its number
        ans = low.index(_clip(ans, 120).lower()) if _clip(ans, 120).lower() in low else None
    try:
        ans = int(ans)
    except (TypeError, ValueError):
        return None
    if isinstance(p.get("answer"), bool) or not 0 <= ans < len(choices):
        return None
    return {"ask": ask, "choices": choices, "answer": ans, "why": _clip(p.get("why") or "", 300)}


def clean_lesson(data, topic=""):
    """What the brain sent, checked and repaired: bad steps and unknown kinds are dropped, sizes are capped.
    Returns ({"title", "steps"}, how many steps were dropped). Raises LessonError if too little is left."""
    if isinstance(data, dict) and "_list" in data:
        data = {"steps": data["_list"]}
    if not isinstance(data, dict):
        raise LessonError("The brain's answer wasn't a lesson. Try again.")
    raw = data.get("steps") if isinstance(data.get("steps"), list) else []
    steps, dropped = [], 0
    for s in raw:
        if not isinstance(s, dict):
            dropped += 1; continue
        say = _clip(s.get("say") or s.get("text") or "", 400)
        if not say:
            dropped += 1; continue
        step = {"say": say}
        role = str(s.get("role") or "").strip().lower()
        if role in lessonplay.ROLES:
            step["role"] = role
        show, pred, ask = clean_show(s.get("show")), clean_predict(s.get("predict")), lessonplay.clean_ask(s.get("ask"))
        if show and not (show["kind"] == "text" and show["text"].strip().lower() == say.strip().lower()):     # a small brain often repeats the sentence
            step["show"] = show
        if ask:
            step["ask"] = ask
        elif pred:
            step["predict"] = pred
        if s.get("ask") is not None and not ask and not pred:
            dropped += 1                                                       # the step stays, its broken question doesn't
        steps.append(step)
    if len(steps) > MAX_STEPS:
        dropped += len(steps) - MAX_STEPS
        steps = steps[:MAX_STEPS]
    if len(steps) < MIN_STEPS:
        raise LessonError("The brain's lesson came back too short or jumbled. Try again, or try a narrower topic.")
    title = _clip(data.get("title") or topic or "Lesson", 80)
    return {"title": title, "steps": steps}, dropped


def clean_topics(data):
    if isinstance(data, dict) and "_list" in data:
        data = {"topics": data["_list"]}
    raw = data.get("topics") if isinstance(data, dict) else None
    out, seen = [], set()
    for x in raw if isinstance(raw, list) else []:
        if isinstance(x, dict):
            x = x.get("title") or x.get("topic")
        if isinstance(x, (dict, list)) or x is None:
            continue
        t = _clip(x, 60)
        if t and t.lower() not in seen:
            seen.add(t.lower()); out.append(t)
    if len(out) < 3:
        raise LessonError("The brain didn't send a usable list of topics. Try again, or add them by hand.")
    return out[:10]


# ---------------- wiring ----------------

def wire_end(v):
    """A breadboard hole like E12, a rail (+, -, T+, B-), or free text like "Pi GPIO17 (pin 11)".
    Returns {"at": canonical text, "kind": "hole" | "rail" | "label"}. Raises LessonError for a hole that isn't on the board."""
    t = _clip(v, 60)
    if not t:
        raise LessonError("Each step needs a from and a to.")
    s = t.replace("−", "-").replace(" ", "").upper()
    rails = {"+": "+", "-": "-", "+RAIL": "+", "-RAIL": "-"}
    for side, words in (("T", ("T", "TOP")), ("B", ("B", "BOTTOM"))):
        for w in words:
            for sign in "+-":
                rails[w + sign] = rails[sign + w] = side + sign
    if s in rails:
        return {"at": rails[s], "kind": "rail"}
    m = re.fullmatch(r"([A-Z])-?(\d{1,3})", s) or re.fullmatch(r"(\d{1,3})-?([A-Z])", s)
    if m:
        a, b = m.groups()
        letter, row = (a, int(b)) if a.isalpha() else (b, int(a))
        if letter.lower() in COLS and 1 <= row <= ROWS:
            return {"at": f"{letter}{row}", "kind": "hole"}
        raise LessonError(f"{t} isn't a hole on the board (columns a to j, rows 1 to 30). For a board pin, write it like \"Arduino {t}\".")
    return {"at": t, "kind": "label"}


def clean_wire_step(s):
    if not isinstance(s, dict):
        raise LessonError("That step is empty.")
    part = _clip(s.get("part") or "", 60)
    if not part:
        raise LessonError("Say what part or wire this step uses.")
    a, b = wire_end(s.get("from")), wire_end(s.get("to"))
    return {"part": part, "from": a["at"], "to": b["at"], "note": _clip(s.get("note") or "", 200)}


def clean_wiring(steps, strict=True):
    """Hand-typed steps are strict (a bad hole is an error you can fix); a brain draft drops the bad ones."""
    if not isinstance(steps, list):
        raise LessonError("No steps came through.")
    out, dropped = [], 0
    for i, s in enumerate(steps):
        try:
            out.append(clean_wire_step(s))
        except LessonError as e:
            if strict:
                raise LessonError(f"Step {i + 1}: {e}")
            dropped += 1
    if len(out) > MAX_WIRE_STEPS:
        if strict:
            raise LessonError(f"That's more than {MAX_WIRE_STEPS} steps. Split it into two guides.")
        dropped += len(out) - MAX_WIRE_STEPS
        out = out[:MAX_WIRE_STEPS]
    return out, dropped


def wiring_row(r, full=True):
    d = dict(r)
    steps = json.loads(d.pop("steps") or "[]")
    d["count"] = len(steps)
    d["check"] = CHECK_LINE if d.get("drafted_by") else ""
    d["label"] = f"Drafted by {d['drafted_by']}, not checked" if d.get("drafted_by") else "Made by hand"
    if full:
        for s in steps:
            s["from_kind"] = wire_end(s["from"])["kind"] if s.get("from") else "label"
            s["to_kind"] = wire_end(s["to"])["kind"] if s.get("to") else "label"
        d["steps"] = steps
    return d


def save_wiring(c, b):
    title = _clip(b.get("title") or "", 80) or "Wiring"
    steps, _ = clean_wiring(b.get("steps") or [], strict=True)
    now = time.time()
    if b.get("id"):
        gid = _int(b["id"], "that guide")
        if not c.execute("SELECT 1 FROM wiring_guides WHERE id = ?", (gid,)).fetchone():
            raise LessonError("That guide is gone.")
        c.execute("UPDATE wiring_guides SET title = ?, steps = ?, updated = ? WHERE id = ?", (title, json.dumps(steps), now, gid))
    else:
        gid = c.execute("INSERT INTO wiring_guides (project, title, steps, created, updated) VALUES (?,?,?,?,?)",
                        (_clip(b.get("project") or "", 80), title, json.dumps(steps), now, now)).lastrowid
    return get_wiring(c, gid)


def get_wiring(c, gid):
    r = c.execute("SELECT * FROM wiring_guides WHERE id = ?", (_int(gid, "that guide"),)).fetchone()
    if not r:
        raise LessonError("That guide is gone.")
    return wiring_row(r)


def list_wiring(c, project=None):
    q, a = "SELECT * FROM wiring_guides", []
    if project:
        q += " WHERE project = ?"; a.append(project)
    return [wiring_row(r, full=False) for r in c.execute(q + " ORDER BY updated DESC", a)]


# ---------------- lessons: library, progress, score ----------------

def lesson_row(r, full=True):
    d = dict(r)
    steps = json.loads(d.pop("steps") or "[]")
    d["answers"] = json.loads(d.get("answers") or "{}")
    d["count"] = len(steps)
    d["predicts"] = sum(1 for s in steps if s.get("predict") or s.get("ask"))
    if full:
        d["steps"] = steps
    else:
        d.pop("answers")
    return d


def get_lesson(c, lid):
    r = c.execute("SELECT * FROM lessons WHERE id = ?", (_int(lid, "that lesson"),)).fetchone()
    if not r:
        raise LessonError("That lesson is gone.")
    return lesson_row(r)


def list_lessons(c, project=None):
    q, a = "SELECT * FROM lessons", []
    if project:
        q += " WHERE project = ?"; a.append(project)
    return [lesson_row(r, full=False) for r in c.execute(q + " ORDER BY updated DESC", a)]


def save_lesson(c, project, topic, lesson, made_by):
    now = time.time()
    return c.execute("INSERT INTO lessons (project, topic, title, steps, made_by, created, updated) VALUES (?,?,?,?,?,?,?)",
                     (project or "", _clip(topic, 120), lesson["title"], json.dumps(lesson["steps"]), made_by, now, now)).lastrowid


def _answers(raw, steps):
    """Only answers to steps that ask something, and only choices that exist."""
    out = {}
    for k, v in (raw or {}).items() if isinstance(raw, dict) else []:
        try:
            i, ch = int(k), int(v)
        except (TypeError, ValueError):
            continue
        p = steps[i].get("predict") if 0 <= i < len(steps) else None
        if p and 0 <= ch < len(p["choices"]):
            out[str(i)] = ch
    return out


def progress(c, lid, pos, answers=None):
    d = get_lesson(c, lid)
    pos = max(0, min(_int(pos, "that step"), d["count"]))
    ans = _answers(answers, d["steps"]) if answers is not None else d["answers"]
    c.execute("UPDATE lessons SET pos = ?, answers = ?, updated = ? WHERE id = ?", (pos, json.dumps(ans), time.time(), d["id"]))
    return {"pos": pos, "answers": ans}


def finish(c, lid, answers=None):
    """Score it on the Pi from the stored right answers; the next play starts at the top."""
    d = get_lesson(c, lid)
    ans = _answers(answers if answers is not None else d["answers"], d["steps"])
    right = sum(1 for k, v in ans.items() if d["steps"][int(k)]["predict"]["answer"] == v)
    now = time.time()
    c.execute("UPDATE lessons SET done = ?, score = ?, total = ?, plays = plays + 1, pos = 0, answers = '{}', updated = ? WHERE id = ?",
              (now, right, d["predicts"], now, d["id"]))
    return {"right": right, "total": d["predicts"]}


def as_text(d):
    """A short plain-text version of a lesson, for the class's notes."""
    out = [f"Lesson: {d['title']}", ""]
    for i, s in enumerate(d["steps"], 1):
        out.append(f"{i}. {s['say']}")
        sh = s.get("show") or {}
        k = sh.get("kind")
        if k == "text":
            out.append("   " + sh["text"])
        elif k == "list":
            out += [f"   - {x}" for x in sh["items"]]
        elif k == "code":
            out += ["   " + x for x in sh["text"].split("\n")]
        elif k == "math":
            out += ["   " + x for x in sh["lines"]]
        elif k == "table":
            out += ["   " + " | ".join(r) for r in sh["rows"]]
        elif k == "compare":
            for side in (sh["left"], sh["right"]):
                out.append(f"   {side['title'] or 'Side'}: " + "; ".join(side["items"]))
        p = s.get("predict")
        if p:
            out.append(f"   Q: {p['ask']} Answer: {p['choices'][p['answer']]}." + (f" {p['why']}" if p["why"] else ""))
    return "\n".join(out).strip()


def to_notes(c, lid):
    d = get_lesson(c, lid)
    if d.get("noted") and c.execute("SELECT 1 FROM notes WHERE id = ?", (d["noted"],)).fetchone():
        return {"note": d["noted"], "said": "It's already in your notes."}
    project = d["project"] or "General"
    nid = c.execute("INSERT INTO notes (project, kind, text, created) VALUES (?, 'note', ?, ?)", (project, as_text(d), time.time())).lastrowid
    c.execute("UPDATE lessons SET noted = ? WHERE id = ?", (nid, d["id"]))
    return {"note": nid, "said": f"Saved to your notes in {project}."}


def delete_lesson(c, lid):
    lid = _int(lid, "that lesson")
    c.execute("DELETE FROM lessons WHERE id = ?", (lid,))
    c.execute("UPDATE lesson_paths SET lesson_id = NULL WHERE lesson_id = ?", (lid,))


# ---------------- a class's path ----------------

def path(c, project):
    out = []
    for r in c.execute("SELECT p.*, l.done AS l_done, l.id AS l_id, l.score AS l_score, l.total AS l_total FROM lesson_paths p "
                       "LEFT JOIN lessons l ON l.id = p.lesson_id WHERE p.project = ? ORDER BY p.pos, p.id", (project,)):
        d = {"id": r["id"], "title": r["title"], "lesson_id": r["l_id"], "score": r["l_score"], "total": r["l_total"]}
        d["status"] = "done" if r["l_done"] else "ready" if r["l_id"] else "new"
        d["mastery"] = lessonplay.mastery(c, r["l_id"]) if r["l_id"] else None
        out.append(d)
    for d in out:                                                              # the first one not mastered yet is where you are
        if d["mastery"] is None or d["mastery"] < lessonplay.DONE_AT:
            d["current"] = True
            break
    return out


def _need_project(project):
    project = _clip(project or "", 80)
    if not project:
        raise LessonError("Pick a class first.")
    return project


def path_add(c, project, title):
    project, title = _need_project(project), _clip(title or "", 60)
    if not title:
        raise LessonError("Give the topic a name.")
    if any(n["title"].lower() == title.lower() for n in path(c, project)):
        raise LessonError("That topic is already on the path.")
    top = c.execute("SELECT COALESCE(MAX(pos), -1) FROM lesson_paths WHERE project = ?", (project,)).fetchone()[0]
    c.execute("INSERT INTO lesson_paths (project, title, pos, created) VALUES (?,?,?,?)", (project, title, top + 1, time.time()))
    return path(c, project)


def _node(c, nid):
    r = c.execute("SELECT * FROM lesson_paths WHERE id = ?", (_int(nid, "that topic"),)).fetchone()
    if not r:
        raise LessonError("That topic is gone.")
    return r


def path_rename(c, nid, title):
    r, title = _node(c, nid), _clip(title or "", 60)
    if not title:
        raise LessonError("Give the topic a name.")
    c.execute("UPDATE lesson_paths SET title = ? WHERE id = ?", (title, r["id"]))
    return path(c, r["project"])


def path_move(c, nid, step):
    r = _node(c, nid)
    ids = [n["id"] for n in path(c, r["project"])]
    i = ids.index(r["id"]); j = i + (1 if _int(step, "which way") > 0 else -1)
    if 0 <= j < len(ids):
        ids[i], ids[j] = ids[j], ids[i]
    for pos, x in enumerate(ids):
        c.execute("UPDATE lesson_paths SET pos = ? WHERE id = ?", (pos, x))
    return path(c, r["project"])


def path_remove(c, nid):
    r = _node(c, nid)
    c.execute("DELETE FROM lesson_paths WHERE id = ?", (r["id"],))
    return path(c, r["project"])


def link_node(c, nid, lid):
    if nid:
        c.execute("UPDATE lesson_paths SET lesson_id = ? WHERE id = ?", (lid, int(nid)))


# ---------------- what goes to the brain ----------------

def grounding(c, cfg, project):
    """A few of the class's recent notes and its deadlines, unless the privacy rule says no.
    Returns (notes, deadlines, said): notes/deadlines are lists of plain strings."""
    if not project:
        return [], [], ""
    office = assistant.office_projects(c)
    if project in office and not assistant.brain_cfg(cfg)["local"]:
        return [], [], assistant.OFFICE_NOTE
    notes, used = [], 0
    for r in c.execute("SELECT project, text FROM notes WHERE project = ? ORDER BY created DESC, id DESC LIMIT ?", (project, NOTE_COUNT * 2)):
        if r["project"] != project:
            continue
        t = _clip(r["text"], NOTE_CLIP)
        if not t or used + len(t) > NOTE_BUDGET:
            continue
        notes.append(t); used += len(t)
        if len(notes) >= NOTE_COUNT:
            break
    dues = []
    try:
        import planner
        dues = [_clip(d["title"], 80) for d in planner.deadlines(c, project)][:8]
    except Exception:
        dues = []
    return notes, dues, ""


SYSTEM = "You write short, clear lessons for a high-school student. Reply with JSON only: no markdown, no HTML, no other text."

LESSON_SHAPE = (
    'Shape: {"title":"...","steps":[{"role":"hook|build|check|recap","say":"one or two plain sentences","show":{...},"ask":{...}}]}\n'
    "Teach by doing: the student tries something on most steps, then the explanation comes. Rules:\n"
    "- Step 1 is a hook: a problem they can almost solve, with an ask and no explanation yet.\n"
    "- Most steps have an ask. Each build step adds only one new idea.\n"
    "- The second to last step is a check: the same idea in a new situation, with no hint.\n"
    "- The last step is a recap with show kind recap and no ask.\n"
    "- say comes after the try, so write it as the explanation of what they just did. Keep it under 60 words.\n"
    "show is optional. It must be exactly one of:\n"
    '{"kind":"text","text":"..."}\n'
    '{"kind":"list","items":["...","..."]}\n'
    '{"kind":"code","text":"..."}\n'
    '{"kind":"math","lines":["2x + 3 = 11","2x = 8","x = 4"]}\n'
    '{"kind":"table","rows":[["head","head"],["cell","cell"]]}\n'
    '{"kind":"compare","left":{"title":"...","items":["..."]},"right":{"title":"...","items":["..."]}}\n'
    '{"kind":"graph","fns":["x^2","2*x+1"],"points":[[1,1]],"x":[-5,5]}  (formulas in x with + - * / ^ ( ) sqrt sin cos abs)\n'
    '{"kind":"recap","items":["at most 3 takeaways"]}\n'
    "ask is one of these. hint (one line, never on check steps) and why (the explanation shown after) go on any of them:\n"
    '{"kind":"choice","ask":"...","choices":["a","b","c"],"answer":1,"wrong":{"0":"why a is a tempting mistake","2":"why c fails"},"why":"..."}\n'
    '{"kind":"multi","ask":"Pick all that...","choices":["a","b","c","d"],"answer":[0,2],"why":"..."}\n'
    '{"kind":"number","ask":"...","answer":12.5,"tol":0.1,"unit":"cm","why":"..."}\n'
    '{"kind":"blank","text":"Water boils at ___ degrees C at sea level","answers":["100"],"why":"..."}\n'
    '{"kind":"order","ask":"Put these in order","items":["first","second","third"],"why":"..."}  (items in the RIGHT order; the hub mixes them)\n'
    '{"kind":"sort","ask":"Sort these","buckets":["Metal","Nonmetal"],"items":[{"t":"Fe","b":0},{"t":"O","b":1},{"t":"Cu","b":0}],"why":"..."}\n'
    '{"kind":"slider","ask":"Set k so the line goes through (2,6)","var":{"name":"k","min":0,"max":5,"step":0.5,"start":1},"plot":"k*x","points":[[2,6]],"x":[-1,5],"goal":{"answer":3,"tol":0},"why":"..."}\n'
    "answer counts choices from 0. wrong explains the exact misconception behind that choice, never just \"that's wrong\". "
    "Use a mix of kinds. Use slider or graph only when there's a formula to see."
)


def lesson_prompt(topic, project, notes):
    out = [f"Topic: {topic}"]
    if project:
        out.append(f"Class: {project}")
    out.append(f"Make a lesson of 6 to {MAX_STEPS} steps that builds up one idea at a time.")
    out.append(LESSON_SHAPE)
    if notes:
        out.append("Notes from this class (use them where they help, don't copy them):\n" + "\n".join("- " + n for n in notes))
    return "\n\n".join(out)


def path_prompt(project, notes, dues):
    out = [f"Class: {project}", "Suggest an ordered path of 5 to 10 short topics to learn for this class, easiest first.",
           'Shape: {"topics":["...","..."]} Each topic is a few words.']
    if notes:
        out.append("Recent notes from this class:\n" + "\n".join("- " + n for n in notes))
    if dues:
        out.append("Coming up in this class:\n" + "\n".join("- " + d for d in dues))
    return "\n\n".join(out)


def wiring_prompt(ask):
    return "\n\n".join([
        f"Build: {ask}",
        "Write a step-by-step breadboard wiring guide for a beginner. The breadboard has columns a-e and f-j, rows 1 to 30, "
        'and power rails written "+" and "-". A hole is a column letter and a row number, like "E12". '
        'Anything off the board is plain words, like "Pi GPIO17 (pin 11)" or "Pi GND (pin 6)".',
        'Shape: {"title":"...","steps":[{"part":"220 ohm resistor","from":"E12","to":"E16","note":"short tip"}]} '
        "One part or wire per step, at most 20 steps.",
    ])


# ---------------- jobs (the brain works in the background) ----------------

def _state(app):
    st = app.get("lessons_state")
    if st is None:
        st = {"tasks": set(), "lock": asyncio.Lock()}
        app["lessons_state"] = st
    return st


def job_row(r):
    return dict(r) if r else None


def get_job(c, jid):
    r = c.execute("SELECT * FROM lesson_jobs WHERE id = ?", (str(jid or ""),)).fetchone()
    if not r:
        raise LessonError("That job is gone.")
    return job_row(r)


def jobs(c, project=None, since=None):
    since = since if since is not None else time.time() - 6 * 3600
    q, a = "SELECT * FROM lesson_jobs WHERE (status = 'working' OR updated > ?)", [since]
    if project:
        q += " AND project = ?"; a.append(project)
    return [job_row(r) for r in c.execute(q + " ORDER BY created DESC LIMIT 20", a)]


def new_job(c, kind, project="", topic="", node=None):
    topic = _clip(topic or "", 200)
    if kind in ("lesson", "wiring") and not topic:
        raise LessonError("Type a topic first." if kind == "lesson" else "Say what you're building first.")
    if kind == "path":
        project = _need_project(project)
    if c.execute("SELECT 1 FROM lesson_jobs WHERE status = 'working' AND kind = ? AND project = ? AND topic = ?", (kind, project or "", topic)).fetchone():
        raise LessonError("That one is already being made.")
    jid, now = uuid.uuid4().hex[:12], time.time()
    c.execute("INSERT INTO lesson_jobs (id, kind, project, topic, node, status, created, updated) VALUES (?,?,?,?,?,?,?,?)",
              (jid, kind, project or "", topic, int(node) if node else None, "working", now, now))
    return jid


async def ask_brain(app, text, max_tokens=1400):
    """One question to the brain. Returns (parsed JSON or None, the brain's name)."""
    cfg = app.get("cfg") or {}
    started = time.time()
    msg, _ = await assistant.chat(app, cfg, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}],
                                  timeout=float(cfg.get("lessons_timeout", 300)), max_tokens=max_tokens)
    name = assistant.brain_cfg(cfg)["name"]
    if (assistant.FELL_BACK.get("at") or 0) >= started:
        name = "The Pi's own brain"
    return brain.parse_json(assistant.clean((msg or {}).get("content") or "")), name


def _finish_job(app, jid, status, result=None, said="", error=""):
    with app["db"]() as c:
        c.execute("UPDATE lesson_jobs SET status = ?, result = ?, said = ?, error = ?, updated = ? WHERE id = ?",
                  (status, result, said, error, time.time(), jid))


async def run_job(app, jid):
    """Do one job: read what's needed, let go of the database while the brain thinks, then save."""
    async with _state(app)["lock"]:                       # one at a time: a small Pi brain can't do two at once
        with app["db"]() as c:
            job = get_job(c, jid)
            cfg = app.get("cfg") or {}
            notes, dues, said = grounding(c, cfg, job["project"]) if job["kind"] in ("lesson", "path") else ([], [], "")
        try:
            if job["kind"] == "lesson":
                data, name = await ask_brain(app, lesson_prompt(job["topic"], job["project"], notes), max_tokens=3200)
                lesson, dropped = clean_lesson(data, job["topic"])
                with app["db"]() as c:
                    lid = save_lesson(c, job["project"], job["topic"], lesson, name)
                    link_node(c, job["node"], lid)
                bits = [said] if said else []
                if dropped:
                    bits.append(f"Left out {dropped} step{'s' if dropped != 1 else ''} that didn't make sense.")
                _finish_job(app, jid, "ready", lid, " ".join(bits))
            elif job["kind"] == "path":
                data, name = await ask_brain(app, path_prompt(job["project"], notes, dues), max_tokens=500)
                topics = clean_topics(data)
                added = 0
                with app["db"]() as c:
                    for t in topics:
                        try:
                            path_add(c, job["project"], t); added += 1
                        except LessonError:
                            pass
                _finish_job(app, jid, "ready", added, " ".join(x for x in (said, f"Added {added} topic{'s' if added != 1 else ''}.") if x))
            elif job["kind"] == "wiring":
                data, name = await ask_brain(app, wiring_prompt(job["topic"]), max_tokens=1400)
                data = data if isinstance(data, dict) else {}
                steps, dropped = clean_wiring(data["_list"] if "_list" in data else data.get("steps"), strict=False)
                if not steps:
                    raise LessonError("The brain's wiring guide didn't have any steps that fit the board. Try again, or type it by hand.")
                now = time.time()
                with app["db"]() as c:
                    gid = c.execute("INSERT INTO wiring_guides (project, title, steps, drafted_by, ask, created, updated) VALUES (?,?,?,?,?,?,?)",
                                    (job["project"], _clip(data.get("title") or job["topic"], 80), json.dumps(steps), name,
                                     job["topic"], now, now)).lastrowid
                _finish_job(app, jid, "ready", gid, f"Left out {dropped} step{'s' if dropped != 1 else ''} that didn't fit the board." if dropped else "")
            else:
                raise LessonError("Unknown kind of job.")
        except (LessonError, assistant.AssistantError) as e:
            _finish_job(app, jid, "failed", error=str(e))
        except Exception as e:                            # never leave a job spinning forever
            _finish_job(app, jid, "failed", error=f"Something went wrong making it ({type(e).__name__}). Try again.")
    with app["db"]() as c:
        return get_job(c, jid)


def start(app, jid):
    st = _state(app)
    t = asyncio.ensure_future(run_job(app, jid))
    st["tasks"].add(t)
    t.add_done_callback(st["tasks"].discard)
    return t


def brain_info(cfg):
    b = assistant.brain_cfg(cfg or {})
    return {"name": b["name"], "local": b["local"], "set": bool(b["url"])}


# ---------------- routes ----------------

def _err(fn):
    async def wrapped(request):
        try:
            return web.json_response(await fn(request))
        except LessonError as e:
            return web.json_response({"error": str(e)}, status=400)
    return wrapped


async def _body(request):
    if not request.can_read_body:
        return {}
    try:
        b = await request.json()
    except Exception:
        raise LessonError("That request didn't make sense.")
    return b if isinstance(b, dict) else {}


def _q(request, k):
    return (request.query.get(k) or "").strip()


async def api_list(request):
    p = _q(request, "project")
    with request.app["db"]() as c:
        return {"lessons": list_lessons(c, p or None), "jobs": jobs(c, p or None), "brain": brain_info(request.app.get("cfg"))}


async def api_get(request):
    with request.app["db"]() as c:
        return {"lesson": get_lesson(c, _q(request, "id"))}


async def api_make(request):
    b = await _body(request)
    with request.app["db"]() as c:
        if b.get("node"):
            _node(c, b["node"])
        jid = new_job(c, "lesson", _clip(b.get("project") or "", 80), b.get("topic"), b.get("node"))
    start(request.app, jid)
    with request.app["db"]() as c:
        return {"job": get_job(c, jid)}


async def api_job(request):
    with request.app["db"]() as c:
        return {"job": get_job(c, _q(request, "id"))}


async def api_jobs(request):
    p = _q(request, "project")
    with request.app["db"]() as c:
        return {"jobs": jobs(c, p or None)}


async def api_progress(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return progress(c, b.get("id"), b.get("pos", 0), b.get("answers"))


async def api_finish(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return finish(c, b.get("id"), b.get("answers"))


async def api_to_notes(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return to_notes(c, b.get("id"))


async def api_delete(request):
    b = await _body(request)
    with request.app["db"]() as c:
        delete_lesson(c, b.get("id"))
        return {"ok": True}


async def api_path(request):
    p = _need_project(_q(request, "project"))
    with request.app["db"]() as c:
        return {"path": path(c, p), "jobs": [j for j in jobs(c, p) if j["kind"] in ("path", "lesson")], "brain": brain_info(request.app.get("cfg"))}


async def api_path_add(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return {"path": path_add(c, b.get("project"), b.get("title"))}


async def api_path_rename(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return {"path": path_rename(c, b.get("id"), b.get("title"))}


async def api_path_move(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return {"path": path_move(c, b.get("id"), b.get("step", 1))}


async def api_path_remove(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return {"path": path_remove(c, b.get("id"))}


async def api_path_suggest(request):
    b = await _body(request)
    with request.app["db"]() as c:
        jid = new_job(c, "path", b.get("project"), "path")
    start(request.app, jid)
    with request.app["db"]() as c:
        return {"job": get_job(c, jid)}


async def api_wiring_list(request):
    p = _q(request, "project")
    with request.app["db"]() as c:
        return {"guides": list_wiring(c, p or None), "jobs": [j for j in jobs(c, p or None) if j["kind"] == "wiring"],
                "brain": brain_info(request.app.get("cfg"))}


async def api_wiring_get(request):
    with request.app["db"]() as c:
        return {"guide": get_wiring(c, _q(request, "id"))}


async def api_wiring_save(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return {"guide": save_wiring(c, b)}


async def api_wiring_delete(request):
    b = await _body(request)
    with request.app["db"]() as c:
        c.execute("DELETE FROM wiring_guides WHERE id = ?", (_int(b.get("id"), "that guide"),))
        return {"ok": True}


async def api_wiring_draft(request):
    b = await _body(request)
    with request.app["db"]() as c:
        jid = new_job(c, "wiring", _clip(b.get("project") or "", 80), b.get("ask"))
    start(request.app, jid)
    with request.app["db"]() as c:
        return {"job": get_job(c, jid)}


async def _stop(app):
    for t in list(_state(app)["tasks"]):
        t.cancel()


def setup(app, db):
    """Called once from app.make_app: tables, routes, and tidying jobs a restart cut off."""
    with db() as c:
        init(c)
        c.execute("UPDATE lesson_jobs SET status = 'failed', error = 'The hub restarted before it finished. Try again.', updated = ? "
                  "WHERE status = 'working'", (time.time(),))
    _state(app)
    a = "/api/lessons"
    app.add_routes([
        web.get(a, _err(api_list)), web.get(a + "/get", _err(api_get)), web.post(a + "/make", _err(api_make)),
        web.get(a + "/job", _err(api_job)), web.get(a + "/jobs", _err(api_jobs)),
        web.post(a + "/progress", _err(api_progress)), web.post(a + "/finish", _err(api_finish)),
        web.post(a + "/to_notes", _err(api_to_notes)), web.post(a + "/delete", _err(api_delete)),
        web.get(a + "/path", _err(api_path)), web.post(a + "/path/add", _err(api_path_add)), web.post(a + "/path/rename", _err(api_path_rename)),
        web.post(a + "/path/move", _err(api_path_move)), web.post(a + "/path/remove", _err(api_path_remove)),
        web.post(a + "/path/suggest", _err(api_path_suggest)),
        web.get(a + "/wiring", _err(api_wiring_list)), web.get(a + "/wiring/get", _err(api_wiring_get)),
        web.post(a + "/wiring/save", _err(api_wiring_save)), web.post(a + "/wiring/delete", _err(api_wiring_delete)),
        web.post(a + "/wiring/draft", _err(api_wiring_draft)),
    ])
    app.on_cleanup.append(_stop)
