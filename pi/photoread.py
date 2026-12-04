"""Reading the words on a photo on the Pi itself, with indra-ocr (a 1M-parameter reader that runs on the CPU).

Nothing leaves the Pi, so office photos get read too. Three uses:
- a photo no brain could look at still gets its words written into the note, so search finds it
- "point at question 3" on the mark-up page can find the words on the photo, with no brain at all
- a photo dropped in the inbox with photo reading off gets its words, so it can still be sorted

indra-ocr is optional: `pip install indra-ocr`. The first read downloads its models (about 76 MB) from Hugging Face and
keeps them. Without it the hub works as before. Licence: code Apache-2.0, weights a modified OpenRAIL-M (free for
personal use).
"""
import asyncio
import difflib
import importlib.util
import json
import re
import threading
import time

from aiohttp import web

import photomarks

UNREAD = re.compile(r"\(This photo wasn't read: [^\n]*\)")
HEAD = "Words read on the Pi (no brain looked at the picture):"
STOP = {"the", "a", "an", "of", "to", "in", "on", "at", "is", "and", "or", "my", "for", "find", "where", "show", "me", "point"}
NUMBERED = re.compile(r"^\s*(?:(?:q|question|problem|ex|exercise|no)\.?\s*)?\(?(\d{1,3}[a-z]?)[\.\):]?(?:\s|$)", re.I)

_conv = None
_lock = threading.Lock()


def available():
    return importlib.util.find_spec("indra_ocr") is not None


def is_on(cfg):
    return bool(cfg.get("photo_ocr", True)) and available()


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS photo_text (note_id INTEGER PRIMARY KEY, text TEXT, lines TEXT, ms INTEGER, at REAL, error TEXT)")


def _reader(threads):
    global _conv
    if _conv is None:
        import indra_ocr
        _conv = indra_ocr.load(threads=threads)
    return _conv


def read_path(path, threads=4):
    """Blocking: the words on a photo file. -> {"text", "lines": [{x, y, w, h, text, conf}] as fractions, "ms"}"""
    import cv2
    img = cv2.imread(str(path))
    if img is None:
        raise photomarks.MarkError("The photo couldn't be opened")
    return read_image(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), threads)


def read_image(gray, threads=4):
    """Blocking: the words on a picture already in memory (a grey numpy array, e.g. a frame from the HDMI capture
    stick in hdmihands.py). Same answer as read_path: {"text", "lines": [{x, y, w, h, text, conf}] as fractions, "ms"}"""
    height, width = gray.shape[:2]
    with _lock:                                   # one read at a time: it uses every core it's given
        t = time.time()
        page = _reader(threads).ocr(gray)
        ms = int((time.time() - t) * 1000)
    lines = []
    for ln in page.lines or []:
        x0, y0, x1, y1 = (float(v) for v in ln.box[:4])
        text = " ".join(str(ln.text or "").split())
        if not text:
            continue
        lines.append({"x": round(max(0.0, x0 / width), 4), "y": round(max(0.0, y0 / height), 4),
                      "w": round(min(1.0, (x1 - x0) / width), 4), "h": round(min(1.0, (y1 - y0) / height), 4),
                      "text": text[:400], "conf": round(float(ln.conf or 0), 3)})
    return {"text": "\n".join(l["text"] for l in lines), "lines": lines, "ms": ms}


async def read_file(cfg, path):
    """The words on a photo file, read off the event loop. None when indra-ocr isn't installed or reading is off."""
    if not is_on(cfg):
        return None
    return await asyncio.to_thread(read_path, path, int(cfg.get("ocr_threads") or 4))


def stored(c, note_id):
    r = c.execute("SELECT text, lines, ms, at, error FROM photo_text WHERE note_id = ?", (int(note_id),)).fetchone()
    if not r:
        return None
    return {"text": r["text"] or "", "lines": json.loads(r["lines"] or "[]"), "ms": r["ms"], "at": r["at"], "error": r["error"] or ""}


def store(c, note_id, got=None, error=""):
    got = got or {}
    c.execute("INSERT OR REPLACE INTO photo_text (note_id, text, lines, ms, at, error) VALUES (?,?,?,?,?,?)",
              (int(note_id), got.get("text", ""), json.dumps(got.get("lines", [])), got.get("ms"), time.time(), error[:300]))


def fill_note(c, note_id, words):
    """Put the words into a photo note that no brain read, so search finds it. Notes a brain did read are left alone."""
    r = c.execute("SELECT text FROM notes WHERE id = ?", (int(note_id),)).fetchone()
    if not r or not words.strip() or not UNREAD.search(r["text"] or ""):
        return False
    new = UNREAD.sub(lambda _: HEAD + "\n" + words.strip(), r["text"], count=1)
    c.execute("INSERT INTO notes_fts(notes_fts, rowid, text) VALUES ('delete', ?, ?)", (int(note_id), r["text"]))
    c.execute("UPDATE notes SET text = ? WHERE id = ?", (new, int(note_id)))
    c.execute("INSERT INTO notes_fts(rowid, text) VALUES (?, ?)", (int(note_id), new))
    return True


