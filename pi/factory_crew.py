# Pi Hub - Factory crews: any station can be any AI, and AIs can work together on one ticket.
#
# A crew member ("who") is one of:
#   agent:claude / agent:codex          Claude Code or Codex on the PC with real file access (the solo builder lane)
#   cli:claude / cli:codex / cli:gemini a subscription brain on the PC, no tools: it answers with text
#   tab:<profile>/<tab>                 a free web chat tab in Chrome (the same tabs Research teammates use)
#
# Models that answer with text use the patch lane: they get the ticket, "Done looks like" and the files they may
# change, and reply with whole files (FILE: path ... END FILE) or a unified diff. The PC (hub/factory_patch.py)
# writes it only inside the ticket's worktree and only to the allowed files. A reply in the wrong shape gets one
# "please resend in the format" retry. Afterwards the hub's own checks and a reviewer from a different AI run as usual.
#
# Modes (per repo, on the Factory page):
#   solo   one builder. Text models get the files Hari listed, or a planner picks them.
#   pair   A writes, B reviews it inline and suggests fixes, A applies them (2 rounds at most).
#   crew   a planner splits the ticket into 2-4 parts with their own files (no file in two parts), the parts go to
#          different members in parallel (each sees the whole plan so they agree on the seams), then an integrator
#          fixes the seams. If someone is out of usage or their tab isn't open, the next member stands in, and the
#          trail says "done by X instead of Y".
#
# Each part is locked to one member while they write it (pi/factory_flow.py): a member that's stuck past the lock's
# timeout is released and the next one stands in. When a check, a review note or a line comment names files, only the
# parts that own those files are written again (by whoever wrote them), then the integrator.

import asyncio
import json
import re
import time

import factory as F

MODES = ("solo", "pair", "crew")
DEFAULT = {"mode": "solo", "builder": "agent:claude", "members": [], "planner": "", "integrator": "", "reviewer": "auto"}
WHO = re.compile(r"agent:(claude|codex)|cli:(claude|codex|gemini)|tab:[^/\s]{1,60}/[^/\s]{1,60}")
DENY = re.compile(r"(^\.env|secret|token|credential|password|passwd|id_rsa|\.pem$|\.key$|\.db$|\.sqlite3?$|\.jsonl$)", re.I)
DENY_DIRS = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", "data", "datasets", "dist", "build", "brain", "backups", "models", "secrets"}
CLI_NAMES = {"claude": "Claude (subscription)", "codex": "Codex (subscription)", "gemini": "Gemini (subscription)"}
FORMAT = ("Reply with the complete new content of every file you change, in this exact shape and nothing else around it:\n\n"
          "FILE: relative/path/from/repo/root.ext\n```\n(the whole file)\n```\nEND FILE\n\n"
          "Repeat that for each file. Or reply with one unified diff (--- a/path, +++ b/path, @@ lines). "
          "Only change the files you were given. If nothing needs to change, reply with the words NO CHANGES.")


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS factory_crews (repo TEXT PRIMARY KEY, settings TEXT NOT NULL, updated REAL NOT NULL)")


# ---------------- who's who ----------------

def label(who):
    who = str(who or "")
    if who.startswith("agent:"):
        return {"claude": "Claude Code (on the PC)", "codex": "Codex (on the PC)"}.get(who[6:], who)
    if who.startswith("cli:"):
        return CLI_NAMES.get(who[4:], who)
    if who.startswith("tab:"):
        prof, _, tab = who[4:].partition("/")
        return f"{tab[:1].upper() + tab[1:]} chat tab ({prof})"
    return who


def family(who):
    w = str(who).lower()
    for fam, keys in (("claude", ("claude",)), ("gemini", ("gemini",)), ("openai", ("codex", "chatgpt", "gpt", "openai")), ("perplexity", ("perplexity",))):
        if any(k in w for k in keys):
            return fam
    return w


