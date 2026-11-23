# Research Hub - Study: a notebook-style study helper for every project.
#
# It works only from the project's own sources (notes, photos, filed mail and links, replies,
# and anything pasted in as a source) and makes four things:
#   guide  - a study guide            cards - flashcards
#   quiz   - a multiple-choice quiz   answer - an answer to your question, citing sources
#
# Two brains can do the work:
#   "local"        the small model on this Pi (quick, basic; runs as a background job)
#   a chat tab     a stronger model in one of your connected chats (Claude, Gemini...). The request is
#                  prepared like any relay: you see it and tap Send. When the chat finishes replying,
#                  the reply is turned into the study material.

import datetime
import json
import re
import time

import brain

try:
    import fsrs          # spaced-repetition scheduling (pip install fsrs)
except ImportError:      # the app still runs; only rating cards says what's missing
    fsrs = None

KINDS = ("guide", "cards", "quiz", "map", "answer")
TITLES = {"guide": "Study guide", "cards": "Flashcards", "quiz": "Quiz", "map": "Mind map", "answer": "Answer"}
SOURCE_KINDS = ("source", "note", "photo", "email", "voice", "link", "reply", "agent")
LOCAL_BUDGET, CHAT_BUDGET, LOGIN_BUDGET = 6000, 20000, 90000   # characters of source text each kind of brain is given


class StudyError(Exception):
    pass


def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS study_items (
        id INTEGER PRIMARY KEY, project TEXT, kind TEXT, title TEXT, content TEXT, made_by TEXT, created REAL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS study_jobs (
        id INTEGER PRIMARY KEY, project TEXT, kind TEXT, topic TEXT, engine TEXT, status TEXT, error TEXT,
        pending_id TEXT, watch_id TEXT, created REAL)""")
    c.execute("CREATE TABLE IF NOT EXISTS card_reviews (item_id INTEGER, idx INTEGER, state TEXT, due REAL, reps INTEGER, PRIMARY KEY (item_id, idx))")


# ---------------- sources ----------------

def gather(c, project, budget):
    """The project's sources, newest first, numbered S1, S2... and trimmed to fit the brain's budget."""
    marks = ",".join("?" * len(SOURCE_KINDS))
    rows = [dict(r) for r in c.execute(
        f"SELECT * FROM notes WHERE project = ? AND kind IN ({marks}) ORDER BY (kind = 'source') DESC, created DESC LIMIT 60", (project, *SOURCE_KINDS))]
    out, used = [], 0
    for r in rows:
        room = budget - used
        if room < 200:
            break
        text = re.sub(r"\n{3,}", "\n\n", r["text"].strip())[:min(room, max(1500, budget // 3))]
        out.append({"n": len(out) + 1, "id": r["id"], "kind": r["kind"], "text": text})
        used += len(text)
    return out


def block(sources):
    return "\n\n".join(f"[S{s['n']}] ({s['kind']})\n{s['text']}" for s in sources)


def stats(c, project):
    marks = ",".join("?" * len(SOURCE_KINDS))
    r = c.execute(f"SELECT COUNT(*) AS n, COALESCE(SUM(LENGTH(text)), 0) AS chars FROM notes WHERE project = ? AND kind IN ({marks})",
                  (project, *SOURCE_KINDS)).fetchone()
    return {"count": r["n"], "chars": r["chars"]}


# ---------------- files as sources: PDF, Word, PowerPoint, text ----------------

def _xml_text(data, para_tag, text_tag):
    """Pull the words out of an Office file's XML, one line per paragraph."""
    import xml.etree.ElementTree as ET
    out = []
    for para in ET.fromstring(data).iter(para_tag):
        line = "".join(t.text or "" for t in para.iter(text_tag)).strip()
        if line:
            out.append(line)
    return out


def file_text(name, data):
    """Readable text from an uploaded file. Raises StudyError in plain words if it can't be read."""
    import io
    import zipfile
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    try:
        if ext in ("txt", "md", "markdown", "csv"):
            text = data.decode("utf-8", errors="replace")
        elif ext == "docx":
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                text = "\n".join(_xml_text(z.read("word/document.xml"), W + "p", W + "t"))
        elif ext == "pptx":
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                slides = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.findall(r"\d+", n)[-1]))
                text = "\n\n".join(f"Slide {i}\n" + "\n".join(_xml_text(z.read(n), A + "p", A + "t")) for i, n in enumerate(slides, 1))
        elif ext == "pdf":
            try:
                from pypdf import PdfReader
            except ImportError:
                raise StudyError("PDF reading isn't installed yet. On the Pi run: .venv/bin/pip install pypdf")
            reader = PdfReader(io.BytesIO(data))
            text = "\n\n".join(f"Page {i}\n{(page.extract_text() or '').strip()}" for i, page in enumerate(reader.pages[:300], 1))
        else:
            raise StudyError("That kind of file isn't supported yet. Use PDF, Word (.docx), PowerPoint (.pptx) or plain text.")
    except StudyError:
        raise
    except Exception:
        raise StudyError("That file couldn't be read. It may be damaged or password-protected.")
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(re.sub(r"\s|Page \d+|Slide \d+", "", text)) < 20:
        raise StudyError("No readable text was found in that file. If it's a scan or photos of pages, it has no text layer to read.")
    return text