async def read_note(app, note_id, again=False):
    """Read a photo note's words (once, unless again) and keep them. -> the stored words."""
    cfg, db = app["cfg"], app["db"]
    with db() as c:
        have = stored(c, note_id)
        if have and not have["error"] and not again:
            return have
        note, path = photomarks.photo_of(c, note_id, app["photo_folder"])
    if not is_on(cfg):
        raise photomarks.MarkError("The Pi can't read words on photos yet: install indra-ocr (see README)" if not available()
                                   else "Reading words on photos is off in Settings")
    try:
        got = await read_file(cfg, path)
    except Exception as e:                        # a bad file or a failed model download: keep the reason, try again later
        with db() as c:
            store(c, note_id, error=str(e) or e.__class__.__name__)
        raise photomarks.MarkError("The words couldn't be read: " + (str(e) or e.__class__.__name__))
    with db() as c:
        store(c, note_id, got)
        if fill_note(c, note_id, got["text"]) and app.get("after_note_change"):
            app["after_note_change"](c, note["project"])
        return stored(c, note_id)


# ---------------- finding things in the words ----------------

def _words(s):
    return [w for w in re.findall(r"[a-z0-9]+", (s or "").lower())]


def _has(word, line_words):
    if word in line_words:
        return True
    if len(word) >= 4:                            # a smudged letter or a plural still counts
        return any(lw.startswith(word) or word.startswith(lw) and len(lw) >= 4 or difflib.SequenceMatcher(None, word, lw).ratio() >= 0.84 for lw in line_words)
    return False


def _union(boxes):
    x0 = min(b["x"] for b in boxes); y0 = min(b["y"] for b in boxes)
    x1 = max(b["x"] + b["w"] for b in boxes); y1 = max(b["y"] + b["h"] for b in boxes)
    pad = 0.006
    x0, y0 = max(0.0, x0 - pad), max(0.0, y0 - pad)
    return {"x": round(x0, 4), "y": round(y0, 4), "w": round(min(1.0, x1 + pad) - x0, 4), "h": round(min(1.0, y1 + pad) - y0, 4)}


def find_text(lines, what):
    """Boxes round what was asked for, from the words on the photo. "question 3" / "3b" boxes the whole question, up to
    the next numbered one. Anything else boxes each line holding the words. -> [{x, y, w, h, label}]"""
    what = " ".join(str(what or "").split())
    if not lines or not what:
        return []
    m = re.fullmatch(r"(?:q|question|problem|number|no\.?|#|ex|exercise)?\s*(\d{1,3}[a-z]?)", what.lower().strip(" ?."))
    if m:
        num = m.group(1)
        out = []
        for i, ln in enumerate(lines):
            hit = NUMBERED.match(ln["text"])
            if not hit or hit.group(1).lower() != num:
                continue
            part = [ln]
            for nxt in lines[i + 1:i + 9]:        # the rest of the question: following lines until the next number or a gap
                if NUMBERED.match(nxt["text"]) or nxt["y"] - (part[-1]["y"] + part[-1]["h"]) > 2.5 * max(ln["h"], 0.01):
                    break
                part.append(nxt)
            out.append({**_union(part), "label": what[:60]})
        return out[:4]
    want = [w for w in _words(what) if w not in STOP] or _words(what)
    if not want:
        return []
    out = []
    for ln in lines:
        lw = _words(ln["text"])
        got = sum(1 for w in want if _has(w, lw))
        if got == len(want) or (len(want) >= 3 and got >= len(want) - 1):
            out.append({**_union([ln]), "label": what[:60]})
    return out[:6]


# ---------------- reading photos in the background ----------------

def waiting(c, limit=3):
    return [r["id"] for r in c.execute(
        "SELECT id FROM notes WHERE kind = 'photo' AND text LIKE '%![[%' AND id NOT IN (SELECT note_id FROM photo_text WHERE error = '' OR at > ?) "
        "ORDER BY created DESC LIMIT ?", (time.time() - 6 * 3600, limit))]


async def read_waiting(app):
    if not is_on(app["cfg"]):
        return 0
    with app["db"]() as c:
        ids = waiting(c)
    done = 0
    for nid in ids:
        try:
            await read_note(app, nid)
            done += 1
        except photomarks.MarkError:
            with app["db"]() as c:                # gone or missing file: don't keep picking it up
                if not stored(c, nid):
                    store(c, nid, error="not readable")
    return done


async def _loop(app):
    await asyncio.sleep(90)
    while True:
        try:
            await read_waiting(app)
        except Exception as e:                    # keep the loop alive; the next pass tries again
            print("photo words:", e)
        await asyncio.sleep(180)


async def _start(app):
    app["photoread_task"] = asyncio.create_task(_loop(app))


async def _stop(app):
    t = app.get("photoread_task")
    if t:
        t.cancel()


# ---------------- routes ----------------

def _err(e, status=400):
    return web.json_response({"error": str(e)}, status=status)


async def api_words(request):
    try:
        with request.app["db"]() as c:
            photomarks.photo_of(c, request.match_info["id"], request.app["photo_folder"])
            have = stored(c, request.match_info["id"])
    except (photomarks.MarkError, ValueError) as e:
        return _err(e, 404)
    return web.json_response({"words": have, "can_read": is_on(request.app["cfg"]), "installed": available()})


async def api_read(request):
    try:
        got = await read_note(request.app, request.match_info["id"], again=True)
    except (photomarks.MarkError, ValueError) as e:
        return _err(e)
    return web.json_response({"words": got, "can_read": True, "installed": True})


def setup(app, db):
    with db() as c:
        init(c)
    app.add_routes([
        web.get("/api/photo/{id}/words", api_words),
        web.post("/api/photo/{id}/words", api_read),
    ])
    app.on_startup.append(_start)
    app.on_cleanup.append(_stop)