def clean_path(p):
    p = str(p or "").strip().strip("\"'`").replace("\\", "/")
    parts = [x for x in p.split("/") if x not in ("", ".")]
    if not p or p.startswith(("/", "~")) or re.match(r"^[A-Za-z]:", p) or not parts or ".." in parts:
        raise F.FactoryError(f"{p or 'An empty path'} isn't a path inside the repo")
    if any(x in DENY_DIRS for x in parts[:-1]) or any(DENY.search(x) for x in parts):
        raise F.FactoryError(f"{'/'.join(parts)} can't be on the list: secrets, .env files and data folders are never shown or changed")
    return "/".join(parts)


def clean_list(files):
    if isinstance(files, str):
        files = re.split(r"[\n,]+", files)
    out = []
    for f in files or []:
        if str(f).strip():
            p = clean_path(f)
            if p not in out:
                out.append(p)
    return out[:40]


def settings(c, repo):
    r = c.execute("SELECT settings FROM factory_crews WHERE repo=?", (repo,)).fetchone()
    return {**DEFAULT, **(json.loads(r["settings"]) if r else {})}


def save(c, repo, s):
    s = {**DEFAULT, **{k: v for k, v in (s or {}).items() if k in DEFAULT}}
    if s["mode"] not in MODES:
        raise F.FactoryError("Pick solo, pair or crew")
    s["members"] = [str(m) for m in (s["members"] or [])][:6]
    for w in [s["builder"]] + s["members"] + [x for x in (s["planner"], s["integrator"]) if x] + ([s["reviewer"]] if s["reviewer"] != "auto" else []):
        if not WHO.fullmatch(str(w)):
            raise F.FactoryError(f"{w} isn't a brain or chat tab the Factory knows")
    if any(m.startswith("agent:") for m in s["members"] + [s["planner"], s["integrator"]]):
        raise F.FactoryError("Crew members answer with text: pick chat tabs or subscription brains (Claude Code works as the solo builder)")
    if s["mode"] == "pair" and len(s["members"]) != 2:
        raise F.FactoryError("A pair is two members: the first writes, the second reviews")
    if s["mode"] == "crew" and len(s["members"]) < 2:
        raise F.FactoryError("A crew needs at least two members")
    c.execute("INSERT OR REPLACE INTO factory_crews (repo, settings, updated) VALUES (?,?,?)", (repo, json.dumps(s), time.time()))
    return s


def attach(c, tid, crew, files):
    """A ticket keeps the crew it was written with, so changing the settings later doesn't change it mid-build."""
    snap = crew if (crew["mode"] != "solo" or not crew["builder"].startswith("agent:")) else {}
    c.execute("UPDATE factory_tickets SET mode=?, crew=?, files=? WHERE id=?", (crew["mode"] if snap else "solo", json.dumps(snap), json.dumps(files), tid))
    if snap:
        who = ", ".join(label(m) for m in crew["members"]) if crew["mode"] != "solo" else label(crew["builder"])
        F.record(c, tid, "crew", f"{crew['mode'].title()} mode: {who}." + (f" Files it may change: {', '.join(files)}." if files else ""))


def set_files(c, tid, files):
    t = F.row(c, tid)
    if t["state"] not in ("queued", "needs_you", "failed"):
        raise F.FactoryError("The file list can be changed while it waits in line or waits for you")
    files = clean_list(files)
    c.execute("UPDATE factory_tickets SET files=?, updated=? WHERE id=?", (json.dumps(files), time.time(), tid))
    F.record(c, tid, "files", "You set the files it may change: " + (", ".join(files) or "none (a planner picks them)") + ".")
    return files


# ---------------- asking anyone: a brain on the PC or a chat tab through Chrome ----------------

async def open_tabs(app):
    try:
        st = await F.pc(app, "GET", "/api/state")
    except Exception:
        return set()
    return {f"{p}/{t['name']}" for p, tabs in (st.get("profiles") or {}).items() for t in tabs or [] if t.get("open", True)}