# ---------------- what to ask the brain ----------------

RULES = ("Use only the numbered sources below. Do not add facts from outside them. "
         "If the sources don't cover something, say so. Refer to sources like [S2].")


def prompt(kind, project, sources, topic="", small=False):
    """Returns (instructions, material). For a chat tab the two are joined into one message."""
    focus = f" Focus on: {topic}." if topic and kind != "answer" else ""
    if kind == "guide":
        ask = ("Write a study guide for a student. Sections: Big picture (3 sentences), Key ideas (bullets), "
               "Important terms with plain definitions, How the ideas connect, Common mistakes, and 5 questions to test yourself with short answers." + focus)
    elif kind == "cards":
        n = 8 if small else 14
        ask = (f"Make {n} flashcards that test understanding, not just recall of wording.{focus} "
               'Reply with JSON only, in this exact shape: {"cards":[{"q":"question","a":"short answer","src":"S1"}]} '
               f"The cards list must contain {n} different cards.")
    elif kind == "quiz":
        n = 5 if small else 10
        ask = (f"Make a {n}-question multiple-choice quiz with 4 choices each and exactly one right answer.{focus} "
               'Reply with JSON only, in this exact shape: {"quiz":[{"q":"the question","choices":["full text of the first choice","full text of the second choice","full text of the third choice","full text of the fourth choice"],"answer":0,"why":"one line on why, with the source like [S1]"}]} '
               f"The quiz list must contain {n} different questions, each about a different fact. "
               "Every choice must be a real answer written out in words (never just a letter). "
               "answer is the position (0-3) of the right choice. Mix up which position is right.")
    elif kind == "map":
        ask = ("Make a mind map of the material: one central topic, 4 to 7 main branches, and 2 to 5 short points under each (a third level only where it helps)." + focus +
               ' Reply with JSON only, in this exact shape: {"title":"central topic","children":[{"title":"main branch","children":[{"title":"point"}]}]}')
    elif kind == "answer":
        if not topic.strip():
            raise StudyError("Type your question first")
        ask = f"Answer this question clearly for a student: {topic.strip()}"
    else:
        raise StudyError("Unknown kind of study material")
    return f"{ask}\n\n{RULES}", f"Project: {project}\n\nSources:\n{block(sources)}"


