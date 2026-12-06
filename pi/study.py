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
#
# Mistake notebook: a card rated Again or a wrong quiz pick is filed with what went wrong and the right answer from the
# card data, and comes back on its own schedule. Recite: say or type a card's answer from memory; the Pi's model (or
# offline matching) grades it against the stored answer and suggests a rating that you confirm. See the end of this file.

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
    # Mistake notebook: every card rated Again and every wrong quiz pick, with the right answer copied from the card data.
    c.execute("""CREATE TABLE IF NOT EXISTS study_mistakes (
        id INTEGER PRIMARY KEY, project TEXT, item_id INTEGER, idx INTEGER, kind TEXT, question TEXT, right_answer TEXT,
        what_went_wrong TEXT, count INTEGER DEFAULT 1, step INTEGER DEFAULT 0, due REAL, resolved INTEGER DEFAULT 0,
        created REAL, last_wrong REAL, UNIQUE (item_id, idx))""")
    c.execute("CREATE TABLE IF NOT EXISTS study_recite_last (item_id INTEGER, idx INTEGER, said TEXT, at REAL, PRIMARY KEY (item_id, idx))")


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


def anki_text(it):
    """A flashcard set as an Anki import file (File > Import in Anki, or AnkiDroid / AnkiMobile): one card per line,
    front TAB back, tagged with the project. Works for quizzes too (question and choices on the front, answer on the back)."""
    clean = lambda s: " ".join(str(s or "").replace("\t", " ").split())  # noqa: E731
    tag = re.sub(r"[^A-Za-z0-9_-]+", "_", it.get("project") or "Hub").strip("_") or "Hub"
    lines = ["#separator:tab", "#html:false", "#tags column:3"]
    if it["kind"] == "cards":
        lines += [f"{clean(x.get('q'))}\t{clean(x.get('a'))}\t{tag}" for x in it["content"] if isinstance(x, dict) and x.get("q")]
    elif it["kind"] == "quiz":
        for x in it["content"]:
            if not isinstance(x, dict) or not x.get("q"):
                continue
            choices = x.get("choices") or x.get("options") or []
            ans = x.get("answer")
            if isinstance(ans, int) and 0 <= ans < len(choices):
                ans = choices[ans]
            front = clean(x["q"]) + (" | " + " / ".join(clean(o) for o in choices) if choices else "")
            lines.append(f"{front}\t{clean(ans)}\t{tag}")
    else:
        raise StudyError("Only flashcards and quizzes go to Anki")
    if len(lines) == 3:
        raise StudyError("That set has no cards")
    return "\n".join(lines) + "\n"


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
    out = {"due": due}
    if rating == "again":
        out["mistake"] = card_mistake(c, it, int(idx), now)
    return out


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
    c.execute("DELETE FROM study_mistakes WHERE item_id = ?", (int(item_id),))
    c.execute("DELETE FROM study_recite_last WHERE item_id = ?", (int(item_id),))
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


# ---------------- mistake notebook: what you got wrong, the right answer (from the card data), and its own review ----------------
# A card rated Again or a wrong quiz pick is filed with what went wrong and the stored right answer, never an invented one.
# Mistakes come back on their own expanding schedule (1, 3, 7, 16, 35 days); after the last one you've beaten it.
MISTAKE_DAYS = (1, 3, 7, 16, 35)
DAY = 86400


def _file_mistake(c, it, idx, kind, question, right, wrong, now=None):
    now = now or time.time()
    row = c.execute("SELECT id, count FROM study_mistakes WHERE item_id = ? AND idx = ?", (it["id"], idx)).fetchone()
    if row:
        c.execute("UPDATE study_mistakes SET kind = ?, question = ?, right_answer = ?, what_went_wrong = ?, count = count + 1, step = 0,"
                  " due = ?, resolved = 0, last_wrong = ? WHERE id = ?", (kind, question, right, wrong, now + MISTAKE_DAYS[0] * DAY, now, row["id"]))
        return row["id"]
    return c.execute("INSERT INTO study_mistakes (project, item_id, idx, kind, question, right_answer, what_went_wrong, count, step, due,"
                     " resolved, created, last_wrong) VALUES (?,?,?,?,?,?,?,1,0,?,0,?,?)",
                     (it["project"], it["id"], idx, kind, question, right, wrong, now + MISTAKE_DAYS[0] * DAY, now, now)).lastrowid


