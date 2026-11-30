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
#   debate    two AIs argue it out: one answers, the other challenges, the first replies, the second gives a verdict
#   custom    your own steps
#   personas  one draft, read by a few people in turn (a parent, a teacher, a donor), then a combined verdict
#   grant     internal grant check: one drafts from a facts block only, a skeptical funder flags every claim
#             the facts don't back, the drafter fixes it, then the funder gives a verdict. Nothing leaves the Pi.
#   split     split the work: a lead splits the question into 2-4 parts and names who takes each; they answer
#             their parts at the same time (each sees the whole plan), then the lead merges them and notes gaps
#   build     build together: teammates take turns improving one shared draft, each saying what it changed and
#             keeping a running "notes for the team"; it ends with a final pass
#   council   everyone answers, each ranks the others' answers with the names hidden (council.py, voting.py),
#             then a chairman writes the final answer from the rankings
#   deepbrief a researched, cited brief: viewpoints, questions, research rounds, outline, sections (deepbrief.py)
#
# Extras (2026-11-25): "Everyone answers" can end with a vote; Frenemies must name real flaws or say why there
# are none, a rubber-stamp challenge is pushed back once, and it stops early when the two sides converge
# (deliberate.py); any flow can end with a claim-to-source check, always on for the Grant check (claimaudit.py);
# Hari can add a steer mid-run. Per-flow settings and results live in flows.extras (JSON).
#
# A teammate is a chat tab in Chrome on the PC, or a subscription brain on the PC (Claude Code, Codex,
# Gemini CLI: member kind 'brain', target 'cli:claude' etc.), which answers directly with no tools.
# What each teammate receives = its own rules (Team page) + the step's instruction + the flow's rules
# + the text. When a flow finishes, a brain writes a plain summary of the answers: what they agree on,
# where they disagree, what is still unknown, and the hard words explained.
#
# When a subscription brain can't answer (usage limit, not signed in, not installed), its turn is retried on
# the next brain in the project's fallback order and the reply says "answered by X instead of Y" (brainhealth.py).
# A chat tab is never swapped. Each flow and reply has a plain state: working, needs you, done or failed; a flow
# that stops moving or fails pings the screen and shows on Home.

import asyncio
import hashlib
import json
import re
import time
import uuid

import brain
import brainhealth
import claimaudit
import council
import deepbrief
import deliberate
import ideas

BOSS = ("Write clear, numbered instructions that another AI can follow to do the task below. "
        "Say what a good result looks like. Reply with the instructions only.")
AUDIT = ("Audit the answer below. List each factual error, weak argument or unsupported claim with a fix, "
         "then say what holds up. Be specific and brief.")
CHAIN = "Build on the answer below: fix what is wrong, add what is missing, then give the improved full answer."
CHALLENGE = ("You are debating a rival AI. It answered the question; its answer is below. Don't agree just to be polite. Under the "
             "heading '## Flaws', list at least {n} concrete flaws, numbered: a wrong fact, a missing piece, a weak step or an unsupported "
             "claim, each quoting the words it is about and saying why (with sources where you can). Only if you truly find none, write "
             "'No flaw found, because ...' with your reasons instead. Then say plainly what it got right, and give your own best answer.")
CHALLENGE_AGAIN = ("You are debating a rival AI; the conversation so far is below. Look hard at its latest revised answer. Don't agree "
                   "just to be polite. Under '## Flaws', list at least {n} concrete flaws that are still there, numbered, each quoting "
                   "the words it is about and saying why. Only if you truly find none, write 'No flaw found, because ...' with your reasons.")
PUSHBACK = ("You were asked to challenge the answer, but your reply mostly agreed with it ({why}). Look again, harder. Under '## Flaws' "
            "list at least {n} concrete flaws, numbered, each quoting the words it is about and saying why. If there really are none, "
            "write 'No flaw found, because ...' and give real reasons. Your earlier reply is at the end.")
REPLY = ("You are in a debate. Below is the conversation so far: your first answer and a rival AI's challenge. Answer each of "
         "its points: concede where it is right, push back with reasons where it is wrong. Then give your revised full answer "
         "under the heading '## Revised answer'.")
RUBBER_CHECK = ("A debater was told to find real flaws in a rival's answer. Read its reply. Does it name specific, concrete flaws, or "
                'does it mostly agree to be polite? Reply with JSON only: {"rubber_stamp": true or false, "why": "one short line"}')
VERDICT = ("This is the last turn of a debate between you and a rival AI; the conversation is below. Say what you two now agree "
           "on, what is still disputed and why, then give the final best answer that combines what held up.")
PERSONA = ("Read the draft below as {persona}. Stay in that role. Say what lands well, what is confusing, what is missing "
           "and what would put you off, quoting the exact words. Then list your top 3 fixes. Judge only the draft; don't rewrite it all.")
PERSONA_VERDICT = ("Below are reviews of one draft by different readers. Combine them: what every reader liked, where they disagree, "
                   "and a numbered list of the fixes that matter most, best first. Then give a one-line verdict: ready, nearly ready, or needs work.")
PERSONAS = ["a parent of a student", "a teacher", "a donor"]
FACTS = ("FACTS BLOCK. These are the only facts you may use. Anything that is not stated here is unknown: write TODO(what is missing) "
         "instead of guessing. Never invent numbers, names, dates, EINs, partners or outcomes. This is an internal check; nothing is sent to a funder.")
GRANT_DRAFT = ("Draft the grant answer asked for below, using only the facts block. Where the question needs something the facts don't give, "
               "write TODO(what is missing) in its place. Keep to any word limit in the question.")
GRANT_REVIEW = ("You are a skeptical funder reviewing the draft below. Check every claim against the facts block. List each claim that the facts "
                "don't support, word for word, and say what is missing; mark invented numbers or outcomes plainly. Then list what is vague or weak.")
GRANT_FIX = ("A skeptical funder reviewed your draft; the conversation is below. Fix every flagged claim: remove it, or replace it with TODO(what is "
             "missing) unless the facts block supports it. Then give the corrected full draft, followed by the list of TODOs.")
GRANT_VERDICT = ("This is your final review as the skeptical funder; the conversation is below. Give a verdict: ready to send, fix first, or not ready. "
                 "List every claim still not backed by the facts block and every TODO Hari must fill in. Do not add facts of your own.")
SPLIT = ("You lead a team of AIs: {names}. Split the question below into 2 to 4 sub-questions that together cover it, "
         "with no overlap, and give each one to a teammate. Reply with the plan only, one numbered line each, in this shape:\n"
         "1. <sub-question> -> <teammate name>\nUse only these names: {names}. A teammate may take more than one line.")
PART = ("You are one of a team splitting up a question. The whole plan is below so you know who covers what. Answer only "
        "your part, thoroughly and with sources where you can. Don't answer the other parts; mention anything you notice they should cover.")
MERGE = ("You split this question into parts and your teammates answered them; their parts are below. Merge them into one "
         "clear answer to the original question. Keep what is solid, fix contradictions, and end with a short 'Gaps' list: "
         "what no part covered or a part left weak, and which part it was.")
