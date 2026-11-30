# Dreams: Coco learns Hari overnight, and only keeps what a replay proved (ideas from aydinnyunus/sleep and letta "dreaming").
#
# Awake: every message Hari sends the assistant is noted here (his words, and the answer he was reacting to), on the Pi only.
# Asleep (once a night, 1-5 am, or when he taps "Dream now"):
#   1. Mine candidate lessons from the day, each one plain sentence with its evidence:
#        corrections ("no, shorter", "simpler please") seen at least twice, the same request on 3+ different days,
#        kinds of interruptions he keeps waving away (welcome.py), and his habits (patterns.py).
#   2. Replay test: for 2-3 past requests, a writer brain answers twice, with and without the lesson. A judge brain
#      (a different one when two are free) sees both answers in random order, blind, next to what Hari actually
#      accepted or asked for, and picks the closer one. A lesson is promoted only if it wins clearly
#      (at least 2 wins and 2 more wins than losses). Otherwise it stays "not proven" and is retested when more
#      evidence arrives. Calls are budgeted; with no brain free, nothing is promoted.
#   3. Promoted lessons wait in "Proposed lessons". Hari approves, edits or rejects each one. Only approved lessons
#      reach the assistant (lessons_text). He can forget one later; one his newer chats contradict is flagged.
# Privacy: messages about office projects are never mined or replayed, and nothing here holds a window title.

import datetime
import json
import random
import re
import time

import cocobrain

DAY = 86400
KEEP_DAYS = 30
NIGHT_BUDGET = 24              # brain calls per night at most
MAX_TESTS = 3
MIN_TESTS = 2

# (id, what he says when correcting, the lesson, the opposite id)
CORRECTIONS = [
    ("short", r"\b(shorter|too long|more concise|be brief|keep it short|tl;?dr|fewer words|less text)\b", "Keep answers short and to the point.", "long"),
    ("long", r"\b(more detail|longer|elaborate|explain more|go deeper|too short|more depth)\b", "Give fuller answers with more detail.", "short"),
    ("simple", r"\b(simpler|plain english|too complicated|too confusing|easier words|eli5)\b", "Use simple, plain words.", "tech"),
    ("tech", r"\b(more technical|too basic|be precise|more precise)\b", "Be technical and precise.", "simple"),
    ("bullets", r"\b(bullet points?|as a list|in a list|use bullets)\b", "Use short bullet lists when listing things.", "prose"),
    ("prose", r"\b(no bullets|full sentences|not a list|in paragraphs?)\b", "Write in full sentences, not bullet lists.", "bullets"),
    ("steps", r"\b(step by step|numbered steps|one step at a time)\b", "Break how-to answers into numbered steps.", None),
    ("noemoji", r"\b(no emojis?|stop (using|with) emojis?)\b", "Don't use emojis.", None),
]
CORR = [(i, re.compile(p, re.I), lesson, opp) for i, p, lesson, opp in CORRECTIONS]
GENERIC_NO = re.compile(r"^\s*(no[,.! ]|nope|not what i|that's wrong|that is wrong|wrong[,.!]|i meant|actually[, ])", re.I)
ACKS = {"ok", "okay", "cool", "thanks", "thank", "thx", "yes", "yeah", "yep", "no", "sure", "great", "nice", "got", "so", "much", "good", "perfect", "lol"}
STOP = {"the", "a", "an", "to", "of", "and", "is", "it", "my", "me", "i", "for", "on", "in", "what", "how", "can", "you", "please", "do", "this", "that"}


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS dream_chats (id INTEGER PRIMARY KEY, ts REAL, project TEXT, text TEXT, prev_text TEXT, prev_reply TEXT, office INTEGER DEFAULT 0)")
    c.execute("CREATE INDEX IF NOT EXISTS dream_chats_ts ON dream_chats (ts)")
    c.execute("""CREATE TABLE IF NOT EXISTS dream_lessons (id INTEGER PRIMARY KEY, sig TEXT UNIQUE, text TEXT, kind TEXT, evidence TEXT DEFAULT '[]',
                 status TEXT DEFAULT 'candidate', wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0, ties INTEGER DEFAULT 0, tests TEXT DEFAULT '[]',
                 note TEXT DEFAULT '', flag TEXT DEFAULT '', tested_n INTEGER DEFAULT 0, created REAL, updated REAL)""")
    c.execute("CREATE TABLE IF NOT EXISTS dream_runs (id INTEGER PRIMARY KEY, ts REAL, day TEXT, report TEXT)")


