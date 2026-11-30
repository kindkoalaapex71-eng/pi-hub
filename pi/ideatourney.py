# Idea tournament: more original ideas on the idea board (pi/ideas.py), without changing how the board works.
#
# Ideas from llnl/open-ai-co-scientist (generate -> reflect -> Elo tournament -> evolve) and declare-lab/IDEAgent
# (quality-diversity: keep ideas that are different, not only good).
#   tournament   two ideas debate, a brain judges which better serves the board's goal and says why; Elo is
#                worked out here in code (start 1200, K 32). Budgeted: a few matches per tap.
#   archive      each idea gets plain features: field, method, who it helps, how hard. Ideas sharing
#                (field, method, who) share a cell; the best of each cell is kept on top, so the board shows a spread,
#                and the empty cells are named ("no idea yet that uses hardware and helps clinics").
#   novelty      word overlap with the ideas already there; a near-copy is flagged and can be merged.
#   devil        "what would make this fail": three ways it fails and a fix for each.
#   idea of day  once a day two DIFFERENT projects (their briefs, goals and notes) are crossed into one idea, judged,
#                and shown on the morning page only if it clears the bar. Keep / Not for me feed welcome.py.
# Office projects are never sent to a brain. Nothing runs by itself except the idea of the day (one cross, one judge).

import datetime
import json
import random
import re
import time

import cocobrain

START, K = 1200.0, 32.0
DUP_AT = 0.6                    # word overlap at which a new idea counts as a near-copy
DAY_BAR = 11                    # idea of the day must score at least this out of 15 (silver)
FIELDS = {"health": r"health|dental|teeth|clinic|patient|medical|breath|lung|asthma|respirat|hygiene|care",
          "education": r"school|student|learn|teach|class|study|tutor|lesson|exam|homework",
          "transport": r"traffic|car|road|transit|bus|drive|commute|vehicle",
          "environment": r"climate|energy|waste|water|air quality|pollut|recycl|green",
          "community": r"community|volunteer|donat|nonprofit|charity|family|neighbo|outreach|fundrais",
          "computing": r"app|software|website|bot|ai\b|model|algorithm|code|data"}
METHODS = {"hardware": r"sensor|device|arduino|raspberry|pi\b|hardware|wearable|circuit|robot|3d print",
           "AI or data": r"\bai\b|machine learning|model|dataset|predict|classif|neural|llm|data",
           "software": r"app|website|bot|software|dashboard|extension|platform|tool",
           "outreach": r"campaign|event|workshop|drive|partner|outreach|flyer|social media|talk",
           "research": r"study|experiment|survey|measure|test|research|trial|compare"}
HELPS = {"students": r"student|teen|kid|youth|classmate|school",
         "clinics and doctors": r"clinic|doctor|dentist|orthodont|nurse|hospital",
         "families": r"famil|parent|home|household",
         "researchers": r"research|scientist|lab\b|paper",
         "the public": r"public|community|people|everyone|city|town"}
EFFORT = {"hard": r"hardware|clinical|trial|partner|fda|years|large|build a device|manufactur",
          "easy": r"simple|quick|this week|small|flyer|survey|spreadsheet|prototype"}


class TourneyError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS idea_elo (idea_id INTEGER PRIMARY KEY, elo REAL, games INTEGER DEFAULT 0)")
    c.execute("CREATE TABLE IF NOT EXISTS idea_matches (id INTEGER PRIMARY KEY, project TEXT, a INTEGER, b INTEGER, winner INTEGER, reason TEXT, judge TEXT, ts REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS idea_cells (idea_id INTEGER PRIMARY KEY, field TEXT, method TEXT, helps TEXT, effort TEXT, by TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS idea_notes (id INTEGER PRIMARY KEY, idea_id INTEGER, kind TEXT, text TEXT, ts REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS idea_day (day TEXT PRIMARY KEY, project_a TEXT, project_b TEXT, title TEXT, text TEXT, risk TEXT,"
              " score INTEGER, reason TEXT, shown INTEGER, answer TEXT DEFAULT '', idea_id INTEGER, created REAL)")


# ---------------- Elo ----------------