BUILD_START = ("You are starting a shared draft that your teammates will take turns improving. Write the first full draft for the "
               "request below. Reply in exactly this shape:\n## Draft\n<the full draft>\n## What I changed\n<one line: started the draft>\n"
               "## Notes for the team\n<what is still missing or weak, and what you suggest the next teammate does>")
BUILD_TURN = ("You are taking your turn on a shared draft; the latest draft and the team's notes are below. Improve the draft: act on "
              "the notes, fix what is wrong, add what is missing. Don't start over. Reply in exactly this shape:\n## Draft\n<the full improved draft>\n"
              "## What I changed\n<a short list>\n## Notes for the team\n<keep earlier notes that still matter, cross out what you did, "
              "and add what you left for the next teammate>")
BUILD_FINAL = ("This is the final pass on a shared draft; the latest draft and the team's notes are below. Act on the notes that are left, "
               "make it consistent and polished, and reply in exactly this shape:\n## Draft\n<the finished draft>\n## What I changed\n"
               "<a short list>\n## Notes for the team\n<anything still open that a person should check, or 'None'>")
KINDS = {
    "everyone": {"name": "Everyone answers", "what": "The same question goes to every teammate. You compare the answers.", "min": 1},
    "boss": {"name": "Boss to worker", "what": "One AI writes the instructions. Another AI does the work.", "min": 2},
    "audit": {"name": "Answer, then audit", "what": "One AI answers. The others check it for mistakes.", "min": 2},
    "chain": {"name": "Chain", "what": "Each AI improves on the one before it.", "min": 2},
    "debate": {"name": "Frenemies", "what": "Two AIs argue it out: one answers, the other challenges it, they reply, then a verdict.", "min": 2},
    "split": {"name": "Split the work", "what": "A lead splits the question into parts and hands them out. Everyone answers their part at once, then the lead merges them and notes the gaps.", "min": 2},
    "build": {"name": "Build together", "what": "Teammates take turns improving one shared draft, keeping running notes for each other, then a final pass.", "min": 2},
    "personas": {"name": "Persona reviews", "what": "Your draft is read by a parent, a teacher and a donor (you can change them), then a combined verdict.", "min": 1},
    "grant": {"name": "Grant check (internal)", "what": "One drafts from your facts only, a skeptical funder flags every unsupported claim, then a verdict. Nothing is sent.", "min": 1},
    "council": {"name": "Council", "what": "Everyone answers, then each ranks the others' answers with the names hidden. A chairman writes the final answer from the vote.", "min": 2},
    "deepbrief": {"name": "Deep Brief", "what": "A researched brief with sources: viewpoints, questions, research rounds, an outline, then sections. Saved to the notebook.", "min": 1},
    "custom": {"name": "Custom", "what": "You choose who does each step.", "min": 1},
}
DEBATE_ROUNDS = 3        # Frenemies: at most this many challenge-and-reply rounds before the verdict
MIN_FLAWS = 2            # the challenger must name at least this many concrete flaws (or say why there are none)
STEERS_MAX = 5
DIGEST = ("You help a high-school student read answers that AI assistants gave to a research question. "
          'Reply with JSON only, in this shape: {"summary":"2 or 3 plain sentences that answer the question",'
          '"agree":["point"],"disagree":["point"],"unknown":["point"],"terms":[{"word":"term","meaning":"one plain line"}]} '
          "agree = the points the answers share (the main points, if there is one answer). "
          "disagree = where the answers conflict, or problems an auditor found. unknown = what is still not settled. "
          "terms = up to 8 hard words, copied exactly as they appear in the answers. Short, plain sentences. No jargon.")
SIMPLER = ("Rewrite the text below so a high-school student can follow it. Keep every key point and number. "
           "Use short sentences and everyday words; explain any term you must keep. Reply with the rewritten text only.")
LOST_AFTER = 20 * 60          # a reply the hub no longer knows about (PC restarted) is given up on after this long
STUCK_AFTER = 15 * 60         # a running flow with no new reply for this long is flagged as needing you
FACTS_MAX = 12000
FACT_FILES = (".md", ".txt")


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
    have = [r[1] for r in c.execute("PRAGMA table_info(flows)")]
    for col, kind in (("facts", "TEXT DEFAULT ''"), ("alerted", "REAL"), ("archived", "INTEGER DEFAULT 0"), ("plan", "TEXT"), ("extras", "TEXT")):
        if col not in have:
            c.execute(f"ALTER TABLE flows ADD COLUMN {col} {kind}")
    have = [r[1] for r in c.execute("PRAGMA table_info(flow_replies)")]
    for col in ("answered_by", "note", "part"):
        if col not in have:
            c.execute(f"ALTER TABLE flow_replies ADD COLUMN {col} TEXT")
    brainhealth.init(c)


# ---------------- choosing and building a flow ----------------

def team(c, project):
    """The teammates a flow can use: chat tabs and subscription brains that are switched on, in the order they were added."""
    return [dict(r) for r in c.execute("SELECT * FROM members WHERE project = ? AND kind IN ('tab', 'brain') AND COALESCE(active, 1) = 1 ORDER BY id", (project,))]