def card_mistake(c, it, idx, now=None):
    """A card rated Again. If it was just recited, what you said is part of what went wrong."""
    card = it["content"][idx]
    said = c.execute("SELECT said, at FROM study_recite_last WHERE item_id = ? AND idx = ?", (it["id"], idx)).fetchone()
    if said and (now or time.time()) - said["at"] < 3600 and said["said"].strip():
        wrong = f'You recited: "{said["said"].strip()[:300]}". You rated it Again.'
        kind = "recite"
    else:
        wrong, kind = "You rated this card Again: it didn't come back to you.", "card"
    c.execute("DELETE FROM study_recite_last WHERE item_id = ? AND idx = ?", (it["id"], idx))
    return _file_mistake(c, it, idx, kind, card.get("q", ""), card.get("a", ""), wrong, now)


def quiz_mistake(c, item_id, idx, picked, now=None):
    """A wrong quiz pick: what you picked, and the right choice and its reason from the quiz itself."""
    it = item(c, item_id)
    try:
        idx, picked = int(idx), int(picked)
    except (TypeError, ValueError):
        raise StudyError("That question is gone")
    if it["kind"] != "quiz" or not 0 <= idx < len(it["content"]):
        raise StudyError("That question is gone")
    q = it["content"][idx]
    if not 0 <= picked < len(q["choices"]):
        raise StudyError("Pick one of the choices")
    if picked == q["answer"]:
        return None                                   # right answers aren't mistakes
    right = q["choices"][q["answer"]] + (f" ({q['why']})" if q.get("why") else "")
    return _file_mistake(c, it, idx, "quiz", q["q"], right, f'You picked "{q["choices"][picked]}".', now)


def mistakes(c, project, now=None, everything=False):
    """The notebook for one project: due ones first. With everything, also the ones not due yet."""
    now = now or time.time()
    rows = [dict(r) for r in c.execute("SELECT * FROM study_mistakes WHERE project = ? AND resolved = 0 ORDER BY due", (project,))]
    due = [r for r in rows if r["due"] <= now]
    return {"due": len(due), "open": len(rows), "beaten": c.execute("SELECT COUNT(*) FROM study_mistakes WHERE project = ? AND resolved = 1", (project,)).fetchone()[0],
            "mistakes": rows if everything else due}


def review_mistake(c, mid, right, now=None):
    """Review mode: got it -> it comes back later (1, 3, 7, 16, 35 days), then it's beaten. Wrong again -> back to day 1."""
    now = now or time.time()
    r = c.execute("SELECT * FROM study_mistakes WHERE id = ?", (int(mid),)).fetchone()
    if not r:
        raise StudyError("That mistake is gone")
    if right:
        step = r["step"] + 1
        if step >= len(MISTAKE_DAYS):
            c.execute("UPDATE study_mistakes SET step = ?, resolved = 1 WHERE id = ?", (step, r["id"]))
            return {"beaten": True, "due": None}
        due = now + MISTAKE_DAYS[step] * DAY
        c.execute("UPDATE study_mistakes SET step = ?, due = ? WHERE id = ?", (step, due, r["id"]))
        return {"beaten": False, "due": due}
    due = now + MISTAKE_DAYS[0] * DAY
    c.execute("UPDATE study_mistakes SET step = 0, due = ?, count = count + 1, last_wrong = ? WHERE id = ?", (due, now, r["id"]))
    return {"beaten": False, "due": due}


# ---------------- recite: say or type the answer from memory, get a suggested rating, you confirm ----------------
STOP = set("a an the of to in on at for and or is are was were be by with as it its this that from into than then".split())
VERDICT_RATING = {"right": "good", "close": "hard", "wrong": "again"}
GRADE = ("You check a student's answer, given from memory, against the stored answer of a flashcard. Judge ONLY against the "
         "stored answer: same meaning in other words is right; part of it is close; anything else is wrong. Don't add facts. "
         'Reply with JSON only: {"verdict":"right|close|wrong","missing":"what from the stored answer was missing or wrong, in a few words, or empty"}')


def _words(text):
    return re.sub(r"[^a-z0-9 ]+", " ", str(text or "").lower()).split()


