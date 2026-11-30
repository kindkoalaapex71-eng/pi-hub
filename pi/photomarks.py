"""Marked-up photos: boxes drawn on a photo note to point at things.

Say "the mitochondria" or "question 3" and the brain that reads photos sends back where it is, as boxes. The hub draws
them over the photo. With no brain that can see the photo, you draw the boxes yourself. Boxes are fractions of the
photo (0 to 1), so they fit any screen.

The same rule as reading photos: office photos never go to an online brain, and the small brain on the Pi only sees
photos when a vision model is loaded (llm_vision).

When the Pi can read words on photos (photoread.py, indra-ocr), "question 3" or "mitochondria" is looked for in the words
first. That needs no brain, so it works offline and on office photos. Only when the words don't have it does a brain look.
"""
import base64
import json
import re
import time

from aiohttp import web

import assistant
import brain

MAX_MARKS = 12
TYPES = {"png": "image/png", "webp": "image/webp", "jpg": "image/jpeg", "jpeg": "image/jpeg"}
PROMPT = ("You point at things in a photo of a student's notes, a worksheet, the board or a circuit. Find each thing the student asks about. "
          'Reply with ONLY JSON: {"boxes":[{"label":"short name","x":0.1,"y":0.2,"w":0.3,"h":0.1}]}. '
          "x and y are the top left corner and w and h the size, all as fractions of the photo's width and height, from 0 to 1. "
          'One box per thing, tight around it. If it isn\'t in the photo, reply {"boxes":[]}.')


class MarkError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS photo_marks (note_id INTEGER PRIMARY KEY, marks TEXT, by TEXT, at REAL)")


def clean(marks, by="you"):
    """Boxes from the screen or a brain, made safe: numbers in 0..1, at least a sliver wide, a short label, at most 12."""
    out = []
    for m in marks if isinstance(marks, list) else []:
        if not isinstance(m, dict):
            continue
        try:
            x, y, w, h = (max(0.0, min(1.0, float(m.get(k)))) for k in ("x", "y", "w", "h"))
        except (TypeError, ValueError):
            continue
        w, h = min(w, 1 - x), min(h, 1 - y)
        if w < 0.005 or h < 0.005:
            continue
        out.append({"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4),
                    "label": " ".join(str(m.get("label") or "").split())[:60], "by": str(m.get("by") or by)[:30]})
    return out[:MAX_MARKS]