def recommend(question, count):
    """Suggest a flow from the wording of the question, with a one-line reason."""
    q = (question or "").lower()
    if count < 2:
        return "everyone", "Only one teammate is switched on, so it simply answers."
    if re.search(r"deep ?brief|\bbrief(ing)? (me|on)\b|research brief|deep research|with (citations|sources)|cited (brief|report)", q):
        return "deepbrief", "You want a researched brief with sources, so the team looks at it from several viewpoints, digs in, and writes it up with citations."
    if re.search(r"\bcouncil\b|best answer|rank (the |their )?answers|which answer is best|second opinions|let them vote|\bvote on\b", q):
        return "council", "You want the best of several answers, so each AI ranks the others with names hidden and a chairman writes the final one."
    if re.search(r"co-?writ|write (it |this )?together|together on|work together|collaborat|team up|shared draft|take turns", q):
        return "build", "You want them working on one piece, so they take turns improving a shared draft with notes for each other."
    if re.search(r"everything about|big report|full report|cover (all|every) (the )?(angles|aspects|sides)|all (the )?angles|every angle|all aspects|comprehensive|in depth overview|deep dive|literature review", q):
        return "split", "This is big, so a lead splits it into parts, each AI takes one at the same time, and the lead merges them."
    if re.search(r"\bdebate|\bargue|pros and cons|which is better|\bvs\.?\s|versus|frenem", q):
        return "debate", "This has two sides, so two AIs argue it out and you get a verdict."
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
        steps = [{"members": chosen, "instruction": "", "label": "Everyone answers"}]
        if picks.get("vote") and len(chosen) > 1:         # the vote as an end step: each ranks the others, names hidden
            steps.append({"members": chosen, "instruction": council.RANK, "label": "Each ranks the others (names hidden)", "rank": True})
        return steps
    if kind == "council":
        chair = int(picks["chair"]) if picks.get("chair") and int(picks["chair"]) in ids else first
        return [{"members": chosen, "instruction": "", "label": "Everyone answers"},
                {"members": chosen, "instruction": council.RANK, "label": "Each ranks the others (names hidden)", "rank": True},
                {"members": [chair], "instruction": council.CHAIR, "label": "Chairman writes the final answer", "sees": "council"}]
    if kind == "deepbrief":
        names = ", ".join(m["name"] for m in mates if m["id"] in chosen)
        return deepbrief.build(chosen, first, names, deepbrief.clamp_depth(picks.get("depth") or deepbrief.DEPTH))
    if kind == "boss":
        return [{"members": [first], "instruction": BOSS, "label": "Writes the instructions"},
                {"members": rest[:1], "instruction": "", "label": "Does the work"}]
    if kind == "audit":
        return [{"members": [first], "instruction": "", "label": "Answers"},
                {"members": rest, "instruction": AUDIT, "label": "Checks the answer"}]
    if kind == "debate":
        a, b = first, rest[0]
        n, rounds = clamp(picks.get("min_flaws"), 1, 5, MIN_FLAWS), clamp(picks.get("rounds"), 1, DEBATE_ROUNDS, 1)
        steps = [{"members": [a], "instruction": "", "label": "Answers", "role": "answer"}]
        for r in range(1, rounds + 1):
            tail = "" if r == 1 else f" (round {r})"
            steps += [{"members": [b], "instruction": (CHALLENGE if r == 1 else CHALLENGE_AGAIN).format(n=n), "label": "Challenges it" + tail,
                       "role": "challenge", "round": r, "min_flaws": n},
                      {"members": [a], "instruction": REPLY, "label": "Replies" + tail, "role": "reply", "round": r}]
        return steps + [{"members": [b], "instruction": VERDICT, "label": "Verdict", "role": "verdict"}]
    if kind == "chain":
        order = [first] + rest
        return [{"members": [m], "instruction": "" if n == 0 else CHAIN, "label": "Answers" if n == 0 else "Improves it"} for n, m in enumerate(order)]
    if kind == "split":
        names = ", ".join(m["name"] for m in mates if m["id"] in rest)
        return [{"members": [first], "instruction": SPLIT.format(names=names), "label": "Splits the work"},
                {"members": rest, "instruction": PART, "label": "Each answers a part", "split": True},
                {"members": [first], "instruction": MERGE, "label": "Merges the parts", "sees": "parts"}]
    if kind == "build":
        order = ([first] + rest)[:4]
        return ([{"members": [m], "instruction": BUILD_START if n == 0 else BUILD_TURN, "label": "Starts the draft" if n == 0 else f"Turn {n + 1}: improves it", "build": True}
                 for n, m in enumerate(order)] + [{"members": [first], "instruction": BUILD_FINAL, "label": "Final pass", "build": True}])
    if kind == "personas":
        people = clean_personas(picks.get("personas"))
        order = [first] + rest
        steps = [{"members": [order[n % len(order)]], "instruction": PERSONA.format(persona=who), "label": f"As {who}", "persona": who, "sees": "question"}
                 for n, who in enumerate(people)]
        return steps + [{"members": [first], "instruction": PERSONA_VERDICT, "label": "Combined verdict", "sees": "all"}]
    if kind == "grant":
        by_id = {m["id"]: m for m in mates}
        if not picks.get("first"):                    # Claude drafts when it is on the team
            first = next((i for i in chosen if by_id[i].get("target") == "cli:claude"), first)
            rest = [i for i in chosen if i != first]
        rival = (rest[:1] or [first])[0]
        return [{"members": [first], "instruction": GRANT_DRAFT, "label": "Drafts from the facts"},
                {"members": [rival], "instruction": GRANT_REVIEW, "label": "Skeptical funder review", "sees": "all"},
                {"members": [first], "instruction": GRANT_FIX, "label": "Fixes the flagged claims", "sees": "all"},
                {"members": [rival], "instruction": GRANT_VERDICT, "label": "Funder's verdict", "sees": "all"}]
    steps = []
    for n, st in enumerate(custom or [], 1):
        mids = [int(x) for x in st.get("members", []) if int(x) in ids]
        if not mids:
            raise FlowError(f"Step {n} needs at least one teammate that is switched on")
        steps.append({"members": mids, "instruction": (st.get("instruction") or "").strip()[:1500], "label": f"Step {n}"})
    if not steps:
        raise FlowError("Add at least one step")
    return steps[:6]


def clean_personas(people):
    """Up to 5 short reader descriptions; the defaults when none are given."""
    out = []
    for p in people or []:
        p = " ".join(str(p or "").split())[:120]
        if p and p.lower() not in [x.lower() for x in out]:
            out.append(p)
    return out[:5] or list(PERSONAS)