def fuzzy_grade(said, answer):
    """Offline grading: how much of the stored answer's key words came back (typos allowed), and how close it reads."""
    from difflib import SequenceMatcher
    a_all, s_all = _words(answer), _words(said)
    a = [w for w in a_all if w not in STOP] or a_all
    s = [w for w in s_all if w not in STOP] or s_all
    if not a or not s:
        return {"score": 0.0, "verdict": "wrong", "missing": ", ".join(a[:6])}
    near = lambda w, x: w == x or (len(w) > 3 and SequenceMatcher(None, w, x).ratio() >= 0.8)   # noqa: E731
    hit = [w for w in a if any(near(w, x) for x in s)]
    recall = len(hit) / len(a)
    precision = sum(1 for x in s if any(near(w, x) for w in a)) / len(s)
    seq = SequenceMatcher(None, " ".join(s), " ".join(a)).ratio()
    score = round(max(seq, 0.8 * recall + 0.2 * precision), 2)
    verdict = "right" if score >= 0.8 else "close" if score >= 0.5 else "wrong"
    missing = [w for w in a if w not in hit]
    return {"score": score, "verdict": verdict, "missing": ", ".join(dict.fromkeys(missing))[:200]}


async def grade_recite(app, cfg, db, item_id, idx, said):
    """Grade a recited answer against the stored one: the Pi's model if it answers, else offline matching.
    Only suggests a rating; Hari confirms it with the normal Again/Hard/Good/Easy buttons."""
    with db() as c:                        # short: the database isn't held while the model thinks
        return await _grade(app, cfg, c, item_id, idx, said)


async def _grade(app, cfg, c, item_id, idx, said):
    it = item(c, item_id)
    try:
        idx = int(idx)
    except (TypeError, ValueError):
        raise StudyError("That card is gone")
    if it["kind"] != "cards" or not 0 <= idx < len(it["content"]):
        raise StudyError("That card is gone")
    said = " ".join(str(said or "").split())[:1000]
    if not said:
        raise StudyError("Say or type your answer first")
    card = it["content"][idx]
    c.execute("INSERT INTO study_recite_last (item_id, idx, said, at) VALUES (?,?,?,?) ON CONFLICT(item_id, idx) DO UPDATE SET said = excluded.said, at = excluded.at",
              (it["id"], idx, said, time.time()))
    c.commit()
    out = fuzzy_grade(said, card.get("a", ""))
    out["graded_by"] = "match"
    try:
        g = await brain.organizer(app, cfg, GRADE, f"Question: {card.get('q', '')}\nStored answer: {card.get('a', '')}\nStudent said: {said}", as_json=True, timeout=60)
    except Exception:
        g = None
    if isinstance(g, dict) and g.get("verdict") in VERDICT_RATING:
        out.update(verdict=g["verdict"], missing=str(g.get("missing") or "")[:200], graded_by="brain")
    out.update(suggested=VERDICT_RATING[out["verdict"]], right_answer=card.get("a", ""), question=card.get("q", ""), said=said)
    return out


# ---------------- routes (study.setup is called from app.make_app) ----------------

def setup(app, db):
    from aiohttp import web

    async def body(request):
        return await request.json() if request.can_read_body else {}

    async def api_mistakes(request):
        with db() as c:
            return web.json_response(mistakes(c, request.query.get("project", ""), everything=request.query.get("all") == "1"))

    async def api_quiz_mistake(request):
        b = await body(request)
        with db() as c:
            return web.json_response({"mistake": quiz_mistake(c, b.get("item", -1), b.get("i", -1), b.get("picked", -1))})

    async def api_review(request):
        b = await body(request)
        with db() as c:
            return web.json_response(review_mistake(c, request.match_info["id"], b.get("result") == "right"))

    async def api_forget(request):
        with db() as c:
            c.execute("DELETE FROM study_mistakes WHERE id = ?", (int(request.match_info["id"]),))
        return web.json_response({"ok": True})

    async def api_recite(request):
        b = await body(request)
        return web.json_response(await grade_recite(request.app, request.app["cfg"], db, b.get("item", -1), b.get("i", -1), b.get("said", "")))

    with db() as c:
        init(c)
    app.add_routes([web.get("/api/study/mistakes", api_mistakes), web.post("/api/study/mistake", api_quiz_mistake),
                    web.post("/api/study/mistakes/{id}/review", api_review), web.post("/api/study/mistakes/{id}/delete", api_forget),
                    web.post("/api/study/recite", api_recite)])