def out_reason(app, who, tabs, today=None):
    """Why this member can't take work right now, or None."""
    if who.startswith("cli:"):
        b = who[4:]
        skip = {**F.SKIP_UNTIL, **(app["cfg"].get("factory_skip_until") or {})}
        if skip.get(b) and (today or time.strftime("%Y-%m-%d")) < skip[b]:
            return f"out of usage until {skip[b]}"
        try:
            import brainhealth
            with app["db"]() as c:
                r = brainhealth.out(c, who)
            if r:
                return brainhealth.why(r)
        except Exception:
            pass
    if who.startswith("tab:") and who[4:] not in tabs:
        return "its tab isn't open"
    return None


async def ask(app, who, prompt):
    if who.startswith("cli:"):
        try:
            r = await F.pc(app, "POST", "/api/brains/ask", {"brain": who[4:], "prompt": prompt}, timeout=600)
        except Exception as e:
            try:
                import brainhealth
                with app["db"]() as c:
                    brainhealth.mark_bad(c, who, str(e))
            except Exception:
                pass
            raise
        text = (r.get("text") or "").strip()
        if not text:
            raise F.FactoryError(f"{label(who)} came back empty")
        return text
    if who.startswith("tab:"):
        async with app["factory_tab_locks"].setdefault(who, asyncio.Lock()):      # one question at a time per chat tab
            return await _ask_tab(app, who, prompt)
    raise F.FactoryError(f"{label(who)} can't answer with text")


async def _ask_tab(app, who, prompt):
    target = who[4:]
    sent = await F.pc(app, "POST", "/api/send", {"to": [target], "text": prompt, "confirm": False, "submit": True, "project": "Factory"}, timeout=120)
    r = next((x for x in sent.get("results", []) if x.get("to") == target), {})
    if not (r.get("ok") and r.get("watch")):
        raise F.FactoryError(f"{label(who)}: {r.get('error') or 'it was not sent'}")
    deadline = time.time() + float(app["cfg"].get("factory_tab_wait", 900))
    while time.time() < deadline:
        await asyncio.sleep(float(app["cfg"].get("factory_poll", 2)))
        st = await F.pc(app, "GET", "/api/state")
        w = next((x for x in st.get("watches", []) if x.get("id") == r["watch"]), None)
        if w and w.get("status") == "done" and w.get("reply"):
            return w["reply"]
        if w and w.get("status") in ("timeout", "error"):
            raise F.FactoryError(f"{label(who)} didn't finish a reply in time")
    raise F.FactoryError(f"{label(who)} didn't finish a reply in time")


async def ask_any(app, wanted, pool, prompt, tabs):
    """Ask `wanted`; if it's out or fails, the next member of the pool stands in. Returns (text, who did it, note)."""
    i = pool.index(wanted) if wanted in pool else -1
    order = [wanted] + [p for p in pool[i + 1:] + pool[:max(i, 0)] if p != wanted]     # the members after it first, then the rest
    tried = []
    for who in order:
        why = out_reason(app, who, tabs)
        if why:
            tried.append(f"{label(who)} {why}"); continue
        try:
            text = await ask(app, who, prompt)
        except Exception as e:
            tried.append(f"{label(who)}: {str(e)[:120]}"); continue
        note = f"done by {label(who)} instead of {label(wanted)} ({'; '.join(tried)})" if who != wanted else ""
        return text, who, note
    raise F.FactoryError("No one in the crew could do it: " + "; ".join(tried))


# ---------------- prompts ----------------

def ticket_text(t):
    return f"Ticket #{t['id']} in {t['repo']}: {t['title']}\n\nDone looks like:\n{t['done_looks']}"