def clamp(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def extras_of(flow):
    x = flow.get("extras")
    if isinstance(x, dict):
        return x
    try:
        return json.loads(x) if x else {}
    except ValueError:
        return {}


def set_extra(c, fid, key, value):
    """Save one setting or result on the flow (read, change, write in one go: nothing awaits in between)."""
    r = c.execute("SELECT extras FROM flows WHERE id = ?", (int(fid),)).fetchone()
    x = extras_of({"extras": r["extras"] if r else None})
    if value is None:
        x.pop(key, None)
    else:
        x[key] = value
    c.execute("UPDATE flows SET extras = ? WHERE id = ?", (json.dumps(x), int(fid)))
    return x


def step_prefix(flow, idx):
    st = flow["steps"][idx]
    parts = [st["instruction"]]
    if idx > 0 and st.get("sees") != "question":
        parts.append(f"The original question was: {flow['question']}")
    parts.append(flow["rules"])
    if (flow.get("facts") or "").strip():
        parts.append(FACTS + "\n<<<FACTS\n" + flow["facts"].strip() + "\nFACTS>>>")
    steers = [s["text"] for s in extras_of(flow).get("steers") or [] if s.get("text")]
    if steers and idx > 0:                 # Hari's mid-run notes go to every step after he adds them
        parts.append("Hari added this while the team was working. Follow it:\n" + "\n".join(f"- {s}" for s in steers))
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


def step_text(c, flow, idx):
    """What a step is given: your question first, afterwards the replies of the step before."""
    sees = flow["steps"][idx].get("sees")
    if idx == 0 or sees == "question":    # a persona reads the draft itself, not the review before it
        return flow["question"]
    if sees == "council":                  # the chairman: every answer with its author, the rankings and the count
        return council.chair_text(c, flow)
    if sees == "parts":                    # the lead merges: its plan, then each part with who answered it
        plan = flow.get("plan") or []
        plan = json.loads(plan) if isinstance(plan, str) else plan
        got = {}
        for r in c.execute("SELECT name, part, text, status, error FROM flow_replies WHERE flow_id = ? AND step = ? ORDER BY id", (flow["id"], idx - 1)):
            got.setdefault(r["name"], []).append(dict(r))
        out = ["The plan:"] + [f"{x['n']}. {x['part']} -> {x['name']}" for x in plan]
        for r in [x for rows in got.values() for x in rows]:
            body = r["text"] if r["status"] == "done" else f"(No answer: {r['error'] or r['status']})"
            out.append(f"\n--- {r['part'] or 'Part'} (by {r['name']}) ---\n{body}")
        return "\n".join(out)
    if flow["kind"] == "debate" or sees == "all":      # a debate turn sees the whole conversation, not just the last reply
        said = c.execute("SELECT name, step, text FROM flow_replies WHERE flow_id = ? AND step >= 0 AND step < ? AND status = 'done' ORDER BY step, id",
                         (flow["id"], idx)).fetchall()
        return "\n\n".join(f"--- {r['name']} ({flow['steps'][r['step']]['label']}) ---\n{r['text']}" for r in said)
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
    d["plan"] = json.loads(d["plan"]) if d.get("plan") else None
    reps = [dict(x) for x in c.execute("SELECT * FROM flow_replies WHERE flow_id = ? AND step >= 0 ORDER BY step, id", (d["id"],))]
    d["waiting"] = sum(1 for x in reps if x["status"] == "waiting")
    for x in reps:
        x["state"], x["state_why"] = reply_state(x)
        if d["kind"] == "build" and x["status"] == "done":
            x["team_notes"], x["changed"] = build_sections(x["text"])
    d["state"], d["state_why"] = flow_state(d, reps)
    d["ready_to_close"] = d["status"] in ("done", "failed", "stopped") and bool(d.get("seen")) and not d.get("archived")
    d["extras"] = extras_of(d)
    if full:
        d["replies"] = reps
        add_views(c, d, reps)
    return d


def add_views(c, d, reps):
    """What the flow page shows on top of the replies: the vote, the debate checks, the claim check, the brief."""
    x = d["extras"]
    d["audit"] = x.get("audit")
    d["steers"] = x.get("steers") or []
    d["skipped"] = x.get("skipped") or {}
    d["early_stop"] = x.get("early_stop")
    if any(s.get("rank") for s in d["steps"]):
        d["vote"] = council.vote(c, d, reps)
    if d["kind"] == "debate":
        d["challenges"] = x.get("challenge") or {}
        d["pushed"] = x.get("pushed") or {}
        first = next((r["text"] for r in reps if r["status"] == "done" and d["steps"][r["step"]].get("role") == "answer"), None)
        last = next((r["text"] for r in reversed(reps) if r["status"] == "done" and d["steps"][r["step"]].get("role") == "reply"), None)
        d["what_changed"] = deliberate.what_changed(first, last) if first and last else None
    if d["kind"] == "deepbrief":
        b = x.get("brief") or {}
        d["brief"] = {"perspectives": b.get("perspectives") or [], "rounds": b.get("rounds") or {}, "sections": b.get("sections") or [],
                      "text": deepbrief.final_text(c, d), "saved": b.get("saved")}
        d["calls"] = {"used": sum(1 for r in reps), "max": deepbrief.budget(d),
                      "planned": deepbrief.estimate(len(d["steps"][1]["members"]) if len(d["steps"]) > 1 else 1,
                                                    sum(1 for s in d["steps"] if s.get("phase") == "research"), deepbrief.budget(d))}


def build_sections(text):
    """From a Build-together turn: its 'Notes for the team' and 'What I changed' sections ('' when it didn't use them)."""
    def section(name):
        m = re.search(r"^#+\s*" + name + r"\s*:?\s*$(.*?)(?=^#+\s|\Z)", text or "", re.I | re.M | re.S)
        return m.group(1).strip()[:2000] if m else ""
    return section("notes for the team"), section("what i changed")


def reply_state(rep):
    """working / needs_you / done / failed / stopped for one reply, with a plain reason."""
    st = rep["status"]
    if st == "waiting":
        return "working", f"{rep['name']} is writing"
    if st == "done":
        return "done", rep.get("note") or ""
    if st == "stopped":
        return "stopped", "Stopped"
    if st == "redo":                                    # a rubber-stamp challenge that was pushed back once
        return "redo", rep.get("note") or "Pushed back: it agreed without naming real flaws"
    if brainhealth.classify(rep.get("error")):          # usage limit / sign-in / install: only you can fix it
        return "needs_you", rep.get("error") or ""
    return "failed", rep.get("error") or "It couldn't answer"


def last_progress(flow, reps):
    return max([flow.get("updated") or 0] + [r.get("done") or 0 for r in reps] + [r.get("sent") or 0 for r in reps])


def flow_state(flow, reps, now=None):
    """The flow's plain state: working, needs_you, done, failed, stopped or closed, with why."""
    now = now or time.time()
    st = flow["status"]
    if flow.get("archived"):
        return "closed", "Closed"
    if st == "review":
        return "needs_you", "Check the first message and tap Go"
    if st == "running":
        idle = now - last_progress(flow, reps)
        if idle > STUCK_AFTER:
            return "needs_you", f"No progress for {int(idle // 60)} minutes. Check the PC, or stop it and ask again."
        return "working", "The team is working"
    if st == "done":
        return "done", "Answers are in"
    if st == "stopped":
        return "stopped", "You stopped it"
    return "failed", flow.get("error") or "It didn't finish"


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


def create(c, project, question, kind, picks=None, custom=None, rules="", facts=""):
    question = (question or "").strip()
    if not question:
        raise FlowError("Type your question first" if kind not in ("personas", "grant") else "Paste the draft or the grant question first")
    facts = (facts or "").strip()
    if kind == "grant" and not facts:
        raise FlowError("Paste the facts block first (or load it from a file). The grant check only uses facts you give it.")
    if len(facts) > FACTS_MAX:
        raise FlowError(f"The facts block is too long (over {FACTS_MAX} characters). Trim it to the facts this answer needs.")
    steps = build_steps(c, project, kind, picks, custom)
    picks = picks or {}
    extras = {}
    if picks.get("audit") or kind == "grant":           # the claim check at the end: optional, always on for the Grant check
        extras["audit_on"] = True
    if kind == "deepbrief":
        extras["budget"] = deepbrief.clamp_budget(picks.get("max_calls") or deepbrief.BUDGET)
    if kind == "council" or any(s.get("rank") for s in steps):
        extras["council"] = {"maps": {}}
    now = time.time()
    fid = c.execute("INSERT INTO flows (project, question, kind, steps, rules, status, created, updated, facts, extras) VALUES (?,?,?,?,?,'review',?,?,?,?)",
                    (project, question[:6000], kind, json.dumps(steps), (rules or "").strip()[:2000], now, now, facts, json.dumps(extras))).lastrowid
    c.execute("INSERT OR REPLACE INTO docs VALUES (?, ?, ?, ?)", (project, "flowrules:" + kind, (rules or "").strip()[:2000], now))
    return fid


def saved_rules(c, project):
    return {r["kind"].split(":", 1)[1]: r["text"] for r in c.execute("SELECT kind, text FROM docs WHERE project = ? AND kind LIKE 'flowrules:%'", (project,))}


# ---------------- running ----------------

def parse_plan(text, helpers):
    """The lead's numbered plan as [(sub-question, member)]: 2 to 4 parts, each given to the teammate it names
    (or handed round in turn when it names nobody we know)."""
    lines = []
    for ln in (text or "").splitlines():
        m = re.match(r"\s*(?:\d+[.)]|[-*\u2022])\s+(.+)", ln)
        if m and len(m.group(1).strip()) > 3:
            lines.append(m.group(1).strip())
    parts = []
    for n, ln in enumerate(lines[:4]):
        who = None
        for h in sorted(helpers, key=lambda x: -len(x["name"])):
            tail = re.search(r"(?:->|\u2192|\u2014|\u2013|-|:|\(|\[)\s*\**" + re.escape(h["name"]) + r"\**\s*[)\]]?\.?\s*$", ln, re.I)
            if tail:
                who, ln = h, ln[:tail.start()].strip()
                break
        parts.append((ln.strip(" *"), who or helpers[n % len(helpers)]))
    return parts if len(parts) >= 2 else []


def split_texts(c, flow, idx, members):
    """For a split step: {member id: (text, part label)} for the teammates who got a part, and the saved plan."""
    lead = c.execute("SELECT text FROM flow_replies WHERE flow_id = ? AND step = ? AND status = 'done' ORDER BY id LIMIT 1", (flow["id"], idx - 1)).fetchone()
    parts = parse_plan(lead["text"] if lead else "", members)
    if not parts:                              # the lead didn't give a usable plan: everyone takes the whole question
        parts = [(flow["question"], m) for m in members]
    plan = [{"n": n, "part": q, "member": m["id"], "name": m["name"]} for n, (q, m) in enumerate(parts, 1)]
    overview = "The plan:\n" + "\n".join(f"{x['n']}. {x['part']} -> {x['name']}" for x in plan)
    out = {}
    for m in members:
        mine = [x for x in plan if x["member"] == m["id"]]
        if mine:
            label = ", ".join(f"Part {x['n']}" for x in mine)
            asks = "\n".join(f"{x['n']}. {x['part']}" for x in mine)
            out[m["id"]] = (f"{overview}\n\nThe original question was: {flow['question']}\n\nYour part{'s' if len(mine) > 1 else ''}:\n{asks}",
                            f"{label}: {'; '.join(x['part'] for x in mine)}"[:300])
    return out, plan


async def send_step(app, fid, idx, push=None):
    """Send one step to its teammates and start waiting for their replies. In a split step each teammate gets its own part;
    a ranking step gives each ranker the others' answers, names hidden; a Deep Brief step is worked out as it runs.
    push = (member id, why, earlier reply): ask that challenger once more, harder (a rubber-stamp challenge)."""
    with app["db"]() as c:
        flow = get(c, fid)
        st = flow["steps"][idx]
        members = brain.get_members(c, st["members"])
        text, prefix = step_text(c, flow, idx), step_prefix(flow, idx)
        per = {}
        if push:
            mid, why, earlier = push
            members = [m for m in members if m["id"] == mid]
            prefix = PUSHBACK.format(why=why, n=st.get("min_flaws") or MIN_FLAWS) + "\n\n" + prefix
            text = f"{text}\n\n--- Your earlier reply ---\n{earlier}"
        elif st.get("split"):
            per, plan = split_texts(c, flow, idx, members)
            members = [m for m in members if m["id"] in per]
            c.execute("UPDATE flows SET plan=? WHERE id=?", (json.dumps(plan), fid))
        elif st.get("rank"):
            per, maps = council.rank_texts(c, flow, idx, members)
            members = [m for m in members if m["id"] in per]
            set_extra(c, fid, "council", {**(flow["extras"].get("council") or {}), "maps": maps})
        elif st.get("phase"):
            left = deepbrief.budget(flow) - deepbrief.used(c, flow)            # the hard budget: never send past it
            if left < 1:
                c.execute("UPDATE flows SET status='failed', error=?, updated=? WHERE id=?",
                          (f"It reached its budget of {deepbrief.budget(flow)} AI calls before the brief was finished.", time.time(), fid))
                return
            limit = min(left, max(1, deepbrief.room(c, flow, idx)))
            per, save = deepbrief.texts(c, flow, idx, members, limit)
            members = [m for m in members if m["id"] in per]
            if save:
                b = flow["extras"].get("brief") or {}
                if "round" in save:
                    k, qs = save.pop("round")
                    b.setdefault("rounds", {})[k] = qs
                b.update(save)
                set_extra(c, fid, "brief", b)
        if not members:
            c.execute("UPDATE flows SET status='failed', error=?, updated=? WHERE id=?", ("Nobody had anything to do in this step.", time.time(), fid))
            return
    own = lambda m: per.get(m["id"], (text, None))
    mates = [m for m in members if m["kind"] == "tab"]
    thinkers = [m for m in members if m["kind"] == "brain"]
    groups = {}                                # one send per distinct text, so a split hands each tab its own part
    for m in mates:
        tabs, prefixes = groups.setdefault(own(m)[0], ([], {}))
        if m["target"] not in tabs:
            tabs.append(m["target"])
            prefixes[m["target"]] = (m.get("orders") or "").strip()
    results, problem = {}, None
    for body, (tabs, prefixes) in groups.items():
        try:
            sent = await app["hub_call"](app, "POST", "/api/send", {"to": tabs, "text": body, "prefix": prefix, "prefixes": prefixes,
                                                                    "confirm": False, "submit": True, "project": flow["project"]}, timeout=120)
            results.update({r["to"]: r for r in sent.get("results", [])})
        except Exception as e:
            problem = str(e)
            results.update({t: {"error": str(e)[:200]} for t in tabs})
    if problem and not thinkers and not any(r.get("ok") for r in results.values()):
        with app["db"]() as c:
            c.execute("UPDATE flows SET status='failed', error=?, updated=? WHERE id=?", (problem[:300], time.time(), fid))
        return
    now = time.time()
    with app["db"]() as c:
        for m in thinkers:                # a subscription brain answers directly; the tick picks its reply up like a tab's
            body, part = own(m)
            top = "\n\n".join(x for x in ((m.get("orders") or "").strip(), prefix) if x)
            rid = c.execute("INSERT INTO flow_replies (flow_id, step, member_id, name, target, watch_id, status, sent, part) VALUES (?,?,?,?,?,?,'waiting',?,?)",
                            (fid, idx, m["id"], m["name"], m["target"], "brain:" + uuid.uuid4().hex[:12], now, part)).lastrowid
            task = asyncio.create_task(ask_brain(app, rid, m["target"], f"{top}\n\n{body}" if top else body, flow["project"]))
            app["flow_tasks"].add(task)
            task.add_done_callback(app["flow_tasks"].discard)
        for m in mates:
            r = results.get(m["target"], {})
            ok = bool(r.get("ok") and r.get("watch"))
            c.execute("INSERT INTO flow_replies (flow_id, step, member_id, name, target, watch_id, status, error, sent, part) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (fid, idx, m["id"], m["name"], m["target"], r.get("watch"), "waiting" if ok else "failed",
                       None if ok else (r.get("error") or "It wasn't sent")[:200], now, own(m)[1]))
        c.execute("UPDATE flows SET step=?, status='running', updated=? WHERE id=? AND status IN ('review', 'running')", (idx, now, fid))


