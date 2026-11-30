# Research Hub - Deep Brief (flow kind "deepbrief"): a researched, cited brief written by the whole team.
# Written from scratch for Pi Hub. The shape follows public ideas (STORM's viewpoints and outline-first writing,
# gpt-researcher's planner and writers, deep-research's capped follow-up loop); no code or prompts were copied.
#
#   1. The lead proposes 3-4 viewpoints on the question.
#   2. Each teammate takes viewpoints and writes the questions someone with that view would ask.
#   3. Research round 1: the questions are shared out and answered in parallel, each answer ending with
#      "Learnings" and "Follow-up questions".
#   4. Follow-up rounds (depth, default 2 rounds in all): the follow-up questions, fewer each round, answered again.
#   5. The lead writes an outline and hands out the sections; the writers write them in parallel, tagging every fact
#      with the note it came from ([S2], or [F] for your facts block); the lead puts the brief together.
#
# Every teammate turn is one AI call. The run has a hard budget (default 12 calls, shown before Go): optional rounds
# are skipped or trimmed so the outline, the sections and the final brief always fit, and nothing is ever sent past
# the budget. Stop works as in every flow, and Hari can add a steer between rounds ("Ask me mid-run").
# The finished brief, with its list of sources, is saved to the project's notes and notebook.

import math
import re

BUDGET = 12
BUDGET_MIN, BUDGET_MAX = 5, 24
DEPTH = 2
BREADTH = 6                     # questions in research round 1; each later round gets half as many
NOTE_MAX = 3000                 # each research note is cut to this many characters when it is passed on

PERSPECTIVES = ("You lead a research team writing a short brief on the question below. Propose 3 or 4 different viewpoints "
                "to look at it from (for example a student, a scientist, a skeptic, a parent, someone who pays for it), so the "
                "brief isn't one-sided. Reply with the list only, one numbered line each:\n1. <viewpoint>: <what it cares about, one line>")
QUESTIONS = ("You are helping research the question below from the viewpoint or viewpoints you are given. Write up to 3 sharp "
             "questions for each viewpoint: what someone with that view would need answered. Reply with the questions only, "
             "one numbered line each.")
RESEARCH = ("You are a researcher on a team writing a brief. Answer each question you are given, plainly and accurately, naming "
            "sources where you can (a study, a website, an organisation). Write 'unknown' rather than guess. Reply in this shape:\n"
            "## Answers\n<each question in bold, then its answer>\n## Learnings\n- <the 2 to 4 most important things you found>\n"
            "## Follow-up questions\n- <up to 2 questions worth digging into next, or None>")
OUTLINE = ("You lead a team writing a brief on the question below. The viewpoints and the team's research notes are below; each "
           "note has a tag like [S1]. Write an outline of 2 to 4 sections that answers the question, and give each section to a "
           "teammate. Reply with the outline only, one numbered line each, in this shape:\n"
           "1. <section title>: <what it covers> -> <teammate name>\nUse only these names: {names}.")
SECTION = ("You are writing your part of a team brief. The outline and the research notes are below. Write only your section or "
           "sections, with a heading each, in plain words a high-school student can follow. After every fact put the tag of the "
           "note it came from, like [S2], or [F] for the facts block. Use only what the notes or facts say; where something is "
           "missing write 'not found yet' instead of guessing.")
ASSEMBLE = ("You lead the team. Put the sections below together into one brief that answers the question: a 3-sentence summary "
            "at the top, then the sections with their headings, then 'Open questions'. Keep every tag like [S2] or [F] exactly "
            "where it is. Don't add tags that aren't there and don't add facts of your own.")


def clamp_budget(n):
    try:
        return max(BUDGET_MIN, min(BUDGET_MAX, int(n)))
    except (TypeError, ValueError):
        return BUDGET


def clamp_depth(n):
    try:
        return max(1, min(3, int(n)))
    except (TypeError, ValueError):
        return DEPTH


def build(chosen, lead, names, depth=DEPTH):
    """The steps of a Deep Brief: the research rounds are fixed up front; what each teammate gets is decided as it runs."""
    steps = [{"members": [lead], "instruction": PERSPECTIVES, "label": "Picks 3-4 viewpoints", "phase": "perspectives"},
             {"members": chosen, "instruction": QUESTIONS, "label": "Asks questions for each viewpoint", "phase": "questions"}]
    for r in range(1, depth + 1):
        steps.append({"members": chosen, "instruction": RESEARCH, "label": "Research round 1" if r == 1 else f"Follow-up round {r}",
                      "phase": "research", "round": r})
    return steps + [{"members": [lead], "instruction": OUTLINE.format(names=names), "label": "Writes the outline", "phase": "outline"},
                    {"members": chosen, "instruction": SECTION, "label": "Writes the sections", "phase": "sections"},
                    {"members": [lead], "instruction": ASSEMBLE, "label": "Puts the brief together", "phase": "assemble"}]


