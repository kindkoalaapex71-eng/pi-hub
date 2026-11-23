# Research Hub - Ideas: an idea board for every project.
#
# Each project's board has a goal. You seed ideas; a brain then
#   branches  an idea into a few different takes,
#   crosses   two ideas into a new one that needs both,
#   judges    every idea like a strict jury: originality, feasibility and impact, 1-5 each, with a
#             one-line reason and keywords. The medal is worked out here in code, never by the model:
#             bronze from 9/15, silver from 11, gold from 13. Gold is meant to be rare.
#   briefs    a strong idea into a short project brief (what to build first, open questions).
# "Evolve one step" picks parents by score and breeds once. Nothing runs by itself: every step is a
# tap, so no brain is ever used while you're away.
#
# Brains: your subscriptions through the PC ("cli:claude" etc.) or the small model on this Pi ("local").

import json
import random
import time

import brain

MEDALS = ((13, "gold"), (11, "silver"), (9, "bronze"))
JURY = ("You are a strict, fair jury. Score each idea against the goal on three scales from 1 to 5: "
        "originality (1 = everyone has thought of it, 5 = genuinely new), feasibility (1 = can't realistically be done by one "
        "student with little money, 5 = could start this week), impact (1 = barely matters for the goal, 5 = would change the outcome). "
        "Most ideas deserve 2 or 3 on each scale; a 5 is rare and must be earned. Give one plain sentence of reason and 2 to 4 keywords.")


class IdeaError(Exception):
    pass