async def ask_brain(app, rid, engine, prompt, project="General"):
    """One subscription-brain turn: ask it on the PC and file the reply (or the plain reason it failed).
    If the brain is out (usage limit, not signed in, not installed) the next brain in the project's fallback order
    answers instead, and the reply says so. Brains known to be out are skipped without asking."""
    tried, reasons, first_err, text, used = [], [], None, None, engine
    with app["db"]() as c:
        known = brainhealth.out(c, engine)
        if known:
            tried.append(engine)
            reasons.append(brainhealth.why(known))
            used = brainhealth.next_engine(c, project, tried) or engine     # nobody else free: try it anyway
    while used:
        try:
            r = await app["hub_call"](app, "POST", "/api/brains/ask", {"brain": used, "prompt": prompt}, timeout=480)
            text = (r.get("text") or "").strip()
            if not text:
                raise FlowError(r.get("error") or "It came back empty")
            with app["db"]() as c:
                brainhealth.mark_ok(c, used)
            break
        except Exception as e:
            err = str(e)[:300] or "It couldn't answer"
            first_err = first_err or err
            if used not in tried:
                tried.append(used)
            with app["db"]() as c:
                state = brainhealth.mark_bad(c, used, err)
                if not state:                        # a different kind of failure: no stand-in
                    break
                reasons.append(brainhealth.why(brainhealth.out(c, used)) if brainhealth.out(c, used) else err)
                used = brainhealth.next_engine(c, project, tried)
    if text is not None:
        note = None
        if used != engine:
            note = f"Answered by {brainhealth.name(used)} instead of {brainhealth.name(engine)} ({'; '.join(reasons[:2])})"[:300]
        update = ("done", text, None, used, note)
    else:
        others = [brainhealth.name(e) for e in tried if e != engine]
        error = (first_err or "It couldn't answer") + (f" Also tried: {', '.join(others)}." if others else "")
        update = ("failed", None, error[:400], None, None)
    with app["db"]() as c:
        c.execute("UPDATE flow_replies SET status=?, text=?, error=?, answered_by=?, note=?, done=? WHERE id=? AND status='waiting'", (*update, time.time(), rid))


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
                if (r["watch_id"] or "").startswith("brain:"):        # answered by ask_brain, not by a chat tab
                    if now - (r["sent"] or now) > LOST_AFTER:
                        c.execute("UPDATE flow_replies SET status='failed', error=?, done=? WHERE id=?", ("The PC lost track of this reply", now, r["id"]))
                    continue
                w = watches.get(r["watch_id"])
                if w and w.get("status") == "done" and w.get("reply"):
                    c.execute("UPDATE flow_replies SET status='done', text=?, done=? WHERE id=?", (w["reply"], now, r["id"]))
                elif w and w.get("status") in ("timeout", "error") and w.get("resolution") == "cancel":
                    # Hari tapped "Cancel all" on the relay card: stop the whole flow, not just this reply
                    c.execute("UPDATE flow_replies SET status='failed', error=?, done=? WHERE id=?", ("Cancelled by you", now, r["id"]))
                    stop(c, r["flow_id"])
                elif w and w.get("status") in ("timeout", "error"):
                    err = "Skipped by you" if w.get("resolution") == "skip" else "No finished reply in time"
                    c.execute("UPDATE flow_replies SET status='failed', error=?, done=? WHERE id=?", (err, now, r["id"]))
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
                    if not f.get("alerted") and time.time() - last_progress(f, reps) > STUCK_AFTER:
                        c.execute("UPDATE flows SET alerted=? WHERE id=?", (time.time(), f["id"]))
                        finished.append(f["id"])              # stuck: ping once, and Home shows it as needing you
                    continue
                steps = json.loads(f["steps"])
                if not any(r["status"] == "done" for r in reps):
                    redo = [r for r in reps if r["status"] == "redo"]
                    if redo:                                  # the push-back got no answer: the first challenge stands
                        c.execute("UPDATE flow_replies SET status='done' WHERE id=?", (redo[-1]["id"],))
                        continue
                    c.execute("UPDATE flows SET status='failed', error=?, updated=?, alerted=? WHERE id=?",
                              (f"Step {f['step'] + 1} got no reply. {reps[0]['error'] or ''}".strip(), time.time(), time.time(), f["id"]))
                    finished.append(f["id"])                  # pings the screen: it needs you
                    continue
            if await check_challenge(app, f, steps, reps):     # a rubber-stamp challenge was pushed back: wait for the new one
                continue
            with app["db"]() as c:
                if c.execute("SELECT status FROM flows WHERE id = ?", (f["id"],)).fetchone()["status"] != "running":
                    continue                                  # stopped while it was being checked
                nxt = next_step(c, get(c, f["id"]), f["step"])
                last = nxt >= len(steps)
                if last:
                    c.execute("UPDATE flows SET status='done', updated=? WHERE id=?", (time.time(), f["id"]))
                    after_done(app, c, f["id"])
            if last:
                finished.append(f["id"])
                app["flow_tasks"].add(t := asyncio.create_task(digest(app, f["id"])))
                t.add_done_callback(app["flow_tasks"].discard)
            else:
                await send_step(app, f["id"], nxt)
    return finished