def expected(ra, rb):
    return 1.0 / (1.0 + 10 ** ((rb - ra) / 400.0))


def update(ra, rb, result):
    """result 1 = A won, 0 = B won, 0.5 = tie. -> new (ra, rb)."""
    ea = expected(ra, rb)
    return ra + K * (result - ea), rb + K * ((1 - result) - (1 - ea))


def elo(c, iid):
    r = c.execute("SELECT elo FROM idea_elo WHERE idea_id = ?", (iid,)).fetchone()
    return r[0] if r else START


def pairs(ideas, c, rng=None, n=3):
    """Pick up to n pairs that haven't met, closest in Elo first (the most informative debates)."""
    rng = rng or random.Random()
    met = {(r[0], r[1]) for r in c.execute("SELECT MIN(a, b), MAX(a, b) FROM idea_matches")}
    cand = []
    for i, a in enumerate(ideas):
        for b in ideas[i + 1:]:
            key = (min(a["id"], b["id"]), max(a["id"], b["id"]))
            if key not in met:
                cand.append((abs(elo(c, a["id"]) - elo(c, b["id"])) + rng.random(), a, b))
    cand.sort(key=lambda x: x[0])
    out, used = [], set()
    for _, a, b in cand:
        if a["id"] in used or b["id"] in used:
            continue
        out.append((a, b))
        used |= {a["id"], b["id"]}
        if len(out) >= n:
            break
    return out


def debate_prompt(goal, a, b):
    return ("Two ideas compete for the same goal. First give the strongest case for each in one sentence, then judge strictly "
            "which one better serves the goal (originality, whether one student could really do it, and impact). Order doesn't matter.\n\n"
            f"Goal: {goal}\n\nIdea A: {a['title']}. {a['text'][:700]}\n\nIdea B: {b['title']}. {b['text'][:700]}\n\n"
            'Reply with JSON only: {"for_a": "...", "for_b": "...", "winner": "A" or "B" or "tie", "reason": "one plain sentence"}')


def _json(text):
    import brain
    out = brain.parse_json(text)
    return out if isinstance(out, dict) else {}


async def tournament(app, project, matches=3, rng=None):
    """Run a few debates on one board. -> list of match results."""
    import ideas
    rng = rng or random.Random()
    with app["db"]() as c:
        init(c)
        if project in _office(c):
            raise TourneyError("Office boards are never sent to an online brain")
        goal = ideas.goal_of(c, project)
        if not goal:
            raise TourneyError("Set a goal for this board first")
        board = [i for i in ideas.board(c, project) if not _dup_of(c, i["id"])]
        todo = pairs(board, c, rng, matches)
        writer, judge, _ = cocobrain.writer_and_judge(c)
    if len(board) < 2:
        raise TourneyError("A tournament needs at least two ideas")
    if not todo:
        return []
    if not judge:
        raise TourneyError("No brain is free right now")
    budget, out = cocobrain.Budget(matches), []
    for a, b in todo:
        flip = rng.random() < 0.5                          # random order, so position can't decide it
        x, y = (b, a) if flip else (a, b)
        try:
            said, who = await cocobrain.ask(app, judge, debate_prompt(goal, x, y), budget)
        except cocobrain.NoBrain as e:
            if not out:
                raise TourneyError(str(e))
            break
        got = _json(said)
        w = str(got.get("winner") or "tie").strip().upper()
        res_x = 1.0 if w == "A" else 0.0 if w == "B" else 0.5
        res_a = 1 - res_x if flip else res_x
        with app["db"]() as c:
            ra, rb = update(elo(c, a["id"]), elo(c, b["id"]), res_a)
            for iid, r in ((a["id"], ra), (b["id"], rb)):
                c.execute("INSERT INTO idea_elo (idea_id, elo, games) VALUES (?,?,1) ON CONFLICT(idea_id) DO UPDATE SET elo = ?, games = games + 1", (iid, r, r))
            winner = a["id"] if res_a == 1 else b["id"] if res_a == 0 else None
            reason = str(got.get("reason") or "")[:300]
            c.execute("INSERT INTO idea_matches (project, a, b, winner, reason, judge, ts) VALUES (?,?,?,?,?,?,?)", (project, a["id"], b["id"], winner, reason, who, time.time()))
        out.append({"a": a["title"], "b": b["title"], "winner": winner, "reason": reason, "judge": who})
    return out