def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS ideas (
        id INTEGER PRIMARY KEY, project TEXT, title TEXT, text TEXT, kind TEXT, parents TEXT,
        originality INTEGER, feasibility INTEGER, impact INTEGER, reason TEXT, keywords TEXT, medal TEXT,
        brief TEXT, made_by TEXT, created REAL)""")


def medal_for(total):
    return next((name for floor, name in MEDALS if total >= floor), "")


def goal_of(c, project):
    r = c.execute("SELECT text FROM docs WHERE project = ? AND kind = 'goal'", (project,)).fetchone()
    return (r["text"] if r else "").strip()


def set_goal(c, project, goal):
    c.execute("INSERT OR REPLACE INTO docs VALUES (?, 'goal', ?, ?)", (project, goal.strip()[:600], time.time()))


def row(r):
    d = dict(r)
    d["parents"] = json.loads(d["parents"] or "[]")
    d["keywords"] = json.loads(d["keywords"] or "[]")
    d["score"] = (d["originality"] or 0) + (d["feasibility"] or 0) + (d["impact"] or 0)
    d["has_brief"] = bool(d.pop("brief"))
    return d


def board(c, project):
    rows = [row(r) for r in c.execute("SELECT * FROM ideas WHERE project = ? ORDER BY id DESC LIMIT 200", (project,))]
    return sorted(rows, key=lambda d: (-d["score"], -d["id"]))


def get(c, idea_id):
    r = c.execute("SELECT * FROM ideas WHERE id = ?", (int(idea_id),)).fetchone()
    if not r:
        raise IdeaError("That idea is gone")
    return dict(r)


# ---------------- talking to a brain ----------------

async def think(app, cfg, engine, system, user, as_json=True):
    """Ask the chosen brain. Returns a dict (as_json) or text; None means the Pi's model isn't ready yet."""
    if str(engine).startswith("cli:"):
        r = await app["hub_call"](app, "POST", "/api/brains/ask", {"brain": engine, "prompt": f"{system}\n\n{user}"}, timeout=480)
        text = r.get("text", "")
        out = brain.parse_json(text) if as_json else text.strip()
        if as_json and not isinstance(out, dict):
            raise IdeaError("The reply wasn't in the format asked for. Try again.")
        return out
    out = await brain.organizer(app, cfg, system, user, as_json=as_json)
    if as_json and out is not None and not isinstance(out, dict):
        raise IdeaError("The reply wasn't in the format asked for. Try again.")
    return out


def clip(n):
    try:
        return max(1, min(5, int(n)))
    except (TypeError, ValueError):
        return 0


async def judge(app, cfg, engine, goal, drafts):
    """Score a list of {title, text}. Returns the same list with scores, reason and keywords added, or None."""
    listing = "\n".join(f"{i}. {d['title']}: {d['text']}" for i, d in enumerate(drafts, 1))
    out = await think(app, cfg, engine,
        JURY + ' Reply with JSON only: {"verdicts":[{"n":1,"originality":3,"feasibility":3,"impact":3,"reason":"one sentence","keywords":["word","word"]}]} '
        "with one verdict per idea, using each idea's number as n.",
        f"Goal: {goal}\n\nIdeas to judge:\n{listing}")
    if out is None:
        return None
    by_n = {}
    verdicts = out.get("verdicts") or out.get("_list") or ([out] if "originality" in out else [])
    for pos, v in enumerate(verdicts, 1):
        if isinstance(v, dict) and v.get("n") is None:
            v["n"] = pos                                     # no numbers given: take them in order
    for v in verdicts:
        if isinstance(v, dict):
            try:
                by_n[int(v.get("n"))] = v
            except (TypeError, ValueError):
                pass
    for i, d in enumerate(drafts, 1):
        v = by_n.get(i) or {}
        d.update(originality=clip(v.get("originality")), feasibility=clip(v.get("feasibility")), impact=clip(v.get("impact")),
                 reason=str(v.get("reason") or "").strip()[:300],
                 keywords=[str(k).strip()[:30] for k in (v.get("keywords") or []) if str(k).strip()][:4])
    return drafts


def clean_drafts(out, limit):
    drafts = []
    found = out.get("ideas") or out.get("_list") or ([out] if out.get("text") else [])
    if isinstance(found, dict):
        found = [found]
    for x in found[:limit]:
        if isinstance(x, dict) and str(x.get("text", "")).strip():
            text = str(x["text"]).strip()[:700]
            drafts.append({"title": (str(x.get("title") or "").strip() or text[:50])[:80], "text": text})
    if not drafts:
        raise IdeaError("No usable ideas came back. Try again.")
    return drafts


def save(c, project, draft, kind, parents, made_by):
    total = draft.get("originality", 0) + draft.get("feasibility", 0) + draft.get("impact", 0)
    return c.execute(
        "INSERT INTO ideas (project, title, text, kind, parents, originality, feasibility, impact, reason, keywords, medal, made_by, created) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (project, draft["title"], draft["text"], kind, json.dumps(parents), draft.get("originality", 0), draft.get("feasibility", 0), draft.get("impact", 0),
         draft.get("reason", ""), json.dumps(draft.get("keywords", [])), medal_for(total), made_by, time.time())).lastrowid


def pick_parents(ideas, rng=random):
    """Tournament selection: draw a few at random, keep the best; do it twice for two different parents."""
    scored = [i for i in ideas if i["score"]]
    if len(scored) < 2:
        return None

    def one(exclude=None):
        pool = [i for i in scored if i is not exclude]
        return max(rng.sample(pool, min(3, len(pool))), key=lambda i: i["score"])
    a = one()
    return a, one(exclude=a)


WHO = {"local": "This Pi", "cli:claude": "Claude", "cli:codex": "ChatGPT", "cli:gemini": "Gemini"}


async def job_idea(app, cfg, c, job):
    """One step on the board. Raises IdeaError (shown on the board) or returns None to retry later."""
    pay = json.loads(job["payload"])
    project, engine, op = job["project"], pay.get("engine") or "local", pay["op"]
    goal, who = goal_of(c, project), WHO.get(pay.get("engine") or "local", "A brain")
    if not goal:
        raise IdeaError("Set a goal for this board first")
    existing = "; ".join(i["title"] for i in board(c, project)[:25]) or "(none yet)"

    if op == "seed":
        drafts = [{"title": pay["text"].strip()[:60], "text": pay["text"].strip()[:700]}]
        title = await think(app, cfg, engine, 'Give this idea a short, plain title (at most 6 words). Reply with JSON only: {"title":"..."}', pay["text"])
        if title is None:
            return None
        if str(title.get("title") or "").strip():
            drafts[0]["title"] = str(title["title"]).strip()[:80]
        kind, parents = "seed", []
    elif op == "branch":
        src = get(c, pay["id"])
        out = await think(app, cfg, engine,
            "Branch this idea into 3 clearly different takes that serve the goal: a different mechanism, audience or angle each, not rewordings. "
            'Each is 2 to 3 plain sentences. Reply with JSON only: {"ideas":[{"title":"short title","text":"the idea"}]}',
            f"Goal: {goal}\n\nIdea to branch: {src['title']}: {src['text']}\n\nAlready on the board (avoid repeating): {existing}")
        if out is None:
            return None
        drafts, kind, parents = clean_drafts(out, 3), "branch", [src["id"]]
    elif op == "cross":
        a, b = get(c, pay["a"]), get(c, pay["b"])
        out = await think(app, cfg, engine,
            "Cross these two ideas into ONE new idea that needs something essential from both and is stronger for the goal than either alone. "
            'It is 2 to 3 plain sentences, not a list of both. Reply with JSON only: {"ideas":[{"title":"short title","text":"the idea"}]}',
            f"Goal: {goal}\n\nIdea A: {a['title']}: {a['text']}\n\nIdea B: {b['title']}: {b['text']}")
        if out is None:
            return None
        drafts, kind, parents = clean_drafts(out, 1), "cross", [a["id"], b["id"]]
    elif op == "brief":
        src = get(c, pay["id"])
        text = await think(app, cfg, engine,
            "Write a short project brief for a student to start on this idea. Sections: What it is (2 sentences), Why it serves the goal, "
            "Smallest first version (what to build or do first), First 5 steps, What it needs (time, money, people), Open questions and risks. Plain words.",
            f"Goal: {goal}\n\nIdea: {src['title']}: {src['text']}\n\nJury said: {src['reason']}", as_json=False)
        if text is None:
            return None
        if len(text) < 40:
            raise IdeaError("The brief came back empty. Try again.")
        c.execute("UPDATE ideas SET brief = ? WHERE id = ?", (text, src["id"]))
        return "brief written"
    else:
        raise IdeaError("Unknown step")

    judged = await judge(app, cfg, engine, goal, drafts)
    if judged is None:
        return None
    for d in judged:
        save(c, project, d, kind, parents, who)
    return f"{len(judged)} idea(s) added"


brain.JOBS["idea"] = job_idea
