# Research Hub - Flows: one question, sent through a project's team in a set order.
#
# A flow is a short, fixed list of steps. Each step sends text to one or more teammates (chat tabs)
# and waits for their replies. The first step gets your question; every later step gets the replies
# of the step before it. You review the first message once and tap Go; the flow then runs its steps
# and stops at the end. It never starts by itself and never loops: when the last step has answered
# (or you tap Stop) it is over.
#
#   everyone  one step: every teammate answers the question
#   boss      one writes the instructions, another does the work
#   audit     one answers, the others check it for mistakes
#   chain     A, then B builds on A, then C builds on B
#   custom    your own steps
#
# What each teammate receives = its own rules (Team page) + the step's instruction + the flow's rules
# + the text. When a flow finishes, a brain writes a plain summary of the answers: what they agree on,
# where they disagree, what is still unknown, and the hard words explained.

import asyncio
import hashlib
import json
import re
import time

import brain
import ideas

BOSS = ("Write clear, numbered instructions that another AI can follow to do the task below. "
        "Say what a good result looks like. Reply with the instructions only.")
AUDIT = ("Audit the answer below. List each factual error, weak argument or unsupported claim with a fix, "
         "then say what holds up. Be specific and brief.")
CHAIN = "Build on the answer below: fix what is wrong, add what is missing, then give the improved full answer."
KINDS = {
    "everyone": {"name": "Everyone answers", "what": "The same question goes to every teammate. You compare the answers.", "min": 1},
    "boss": {"name": "Boss to worker", "what": "One AI writes the instructions. Another AI does the work.", "min": 2},
    "audit": {"name": "Answer, then audit", "what": "One AI answers. The others check it for mistakes.", "min": 2},
    "chain": {"name": "Chain", "what": "Each AI improves on the one before it.", "min": 2},
    "custom": {"name": "Custom", "what": "You choose who does each step.", "min": 1},
}
DIGEST = ("You help a high-school student read answers that AI assistants gave to a research question. "
          'Reply with JSON only, in this shape: {"summary":"2 or 3 plain sentences that answer the question",'
          '"agree":["point"],"disagree":["point"],"unknown":["point"],"terms":[{"word":"term","meaning":"one plain line"}]} '
          "agree = the points the answers share (the main points, if there is one answer). "
          "disagree = where the answers conflict, or problems an auditor found. unknown = what is still not settled. "
          "terms = up to 8 hard words, copied exactly as they appear in the answers. Short, plain sentences. No jargon.")
SIMPLER = ("Rewrite the text below so a high-school student can follow it. Keep every key point and number. "
           "Use short sentences and everyday words; explain any term you must keep. Reply with the rewritten text only.")
LOST_AFTER = 20 * 60          # a reply the hub no longer knows about (PC restarted) is given up on after this long


class FlowError(Exception):
    pass