def _office(c):
    import nowdoing
    return nowdoing.office(c)


# ---------------- awake: noting what Hari says ----------------

def tap(c, body, now=None):
    """Note one message to the assistant (from the /api/assistant request body). -> row id or None."""
    now = now or time.time()
    text = " ".join(str((body or {}).get("text") or "").split())[:1500]
    if not text:
        return None
    project = str(body.get("project") or "")[:120]
    hist = [m for m in (body.get("history") or []) if isinstance(m, dict)]
    prev_reply = next((str(m.get("content") or "") for m in reversed(hist) if m.get("role") == "assistant"), "")[:3000]
    prev_text = next((str(m.get("content") or "") for m in reversed(hist) if m.get("role") == "user"), "")[:1500]
    office = 1 if project in _office(c) or "office" in str(body.get("screen") or "").lower() else 0
    rid = c.execute("INSERT INTO dream_chats (ts, project, text, prev_text, prev_reply, office) VALUES (?,?,?,?,?,?)",
                    (now, project, text, prev_text, prev_reply, office)).lastrowid
    c.execute("DELETE FROM dream_chats WHERE ts < ?", (now - KEEP_DAYS * DAY,))
    return rid


def chats(c, since=0):
    return [dict(r) for r in c.execute("SELECT * FROM dream_chats WHERE office = 0 AND ts >= ? ORDER BY id", (since,))]


# ---------------- asleep, step 1: mining candidates ----------------

def correction_of(text):
    """-> the correction id this message is, or 'other' for a plain 'no, ...', or None."""
    for i, rx, _, _ in CORR:
        if rx.search(text or ""):
            return i
    return "other" if GENERIC_NO.search(text or "") else None


def _norm(text):
    return frozenset(w for w in re.findall(r"[a-z0-9']+", (text or "").lower()) if w not in STOP)