def files_text(files):
    out = []
    for f in files:
        if f.get("new"):
            out.append(f"FILE: {f['path']}\n(this file doesn't exist yet: create it)\nEND FILE")
        elif f.get("binary"):
            out.append(f"FILE: {f['path']}\n(binary file: leave it alone)\nEND FILE")
        else:
            out.append(f"FILE: {f['path']}\n```\n{f['text']}\n```\nEND FILE" + ("\n(shortened: only the start is shown)" if f.get("cut") else ""))
    return "\n\n".join(out)


def plan_text(plan):
    return "\n".join(f"Part {i + 1}: {p['title']} (files: {', '.join(p['files'])}) - {p.get('interfaces') or ''}".rstrip(" -") for i, p in enumerate(plan["parts"]))


def write_prompt(t, files, part=None, plan=None, extra=None):
    lines = ["You are writing code for a software factory. You can't run anything; the hub will apply your reply, run the checks itself, and another AI will review it.", "",
             ticket_text(t), ""]
    if plan and part:
        lines += [f"The work is split between several AIs. The plan: {plan.get('summary') or ''}", plan_text(plan), "",
                  f"YOUR part is: {part['title']}. Only change these files: {', '.join(part['files'])}. Keep to the interfaces in the plan so the parts fit together.", ""]
    if extra:
        lines += [extra, ""]
    lines += ["The files you may change, as they are now:", files_text(files), "", FORMAT]
    return "\n".join(lines)


def plan_prompt(t, listing, allowed, lo, hi):
    lines = ["You are the planner in a software factory. Split this ticket into parts that different AIs can write at the same time.", "", ticket_text(t), "",
             f"Make {lo} to {hi} parts. Each part lists the files it may change. A file can be in only ONE part. Say in 'interfaces' what each part provides "
             "to the others (function names, arguments, file formats) so they fit together.",
             'Reply with JSON only: {"summary": "one line", "parts": [{"title": "...", "files": ["path"], "interfaces": "..."}]}']
    if allowed:
        lines += ["", "Only these files may be changed: " + ", ".join(allowed)]
    lines += ["", "Files in the repo (new files are fine too):", "\n".join(listing[:400])]
    return "\n".join(lines)


def check_plan(text, lo, hi, allowed):
    """The planner's split, checked: the right number of parts, safe paths, nothing off the list, no file claimed twice."""
    import brain
    obj = brain.parse_json(text) if text else None
    if not isinstance(obj, dict) or not isinstance(obj.get("parts"), list):
        raise F.FactoryError("it wasn't the JSON asked for")
    parts, owner = [], {}
    for i, p in enumerate(obj["parts"]):
        if not isinstance(p, dict):
            raise F.FactoryError(f"part {i + 1} isn't an object")
        files = clean_list(p.get("files") or [])
        if not files:
            raise F.FactoryError(f"part {i + 1} has no files")
        for f in files:
            if allowed and f not in allowed:
                raise F.FactoryError(f"part {i + 1} claims {f}, which isn't on the ticket's list")
            if f in owner:
                raise F.FactoryError(f"part {i + 1} and part {owner[f] + 1} both claim {f}; a file can be in only one part")
            owner[f] = i
        parts.append({"title": str(p.get("title") or f"Part {i + 1}")[:120], "files": files, "interfaces": str(p.get("interfaces") or "")[:600]})
    if not lo <= len(parts) <= hi:
        raise F.FactoryError(f"it made {len(parts)} parts; {lo} to {hi} were asked for")
    return {"summary": str(obj.get("summary") or "")[:300], "parts": parts}


def summary_of(text):
    head = re.split(r"^[ \t>*#`]*FILE:|^diff --git|^--- a/", text or "", maxsplit=1, flags=re.M)[0]
    return " ".join(head.split())[:300]


# ---------------- the stations ----------------