def parse(kind, text):
    """Turn the brain's reply into stored content. Raises StudyError if it isn't usable."""
    text = (text or "").strip()
    if kind in ("guide", "answer"):
        if len(text) < 20:
            raise StudyError("The reply was empty")
        return text
    data = brain.parse_json(text)
    if not isinstance(data, dict):
        raise StudyError("The reply wasn't in the format asked for. Try again.")
    if kind == "map":
        def node(x, depth=0):
            if not isinstance(x, dict) or not str(x.get("title", "")).strip() or depth > 3:
                return None
            kids = [n for n in (node(k, depth + 1) for k in (x.get("children") or [])[:12]) if n]
            return {"title": str(x["title"]).strip()[:160], "children": kids}
        tree = node(data)
        if not tree or not tree["children"]:
            raise StudyError("No usable mind map came back. Try again.")
        return tree
    if kind == "cards":
        cards = [{"q": str(x.get("q", "")).strip(), "a": str(x.get("a", "")).strip(), "src": str(x.get("src", "")).strip()}
                 for x in data.get("cards") or [] if isinstance(x, dict)]
        cards = [x for x in cards if x["q"] and x["a"]]
        if not cards:
            raise StudyError("No usable flashcards came back. Try again.")
        return cards
    quiz = []
    for x in data.get("quiz") or []:
        if not isinstance(x, dict):
            continue
        choices = [str(ch).strip() for ch in (x.get("choices") or []) if str(ch).strip()]
        try:
            answer = int(x.get("answer"))
        except (TypeError, ValueError):
            continue
        letters = all(len(ch.strip(" .)")) <= 1 for ch in choices) or any("full text of" in ch.lower() for ch in choices)  # placeholders, not answers
        if str(x.get("q", "")).strip() and len(choices) >= 2 and 0 <= answer < len(choices) and not letters:
            quiz.append({"q": str(x["q"]).strip(), "choices": choices, "answer": answer, "why": str(x.get("why", "")).strip()})
    if not quiz:
        raise StudyError("No usable quiz questions came back. Try again.")
    return quiz


# ---------------- storing ----------------

def save_item(c, project, kind, content, made_by, topic=""):
    title = TITLES[kind] + (f": {topic.strip()[:60]}" if topic.strip() else "")
    return c.execute("INSERT INTO study_items (project, kind, title, content, made_by, created) VALUES (?,?,?,?,?,?)",
                     (project, kind, title, json.dumps(content), made_by, time.time())).lastrowid


def item(c, item_id):
    r = c.execute("SELECT * FROM study_items WHERE id = ?", (int(item_id),)).fetchone()
    if not r:
        raise StudyError("That study material is gone")
    return {**dict(r), "content": json.loads(r["content"])}


# ---------------- spaced review: each flashcard comes back when you're about to forget it (py-fsrs) ----------------
RATINGS = {"again": 1, "hard": 2, "good": 3, "easy": 4}


def _scheduler():
    if fsrs is None:
        raise StudyError("Spaced review needs one more piece on this Pi. Run update.sh once and it will be there.")
    return fsrs.Scheduler()


def rate_card(c, item_id, idx, rating, now=None):
    """Record how well a card was remembered; returns when it is due next."""
    it = item(c, item_id)
    if it["kind"] != "cards" or not 0 <= int(idx) < len(it["content"]):
        raise StudyError("That card is gone")
    if rating not in RATINGS:
        raise StudyError("Pick Again, Hard, Good or Easy")
    sched, when = _scheduler(), datetime.datetime.fromtimestamp(now or time.time(), datetime.timezone.utc)
    row = c.execute("SELECT state FROM card_reviews WHERE item_id = ? AND idx = ?", (int(item_id), int(idx))).fetchone()
    card = fsrs.Card.from_json(row["state"]) if row else fsrs.Card()
    card, _ = sched.review_card(card, fsrs.Rating(RATINGS[rating]), review_datetime=when)
    due = card.due.timestamp()
    c.execute("INSERT INTO card_reviews (item_id, idx, state, due, reps) VALUES (?,?,?,?,1) "
              "ON CONFLICT(item_id, idx) DO UPDATE SET state = excluded.state, due = excluded.due, reps = reps + 1", (int(item_id), int(idx), card.to_json(), due))
    return {"due": due}