def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS flows (
        id INTEGER PRIMARY KEY, project TEXT, question TEXT, kind TEXT, steps TEXT, rules TEXT, step INTEGER DEFAULT 0,
        status TEXT, error TEXT, digest TEXT, digest_state TEXT DEFAULT '', digest_by TEXT DEFAULT '', seen INTEGER DEFAULT 0,
        created REAL, updated REAL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS flow_replies (
        id INTEGER PRIMARY KEY, flow_id INTEGER, step INTEGER, member_id INTEGER, name TEXT, target TEXT,
        watch_id TEXT, status TEXT, text TEXT, error TEXT, simple TEXT, sent REAL, done REAL)""")
    c.execute("CREATE TABLE IF NOT EXISTS explained (hash TEXT PRIMARY KEY, text TEXT, created REAL)")
    if "active" not in [r[1] for r in c.execute("PRAGMA table_info(members)")]:
        c.execute("ALTER TABLE members ADD COLUMN active INTEGER DEFAULT 1")


# ---------------- choosing and building a flow ----------------

def team(c, project):
    """The teammates a flow can use: chat tabs that are switched on, in the order they were added."""
    return [dict(r) for r in c.execute("SELECT * FROM members WHERE project = ? AND kind = 'tab' AND COALESCE(active, 1) = 1 ORDER BY id", (project,))]


def recommend(question, count):
    """Suggest a flow from the wording of the question, with a one-line reason."""
    q = (question or "").lower()
    if count < 2:
        return "everyone", "Only one teammate is switched on, so it simply answers."
    if re.search(r"fact.?check|is it true|is this (true|right|correct)|verify|accura|audit|critique|proofread|review (this|my)|check (this|my|if|whether)|mistake|flaw", q):
        return "audit", "This is a check, so one AI answers and the others look for mistakes."
    if re.search(r"\b(write|draft|build|code|implement|design|create|plan|outline|make (a|an|me|my))\b", q):
        return "boss", "This is a make-something task, so one AI writes the instructions and another does the work."
    if re.search(r"step by step|improve|refine|iterate|polish|expand on|go deeper|build on", q):
        return "chain", "This gets better in passes, so each AI improves on the last."
    return "everyone", "This is an open question, so more viewpoints help."


def build_steps(c, project, kind, picks=None, custom=None):
    """Turn a flow kind (and who you picked) into its steps."""
    if kind not in KINDS:
        raise FlowError("Pick a flow")
    mates = team(c, project)
    ids = [m["id"] for m in mates]
    if not ids:
        raise FlowError("Add a teammate on the Team page first, and switch it on")
    picks = picks or {}
    chosen = [int(i) for i in (picks.get("order") or []) if int(i) in ids] or ids
    if len(chosen) < KINDS[kind]["min"] and kind != "custom":
        raise FlowError(f"{KINDS[kind]['name']} needs at least {KINDS[kind]['min']} teammates switched on")
    first = int(picks["first"]) if picks.get("first") and int(picks["first"]) in ids else chosen[0]
    rest = [i for i in chosen if i != first]
    if kind == "everyone":
        return [{"members": chosen, "instruction": "", "label": "Everyone answers"}]
    if kind == "boss":
        return [{"members": [first], "instruction": BOSS, "label": "Writes the instructions"},
                {"members": rest[:1], "instruction": "", "label": "Does the work"}]
    if kind == "audit":
        return [{"members": [first], "instruction": "", "label": "Answers"},
                {"members": rest, "instruction": AUDIT, "label": "Checks the answer"}]
    if kind == "chain":
        order = [first] + rest
        return [{"members": [m], "instruction": "" if n == 0 else CHAIN, "label": "Answers" if n == 0 else "Improves it"} for n, m in enumerate(order)]
    steps = []
    for n, st in enumerate(custom or [], 1):
        mids = [int(x) for x in st.get("members", []) if int(x) in ids]
        if not mids:
            raise FlowError(f"Step {n} needs at least one teammate that is switched on")
        steps.append({"members": mids, "instruction": (st.get("instruction") or "").strip()[:1500], "label": f"Step {n}"})
    if not steps:
        raise FlowError("Add at least one step")
    return steps[:6]


def step_prefix(flow, idx):
    st = flow["steps"][idx]
    parts = [st["instruction"]]
    if idx > 0:
        parts.append(f"The original question was: {flow['question']}")
    parts.append(flow["rules"])
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


def step_text(c, flow, idx):
    """What a step is given: your question first, afterwards the replies of the step before."""
    if idx == 0:
        return flow["question"]
    prev = [r for r in c.execute("SELECT name, text FROM flow_replies WHERE flow_id = ? AND step = ? AND status = 'done' ORDER BY id", (flow["id"], idx - 1))]
    if len(prev) == 1:
        return prev[0]["text"]
    return "\n\n".join(f"--- {r['name']} ---\n{r['text']}" for r in prev)


def row(c, r, full=True):
    d = dict(r)
    d["steps"] = json.loads(d["steps"])
    d["digest"] = json.loads(d["digest"]) if d["digest"] else None
    names = {m["id"]: m["name"] for m in c.execute("SELECT id, name FROM members WHERE project = ?", (d["project"],))}
    for st in d["steps"]:
        st["names"] = [names.get(i, "removed") for i in st["members"]]
    d["kind_name"] = KINDS.get(d["kind"], {}).get("name", d["kind"])
    reps = [dict(x) for x in c.execute("SELECT * FROM flow_replies WHERE flow_id = ? AND step >= 0 ORDER BY step, id", (d["id"],))]
    d["waiting"] = sum(1 for x in reps if x["status"] == "waiting")
    if full:
        d["replies"] = reps
    return d


def get(c, fid):
    r = c.execute("SELECT * FROM flows WHERE id = ?", (int(fid),)).fetchone()
    if not r:
        raise FlowError("That flow is gone")
    return row(c, r)


def preview(c, flow):
    """Exactly what the first step's teammates will receive, so it can be checked before Go."""
    mates = brain.get_members(c, flow["steps"][0]["members"])
    prefix = step_prefix(flow, 0)
    out = []
    for m in mates:
        top = "\n\n".join(x for x in ((m.get("orders") or "").strip(), prefix) if x)
        out.append({"name": m["name"], "target": m["target"], "text": f"{top}\n\n{flow['question']}" if top else flow["question"]})
    return out


def create(c, project, question, kind, picks=None, custom=None, rules=""):
    question = (question or "").strip()
    if not question:
        raise FlowError("Type your question first")
    steps = build_steps(c, project, kind, picks, custom)
    now = time.time()
    fid = c.execute("INSERT INTO flows (project, question, kind, steps, rules, status, created, updated) VALUES (?,?,?,?,?,'review',?,?)",
                    (project, question[:6000], kind, json.dumps(steps), (rules or "").strip()[:2000], now, now)).lastrowid
    c.execute("INSERT OR REPLACE INTO docs VALUES (?, ?, ?, ?)", (project, "flowrules:" + kind, (rules or "").strip()[:2000], now))
    return fid


def saved_rules(c, project):
    return {r["kind"].split(":", 1)[1]: r["text"] for r in c.execute("SELECT kind, text FROM docs WHERE project = ? AND kind LIKE 'flowrules:%'", (project,))}


# ---------------- running ----------------

async def send_step(app, fid, idx):
    """Send one step to its teammates and start waiting for their replies."""
    with app["db"]() as c:
        flow = get(c, fid)
        mates = [m for m in brain.get_members(c, flow["steps"][idx]["members"]) if m["kind"] == "tab"]
        text, prefix = step_text(c, flow, idx), step_prefix(flow, idx)
    tabs, prefixes = [], {}
    for m in mates:
        if m["target"] not in tabs:
            tabs.append(m["target"])
            prefixes[m["target"]] = (m.get("orders") or "").strip()
    try:
        sent = await app["hub_call"](app, "POST", "/api/send", {"to": tabs, "text": text, "prefix": prefix, "prefixes": prefixes,
                                                                "confirm": False, "submit": True, "project": flow["project"]}, timeout=120)
        results = {r["to"]: r for r in sent.get("results", [])}
    except Exception as e:
        with app["db"]() as c:
            c.execute("UPDATE flows SET status='failed', error=?, updated=? WHERE id=?", (str(e)[:300], time.time(), fid))
        return
    now = time.time()
    with app["db"]() as c:
        for m in mates:
            r = results.get(m["target"], {})
            ok = bool(r.get("ok") and r.get("watch"))
            c.execute("INSERT INTO flow_replies (flow_id, step, member_id, name, target, watch_id, status, error, sent) VALUES (?,?,?,?,?,?,?,?,?)",
                      (fid, idx, m["id"], m["name"], m["target"], r.get("watch"), "waiting" if ok else "failed",
                       None if ok else (r.get("error") or "It wasn't sent")[:200], now))
        c.execute("UPDATE flows SET step=?, status='running', updated=? WHERE id=?", (idx, now, fid))


async def go(app, fid):
    with app["db"]() as c:
        flow = get(c, fid)
        if flow["status"] != "review":
            raise FlowError("That flow has already started")
    await send_step(app, fid, 0)
    with app["db"]() as c:
        flow = get(c, fid)
    if flow["status"] == "failed":
        raise FlowError(flow["error"] or "It couldn't be sent")
    return flow


def stop(c, fid):
    c.execute("UPDATE flows SET status='stopped', updated=? WHERE id=? AND status IN ('review','running')", (time.time(), int(fid)))
    c.execute("UPDATE flow_replies SET status='stopped' WHERE flow_id=? AND status='waiting'", (int(fid),))


async def tick(app, state):
    """Move running flows along using the hub's latest state. Called whenever the state is read."""
    lock = app["flow_lock"]
    if lock.locked():
        return []
    finished = []
    async with lock:
        watches = {w["id"]: w for w in (state or {}).get("watches") or []}
        with app["db"]() as c:
            waiting = [dict(r) for r in c.execute("SELECT * FROM flow_replies WHERE status = 'waiting'")]
            now = time.time()
            for r in waiting:
                w = watches.get(r["watch_id"])
                if w and w.get("status") == "done" and w.get("reply"):
                    c.execute("UPDATE flow_replies SET status='done', text=?, done=? WHERE id=?", (w["reply"], now, r["id"]))
                elif w and w.get("status") in ("timeout", "error"):
                    c.execute("UPDATE flow_replies SET status='failed', error=?, done=? WHERE id=?", ("No finished reply in time", now, r["id"]))
                elif not w and now - (r["sent"] or now) > LOST_AFTER:
                    c.execute("UPDATE flow_replies SET status='failed', error=?, done=? WHERE id=?", ("The PC lost track of this reply", now, r["id"]))
            # a teammate was asked to write the summary: its reply is the summary
            for r in c.execute("SELECT * FROM flow_replies WHERE step = -1 AND status IN ('done', 'failed') AND simple IS NULL").fetchall():
                c.execute("UPDATE flow_replies SET simple = 'used' WHERE id = ?", (r["id"],))
                try:
                    if r["status"] != "done":
                        raise FlowError(r["error"] or "no reply")
                    out = brain.parse_json(r["text"])
                    if not isinstance(out, dict):
                        raise FlowError("it didn't reply in the format asked for")
                    c.execute("UPDATE flows SET digest=?, digest_state='done', digest_by=?, updated=? WHERE id=?",
                              (json.dumps(clean_digest(out)), r["name"], now, r["flow_id"]))
                except Exception as e:
                    c.execute("UPDATE flows SET digest_state='failed', error=?, updated=? WHERE id=?", (f"No summary yet: {r['name']}: {e}"[:300], now, r["flow_id"]))
            running = [dict(r) for r in c.execute("SELECT * FROM flows WHERE status = 'running'")]
        for f in running:
            with app["db"]() as c:
                reps = [dict(r) for r in c.execute("SELECT * FROM flow_replies WHERE flow_id = ? AND step = ?", (f["id"], f["step"]))]
                if not reps or any(r["status"] == "waiting" for r in reps):
                    continue
                steps = json.loads(f["steps"])
                if not any(r["status"] == "done" for r in reps):
                    c.execute("UPDATE flows SET status='failed', error=?, updated=? WHERE id=?",
                              (f"Step {f['step'] + 1} got no reply. {reps[0]['error'] or ''}".strip(), time.time(), f["id"]))
                    continue
                last = f["step"] + 1 >= len(steps)
                if last:
                    c.execute("UPDATE flows SET status='done', updated=? WHERE id=?", (time.time(), f["id"]))
            if last:
                finished.append(f["id"])
                app["flow_tasks"].add(t := asyncio.create_task(digest(app, f["id"])))
                t.add_done_callback(app["flow_tasks"].discard)
            else:
                await send_step(app, f["id"], f["step"] + 1)
    return finished


def any_running(c):
    return bool(c.execute("SELECT 1 FROM flows WHERE status = 'running' LIMIT 1").fetchone())


# ---------------- reading help: summary, simpler wording ----------------

def default_engine(c, project):
    r = c.execute("SELECT text FROM docs WHERE project = ? AND kind = 'summarizer'", (project,)).fetchone()
    return (r["text"] if r else "") or "cli:claude"


def clean_digest(out):
    def lines(key):
        v = out.get(key) or []
        v = [v] if isinstance(v, str) else v
        return [str(x).strip()[:400] for x in v if str(x).strip()][:8]
    terms = []
    for t in out.get("terms") or []:
        if isinstance(t, dict) and str(t.get("word") or "").strip() and str(t.get("meaning") or "").strip():
            terms.append({"word": str(t["word"]).strip()[:60], "meaning": str(t["meaning"]).strip()[:240]})
    d = {"summary": str(out.get("summary") or "").strip()[:900], "agree": lines("agree"), "disagree": lines("disagree"),
         "unknown": lines("unknown"), "terms": terms[:8]}
    if not d["summary"] and not d["agree"]:
        raise FlowError("The summary came back empty")
    return d


async def digest(app, fid, engine=None):
    """Write the plain summary of a finished flow. Tries the chosen brain, then the Pi's own model."""
    with app["db"]() as c:
        flow = get(c, fid)
        engine = engine or default_engine(c, flow["project"])
        c.execute("UPDATE flows SET digest_state='working', updated=? WHERE id=?", (time.time(), fid))
    done = [r for r in flow["replies"] if r["status"] == "done"]
    if not done:
        with app["db"]() as c:
            c.execute("UPDATE flows SET digest_state='failed', error='There are no answers to summarize' WHERE id=?", (fid,))
        return
    if str(engine).startswith("member:"):          # one of the project's own chats writes it
        answers = "\n\n".join(f"=== {r['name']} ({flow['steps'][r['step']]['label']}) ===\n{r['text'][:7000]}" for r in done)
        try:
            with app["db"]() as c:
                m = brain.get_members(c, [int(engine.split(":")[1])])[0]
            sent = await app["hub_call"](app, "POST", "/api/send", {"to": [m["target"]], "text": f"{DIGEST}\n\nQuestion: {flow['question']}\n\nAnswers:\n{answers}",
                                                                    "confirm": False, "submit": True, "project": flow["project"]}, timeout=120)
            res = (sent.get("results") or [{}])[0]
            if not (res.get("ok") and res.get("watch")):
                raise FlowError(res.get("error") or "it wasn't sent")
            with app["db"]() as c:
                c.execute("INSERT INTO flow_replies (flow_id, step, member_id, name, target, watch_id, status, sent) VALUES (?,-1,?,?,?,?,'waiting',?)",
                          (fid, m["id"], m["name"], m["target"], res["watch"], time.time()))
        except Exception as e:
            with app["db"]() as c:
                c.execute("UPDATE flows SET digest_state='failed', error=?, updated=? WHERE id=?", (f"No summary yet: {e}"[:300], time.time(), fid))
        return
    result, by, problem = None, "", ""
    for eng in dict.fromkeys([engine, "local"]):
        cap = 1500 if eng == "local" else 7000
        answers = "\n\n".join(f"=== {r['name']} ({flow['steps'][r['step']]['label']}) ===\n{r['text'][:cap]}" for r in done)
        try:
            out = await ideas.think(app, app["cfg"], eng, DIGEST, f"Question: {flow['question']}\n\nAnswers:\n{answers}")
            if out is None:
                problem = problem or "The model on this Pi isn't running"
                continue
            result, by = clean_digest(out), ideas.WHO.get(eng, "A brain")
            break
        except Exception as e:
            problem = str(e)[:240]
    with app["db"]() as c:
        if result:
            c.execute("UPDATE flows SET digest=?, digest_state='done', digest_by=?, updated=? WHERE id=?", (json.dumps(result), by, time.time(), fid))
        else:
            c.execute("UPDATE flows SET digest_state='failed', error=?, updated=? WHERE id=?", (f"No summary yet: {problem}", time.time(), fid))


async def explain(app, text, engine="cli:claude"):
    """The same text in simpler words. Remembered, so asking twice costs nothing."""
    text = (text or "").strip()
    if not text:
        raise FlowError("There's nothing to explain")
    key = hashlib.sha256(text.encode()).hexdigest()
    with app["db"]() as c:
        r = c.execute("SELECT text FROM explained WHERE hash = ?", (key,)).fetchone()
    if r:
        return r["text"]
    out, problem = None, ""
    for eng in dict.fromkeys([engine, "local"]):
        try:
            out = await ideas.think(app, app["cfg"], eng, SIMPLER, text[:1800 if eng == "local" else 9000], as_json=False)
            if out:
                break
            problem = problem or "The model on this Pi isn't running"
        except Exception as e:
            problem = str(e)[:240]
    if not out or len(out) < 20:
        raise FlowError(f"Couldn't simplify it right now. {problem}".strip())
    with app["db"]() as c:
        c.execute("INSERT OR REPLACE INTO explained VALUES (?, ?, ?)", (key, out, time.time()))
    return out