def pull_boxes(text):
    """The boxes out of a brain's reply, which may have words or a code fence around the JSON."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise MarkError("The brain didn't send back any boxes")
    try:
        data = json.loads(m.group(0))
    except ValueError:
        raise MarkError("The brain's boxes couldn't be read")
    return data.get("boxes") if isinstance(data, dict) else []


def photo_of(c, note_id, folder):
    """(note row, file path) for a photo note, or raises MarkError."""
    r = c.execute("SELECT id, project, kind, text FROM notes WHERE id = ?", (int(note_id),)).fetchone()
    if not r:
        raise MarkError("That note is gone")
    found = re.findall(r"!\[\[([^\]\n/\\]+)\]\]", r["text"] or "")
    name = next((f for f in found if f.rsplit(".", 1)[-1].lower() in TYPES), None)
    if not name:
        raise MarkError("That note has no photo")
    path = folder(r["project"]) / name
    if not path.is_file():
        raise MarkError("The photo file isn't on the Pi any more")
    return dict(r), path


def get_marks(c, note_id):
    r = c.execute("SELECT marks, by, at FROM photo_marks WHERE note_id = ?", (int(note_id),)).fetchone()
    return {"marks": json.loads(r["marks"] or "[]"), "at": r["at"]} if r else {"marks": [], "at": None}


def put_marks(c, note_id, marks, now=None):
    c.execute("INSERT OR REPLACE INTO photo_marks (note_id, marks, by, at) VALUES (?,?,?,?)", (int(note_id), json.dumps(marks), "", now or time.time()))
    return get_marks(c, note_id)


def can_see(c, cfg, project):
    """'' if a brain may look at this photo, otherwise the reason it may not."""
    b = assistant.brain_cfg(cfg)
    if project in assistant.office_projects(c) and not b["local"]:
        return "office photos are never sent to an online brain. Draw the boxes yourself"
    if b["own"] and not cfg.get("llm_vision"):
        return "the small brain on the Pi can't see photos. Draw the boxes yourself, or pick a brain that can under Brain"
    return ""


async def point(app, note_id, what, now=None):
    """Ask the brain where `what` is and add its boxes to the photo. -> {"marks", "found", "said"}"""
    what = " ".join(str(what or "").split())[:200]
    if len(what) < 2:
        raise MarkError("Say what to point at")
    cfg, db = app["cfg"], app["db"]
    with db() as c:
        note, path = photo_of(c, note_id, app["photo_folder"])
        why = can_see(c, cfg, note["project"])
    import photoread                              # here, not at the top: photoread imports this file
    if photoread.is_on(cfg):                      # the words on the photo first: on the Pi, free, and fine for office photos
        try:
            words = await photoread.read_note(app, note_id)
        except MarkError:
            words = None
        found = clean(photoread.find_text((words or {}).get("lines"), what), by="words on the photo")
        if found:
            return _keep(db, note_id, what, found, now, f"Found {len(found)} for {what} in the words on the photo.")
        if why:
            with db() as c:
                return {**get_marks(c, note_id), "found": 0, "said": f"I couldn't find {what} in the words on the photo. Draw a box yourself, or ask a brain that can see pictures."}
    if why:
        raise MarkError("I can't look at it: " + why)
    mime = TYPES[path.suffix.lstrip(".").lower()]
    messages = [{"role": "system", "content": PROMPT},
                {"role": "user", "content": [{"type": "text", "text": "Point at: " + what},
                                             {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"}}]}]
    try:
        msg, usage = await assistant.chat(app, cfg, messages, timeout=300, max_tokens=600)
    except assistant.AssistantError as e:
        raise MarkError(str(e))
    b = assistant.brain_cfg(cfg)
    found = clean(pull_boxes(assistant.clean(msg.get("content") or "")), by=b["name"])
    for m in found:
        m["label"] = m["label"] or what[:60]
    with db() as c:
        c.execute("INSERT INTO assistant_log (ts, brain, tokens_in, tokens_out) VALUES (?,?,?,?)",
                  (time.time(), b["name"], int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)))
    return _keep(db, note_id, what, found, now, f"Found {len(found)} for {what}." if found else f"I couldn't find {what} in the photo.")


def _keep(db, note_id, what, found, now, said):
    with db() as c:
        kept = [m for m in get_marks(c, note_id)["marks"] if m.get("label", "").lower() != what[:60].lower()]     # asking again replaces the old boxes for it
        out = put_marks(c, note_id, clean(kept + found), now)
    return {**out, "found": len(found), "said": said}


# ---------------- routes ----------------

def _err(e, status=400):
    return web.json_response({"error": str(e)}, status=status)


async def api_photo(request):
    try:
        with request.app["db"]() as c:
            _, path = photo_of(c, request.match_info["id"], request.app["photo_folder"])
    except (MarkError, ValueError) as e:
        return _err(e, 404)
    return web.FileResponse(path, headers={"Content-Type": TYPES[path.suffix.lstrip(".").lower()], "Cache-Control": "private, max-age=86400"})


async def api_marks(request):
    try:
        with request.app["db"]() as c:
            note, _ = photo_of(c, request.match_info["id"], request.app["photo_folder"])
            why = can_see(c, request.app["cfg"], note["project"])
            import photoread
            words = photoread.is_on(request.app["cfg"])
            return web.json_response({**get_marks(c, note["id"]), "can_point": words or not why, "why": why, "words": words,
                                      "by_brain": not why, "project": note["project"]})
    except (MarkError, ValueError) as e:
        return _err(e, 404)


async def api_save(request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    try:
        with request.app["db"]() as c:
            note, _ = photo_of(c, request.match_info["id"], request.app["photo_folder"])
            return web.json_response(put_marks(c, note["id"], clean(body.get("marks") if isinstance(body, dict) else [])))
    except (MarkError, ValueError) as e:
        return _err(e)


async def api_point(request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    try:
        return web.json_response(await point(request.app, request.match_info["id"], (body or {}).get("what")))
    except (MarkError, ValueError) as e:
        return _err(e)


def setup(app, db, brain_dir):
    with db() as c:
        init(c)
    app["photo_folder"] = lambda project: brain_dir() / brain.safe_name(project or "General") / "files"
    app.add_routes([
        web.get("/api/photo/{id}", api_photo),
        web.get("/api/photo/{id}/marks", api_marks),
        web.post("/api/photo/{id}/marks", api_save),
        web.post("/api/photo/{id}/point", api_point),
    ])