def review(c, project, now=None, with_cards=False):
    """What's due for review in one project: cards you've seen whose time has come. Cards never rated are 'new'."""
    now = now or time.time()
    due, new, nxt = [], 0, None
    for r in c.execute("SELECT id, title, content FROM study_items WHERE project = ? AND kind = 'cards' ORDER BY id", (project,)).fetchall():
        cards = json.loads(r["content"])
        seen = {x["idx"]: x["due"] for x in c.execute("SELECT idx, due FROM card_reviews WHERE item_id = ?", (r["id"],))}
        for i, card in enumerate(cards):
            if i not in seen:
                new += 1
            elif seen[i] <= now:
                due.append({"item": r["id"], "i": i, "q": card.get("q", ""), "a": card.get("a", ""), "due": seen[i]})
            elif nxt is None or seen[i] < nxt:
                nxt = seen[i]
    due.sort(key=lambda x: x["due"])
    out = {"due": len(due), "new": new, "next": nxt}
    if with_cards:
        out["cards"] = due[:60]
    return out


def review_everywhere(c, now=None):
    """Projects with cards due, most first (for Home)."""
    out = []
    for p in c.execute("SELECT DISTINCT s.project AS name, COALESCE(p.kind, 'general') AS kind FROM study_items s LEFT JOIN projects p ON p.name = s.project WHERE s.kind = 'cards'").fetchall():
        n = review(c, p["name"], now)["due"]
        if n:
            out.append({"project": p["name"], "kind": p["kind"], "due": n})
    return sorted(out, key=lambda x: -x["due"])


def delete_item(c, item_id):
    c.execute("DELETE FROM card_reviews WHERE item_id = ?", (int(item_id),))
    c.execute("DELETE FROM study_items WHERE id = ?", (int(item_id),))


def listing(c, project):
    items = []
    for r in c.execute("SELECT id, kind, title, made_by, created, content FROM study_items WHERE project = ? ORDER BY id DESC LIMIT 40", (project,)):
        content = json.loads(r["content"])
        size = (f"{len(content)} cards" if r["kind"] == "cards" else f"{len(content)} questions" if r["kind"] == "quiz"
                else f"{len(content.get('children', []))} branches" if r["kind"] == "map" else "")
        items.append({"id": r["id"], "kind": r["kind"], "title": r["title"], "made_by": r["made_by"], "created": r["created"], "size": size})
    jobs = [dict(r) for r in c.execute(
        "SELECT id, kind, topic, engine, status, error, created FROM study_jobs WHERE project = ? AND status != 'done' ORDER BY id DESC LIMIT 10", (project,))]
    return items, jobs


def new_job(c, project, kind, topic, engine, status, pending_id=None):
    return c.execute("INSERT INTO study_jobs (project, kind, topic, engine, status, pending_id, created) VALUES (?,?,?,?,?,?,?)",
                     (project, kind, topic, engine, status, pending_id, time.time())).lastrowid


def finish_job(c, job, text):
    """A brain answered: store the material, or record plainly why it couldn't be used."""
    try:
        content = parse(job["kind"], text)
    except StudyError as e:
        c.execute("UPDATE study_jobs SET status = 'failed', error = ? WHERE id = ?", (str(e), job["id"]))
        return None
    iid = save_item(c, job["project"], job["kind"], content, job["engine"], job["topic"] or "")
    c.execute("UPDATE study_jobs SET status = 'done' WHERE id = ?", (job["id"],))
    return iid


# ---------------- the chat-tab route: sent -> watched -> reply becomes the material ----------------

def on_sent(c, pending_id, results):
    """The user tapped Send on a study request: remember which reply to wait for."""
    watch = next((r.get("watch") for r in results or [] if r.get("ok") and r.get("watch")), None)
    if watch:
        c.execute("UPDATE study_jobs SET status = 'waiting', watch_id = ? WHERE pending_id = ?", (watch, pending_id))
    else:
        c.execute("UPDATE study_jobs SET status = 'failed', error = 'It could not be sent to that chat.' WHERE pending_id = ?", (pending_id,))


def on_cancel(c, pending_id):
    c.execute("DELETE FROM study_jobs WHERE pending_id = ? AND status = 'confirm'", (pending_id,))