# ---------------- features, cells and the archive ----------------

def describe(text):
    """Plain features from the idea's words (no brain): field, method, who it helps, how hard."""
    low = (text or "").lower()
    pick = lambda table, default: max(table, key=lambda k: (len(re.findall(table[k], low)), -list(table).index(k))) if any(re.search(p, low) for p in table.values()) else default
    effort = "hard" if re.search(EFFORT["hard"], low) else "easy" if re.search(EFFORT["easy"], low) else "medium"
    return {"field": pick(FIELDS, "other"), "method": pick(METHODS, "other"), "helps": pick(HELPS, "the public"), "effort": effort}


def cell_of(c, idea):
    r = c.execute("SELECT field, method, helps, effort FROM idea_cells WHERE idea_id = ?", (idea["id"],)).fetchone()
    if r:
        return dict(r)
    f = describe(f"{idea['title']} {idea['text']}")
    c.execute("INSERT OR REPLACE INTO idea_cells (idea_id, field, method, helps, effort, by) VALUES (?,?,?,?,?, 'words')", (idea["id"], f["field"], f["method"], f["helps"], f["effort"]))
    return f


def strength(c, idea):
    """Judge score (out of 15) plus how it did in debates."""
    return idea.get("score", 0) + (elo(c, idea["id"]) - START) / 50.0


def archive(c, project):
    """The best idea per cell (field, method, who it helps), and the empty method x who cells worth filling."""
    import ideas
    init(c)
    board = [i for i in ideas.board(c, project) if not _dup_of(c, i["id"])]
    cells = {}
    for i in board:
        f = cell_of(c, i)
        key = (f["field"], f["method"], f["helps"])
        i = {**i, **f, "elo": round(elo(c, i["id"])), "strength": round(strength(c, i), 1)}
        cells.setdefault(key, []).append(i)
    best = []
    for key, items in cells.items():
        items.sort(key=lambda d: (-d["strength"], {"easy": 0, "medium": 1, "hard": 2}[d["effort"]]))
        best.append({"cell": {"field": key[0], "method": key[1], "helps": key[2]}, "best": items[0], "others": len(items) - 1})
    best.sort(key=lambda b: -b["best"]["strength"])
    filled = {(k[1], k[2]) for k in cells}
    empty = [f"No idea yet that uses {m if m != 'AI or data' else 'AI or data'} and helps {h}" for m in METHODS for h in HELPS if (m, h) not in filled]
    return {"cells": best, "empty": empty[:6], "filled": len(cells), "ideas": len(board)}


# ---------------- novelty ----------------

STOP = {"the", "a", "an", "and", "or", "to", "of", "for", "in", "on", "with", "that", "this", "it", "is", "be", "by", "as", "at", "from", "use", "using", "make", "build"}


def words(text):
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2 and w not in STOP}


def similarity(a, b):
    wa, wb = words(a), words(b)
    return len(wa & wb) / len(wa | wb) if wa and wb else 0.0


def nearest(c, project, text, skip=None):
    """-> (similarity, idea) of the closest idea on the board."""
    import ideas
    best = (0.0, None)
    for i in ideas.board(c, project):
        if i["id"] == skip:
            continue
        s = similarity(text, f"{i['title']} {i['text']}")
        if s > best[0]:
            best = (s, i)
    return best


def _dup_of(c, iid):
    r = c.execute("SELECT text FROM idea_notes WHERE idea_id = ? AND kind = 'dup_of' ORDER BY id DESC LIMIT 1", (iid,)).fetchone()
    return int(r[0]) if r else None


def scan_dups(c, project):
    """Flag near-copies (the newer of two ideas that share most of their words). -> [{idea, of, similarity}]."""
    import ideas
    init(c)
    board = sorted(ideas.board(c, project), key=lambda d: d["id"])
    out = []
    for i, new in enumerate(board):
        for old in board[:i]:
            s = similarity(f"{new['title']} {new['text']}", f"{old['title']} {old['text']}")
            if s >= DUP_AT:
                if not _dup_of(c, new["id"]):
                    c.execute("INSERT INTO idea_notes (idea_id, kind, text, ts) VALUES (?, 'dup_of', ?, ?)", (new["id"], str(old["id"]), time.time()))
                out.append({"idea": new["id"], "title": new["title"], "of": old["id"], "of_title": old["title"], "similarity": round(s, 2)})
                break
    return out