def _said(c, fid, step):
    r = c.execute("SELECT text FROM flow_replies WHERE flow_id = ? AND step = ? AND status = 'done' ORDER BY id DESC LIMIT 1", (fid, step)).fetchone()
    return r["text"] if r else ""


def _skip(c, flow, idx, why):
    x = extras_of(flow).get("skipped") or {}
    x[str(idx)] = why
    flow["extras"] = set_extra(c, flow["id"], "skipped", x)


def next_step(c, flow, idx):
    """The step to run after idx (len(steps) = finished). Frenemies stop early when the two sides converge;
    a Deep Brief skips a round with nothing to ask or no budget left. Skipped steps are noted with the reason."""
    steps, n = flow["steps"], idx + 1
    if flow["kind"] == "debate" and n < len(steps):
        role = steps[idx].get("role")
        verdict = next((i for i, s in enumerate(steps) if s.get("role") == "verdict"), len(steps) - 1)
        why = None
        if role == "challenge":
            chk = (extras_of(flow).get("challenge") or {}).get(str(idx)) or {}
            if chk.get("no_flaw"):
                who = ", ".join(steps[idx].get("names") or []) or "The challenger"
                why = f"{who} found no flaw and said why, so they agree. It went straight to the verdict."
        elif role == "reply" and verdict > n:
            before = next((i for i in range(idx - 1, -1, -1) if steps[i].get("role") in ("answer", "reply")), None)
            if before is not None:
                same = deliberate.overlap(deliberate.revised(_said(c, flow["id"], before)), deliberate.revised(_said(c, flow["id"], idx)))
                if same >= deliberate.CONVERGED:
                    why = f"The answer barely changed this round ({same:.0%} the same), so they have converged. It went straight to the verdict."
        if why and verdict > n:
            for i in range(n, verdict):
                _skip(c, flow, i, why)
            set_extra(c, flow["id"], "early_stop", why)
            n = verdict
    while flow["kind"] == "deepbrief" and n < len(steps):
        why = deepbrief.skip_reason(c, flow, n)
        if not why:
            break
        _skip(c, flow, n, why)
        n += 1
    return n