def estimate(mates, depth, budget):
    """The most AI calls the run can make, shown before Go."""
    m = max(1, mates)
    planned = 1 + m + m * depth + 1 + min(m, 4) + 1
    return min(planned, budget)


def _phase(flow, name):
    return [i for i, s in enumerate(flow["steps"]) if s.get("phase") == name]


def used(c, flow):
    return c.execute("SELECT COUNT(*) FROM flow_replies WHERE flow_id = ? AND step >= 0", (flow["id"],)).fetchone()[0]


def budget(flow):
    return clamp_budget(((flow.get("extras") or {}).get("budget")) or BUDGET)


def reserve_after(flow, idx):
    """Calls that must stay free for the steps that always run (outline, sections, final brief) after this one."""
    return sum(1 for i, s in enumerate(flow["steps"]) if i > idx and s.get("phase") in ("outline", "sections", "assemble"))


def room(c, flow, idx):
    return budget(flow) - used(c, flow) - reserve_after(flow, idx)


def _done(c, flow, idx):
    return [dict(r) for r in c.execute("SELECT member_id, name, text FROM flow_replies WHERE flow_id = ? AND step = ? AND status = 'done' ORDER BY id", (flow["id"], idx))]


def _lines(text):
    out = []
    for ln in (text or "").splitlines():
        m = re.match(r"\s*(?:\d+[.)]|[-*•])\s+(.+)", ln)
        if m:
            s = m.group(1).strip().strip("*").strip()
            if len(s) > 3 and not re.fullmatch(r"(?i)none\.?", s):
                out.append(s[:300])
    return out


def _unique(items, cap):
    seen, out = set(), []
    for x in items:
        k = re.sub(r"\W+", " ", x.lower()).strip()
        if k and k not in seen:
            seen.add(k)
            out.append(x)
    return out[:cap]


def perspectives(c, flow):
    first = _phase(flow, "perspectives")
    got = _done(c, flow, first[0]) if first else []
    return _unique(_lines(got[0]["text"]) if got else [], 4) or [flow["question"]]


def _section(text, name):
    m = re.search(r"^#+\s*" + name + r"\s*:?\s*$(.*?)(?=^#+\s|\Z)", text or "", re.I | re.M | re.S)
    return m.group(1) if m else ""


def questions_for(c, flow, idx):
    """The questions a research round answers: round 1 from the question step, later rounds from the follow-ups."""
    rnd = flow["steps"][idx].get("round", 1)
    cap = max(1, math.ceil(BREADTH / (2 ** (rnd - 1))))
    if rnd == 1:
        q = [x for i in _phase(flow, "questions") for r in _done(c, flow, i) for x in _lines(r["text"])]
        return _unique(q, cap) or perspectives(c, flow)[:cap]
    prev = idx - 1
    asked = {re.sub(r"\W+", " ", x.lower()).strip() for i in _phase(flow, "research") if i < idx for x in (((flow.get("extras") or {}).get("brief") or {}).get("rounds") or {}).get(str(flow["steps"][i].get("round")), [])}
    follow = [x for r in _done(c, flow, prev) for x in _lines(_section(r["text"], r"follow[- ]?up questions?"))]
    return _unique([x for x in follow if re.sub(r"\W+", " ", x.lower()).strip() not in asked], cap)


def skip_reason(c, flow, idx):
    """Why a step is skipped, or None to run it."""
    st = flow["steps"][idx]
    phase = st.get("phase")
    if phase in ("questions", "research"):
        if phase == "research" and st.get("round", 1) > 1 and not questions_for(c, flow, idx):
            return "No follow-up questions came up, so this round was skipped."
        if room(c, flow, idx) < 1:
            return f"Skipped to stay inside the budget of {budget(flow)} AI calls."
    return None


def sources(c, flow):
    """The research notes, tagged S1, S2... in the order they came in: [{"id", "name", "round", "text"}]."""
    out = []
    for i in _phase(flow, "research"):
        for r in _done(c, flow, i):
            rnd = flow["steps"][i].get("round", 1)
            out.append({"id": f"S{len(out) + 1}", "name": f"{r['name']}, research round {rnd}", "round": rnd, "text": r["text"]})
    return out


