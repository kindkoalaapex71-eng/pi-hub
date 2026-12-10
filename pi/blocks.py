"""Answer blocks: the assistant lays out its own answer as UI (generative UI, the idea behind OpenUI, done the hub's way).

cards.py lets the brain NAME a ready-made card that the hub fills in from saved data. This file is the other half: for an
answer the brain writes itself (compare three colleges, plan a study week, the steps of a titration), it can send blocks
from a fixed library instead of a wall of text: table, checklist, steps, chart, stats, compare, timeline, callout, quiz,
buttons, plus follow-up questions.

Safety, the same rules as CocoClicky's explain panel:
  - only the block types below, every field checked and clipped here; anything else is refused and the brain is told why;
  - the screen draws them with its own code as plain text (never HTML from the brain);
  - a button can only do one of four fixed things (ask a follow-up, open a hub app, add a task, open an https link), and
    only when YOU tap it.
Extras: pin an answer to Boards, turn a two-column table into flashcards, and save a checklist as tasks.
"""
import json
import re
import time

from aiohttp import web

import planner

LIMITS = {"blocks": 12, "text": 1200, "title": 100, "cell": 120, "cols": 6, "rows": 20, "items": 15, "points": 12,
          "options": 4, "pros": 6, "next": 4, "buttons": 4, "quiz": 5, "choices": 5}
TONES = ("tip", "note", "warning", "good")
DOES = ("ask", "open", "task", "link")
KINDS = ("heading", "text", "table", "checklist", "steps", "chart", "stats", "compare", "timeline", "callout", "quiz", "buttons")


class BlockError(Exception):
    pass


def _s(v, limit, what, required=True, lines=False):
    if v is None or (isinstance(v, str) and not v.strip()):
        if required:
            raise BlockError(f"{what} needs text")
        return ""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        v = str(v)
    if not isinstance(v, str):
        raise BlockError(f"{what} must be text")
    # lines=True keeps line breaks (a text block that is a list or a report); spaces inside a line still collapse
    v = re.sub(r"\n{3,}", "\n\n", "\n".join(" ".join(ln.split()) for ln in v.splitlines())).strip() if lines else " ".join(v.split())
    return v if len(v) <= limit else v[:limit - 1] + "…"


def _list(v, limit, what):
    if not isinstance(v, list) or not v:
        raise BlockError(f"{what} needs a list")
    return v[:limit]