def merge(c, keep_id, drop_id):
    """Fold a near-copy into the older idea: its text is added under 'Also:', then it's removed. Only on Hari's tap."""
    import ideas
    keep, drop = ideas.get(c, keep_id), ideas.get(c, drop_id)
    extra = drop["text"] if drop["text"] not in keep["text"] else ""
    if extra:
        c.execute("UPDATE ideas SET text = ? WHERE id = ?", ((keep["text"] + "\nAlso: " + extra)[:1400], keep["id"]))
    for t in ("ideas", "idea_elo", "idea_cells"):
        c.execute(f"DELETE FROM {t} WHERE {'id' if t == 'ideas' else 'idea_id'} = ?", (drop["id"],))
    c.execute("DELETE FROM idea_notes WHERE idea_id = ?", (drop["id"],))


# ---------------- devil's advocate ----------------

def devil_prompt(goal, idea):
    return ("Play devil's advocate for a student's idea. Name the three most likely ways it fails, and for each one a concrete fix. "
            f"Be specific to this idea, not generic.\n\nGoal: {goal}\nIdea: {idea['title']}. {idea['text'][:900]}\n\n"
            'Reply with JSON only: {"fails": [{"how": "...", "fix": "..."}]}')


async def devil(app, idea_id):
    import ideas
    with app["db"]() as c:
        init(c)
        idea = ideas.get(c, idea_id)
        if idea["project"] in _office(c):
            raise TourneyError("Office ideas are never sent to an online brain")
        goal = ideas.goal_of(c, idea["project"]) or idea["project"]
        writer, judge, _ = cocobrain.writer_and_judge(c)
    if not judge:
        raise TourneyError("No brain is free right now")
    try:
        said, who = await cocobrain.ask(app, judge, devil_prompt(goal, idea), cocobrain.Budget(2))
    except cocobrain.NoBrain as e:
        raise TourneyError(str(e))
    fails = [{"how": str(f.get("how") or "")[:240], "fix": str(f.get("fix") or "")[:240]} for f in (_json(said).get("fails") or []) if isinstance(f, dict)][:3]
    if not fails:
        raise TourneyError("The reply wasn't in the format asked for. Try again.")
    with app["db"]() as c:
        c.execute("INSERT INTO idea_notes (idea_id, kind, text, ts) VALUES (?, 'devil', ?, ?)", (idea["id"], json.dumps({"fails": fails, "by": who}), time.time()))
    return fails


def notes(c, idea_id):
    out = []
    for r in c.execute("SELECT kind, text, ts FROM idea_notes WHERE idea_id = ? AND kind = 'devil' ORDER BY id DESC LIMIT 3", (int(idea_id),)):
        out.append({"kind": r[0], **json.loads(r[1]), "ts": r[2]})
    return out


# ---------------- idea of the day ----------------

def _office(c):
    import nowdoing
    return nowdoing.office(c)


def project_cards(c):
    """Hari's projects that have something written about them (brief, goal or notes). Office projects left out."""
    office = _office(c)
    out = []
    for r in c.execute("SELECT name FROM projects WHERE name != 'General'").fetchall():
        p = r[0]
        if p in office:
            continue
        bits = [x[0] for x in c.execute("SELECT text FROM docs WHERE project = ? AND kind IN ('brief', 'goal') AND length(text) > 20", (p,))]
        notes_ = [x[0] for x in c.execute("SELECT text FROM notes WHERE project = ? AND kind IN ('note', 'source') ORDER BY id DESC LIMIT 3", (p,))]
        text = " ".join(bits + notes_)
        if len(text) >= 40:
            out.append({"project": p, "about": " ".join(text.split())[:900]})
    return out