SECOND_OPINION_WAIT = 45          # the Pi's model gets this long to give its second opinion on a challenge
SECOND_OPINION_GIVE_UP = 120      # a check still pending after this long (say the Pi restarted) is dropped: heuristics decide


async def check_challenge(app, f, steps, reps):
    """Frenemies: did the challenger name enough concrete flaws (or say why there are none)? A rubber stamp is pushed
    back once. Heuristics first; when they can't tell, the Pi's own small model gives a second opinion. That check runs
    in a background task, never under the flow lock: the reply is marked as pending a check, this returns True (wait)
    on every tick until the task has written its verdict, and only then does the flow push back or move on."""
    st = steps[f["step"]] if f["step"] < len(steps) else {}
    if f["kind"] != "debate" or st.get("role") != "challenge":
        return False
    done = [r for r in reps if r["status"] == "done"]
    if not done:
        return False
    rep = done[-1]
    key = str(f["step"])
    with app["db"]() as c:
        x = extras_of(get(c, f["id"]))
        checks = x.get("challenge") or {}
        seen = checks.get(key)
        if seen and seen.get("reply") == rep["id"]:
            if seen.get("pending"):
                if time.time() - (seen.get("asked") or 0) < SECOND_OPINION_GIVE_UP:
                    return True                       # the second opinion isn't in yet: don't start the next step
                seen = {**seen, "pending": False}
                set_extra(c, f["id"], "challenge", {**checks, key: seen})
            chk = seen                                # already decided (maybe by the background check)
        else:
            chk = deliberate.check_challenge(rep["text"], st.get("min_flaws") or MIN_FLAWS)
            chk["reply"] = rep["id"]
            if chk["unsure"]:
                chk.update(pending=True, asked=time.time())
                set_extra(c, f["id"], "challenge", {**checks, key: chk})
                app["flow_tasks"].add(t := asyncio.create_task(second_opinion(app, f["id"], key, rep["id"], rep["text"])))
                t.add_done_callback(app["flow_tasks"].discard)
                return True
            set_extra(c, f["id"], "challenge", {**checks, key: chk})
        pushed = x.get("pushed") or {}
        if not chk.get("rubber") or key in pushed:
            return False
        set_extra(c, f["id"], "pushed", {**pushed, key: chk["why"]})
        c.execute("UPDATE flow_replies SET status='redo', note=? WHERE id=?", (("Pushed back: " + chk["why"])[:300], rep["id"]))
    await send_step(app, f["id"], f["step"], push=(rep["member_id"], chk["why"], rep["text"][:6000]))
    return True


async def second_opinion(app, fid, key, rid, text):
    """Background task: ask the Pi's model whether a challenge mostly agreed, and save the verdict for the next tick.
    It always clears the pending mark, so a failed or slow check falls back to the heuristics."""
    rubber, why = False, None
    try:
        out = await asyncio.wait_for(ideas.think(app, app["cfg"], "local", RUBBER_CHECK, text[:3000]), SECOND_OPINION_WAIT)
        if isinstance(out, dict) and out.get("rubber_stamp") is True:
            rubber, why = True, "A quick check by the Pi's model says it mostly agreed: " + str(out.get("why") or "")[:160]
    except Exception:
        pass                                          # no second opinion: go with the heuristics
    finally:
        with app["db"]() as c:
            r = c.execute("SELECT extras FROM flows WHERE id = ?", (fid,)).fetchone()
            checks = extras_of({"extras": r["extras"] if r else None}).get("challenge") or {}
            chk = checks.get(key)
            if chk and chk.get("reply") == rid:
                chk = {**chk, "pending": False, "second_opinion": "rubber stamp" if rubber else "real critique"}
                if rubber:
                    chk.update(rubber=True, why=why)
                set_extra(c, fid, "challenge", {**checks, key: chk})


def after_done(app, c, fid):
    """When a flow finishes: a Deep Brief is saved to the notebook, and the claim check starts if it was asked for."""
    flow = get(c, fid)
    x = flow["extras"]
    if flow["kind"] == "deepbrief":
        text = deepbrief.final_text(c, flow)
        if text:
            now = time.time()
            nid = c.execute("INSERT INTO notes (project, kind, text, created) VALUES (?,?,?,?)",
                            (flow["project"], "note", f"# Deep Brief: {flow['question'][:120]}\n\n{text}"[:60000], now)).lastrowid
            c.execute("INSERT INTO notebook (project, section, text, source, created) VALUES (?,?,?,?,?)",
                      (flow["project"], "finding", deepbrief.summary_line(text), f"deep brief {fid}", now))
            set_extra(c, fid, "brief", {**(x.get("brief") or {}), "saved": nid})
            brain.after_new_material(c, flow["project"])
    if x.get("audit_on"):
        start_audit(app, fid)


def start_audit(app, fid, engine=None):
    app["flow_tasks"].add(t := asyncio.create_task(claimaudit.run(app, fid, engine)))
    t.add_done_callback(app["flow_tasks"].discard)


def add_steer(c, fid, text):
    """Hari's note mid-run ("Ask me mid-run"): every step sent after this follows it."""
    f = get(c, fid)
    text = " ".join(str(text or "").split())[:500]
    if not text:
        raise FlowError("Type what you want the team to know")
    if f["status"] not in ("review", "running"):
        raise FlowError("It has finished. Ask a new question instead.")
    steers = f["extras"].get("steers") or []
    if len(steers) >= STEERS_MAX:
        raise FlowError(f"That's the most notes one run can take ({STEERS_MAX}).")
    steers.append({"text": text, "at": f["step"], "time": time.time()})
    set_extra(c, fid, "steers", steers)
    return get(c, fid)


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
    if str(engine).startswith("member:"):
        with app["db"]() as c:
            m = brain.get_members(c, [int(engine.split(":")[1])])[0]
        if m["kind"] == "brain":                    # a subscription-brain teammate: ask its brain directly
            engine = m["target"]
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


# ---------------- after a flow: close it, run it again, keep it ----------------