class Job:
    """One build: the ticket, its crew, the tabs open right now, and a lock so two replies never land at once."""
    def __init__(self, app, t, tabs):
        self.app, self.t, self.tabs, self.lock = app, t, tabs, asyncio.Lock()
        self.crew = json.loads(t["crew"] or "{}") or dict(DEFAULT)
        self.members = self.crew.get("members") or [self.crew.get("builder")]

    def note(self, kind, text):
        with self.app["db"]() as c:
            F.record(c, self.t["id"], kind, text)

    def save_parts(self, parts, plan=None):
        with self.app["db"]() as c:
            c.execute("UPDATE factory_tickets SET parts=?, plan=COALESCE(?, plan), updated=? WHERE id=?",
                      (json.dumps(parts), json.dumps(plan) if plan else None, time.time(), self.t["id"]))

    async def files(self, paths):
        return (await F.pc(self.app, "POST", F.where(self.t) + "read", {**F.ident(self.t), "paths": paths}))["files"]

    async def plan(self, lo, hi, planner):
        allowed = json.loads(self.t["files"] or "[]")
        listing = (await F.pc(self.app, "POST", F.where(self.t) + "files", F.ident(self.t)))["files"]
        prompt, why = plan_prompt(self.t, listing, allowed, lo, hi), ""
        for attempt in (1, 2):
            text, by, note = await ask_any(self.app, planner, self.members, prompt + (f"\n\nYour last plan was refused: {why}. Fix that." if why else ""), self.tabs)
            try:
                plan = check_plan(text, lo, hi, allowed)
            except F.FactoryError as e:
                why = str(e)
                self.note("plan", f"Plan by {label(by)} refused: {why}." + (" Asked once more." if attempt == 1 else ""))
                continue
            self.note("plan", f"Plan by {label(by)}{' (' + note + ')' if note else ''}: {len(plan['parts'])} part(s). {plan['summary']}".strip())
            return plan
        raise F.FactoryError(f"The planner's split didn't work: {why}")

    async def write(self, who, files, part=None, plan=None, extra=None, tag=""):
        """One member writes; the PC applies it inside the allowed files. One resend if the reply is in the wrong shape."""
        import factory_flow
        prompt = write_prompt(self.t, await self.files(files), part, plan, extra)
        text, by, note = await factory_flow.ask_locked(self.app, self.t, tag.strip(" :") or "Build", who, self.members, prompt, self.tabs)
        for attempt in (1, 2):
            async with self.lock:
                res = await F.pc(self.app, "POST", F.where(self.t) + "apply", {**F.ident(self.t), "allowed": files, "reply": text})
            bad = res.get("rejected") or ("it wasn't in the format asked for" + (f" ({res['why']})" if res.get("why") else "") if res.get("malformed") else "")
            if not bad:
                changed = res.get("changed") or []
                self.note("handoff", f"{tag}{label(by)}{' (' + note + ')' if note else ''} changed {', '.join(changed) or 'nothing'}.")
                return {"by": by, "note": note, "changed": changed, "summary": summary_of(text), "status": "done"}
            if attempt == 2:
                self.note("refused", f"{tag}{label(by)}'s reply was refused again: {bad}. Nothing from it was used.")
                return {"by": by, "note": note, "changed": [], "summary": "", "status": "failed", "why": bad}
            self.note("refused", f"{tag}{label(by)}'s reply was refused: {bad}. Asked to resend once.")
            text = await ask(self.app, by, (prompt + "\n\n" if by.startswith("cli:") else "") + f"Your reply couldn't be used: {bad}.\nOnly these files may be changed: {', '.join(files)}.\n\n{FORMAT}\n\nSend the whole answer again in that format.")
        return {}


