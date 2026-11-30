# Research Hub - the claim-to-source audit: an optional last step for any flow, and always on for the Grant check.
# Written from scratch for Pi Hub (the idea of a claim/source/quote checklist comes from public research-checking
# tools; no code or prompts were copied).
#
# A brain lists the factual claims in the flow's final answer and marks each one:
#   supported     with the exact sentence it rests on, copied from the sources
#   unsupported   nothing in the sources says it
#   contradicted  a source says the opposite (with that sentence)
# The sources are only what the flow was given: your facts block and the team's earlier replies (for the Grant
# check, the facts block alone: drafts are not evidence). It never invents a source: every quote is checked here,
# in code, against the real source text, and a "supported" claim whose quote isn't really there becomes unsupported.

import re
import time

import ideas

MAX_CLAIMS = 15
SOURCE_MAX = 6000          # each source is cut to this many characters for the checker
VERDICTS = ("supported", "unsupported", "contradicted")

PROMPT = ("You check a final answer against its sources. List the factual claims the final answer makes (numbers, names, "
          "dates, causes, outcomes; skip opinions and TODO markers), at most " + str(MAX_CLAIMS) + ". For each, look ONLY in the "
          "SOURCES. Reply with JSON only, in this shape: "
          '{"claims":[{"claim":"the claim in a short sentence","verdict":"supported|unsupported|contradicted",'
          '"quote":"the exact sentence from the sources, copied word for word, or empty","source":"the source label"}]} '
          "supported = a source says it (give its sentence). contradicted = a source says otherwise (give that sentence). "
          "unsupported = no source says it (leave quote empty). Never write a quote that is not in the sources word for word.")


def _norm(s):
    s = (s or "").lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"[*_`>#]", " ", s)
    return " ".join(re.sub(r"[^\w%$.,'\-/ ]", " ", s).split()).strip(" .,")


def final_and_sources(c, flow):
    """(the final answer text, [(label, text)] of sources) for a finished flow."""
    import deepbrief
    steps, fid = flow["steps"], flow["id"]
    reps = [dict(r) for r in c.execute("SELECT step, name, text FROM flow_replies WHERE flow_id = ? AND step >= 0 AND status = 'done' ORDER BY step, id", (fid,))]
    kind = flow["kind"]
    if kind == "grant":
        final_step = 2 if len(steps) > 2 else len(steps) - 1          # the drafter's fixed draft, not the funder's verdict
    else:
        final_step = max([r["step"] for r in reps if not steps[r["step"]].get("rank")] or [0])     # a vote is not an answer
    final = "\n\n".join(r["text"] for r in reps if r["step"] == final_step)
    if kind == "deepbrief":
        final = deepbrief.final_text(c, flow) or final
    sources = []
    if (flow.get("facts") or "").strip():
        sources.append(("Facts block", flow["facts"].strip()))
    if kind == "deepbrief":
        sources += [(f"[{s['id']}] {s['name']}", s["text"]) for s in deepbrief.sources(c, flow)]
    elif kind != "grant":
        for r in reps:
            if r["step"] != final_step and not steps[r["step"]].get("rank"):
                sources.append((f"{r['name']} ({steps[r['step']]['label']})", r["text"]))
    return final, sources


def verify(claims, sources):
    """Check every quote against the real sources. A quote that isn't there doesn't count: the claim becomes
    unsupported. The source label is taken from where the quote really is, never from the checker."""
    normed = [(label, _norm(text)) for label, text in sources]
    out = []
    for cl in claims or []:
        if not isinstance(cl, dict):
            continue
        claim = " ".join(str(cl.get("claim") or "").split())[:400]
        if not claim or re.fullmatch(r"(?i)todo.*", claim):
            continue
        verdict = str(cl.get("verdict") or "").strip().lower()
        verdict = verdict if verdict in VERDICTS else "unsupported"
        quote = " ".join(str(cl.get("quote") or "").split())[:600]
        q = _norm(quote)
        where = next((label for label, text in normed if q and len(q) >= 8 and q in text), None)
        note = ""
        if verdict in ("supported", "contradicted") and not where:
            note = "The checker's quote isn't in the sources, so this doesn't count as backed." if quote else "No quote was given, so this doesn't count as backed."
            verdict, quote = "unsupported", ""
        elif verdict == "unsupported":
            quote, where = "", None
        out.append({"claim": claim, "verdict": verdict, "quote": quote if where else "", "source": where or "", "note": note})
    return out[:MAX_CLAIMS]


def todos(text):
    return list(dict.fromkeys(m.strip() for m in re.findall(r"TODO\(([^)]{0,200})\)", text or "")))[:20]


def summary(claims):
    n = {v: sum(1 for x in claims if x["verdict"] == v) for v in VERDICTS}
    return {**n, "total": len(claims)}


def _save(app, fid, value):
    import flows
    with app["db"]() as c:
        flows.set_extra(c, fid, "audit", value)


async def run(app, fid, engine=None):
    """Audit a finished flow's final answer. Tries the chosen brain, then the Pi's own model. Saves the checklist on the flow."""
    import flows
    with app["db"]() as c:
        flow = flows.get(c, fid)
        engine = engine or flows.default_engine(c, flow["project"])
        final, sources = final_and_sources(c, flow)
        flows.set_extra(c, fid, "audit", {"state": "working", "started": time.time()})
    if str(engine).startswith("member:"):
        engine = "cli:claude"
    if not final.strip():
        return _save(app, fid, {"state": "failed", "error": "There is no final answer to check."})
    found = todos(final)
    block = "\n\n".join(f"<<<SOURCE: {label}\n{text[:SOURCE_MAX]}\nSOURCE>>>" for label, text in sources) or "(no sources: nothing was provided)"
    result, by, problem = None, "", ""
    for eng in dict.fromkeys([engine, "local"]):
        try:
            out = await ideas.think(app, app["cfg"], eng, PROMPT, f"Question: {flow['question']}\n\nFINAL ANSWER:\n{final[:9000]}\n\nSOURCES:\n{block}")
            if out is None:
                problem = problem or "The model on this Pi isn't running"
                continue
            if not isinstance(out.get("claims"), list):
                raise ValueError("it didn't list any claims")
            result, by = verify(out["claims"], sources), ideas.WHO.get(eng, "A brain")
            break
        except Exception as e:
            problem = str(e)[:240]
    if result is None:
        return _save(app, fid, {"state": "failed", "error": f"The claim check didn't work: {problem}".strip(), "todos": found})
    _save(app, fid, {"state": "done", "by": by, "claims": result, "counts": summary(result), "todos": found,
                     "sources": [label for label, _ in sources], "done": time.time()})


def as_markdown(audit):
    if not audit or audit.get("state") != "done":
        return []
    mark = {"supported": "[x] supported", "unsupported": "[ ] UNSUPPORTED", "contradicted": "[!] CONTRADICTED"}
    out = ["## Claim check", ""]
    for x in audit.get("claims") or []:
        out.append(f"- {mark[x['verdict']]}: {x['claim']}" + (f"\n  > \"{x['quote']}\" ({x['source']})" if x.get("quote") else "") + (f"\n  ({x['note']})" if x.get("note") else ""))
    if audit.get("todos"):
        out += ["", "**TODOs Hari must fill in:**"] + [f"- TODO({t})" for t in audit["todos"]]
    return out + [""]

