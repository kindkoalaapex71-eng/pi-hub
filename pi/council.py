# Research Hub - the Council flow (kind "council") and the vote at the end of "Everyone answers".
# Written from scratch for Pi Hub (the idea of anonymous peer ranking comes from public "LLM council" projects;
# no code was copied).
#
#   1. Everyone answers on their own.
#   2. Each teammate ranks the OTHER answers. They are relabelled Answer A, B, C, in a different shuffled order for
#      every ranker, cut to the same length so a long answer doesn't win just for being long. Each gives reasons.
#   3. (Council only) the chairman sees every answer with its author, every ranking and the vote count
#      (voting.py), and writes the final answer.
#
# The label-to-author map for every ranker is saved on the flow (extras["council"]["maps"]) so the ballots can be
# read back and the chairman can see who wrote what.

import random
import re

import voting

SHOWN_MAX = 2500     # each answer is cut to this many characters before ranking: length must not win
LABELS = "ABCDEFGH"

RANK = ("Below are answers from other AIs to the question, labelled Answer A, Answer B and so on. You don't know who wrote "
        "which. Rank them from best to worst on accuracy, evidence and usefulness. Don't reward length: a short correct "
        "answer beats a long padded one. Reply in exactly this shape:\n"
        "RANKING: <letters, best first, e.g. B > A > C>\n"
        "APPROVE: <letters of every answer you would be happy to rely on, or NONE>\n"
        "WHY:\n<letter>: <one line reason>\n(one WHY line for each answer)")
CHAIR = ("You chair a council of AIs. Each answered the question on its own, then ranked the others' answers without "
         "knowing who wrote them. Below are every answer with who wrote it, each ranking with its reasons, and the vote "
         "count. Write the final answer: build on what ranked best, fix what the rankers flagged, take the strongest "
         "dissent seriously, and say plainly where the council did not agree.")


def _clip(text, n=SHOWN_MAX):
    text = (text or "").strip()
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + " [cut here: answers are shown at the same length]"


def answers(c, flow, step=0):
    """The finished answers of the answering step: [{member_id, name, text}] in the order they came in."""
    return [dict(r) for r in c.execute("SELECT member_id, name, text FROM flow_replies WHERE flow_id = ? AND step = ? AND status = 'done' ORDER BY id",
                                       (flow["id"], step))]


def rank_texts(c, flow, idx, members):
    """{member id: (text, label)} for a ranking step, and the label maps {ranker id: {"A": author id}}."""
    got = answers(c, flow, idx - 1)
    per, maps = {}, {}
    for m in members:
        others = [a for a in got if a["member_id"] != m["id"]]
        if not others:
            continue
        rng = random.Random(f"{flow['id']}:{m['id']}:{len(others)}")      # a different order for each ranker, same on a rerun
        rng.shuffle(others)
        others = others[:len(LABELS)]
        maps[str(m["id"])] = {LABELS[i]: a["member_id"] for i, a in enumerate(others)}
        body = "\n\n".join(f"--- Answer {LABELS[i]} ---\n{_clip(a['text'])}" for i, a in enumerate(others))
        per[m["id"]] = (f"The question was: {flow['question']}\n\n{body}", f"Ranks {len(others)} answer{'s' if len(others) != 1 else ''}")
    return per, maps