async def build(app, t):
    """Run the text lane for one build round, then hand over to the hub's checks."""
    job = Job(app, t, await open_tabs(app))
    mode, crew = t["mode"] or "solo", job.crew
    feedback = json.loads(t["notes"] or "[]") if t["round"] > 1 else []
    extra = ("This is round %d. The last try wasn't accepted. Fix these:\n" % t["round"] + "\n".join(f"- {n}" for n in feedback)) if feedback else None
    parts = [p for p in json.loads(t["parts"] or "[]") if p.get("title") != "Integration"]
    allowed = json.loads(t["files"] or "[]")
    first = crew.get("builder") if mode == "solo" else job.members[0]

    if mode == "crew":
        if not parts:
            plan = await job.plan(2, 4, crew.get("planner") or job.members[0])
            parts = [{**p, "who": job.members[i % len(job.members)]} for i, p in enumerate(plan["parts"])]
            for i, p in enumerate(parts):
                job.note("handoff", f"Part {i + 1} \"{p['title']}\" ({', '.join(p['files'])}) goes to {label(p['who'])}.")
            job.save_parts(parts, plan)
        else:
            plan = json.loads(t["plan"] or "{}") or {"summary": "", "parts": parts}
        todo = [i for i, p in enumerate(parts) if p.get("status") not in ("done", "failed")]     # new parts, and parts routed back to their owner
        if todo:
            for i in todo:
                if parts[i].get("status") == "redo":                # the owner who wrote it last time gets it back
                    parts[i]["who"] = parts[i].get("by") or parts[i]["who"]
            done = await asyncio.gather(*[job.write(parts[i]["who"], parts[i]["files"], parts[i], plan, extra if parts[i].get("status") == "redo" else None, tag=f"Part {i + 1}: ")
                                          for i in todo], return_exceptions=True)
            for i, d in zip(todo, done):
                parts[i].pop("redo", None)
                parts[i].update(d if isinstance(d, dict) else {"status": "failed", "why": str(d)[:200]})
            job.save_parts(parts, plan)
            if not any(p.get("status") == "done" for p in parts):
                raise F.FactoryError("None of the parts came back usable")
            await F.pc(app, "POST", F.where(t) + "commit", {**F.ident(t), "message": f"Factory #{t['id']}: parts"})
        union = sorted({f for p in parts for f in p["files"]})
        integrator = crew.get("integrator") or job.members[0]
        d = await F.pc(app, "POST", F.where(t) + "diff", {**F.ident(t), "base": t["base_sha"]})
        who_did = "\n".join(f"- Part {i + 1} {p['title']}: by {label(p.get('by') or p['who'])}" + (" (it failed: " + p.get("why", "") + ")" if p.get("status") == "failed" else f". It said: {p.get('summary', '')}")
                            for i, p in enumerate(parts))
        job.note("handoff", f"All parts handed to {label(integrator)} to fit the seams together.")
        res = await job.write(integrator, union, None, None, "You are the integrator. Several AIs each wrote one part of this ticket:\n" + who_did + "\n\nThe plan:\n" + plan_text(plan)
                              + "\n\nThe change so far:\n" + d["diff"][:40_000] + ("\n\n" + extra if extra else "")
                              + "\n\nFix whatever doesn't fit together (names, arguments, imports, missing pieces) and finish anything a failed part left out.", tag="Integrator: ")
        parts_info = parts + [{"title": "Integration", "files": union, "who": integrator, **res}]
        job.save_parts(parts_info, plan)
        return await F.finish_build(app, t, res.get("summary", ""), who=f"The crew ({', '.join(sorted({label(p.get('by') or p['who']) for p in parts_info}))})")

    if not allowed:                                    # nobody listed the files: a planner (or the writer itself) picks them
        plan = await job.plan(1, 1, crew.get("planner") or first)
        allowed = plan["parts"][0]["files"]
        with app["db"]() as c:
            c.execute("UPDATE factory_tickets SET files=? WHERE id=?", (json.dumps(allowed), t["id"]))

    if mode == "pair":
        a, b = job.members[0], job.members[1]
        fixes, result, log = feedback, {}, []
        for rnd in (1, 2):
            note = ("Your partner reviewed your last version and asks for these fixes:\n" + "\n".join(f"- {x}" for x in fixes)) if fixes else extra
            result = await job.write(a, allowed, extra=note, tag=f"Pair round {rnd}: ")
            log.append({"title": f"Round {rnd}: writes", "files": allowed, "who": a, **result})
            if result.get("status") != "done":
                break
            await F.pc(app, "POST", F.where(t) + "commit", {**F.ident(t), "message": f"Factory #{t['id']}: pair round {rnd}"})
            d = await F.pc(app, "POST", F.where(t) + "diff", {**F.ident(t), "base": t["base_sha"]})
            text, by, why = await ask_any(app, b, [m for m in job.members if m != result["by"]] or job.members,
                                          "You are reviewing your partner's code inline, before the hub's checks. " + ticket_text(t) + "\n\nTheir change:\n" + d["diff"][:40_000]
                                          + '\n\nReply with JSON only: {"ok": true or false, "fixes": ["specific fix", ...]}. ok means it fully meets "Done looks like".', job.tabs)
            import brain
            v = brain.parse_json(text) or {}
            fixes = [str(x)[:300] for x in (v.get("fixes") or [])][:10] if isinstance(v, dict) else []
            ok = isinstance(v, dict) and v.get("ok") is True
            job.note("handoff", f"Pair round {rnd}: {label(by)}{' (' + why + ')' if why else ''} reviewed it: " + ("looks right." if ok else f"{len(fixes)} fix(es) for {label(result['by'])}."))
            log.append({"title": f"Round {rnd}: reviews", "files": [], "who": b, "by": by, "note": why, "status": "done", "summary": "; ".join(fixes)[:300] or "looks right"})
            job.save_parts(log)
            if ok or not fixes:
                break
        job.save_parts(log)
        return await F.finish_build(app, t, result.get("summary", ""), who=f"The pair ({label(a)} and {label(b)})")

    res = await job.write(first, allowed, extra=extra, tag="")          # solo, text lane
    job.save_parts([{"title": "Build", "files": allowed, "who": first, **res}])
    if res.get("status") != "done":
        raise F.FactoryError(f"{label(res.get('by') or first)}'s reply couldn't be used: {res.get('why', '')}")
    return await F.finish_build(app, t, res.get("summary", ""), who=label(res["by"]))