def listing(c, project, archived=False):
    """A project's flows, newest first. Closed ones only when asked for."""
    rows = c.execute("SELECT * FROM flows WHERE project = ? AND COALESCE(archived, 0) = ? ORDER BY id DESC LIMIT 30", (project, 1 if archived else 0))
    return [row(c, r, full=False) for r in rows]


def archive(c, fid, on=True):
    """Close a finished flow (it leaves the list and Home; nothing is deleted). Tap again to bring it back."""
    f = get(c, fid)
    if on and f["status"] in ("review", "running"):
        raise FlowError("It's still going. Stop it first, or wait for it to finish.")
    c.execute("UPDATE flows SET archived=?, seen=1, updated=? WHERE id=?", (1 if on else 0, time.time(), f["id"]))
    return get(c, fid)


def rematch(c, fid):
    """The same question again as a new flow to check. A debate or grant check swaps who goes first."""
    f = get(c, fid)
    if f["kind"] == "custom":
        custom = [{"members": s["members"], "instruction": s["instruction"]} for s in f["steps"]]
        return create(c, f["project"], f["question"], "custom", None, custom, f["rules"], f.get("facts") or "")
    picks = {}
    first = f["steps"][0]["members"][0] if f["steps"] and f["steps"][0]["members"] else None
    if f["kind"] in ("debate", "grant") and len(f["steps"]) > 1:
        rival = f["steps"][1]["members"][0]
        if rival != first:
            picks = {"first": rival, "order": [rival, first]}
    elif first:
        picks = {"first": first}
    if f["kind"] == "personas":
        picks["personas"] = [s["persona"] for s in f["steps"] if s.get("persona")]
    x, steps = f["extras"], f["steps"]                  # keep the extras that were picked the first time
    picks["audit"] = bool(x.get("audit_on"))
    picks["vote"] = any(s.get("rank") for s in steps)
    if f["kind"] == "council" and len(steps) > 2:
        picks["chair"] = steps[2]["members"][0]
    if f["kind"] == "debate":
        picks["rounds"] = sum(1 for s in steps if s.get("role") == "challenge") or 1
        picks["min_flaws"] = next((s.get("min_flaws") for s in steps if s.get("min_flaws")), MIN_FLAWS)
    if f["kind"] == "deepbrief":
        picks["depth"] = sum(1 for s in steps if s.get("phase") == "research") or deepbrief.DEPTH
        picks["max_calls"] = x.get("budget") or deepbrief.BUDGET
    return create(c, f["project"], f["question"], f["kind"], picks, None, f["rules"], f.get("facts") or "")


def transcript(c, fid):
    """The whole flow as plain markdown: question, who said what in each step, and the summary."""
    f = get(c, fid)
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(f["created"] or time.time()))
    out = [f"# {f['kind_name']}: {f['question'][:120]}", "", f"Asked {when} in {f['project']}. Status: {f['status']}.", "", "## Question", "", f["question"], ""]
    if f.get("rules"):
        out += ["## Rules", "", f["rules"], ""]
    if (f.get("facts") or "").strip():
        out += ["## Facts block", "", f["facts"].strip(), ""]
    if f["digest"]:
        g = f["digest"]
        out += ["## In short", "", g.get("summary") or ""]
        for title, key in (("They agree", "agree"), ("They disagree", "disagree"), ("Still unknown", "unknown")):
            if g.get(key):
                out += ["", f"**{title}**"] + [f"- {x}" for x in g[key]]
        out.append("")
    if (f.get("brief") or {}).get("text"):
        out += ["## The brief", "", f["brief"]["text"], ""]
    v = f.get("vote")
    if v and v.get("order"):
        out += ["## The vote", "", v["why"], ""] + [f"{i}. {r['name']}: {r['points']} points ({r['score']:.0%}), approved by {r['approvals']}" for i, r in enumerate(v["order"], 1)]
        mr = v.get("minority")
        if mr:
            out += ["", f"**Strongest dissent:** {mr['voter']} put {mr['top_name']} first" + (f": {mr['reason']}" if mr.get("reason") else ".")]
        out.append("")
    if f.get("early_stop"):
        out += [f"_Stopped early: {f['early_stop']}_", ""]
    wc = f.get("what_changed")
    if wc and (wc["added"] or wc["dropped"]):
        out += ["## What changed in the first answer", ""] + [f"- Added: {s}" for s in wc["added"]] + [f"- Dropped: {s}" for s in wc["dropped"]] + [""]
    out += claimaudit.as_markdown(f.get("audit"))
    skipped = f.get("skipped") or {}
    for i, st in enumerate(f["steps"]):
        out += [f"## Step {i + 1}: {st['label']}", ""]
        if str(i) in skipped:
            out += [f"_Skipped: {skipped[str(i)]}_", ""]
        for r in [x for x in f["replies"] if x["step"] == i]:
            head = f"### {r['name']}" + (f" - {r['part']}" if r.get("part") else "") + (f" ({r['note']})" if r.get("note") else "")
            body = r["text"] if r["status"] in ("done", "redo") and r.get("text") else f"_No answer: {r.get('error') or r['status']}_"
            out += [head, "", body, ""]
    return "\n".join(out).strip() + "\n"


def export(c, fid):
    """Keep the flow in the project's notes (searchable, feeds the notebook) and its summary as a notebook finding."""
    f = get(c, fid)
    if f["status"] in ("review", "running"):
        raise FlowError("Export it once it has finished.")
    text = transcript(c, fid)
    now = time.time()
    nid = c.execute("INSERT INTO notes (project, kind, text, created) VALUES (?,?,?,?)", (f["project"], "note", text[:60000], now)).lastrowid
    if f["digest"] and f["digest"].get("summary"):
        c.execute("INSERT INTO notebook (project, section, text, source, created) VALUES (?,?,?,?,?)",
                  (f["project"], "finding", f["digest"]["summary"][:600], f"research flow {f['id']}", now))
    brain.after_new_material(c, f["project"])
    return nid


def load_facts(path):
    """Read a facts block from a text or markdown file on this Pi. Never a secrets file."""
    from pathlib import Path
    raw = str(path or "").strip().strip('"')
    if not raw:
        raise FlowError("Type the file's path")
    p = Path(raw).expanduser()
    low = p.name.lower()
    if p.suffix.lower() not in FACT_FILES:
        raise FlowError("Pick a .md or .txt file")
    if low.startswith(".env") or any(w in low for w in ("secret", "credential", "token", "password", "api key", "apikey")):
        raise FlowError("That looks like a secrets file, so it isn't read")
    if not p.is_file():
        raise FlowError("No file at that path on the Pi")
    if p.stat().st_size > FACTS_MAX * 4:
        raise FlowError("That file is too big for a facts block. Copy just the facts this answer needs.")
    text = p.read_text(encoding="utf-8", errors="replace").strip()
    if len(text) > FACTS_MAX:
        raise FlowError(f"That file has more than {FACTS_MAX} characters. Copy just the facts this answer needs.")
    return text