def on_watches(c, watches):
    """Called with the hub's reply watches: finished ones that belong to a study request become material."""
    made = []
    for w in watches or []:
        job = c.execute("SELECT * FROM study_jobs WHERE watch_id = ? AND status = 'waiting'", (w.get("id"),)).fetchone()
        if not job:
            continue
        if w.get("status") == "done":
            if finish_job(c, dict(job), w.get("reply")):
                made.append(TITLES[job["kind"]])
        elif w.get("status") in ("error", "timeout"):
            c.execute("UPDATE study_jobs SET status = 'failed', error = ? WHERE id = ?",
                      ("The chat didn't finish a reply. Check its tab is open, then try again.", job["id"]))
    return made


# ---------------- the local route: a background job on the Pi's own model ----------------

async def local_quiz(app, cfg, sj, material, want=5):
    """The small model reliably writes one good question at a time, so ask for them one by one,
    each time listing the questions it already has so it picks a new fact."""
    focus = f" Focus on: {sj['topic']}." if sj["topic"] else ""
    got, reached = [], False
    for _ in range(want + 2):
        if len(got) >= want:
            break
        have = "".join(f"\n- {q['q']}" for q in got) or "\n(none yet)"
        one = await brain.organizer(app, cfg,
            f"Write ONE multiple-choice question for a student, with 4 choices and exactly one right answer.{focus} "
            'Reply with JSON only: {"q":"the question","choices":["choice written out in words","...","...","..."],"answer":0,"why":"one line on why, with the source like [S1]"} '
            "answer is the position (0-3) of the right choice. It must test a different fact from the questions already written.\n\n" + RULES,
            f"{material}\n\nQuestions already written:{have}", as_json=True)
        if one is None:
            continue
        reached = True
        try:
            q = parse("quiz", json.dumps({"quiz": [one]}))[0]
        except StudyError:
            continue
        if q["q"].lower() not in {x["q"].lower() for x in got}:
            got.append(q)
    return {"quiz": got} if reached else None

async def job_study(app, cfg, c, job):
    pay = json.loads(job["payload"])
    sj = c.execute("SELECT * FROM study_jobs WHERE id = ?", (pay["study_job"],)).fetchone()
    if not sj or sj["status"] != "working":
        return "study request gone"
    sj = dict(sj)
    if str(pay.get("engine", "")).startswith("cli:"):
        # A subscription brain on the PC (Claude, ChatGPT or Gemini's own command-line app): ask it through the hub.
        system, user = prompt(sj["kind"], sj["project"], gather(c, sj["project"], LOGIN_BUDGET), sj["topic"] or "")
        try:
            r = await app["hub_call"](app, "POST", "/api/brains/ask", {"brain": pay["engine"], "prompt": f"{system}\n\n{user}"}, timeout=480)
        except Exception as e:
            c.execute("UPDATE study_jobs SET status = 'failed', error = ? WHERE id = ?", (str(e)[:300], sj["id"]))
            return "brain could not answer"
        iid = finish_job(c, sj, r.get("text", ""))
        return f"made item {iid}" if iid else "reply not usable"
    if sj["kind"] == "map":
        out = await brain.organizer(app, cfg, *prompt("map", sj["project"], gather(c, sj["project"], LOCAL_BUDGET), sj["topic"] or "", small=True), as_json=True)
        if out is None:
            return None
        iid = finish_job(c, sj, json.dumps(out))
        return f"made item {iid}" if iid else "reply not usable"
    sources = gather(c, sj["project"], LOCAL_BUDGET)
    system, user = prompt(sj["kind"], sj["project"], sources, sj["topic"] or "", small=True)
    if sj["kind"] == "quiz":
        out = await local_quiz(app, cfg, sj, user)
    else:
        out = await brain.organizer(app, cfg, system, user, as_json=sj["kind"] == "cards")
    if out is None:
        return None  # model not reachable: the job queue tries again later
    text = json.dumps(out) if isinstance(out, dict) else out
    iid = finish_job(c, sj, text)
    return f"made item {iid}" if iid else "reply not usable"


brain.JOBS["study"] = job_study