def parse_ballot(text, labels):
    """RANKING / APPROVE / WHY lines from a ranker's reply, in letters. Lenient: falls back to the order the
    answers are first mentioned in."""
    text = text or ""
    labels = list(labels)
    letters = lambda s: [x for x in dict.fromkeys(re.findall(r"\b([A-H])\b", s.upper())) if x in labels]
    m = re.search(r"^\W*RANKING\W*:?\s*(.+)$", text, re.I | re.M)
    ranking = letters(re.sub(r"(?i)\banswer\b", " ", m.group(1))) if m else []
    if not ranking:
        found = []
        for hit in re.finditer(r"\bAnswer\s+([A-H])\b", text):
            if hit.group(1) in labels and hit.group(1) not in found:
                found.append(hit.group(1))
        ranking = found
    a = re.search(r"^\W*APPROVE\W*:?\s*(.+)$", text, re.I | re.M)
    if a:
        approve = [] if re.search(r"\bnone\b", a.group(1), re.I) else letters(re.sub(r"(?i)\banswer\b", " ", a.group(1)))
    else:
        approve = ranking[:max(1, len(ranking) // 2)] if ranking else []
    reasons = {}
    for hit in re.finditer(r"^\s*[-*•]?\s*(?:Answer\s+)?([A-H])\s*[:)\-–—]\s*(.+)$", text, re.M):
        if hit.group(1) in labels and hit.group(1) not in reasons:
            reasons[hit.group(1)] = hit.group(2).strip()[:400]
    return {"ranking": ranking, "approve": approve, "reasons": reasons}


def ballots(c, flow, reps=None):
    """Every ranking reply turned into a ballot over authors (member ids as strings)."""
    maps = ((flow.get("extras") or {}).get("council") or {}).get("maps") or {}
    idx = next((i for i, s in enumerate(flow["steps"]) if s.get("rank")), None)
    if idx is None:
        return [], idx
    if reps is None:
        reps = [dict(r) for r in c.execute("SELECT * FROM flow_replies WHERE flow_id = ? AND step = ?", (flow["id"], idx))]
    out = []
    for r in reps:
        if r["step"] != idx or r["status"] != "done":
            continue
        mp = maps.get(str(r["member_id"]))
        if not mp:
            continue
        b = parse_ballot(r["text"], mp.keys())
        to = lambda xs: [str(mp[x]) for x in xs if x in mp]
        out.append({"voter": r["name"], "voter_id": r["member_id"], "own": str(r["member_id"]), "ranking": to(b["ranking"]),
                    "approve": to(b["approve"]), "reasons": {str(mp[k]): v for k, v in b["reasons"].items() if k in mp}})
    return out, idx


def vote(c, flow, reps=None):
    """The aggregate ranking for the flow page, in teammates' names; None before any ranking is in."""
    bs, idx = ballots(c, flow, reps)
    if idx is None:
        return None
    authors = answers(c, flow, idx - 1)
    if not authors:
        return None
    names = {str(a["member_id"]): a["name"] for a in authors}
    res = voting.tally(bs, list(names))
    nm = lambda k: names.get(k, "?")
    res["order"] = [{**r, "name": nm(r["candidate"])} for r in res["order"]]
    res["winner_name"] = nm(res["winner"]) if res["winner"] else None
    res["approval_winner_name"] = nm(res["approval_winner"]) if res.get("approval_winner") else None
    if res["minority"]:
        res["minority"]["top_name"] = nm(res["minority"]["top"])
        res["minority"]["ranking_names"] = [nm(x) for x in res["minority"]["ranking"]]
    res["ballot_list"] = [{"voter": b["voter"], "ranking": [nm(x) for x in b["ranking"]], "approve": [nm(x) for x in b["approve"]],
                           "reasons": {nm(k): v for k, v in b["reasons"].items()}} for b in bs]
    res["waiting"] = not bs
    return res


def chair_text(c, flow):
    """What the chairman reads: the answers with their authors, each ranking with reasons, and the count."""
    v = vote(c, flow) or {}
    idx = next((i for i, s in enumerate(flow["steps"]) if s.get("rank")), 1)
    out = ["THE ANSWERS (now with who wrote them):"]
    for a in answers(c, flow, idx - 1):
        out.append(f"\n--- {a['name']} ---\n{_clip(a['text'], 6000)}")
    out.append("\nTHE RANKINGS (each ranker saw the others' answers as A, B, C, in its own shuffled order):")
    for b in v.get("ballot_list") or []:
        out.append(f"\n{b['voter']} ranked: {' > '.join(b['ranking']) or '(no usable ranking)'}; would rely on: {', '.join(b['approve']) or 'none'}")
        out += [f"  {k}: {r}" for k, r in b["reasons"].items()]
    if v.get("order"):
        out.append("\nTHE COUNT (Borda points, approvals):")
        out += [f"{i}. {r['name']}: {r['points']} points ({r['score']:.0%}), approved by {r['approvals']}" for i, r in enumerate(v["order"], 1)]
        out.append(v.get("why") or "")
        mr = v.get("minority")
        if mr:
            out.append(f"Strongest dissent: {mr['voter']} put {mr['top_name']} first" + (f" because: {mr['reason']}" if mr.get("reason") else "."))
    return "\n".join(out)