def _notes(c, flow):
    notes = sources(c, flow)
    if not notes:
        return "(No research notes came back. Use only the facts block, or write 'not found yet'.)"
    return "\n\n".join(f"[{s['id']}] {s['name']}\n{s['text'][:NOTE_MAX]}" for s in notes)


def _key(c, flow):
    lines = [f"- [{s['id']}] {s['name']}" for s in sources(c, flow)]
    if (flow.get("facts") or "").strip():
        lines.append("- [F] your facts block")
    return lines


def texts(c, flow, idx, members, limit):
    """{member id: (text, label)} for one Deep Brief step, never more than `limit` teammates; plus what to save."""
    import flows
    st = flow["steps"][idx]
    phase = st.get("phase")
    members = members[:max(0, limit)]
    views = perspectives(c, flow) if phase != "perspectives" else []
    viewlist = "\n".join(f"{n}. {v}" for n, v in enumerate(views, 1))
    per, save = {}, {}
    if phase == "perspectives":
        per = {m["id"]: (flow["question"], None) for m in members[:1]}
    elif phase == "questions":
        save["perspectives"] = views
        for n, m in enumerate(members):
            mine = [v for i, v in enumerate(views) if i % len(members) == n]
            if mine:
                per[m["id"]] = (f"The question: {flow['question']}\n\nYour viewpoint{'s' if len(mine) > 1 else ''}:\n" + "\n".join(f"- {v}" for v in mine),
                                f"Viewpoints: {'; '.join(mine)}"[:300])
    elif phase == "research":
        qs = questions_for(c, flow, idx)
        save["round"] = (str(st.get("round", 1)), qs)
        shift = 1 if len(members) > 1 else 0          # a question goes to someone other than the one who asked it, where possible
        for n, m in enumerate(members):
            mine = [(i + 1, q) for i, q in enumerate(qs) if (i + shift) % len(members) == n]
            if mine:
                per[m["id"]] = (f"The question we are researching: {flow['question']}\n\nThe viewpoints:\n{viewlist}\n\nYour questions:\n" + "\n".join(f"{i}. {q}" for i, q in mine),
                                ("Questions " + ", ".join(str(i) for i, _ in mine))[:300])
    elif phase == "outline":
        per = {m["id"]: (f"The viewpoints:\n{viewlist}\n\nThe research notes:\n{_notes(c, flow)}", None) for m in members[:1]}
    elif phase == "sections":
        outline = next((r["text"] for i in _phase(flow, "outline") for r in _done(c, flow, i)), "")
        parts = flows.parse_plan(outline, members) or [("The whole brief, all sections", members[0])] if members else []
        save["sections"] = [{"n": n, "part": p, "name": m["name"]} for n, (p, m) in enumerate(parts, 1)]
        for m in members:
            mine = [(n, p) for n, (p, who) in enumerate(parts, 1) if who["id"] == m["id"]]
            if mine:
                per[m["id"]] = (f"The outline:\n{outline}\n\nThe research notes:\n{_notes(c, flow)}\n\nYour section{'s' if len(mine) > 1 else ''}:\n" + "\n".join(f"{n}. {p}" for n, p in mine),
                                ("Section " + ", ".join(str(n) for n, _ in mine) + ": " + "; ".join(p for _, p in mine))[:300])
    elif phase == "assemble":
        sec = next((i for i in _phase(flow, "sections")), None)
        written = c.execute("SELECT name, part, text FROM flow_replies WHERE flow_id = ? AND step = ? AND status = 'done' ORDER BY id", (flow["id"], sec)).fetchall() if sec is not None else []
        outline = next((r["text"] for i in _phase(flow, "outline") for r in _done(c, flow, i)), "")
        body = "\n\n".join(f"--- {r['part'] or 'Section'} (by {r['name']}) ---\n{r['text']}" for r in written) or _notes(c, flow)
        per = {m["id"]: (f"The outline:\n{outline}\n\nThe sections:\n{body}\n\nThe tags mean:\n" + "\n".join(_key(c, flow)), None) for m in members[:1]}
    return per, save


def final_text(c, flow):
    """The finished brief with its list of sources, or '' before it is written."""
    last = _phase(flow, "assemble")
    got = _done(c, flow, last[0]) if last else []
    if not got:
        return ""
    key = _key(c, flow)
    return got[0]["text"].strip() + ("\n\n## Sources\n" + "\n".join(key) if key else "")


def summary_line(text):
    """The first real paragraph of the brief, for the notebook."""
    for para in re.split(r"\n\s*\n", text or ""):
        p = " ".join(x for x in para.splitlines() if not x.strip().startswith("#")).strip()
        if len(p) > 40:
            return p[:600]
    return (text or "").strip()[:600]