def cross_prompt(a, b):
    return ("Cross two of a student's projects into ONE new idea that genuinely needs both. Not a list, one idea. "
            "Use only what's written below about each; don't invent facts about them.\n\n"
            f"Project A, {a['project']}: {a['about']}\n\nProject B, {b['project']}: {b['about']}\n\n"
            'Reply with JSON only: {"title": "under 10 words", "text": "2-4 plain sentences: what it is and the first step", "risk": "the one thing most likely to make it fail"}')


async def idea_of_day(app, now=None, rng=None):
    """Once a day: cross two different projects, judge it, keep it only if it clears the bar. -> the day's row (or None)."""
    import ideas
    now = now or time.time()
    rng = rng or random.Random()
    day = datetime.datetime.fromtimestamp(now).date().isoformat()
    with app["db"]() as c:
        init(c)
        old = c.execute("SELECT * FROM idea_day WHERE day = ?", (day,)).fetchone()
        if old:
            return dict(old)
        cards = project_cards(c)
        writer, judge, _ = cocobrain.writer_and_judge(c, now)
    if len(cards) < 2 or not writer:
        return None
    a, b = rng.sample(cards, 2)
    budget = cocobrain.Budget(3)
    try:
        said, w = await cocobrain.ask(app, writer, cross_prompt(a, b), budget)
        draft = _json(said)
        if not draft.get("title") or not draft.get("text"):
            return None
        draft = {"title": str(draft["title"])[:80], "text": str(draft["text"])[:700], "risk": str(draft.get("risk") or "")[:240]}
        goal = f"A useful new idea that helps both {a['project']} and {b['project']}."
        verdicts = await cocobrain.ask(app, judge if judge != w else writer, "\n".join([
            ideas.JURY, f"Goal: {goal}", f"Idea 1: {draft['title']}. {draft['text']}",
            'Reply with JSON only: {"verdicts": [{"n": 1, "originality": 1-5, "feasibility": 1-5, "impact": 1-5, "reason": "...", "keywords": []}]}']), budget, avoid=(w,) if judge != w else ())
    except cocobrain.NoBrain:
        return None
    v = (_json(verdicts[0]).get("verdicts") or [{}])[0]
    score = sum(ideas.clip(v.get(k)) for k in ("originality", "feasibility", "impact"))
    with app["db"]() as c:
        sim, _ = max((nearest(c, p, draft["title"] + " " + draft["text"]) for p in (a["project"], b["project"])), key=lambda x: x[0])
        shown = 1 if score >= DAY_BAR and sim < DUP_AT else 0
        c.execute("INSERT OR REPLACE INTO idea_day (day, project_a, project_b, title, text, risk, score, reason, shown, created) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (day, a["project"], b["project"], draft["title"], draft["text"], draft["risk"], score, str(v.get("reason") or "")[:300], shown, now))
        return dict(c.execute("SELECT * FROM idea_day WHERE day = ?", (day,)).fetchone())


def today_card(c, now=None):
    """For the morning page: today's idea only if it cleared the bar and Hari hasn't answered it."""
    day = datetime.datetime.fromtimestamp(now or time.time()).date().isoformat()
    try:
        r = c.execute("SELECT * FROM idea_day WHERE day = ? AND shown = 1 AND answer = ''", (day,)).fetchone()
    except Exception:
        return None
    return dict(r) if r else None


def answer_day(c, day, answer):
    """Keep: it goes onto project A's idea board. Not for me: it goes away. Both are told to welcome.py."""
    import ideas
    import welcome
    r = c.execute("SELECT * FROM idea_day WHERE day = ?", (day,)).fetchone()
    if not r or r["answer"]:
        raise TourneyError("That idea is gone")
    iid = None
    if answer == "keep":
        iid = ideas.save(c, r["project_a"], {"title": r["title"], "text": r["text"] + (f"\nWhat could make it fail: {r['risk']}" if r["risk"] else "")},
                         "cross", [], "idea of the day")
    elif answer != "no":
        raise TourneyError("Unknown answer")
    c.execute("UPDATE idea_day SET answer = ?, idea_id = ? WHERE day = ?", (answer, iid, day))
    welcome.init(c)
    welcome.record(c, "ideaday", day, "acted" if answer == "keep" else "dismissed", {"shown_at": r["created"]})
    return iid