async def reviewer_order(app, t):
    """Reviewers for a text-lane ticket: never the same kind of AI as anyone who built it (Claude last, as an adversary)."""
    crew = json.loads(t["crew"] or "{}")
    builders = {family(p.get("by") or p.get("who") or "") for p in json.loads(t["parts"] or "[]")} or {family(crew.get("builder", ""))}
    tabs = await open_tabs(app)
    pref = [crew["reviewer"]] if crew.get("reviewer", "auto") != "auto" else []
    pool = pref + ["cli:codex", "cli:gemini"] + [m for m in crew.get("members", []) if m.startswith("tab:")] + sorted("tab:" + x for x in tabs)
    out = []
    for w in pool:
        if w not in out and family(w) not in builders and not out_reason(app, w, tabs):
            out.append(w)
    return out + ["cli:claude"]                         # last: a fresh Claude session, told to assume corners were cut


async def choices(app):
    """Everyone who could be on a crew right now, with why not if they can't."""
    tabs = await open_tabs(app)
    out = [{"who": "agent:claude", "label": label("agent:claude"), "kind": "agent"}, {"who": "agent:codex", "label": label("agent:codex"), "kind": "agent"}]
    out += [{"who": f"cli:{b}", "label": label(f"cli:{b}"), "kind": "brain"} for b in ("claude", "codex", "gemini")]
    out += [{"who": f"tab:{x}", "label": label(f"tab:{x}"), "kind": "tab"} for x in sorted(tabs)]
    for o in out:
        o["why_not"] = out_reason(app, o["who"], tabs) or ""
    return out