def jaccard(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def mine(c, now=None):
    """-> candidate dicts {sig, text, kind, evidence:[...]}. Nothing invented: every one cites what it came from."""
    now = now or time.time()
    rows = chats(c, now - KEEP_DAYS * DAY)
    out = []
    by = {}
    for r in rows:
        k = correction_of(r["text"])
        if k and k != "other" and r["prev_reply"]:
            by.setdefault(k, []).append(r)
    for i, rx, lesson, _ in CORR:
        got = by.get(i, [])
        if len(got) >= 2:
            out.append({"sig": "corr:" + i, "text": lesson, "kind": "style",
                        "evidence": [{"chat": r["id"], "said": r["text"][:200], "when": _day(r["ts"])} for r in got[-6:]]})
    groups = []                                     # the same request on different days
    for r in rows:
        if correction_of(r["text"]):
            continue
        n = _norm(r["text"])
        if len(n) < 2 or n <= ACKS:                 # "ok cool", "thanks so much" aren't requests
            continue
        g = next((g for g in groups if jaccard(g["words"], n) >= 0.6), None)
        if g:
            g["rows"].append(r)
        else:
            groups.append({"words": n, "rows": [r]})
    for g in groups:
        days = {_day(r["ts"]) for r in g["rows"]}
        if len(days) >= 3:
            hours = sorted(datetime.datetime.fromtimestamp(r["ts"]).hour for r in g["rows"])
            ex = g["rows"][-1]["text"][:120]
            out.append({"sig": "ask:" + " ".join(sorted(g["words"]))[:120], "kind": "habit",
                        "text": f'Hari often asks "{ex}", usually around {hours[len(hours) // 2] % 12 or 12} {"am" if hours[len(hours) // 2] < 12 else "pm"}; have it ready.',
                        "evidence": [{"chat": r["id"], "said": r["text"][:200], "when": _day(r["ts"])} for r in g["rows"][-6:]]})
    try:
        import welcome
        for k in welcome.overview(c, now)["kinds"]:
            if k["samples"] >= 5 and k["helped"] < 30:
                out.append({"sig": "welcome:" + k["kind"], "kind": "habit",
                            "text": f"Hari usually doesn't want to be interrupted with {k['words'].lower()}; save them for a summary.",
                            "evidence": [{"what": f"helped {k['helped']}% of {k['samples']} times shown", "counts": k["counts"]}]})
    except Exception:
        pass
    try:
        import patterns
        for p in patterns.learn(c, now)[:5]:
            out.append({"sig": "pattern:" + p["id"], "kind": "habit", "text": "Hari" + p["text"][3:] if p["text"].startswith("You") else p["text"],
                        "evidence": [{"what": p["why"]}]})
    except Exception:
        pass
    return out


def _day(ts):
    return datetime.datetime.fromtimestamp(ts).date().isoformat()


def file_candidates(c, found, now=None):
    """Save new candidates; add new evidence to old ones (a 'not proven' one with more evidence gets retested).
    Rejected ones never come back. -> how many new."""
    now = now or time.time()
    n = 0
    import secretish
    for f in found:
        if secretish.why_secret(f.get("text")):           # a lesson that holds a password, key, card number or SSN is never kept
            continue
        old = c.execute("SELECT * FROM dream_lessons WHERE sig = ?", (f["sig"],)).fetchone()
        if old:
            if old["status"] in ("candidate", "not_proven"):
                c.execute("UPDATE dream_lessons SET evidence = ?, updated = ? WHERE id = ?", (json.dumps(f["evidence"]), now, old["id"]))
            continue
        c.execute("INSERT INTO dream_lessons (sig, text, kind, evidence, status, created, updated) VALUES (?,?,?,?, 'candidate', ?, ?)",
                  (f["sig"], f["text"][:300], f["kind"], json.dumps(f["evidence"]), now, now))
        n += 1
    flag_contradictions(c, found, now)
    return n


def flag_contradictions(c, found, now=None):
    """An approved style lesson whose opposite now has evidence gets flagged for Hari to look at."""
    sigs = {f["sig"]: f for f in found}
    for i, _, lesson, opp in CORR:
        if not opp or "corr:" + opp not in sigs:
            continue
        r = c.execute("SELECT id FROM dream_lessons WHERE sig = ? AND status = 'approved'", ("corr:" + i,)).fetchone()
        if r:
            said = "; ".join(f'"{e["said"]}"' for e in sigs["corr:" + opp]["evidence"][:3])
            c.execute("UPDATE dream_lessons SET flag = ?, updated = ? WHERE id = ?", (f"Recent chats say the opposite: {said}"[:400], now or time.time(), r["id"]))


# ---------------- asleep, step 2: the replay test ----------------

def cases_for(c, lesson):
    """Past requests to replay, with what Hari accepted or asked for. Office chats are never used."""
    rows = {r["id"]: r for r in chats(c)}
    ordered = sorted(rows.values(), key=lambda r: r["id"])
    after = {}                                       # chat id -> the next chat (its prev_reply answered this one)
    for a, b in zip(ordered, ordered[1:]):
        after[a["id"]] = b
    out = []
    ev = json.loads(lesson["evidence"] or "[]")
    for e in ev:
        r = rows.get(e.get("chat"))
        if not r:
            continue
        if lesson["kind"] == "style" and r["prev_text"]:          # the request, and the correction he gave its answer
            nxt = after.get(r["id"])
            accepted = nxt["prev_reply"] if nxt and nxt["prev_reply"] and not correction_of(nxt["text"]) else ""
            out.append({"request": r["prev_text"], "wanted": f'After the first answer Hari said: "{r["text"]}".' + (f"\nThen he accepted this answer:\n{accepted[:1500]}" if accepted else "")})
        elif lesson["kind"] != "style":
            nxt = after.get(r["id"])
            if nxt and nxt["prev_reply"] and not correction_of(nxt["text"]):
                out.append({"request": r["text"], "wanted": f"Hari accepted this answer (he didn't correct it):\n{nxt['prev_reply'][:1500]}"})
    if len(out) < MAX_TESTS and lesson["kind"] != "style":              # habit lessons: any recent accepted exchange
        for r in reversed(ordered):
            nxt = after.get(r["id"])
            if len(out) >= MAX_TESTS:
                break
            if nxt and nxt["prev_reply"] and not correction_of(nxt["text"]) and all(x["request"] != r["text"] for x in out):
                out.append({"request": r["text"], "wanted": f"Hari accepted this answer (he didn't correct it):\n{nxt['prev_reply'][:1500]}"})
    return out[:MAX_TESTS]


def answer_prompt(request, lesson=None):
    head = "You are Coco, a high school student's helpful assistant. Answer his message directly."
    if lesson:
        head += f"\nSomething you've learned about how he likes help: {lesson}"
    return f"{head}\n\nHis message: {request}"


def judge_prompt(case, a, b):
    return ("You compare two answers to the same message. Be strict and fair. Ignore which one is first.\n\n"
            f"The message: {case['request']}\n\nWhat the person actually accepted or asked for:\n{case['wanted']}\n\n"
            f"Answer A:\n{a[:2500]}\n\nAnswer B:\n{b[:2500]}\n\n"
            'Which answer is closer to what the person actually accepted or asked for? Reply with JSON only: {"pick": "A" or "B" or "tie", "why": "one sentence"}')


def parse_pick(text):
    m = re.search(r'"pick"\s*:\s*"?(A|B|tie)"?', text or "", re.I)
    if m:
        return m.group(1).upper() if m.group(1).lower() != "tie" else "tie"
    m = re.match(r"\s*(A|B)\b", text or "")
    return m.group(1) if m else "tie"


def verdict(wins, losses, tests):
    """Promoted only when it wins clearly; with too few tests it can't be proven yet."""
    if tests < MIN_TESTS:
        return "not_proven", "Not enough past requests to test it on yet."
    if wins >= 2 and wins - losses >= 2:
        return "proposed", f"Won {wins} of {tests} blind replays."
    return "not_proven", f"Won {wins}, lost {losses} of {tests} blind replays: not a clear win."


async def replay(app, lesson, budget, writer, judge, rng=None):
    """Run the replay test for one lesson. -> (status, note, results). No brain -> raises cocobrain.NoBrain."""
    rng = rng or random.Random()
    with app["db"]() as c:
        cases = cases_for(c, lesson)
    if len(cases) < MIN_TESTS:
        return "not_proven", "Not enough past requests to test it on yet.", []
    if budget.left < 3 * MIN_TESTS:
        raise cocobrain.NoBrain("Not enough brain calls left tonight")
    results = []
    for case in cases:
        if budget.left < 3:
            break
        plain, w = await cocobrain.ask(app, writer, answer_prompt(case["request"]), budget)
        taught, _ = await cocobrain.ask(app, w, answer_prompt(case["request"], lesson["text"]), budget)
        lesson_first = rng.random() < 0.5
        a, b = (taught, plain) if lesson_first else (plain, taught)
        said, j = await cocobrain.ask(app, judge, judge_prompt(case, a, b), budget, avoid=() if judge == w else (w,))
        pick = parse_pick(said)
        won = "tie" if pick == "tie" else "win" if (pick == "A") == lesson_first else "loss"
        results.append({"request": case["request"][:160], "result": won, "writer": w, "judge": j, "why": _why(said)})
    wins, losses = sum(r["result"] == "win" for r in results), sum(r["result"] == "loss" for r in results)
    status, note = verdict(wins, losses, len(results))
    return status, note, results


def _why(text):
    m = re.search(r'"why"\s*:\s*"([^"]{0,300})', text or "")
    return m.group(1) if m else ""


# ---------------- the night ----------------

def due(c, now=None):
    """Once a night between 1 and 5 am."""
    d = datetime.datetime.fromtimestamp(now or time.time())
    if not 1 <= d.hour < 5:
        return False
    return not c.execute("SELECT 1 FROM dream_runs WHERE day = ?", (d.date().isoformat(),)).fetchone()


async def night(app, now=None, budget_calls=NIGHT_BUDGET, rng=None):
    """Mine, then replay-test what's waiting, within the budget. -> the report."""
    now = now or time.time()
    budget = cocobrain.Budget(budget_calls)
    with app["db"]() as c:
        init(c)
        new = file_candidates(c, mine(c, now), now)
        todo = [dict(r) for r in c.execute("SELECT * FROM dream_lessons WHERE status IN ('candidate', 'not_proven') ORDER BY updated DESC")]
        writer, judge, same = cocobrain.writer_and_judge(c, now)
    report = {"mined": new, "tested": [], "promoted": 0, "brains": {"writer": writer, "judge": judge, "same": same}, "stopped": ""}
    for les in todo:
        n_ev = len(json.loads(les["evidence"] or "[]"))
        if les["status"] == "not_proven" and n_ev <= les["tested_n"]:
            continue                                   # retest only when more evidence arrived
        if not writer:
            report["stopped"] = "No brain was free, so nothing was tested or promoted."
            break
        try:
            status, note, results = await replay(app, les, budget, writer, judge, rng)
        except cocobrain.NoBrain as e:
            report["stopped"] = str(e)
            break
        w, l, t = (sum(r["result"] == x for r in results) for x in ("win", "loss", "tie"))
        with app["db"]() as c:
            c.execute("UPDATE dream_lessons SET status = ?, note = ?, wins = ?, losses = ?, ties = ?, tests = ?, tested_n = ?, updated = ? WHERE id = ?",
                      (status, note, w, l, t, json.dumps(results), n_ev, now, les["id"]))
        report["tested"].append({"id": les["id"], "text": les["text"], "status": status, "note": note})
        report["promoted"] += status == "proposed"
    report["calls"] = budget.used
    with app["db"]() as c:
        c.execute("INSERT INTO dream_runs (ts, day, report) VALUES (?,?,?)", (now, _day(now), json.dumps(report)))
    return report


# ---------------- Hari decides ----------------

def lessons(c):
    out = []
    for r in c.execute("SELECT * FROM dream_lessons WHERE status NOT IN ('forgotten') ORDER BY updated DESC LIMIT 100"):
        d = dict(r)
        d["evidence"], d["tests"] = json.loads(d["evidence"] or "[]"), json.loads(d["tests"] or "[]")
        out.append(d)
    return out


def decide(c, lid, what, text=None, now=None):
    """approve (optionally with edited text), reject, or forget an approved one."""
    r = c.execute("SELECT * FROM dream_lessons WHERE id = ?", (int(lid),)).fetchone()
    if not r:
        raise ValueError("That lesson is gone")
    now = now or time.time()
    if what == "approve":
        if r["status"] not in ("proposed", "approved"):
            raise ValueError("Only lessons a replay proved can be approved")
        new = " ".join(str(text or r["text"]).split())[:300]
        c.execute("UPDATE dream_lessons SET status = 'approved', text = ?, flag = '', updated = ? WHERE id = ?", (new, now, r["id"]))
    elif what == "reject":
        c.execute("UPDATE dream_lessons SET status = 'rejected', updated = ? WHERE id = ?", (now, r["id"]))
    elif what == "forget":
        c.execute("UPDATE dream_lessons SET status = 'forgotten', updated = ? WHERE id = ?", (now, r["id"]))
    else:
        raise ValueError("Unknown choice")


def lessons_text(c):
    """What the assistant is told. Only lessons Hari approved; nothing else ever gets here."""
    try:
        rows = c.execute("SELECT text FROM dream_lessons WHERE status = 'approved' ORDER BY id LIMIT 12").fetchall()
    except Exception:
        return ""
    return ("[Lessons Hari approved about how he likes help:\n" + "\n".join("- " + r[0] for r in rows) + "]") if rows else ""


def last_run(c):
    r = c.execute("SELECT ts, report FROM dream_runs ORDER BY id DESC LIMIT 1").fetchone()
    return {"ts": r[0], **json.loads(r[1])} if r else None