def _num(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        try:
            v = float(str(v).replace(",", ""))
        except ValueError:
            raise BlockError(f"{what} must be a number") from None
    if v != v or abs(v) > 1e15:
        raise BlockError(f"{what} is not a usable number")
    return v


def check_block(b):
    if not isinstance(b, dict):
        raise BlockError("each block must be an object")
    t = b.get("type")
    if t not in KINDS:
        raise BlockError(f"unknown block type {t!r}; use one of {', '.join(KINDS)}")
    L = LIMITS
    title = _s(b.get("title"), L["title"], "title", required=False)
    if t == "heading":
        return {"type": t, "text": _s(b.get("text"), L["title"], "heading")}
    if t == "text":
        return {"type": t, "text": _s(b.get("text"), L["text"], "text", lines=True)}
    if t == "callout":
        return {"type": t, "tone": b.get("tone") if b.get("tone") in TONES else "note", "text": _s(b.get("text"), L["text"], "callout")}
    if t == "table":
        cols = [_s(c, L["cell"], "column") for c in _list(b.get("columns"), L["cols"], "table columns")]
        rows = []
        for r in _list(b.get("rows"), L["rows"], "table rows"):
            if not isinstance(r, list):
                raise BlockError("each table row must be a list of cells")
            cells = [_s(x, L["cell"], "cell", required=False) for x in r[:len(cols)]]
            rows.append(cells + [""] * (len(cols) - len(cells)))
        return {"type": t, "title": title, "columns": cols, "rows": rows}
    if t == "checklist":
        return {"type": t, "title": title, "items": [_s(x, L["cell"], "checklist item") for x in _list(b.get("items"), L["items"], "checklist items")]}
    if t == "steps":
        out = []
        for x in _list(b.get("items"), L["items"], "steps"):
            x = x if isinstance(x, dict) else {"title": x}
            out.append({"title": _s(x.get("title"), L["title"], "step"), "detail": _s(x.get("detail"), 400, "step detail", required=False)})
        return {"type": t, "title": title, "items": out}
    if t == "chart":
        labels = [_s(x, 40, "chart label") for x in _list(b.get("labels"), L["points"], "chart labels")]
        values = [_num(x, "chart value") for x in _list(b.get("values"), L["points"], "chart values")]
        if len(values) != len(labels):
            raise BlockError("a chart needs one value per label")
        return {"type": t, "title": title, "kind": "line" if b.get("kind") == "line" else "bar", "labels": labels, "values": values,
                "unit": _s(b.get("unit"), 12, "unit", required=False)}
    if t == "stats":
        out = []
        for x in _list(b.get("items"), 6, "stats"):
            if not isinstance(x, dict):
                raise BlockError("each stat needs a label and a value")
            out.append({"label": _s(x.get("label"), 40, "stat label"), "value": _s(x.get("value"), 24, "stat value"), "sub": _s(x.get("sub"), 60, "stat note", required=False)})
        return {"type": t, "items": out}
    if t == "compare":
        out = []
        for x in _list(b.get("options"), L["options"], "compare options"):
            if not isinstance(x, dict):
                raise BlockError("each option needs a name")
            out.append({"name": _s(x.get("name"), 60, "option name"),
                        "pros": [_s(p, L["cell"], "pro") for p in (x.get("pros") or [])[:L["pros"]] if str(p).strip()],
                        "cons": [_s(p, L["cell"], "con") for p in (x.get("cons") or [])[:L["pros"]] if str(p).strip()]})
        if len(out) < 2:
            raise BlockError("compare needs at least two options")
        return {"type": t, "title": title, "options": out, "pick": _s(b.get("pick"), 200, "pick", required=False)}
    if t == "timeline":
        out = []
        for x in _list(b.get("items"), L["items"], "timeline"):
            if not isinstance(x, dict):
                raise BlockError("each timeline item needs when and what")
            out.append({"when": _s(x.get("when"), 40, "when"), "what": _s(x.get("what"), L["cell"], "what")})
        return {"type": t, "title": title, "items": out}
    if t == "quiz":
        out = []
        for x in _list(b.get("questions"), L["quiz"], "quiz questions"):
            if not isinstance(x, dict):
                raise BlockError("each quiz question needs q, choices and answer")
            choices = [_s(c, L["cell"], "choice") for c in _list(x.get("choices"), L["choices"], "choices")]
            ans = x.get("answer")
            if not isinstance(ans, int) or isinstance(ans, bool) or not 0 <= ans < len(choices):
                raise BlockError("quiz answer must be the number of the right choice, counting from 0")
            out.append({"q": _s(x.get("q"), 300, "question"), "choices": choices, "answer": ans, "why": _s(x.get("why"), 300, "why", required=False)})
        return {"type": t, "title": title, "questions": out}
    # buttons
    out = []
    for x in _list(b.get("buttons"), L["buttons"], "buttons"):
        if not isinstance(x, dict) or x.get("do") not in DOES:
            raise BlockError(f"each button needs do = one of {', '.join(DOES)}")
        value = _s(x.get("value"), 300, "button value")
        if x["do"] == "link" and not value.startswith("https://"):
            raise BlockError("a link button needs an https:// address")
        out.append({"label": _s(x.get("label"), 40, "button label"), "do": x["do"], "value": value})
    return {"type": "buttons", "buttons": out}


def check(blocks, follow=None):
    """-> {"blocks": [...], "next": [...]}. Raises BlockError with a message the brain can act on."""
    if not isinstance(blocks, list) or not blocks:
        raise BlockError("blocks must be a non-empty list")
    out = [check_block(b) for b in blocks[:LIMITS["blocks"]]]
    nxt = [_s(q, 80, "follow-up") for q in (follow or [])[:LIMITS["next"]] if isinstance(q, str) and q.strip()]
    return {"blocks": out, "next": nxt}


def as_text(blockset):
    """Plain text of a block set: for Copy, and for the brain's memory of what it showed."""
    lines = []
    for b in blockset.get("blocks", []):
        t = b["type"]
        if b.get("title"):
            lines.append(b["title"])
        if t in ("heading", "text"):
            lines.append(b["text"])
        elif t == "callout":
            lines.append(f"{b['tone'].title()}: {b['text']}")
        elif t == "table":
            lines.append(" | ".join(b["columns"]))
            lines += [" | ".join(r) for r in b["rows"]]
        elif t == "checklist":
            lines += ["[ ] " + x for x in b["items"]]
        elif t == "steps":
            lines += [f"{i}. {s['title']}" + (f": {s['detail']}" if s["detail"] else "") for i, s in enumerate(b["items"], 1)]
        elif t == "chart":
            lines += [f"{l}: {v:g}{b['unit']}" for l, v in zip(b["labels"], b["values"])]
        elif t == "stats":
            lines += [f"{s['label']}: {s['value']}" + (f" ({s['sub']})" if s["sub"] else "") for s in b["items"]]
        elif t == "compare":
            for o in b["options"]:
                lines.append(o["name"] + (": + " + "; + ".join(o["pros"]) if o["pros"] else "") + (" ; - " + "; - ".join(o["cons"]) if o["cons"] else ""))
            if b["pick"]:
                lines.append("Pick: " + b["pick"])
        elif t == "timeline":
            lines += [f"{x['when']}: {x['what']}" for x in b["items"]]
        elif t == "quiz":
            for q in b["questions"]:
                lines.append(q["q"] + " " + " / ".join(q["choices"]) + f" (answer: {q['choices'][q['answer']]})")
        lines.append("")
    return "\n".join(lines).strip()


TOOL = {"type": "function", "function": {
    "name": "show_blocks",
    "description": (
        "Lay out your answer on the user's touchscreen as blocks instead of a long reply, when a layout is clearer than "
        "sentences: comparisons, plans, schedules, steps, numbers, lists to tick off, quick practice. Block types: "
        "heading{text}; text{text}; callout{tone: tip|note|warning|good, text}; table{title, columns[], rows[[cells]]}; "
        "checklist{title, items[]}; steps{title, items[{title, detail}]}; chart{title, kind: bar|line, labels[], values[numbers], unit}; "
        "stats{items[{label, value, sub}]}; compare{title, options[{name, pros[], cons[]}], pick}; timeline{title, items[{when, what}]}; "
        "quiz{title, questions[{q, choices[], answer: index from 0, why}]}; buttons{buttons[{label, do: ask|open|task|link, value}]} "
        "(ask = a follow-up question to you, open = a hub app's name, task = a task title, link = an https address). "
        "Only facts you know or looked up; never invent numbers. Also give 'next': up to 4 short follow-up questions. "
        "After calling it, reply with one short line; do not repeat what the blocks say."),
    "parameters": {"type": "object", "properties": {
        "blocks": {"type": "array", "items": {"type": "object"}, "description": "The blocks, top to bottom (max 12)."},
        "next": {"type": "array", "items": {"type": "string"}, "description": "Up to 4 follow-up questions the user might tap."}},
        "required": ["blocks"]}}}


def from_assistant(args, state):
    try:
        out = check(args.get("blocks"), args.get("next"))
    except BlockError as e:
        return {"error": f"Blocks refused: {e}. Fix that and call show_blocks again, or answer in plain text."}
    sets = state.setdefault("blocks", [])
    if len(sets) >= 2:
        return {"error": "Two block sets are already on screen; finish with a short reply."}
    sets.append(out)
    return {"shown": True, "note": "The user can see the blocks. Reply with one short line; don't repeat them."}


# ---------------- extras: Boards (pinned answers), flashcards from a table, checklist to tasks ----------------

def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS block_pins (id INTEGER PRIMARY KEY, title TEXT, project TEXT, content TEXT, question TEXT, created REAL)")


def setup(app, db):
    async def api_pin(request):
        b = await request.json()
        try:
            content = check((b.get("set") or {}).get("blocks"), (b.get("set") or {}).get("next"))
        except BlockError as e:
            return web.json_response({"error": str(e)}, status=400)
        title = _s(b.get("title"), 80, "title", required=False) or next((x.get("title") or x.get("text") for x in content["blocks"] if x.get("title") or x.get("type") == "heading"), "") or "Pinned answer"
        with db() as c:
            pid = c.execute("INSERT INTO block_pins (title, project, content, question, created) VALUES (?,?,?,?,?)",
                            (title[:80], str(b.get("project") or "")[:80], json.dumps(content), str(b.get("question") or "")[:300], time.time())).lastrowid
        return web.json_response({"id": pid, "title": title})

    async def api_pins(request):
        with db() as c:
            rows = c.execute("SELECT * FROM block_pins ORDER BY id DESC LIMIT 60").fetchall()
        return web.json_response({"pins": [{**dict(r), "content": json.loads(r["content"])} for r in rows]})

    async def api_unpin(request):
        with db() as c:
            c.execute("DELETE FROM block_pins WHERE id = ?", (int(request.match_info["id"]),))   # kept in the recycle bin
        return web.json_response({"ok": True})

    async def api_cards(request):
        b = await request.json()
        rows = [r for r in (b.get("rows") or []) if isinstance(r, list) and len(r) >= 2 and str(r[0]).strip() and str(r[1]).strip()][:40]
        if not rows:
            return web.json_response({"error": "That table has no question and answer pairs"}, status=400)
        project = str(b.get("project") or "General").strip()[:80] or "General"
        cards = [{"q": str(r[0])[:300], "a": str(r[1])[:300], "src": ""} for r in rows]
        with db() as c:
            c.execute("INSERT OR IGNORE INTO projects (name) VALUES (?)", (project,))
            sid = c.execute("INSERT INTO study_items (project, kind, title, content, made_by, created) VALUES (?,?,?,?,?,?)",
                            (project, "cards", str(b.get("title") or "Cards from an answer")[:100], json.dumps(cards), "assistant blocks", time.time())).lastrowid
        return web.json_response({"id": sid, "count": len(cards), "project": project})

    async def api_tasks(request):
        b = await request.json()
        items = [str(x).strip() for x in (b.get("items") or []) if str(x).strip()][:LIMITS["items"]]
        if not items:
            return web.json_response({"error": "Nothing to add"}, status=400)
        with db() as c:
            for x in items:
                planner.add_task(c, x)
        return web.json_response({"added": len(items)})

    app.add_routes([web.post("/api/blocks/pin", api_pin), web.get("/api/blocks/pins", api_pins), web.post("/api/blocks/pins/{id}/delete", api_unpin),
                    web.post("/api/blocks/cards", api_cards), web.post("/api/blocks/tasks", api_tasks)])
