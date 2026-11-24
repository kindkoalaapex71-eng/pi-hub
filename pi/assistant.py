# The assistant: one conversation that knows what is saved on this Pi and can do things on the hub.
#
# - The brain is a setting. Anything that speaks the OpenAI chat format works: Inkling 2 Mini (online with a key, or on a
#   computer you own), Ollama, llama-server, or the small model already on this Pi (the fallback when nothing is set).
# - It only runs when you ask it something. Nothing here calls the brain by itself, so an online brain can't spend
#   money in the background. The rundown is plain rules, no brain.
# - Things that change the hub (a new deadline, a new project, filing an inbox item) are shown first and only happen
#   when you tap. Notes and "remember this" are saved straight away and can be deleted.
# - An online brain never gets the Kind Koalas office's notes.

import datetime
import ipaddress
import json
import re
import time
from urllib.parse import urlsplit

from aiohttp import ClientTimeout

import extras
import nextup
import pages
import planner
import sites
import study

PRESETS = {
    "inkling": {"name": "Inkling 2 Mini (online)", "url": "https://openrouter.ai/api", "model": "thinkingmachines/inkling-2-mini"},
}
ASK_FIRST = {"add_deadline", "create_project", "file_inbox"}          # shown to you before they happen
OFFICE_NOTE = "Notes from the Kind Koalas office were left out, because this brain is online."


class AssistantError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS assistant_memory (id INTEGER PRIMARY KEY, text TEXT, project TEXT DEFAULT '', created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS assistant_actions (id INTEGER PRIMARY KEY, tool TEXT, args TEXT, label TEXT, project TEXT, status TEXT DEFAULT 'new', created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS assistant_log (id INTEGER PRIMARY KEY, ts REAL, brain TEXT, tokens_in INTEGER DEFAULT 0, tokens_out INTEGER DEFAULT 0)")


# ---------------- which brain ----------------

def is_local(url):
    """True when the address is this machine or a computer on your own network (so nothing leaves your things)."""
    host = (urlsplit(url if "//" in url else "//" + url).hostname or "").lower()
    if host in ("localhost", "") or host.endswith((".local", ".lan", ".ts.net")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip in ipaddress.ip_network("100.64.0.0/10")       # the last one is Tailscale


def brain_cfg(cfg):
    url = (cfg.get("assistant_url") or "").strip()
    if not url:
        return {"url": cfg.get("llm_url") or "", "model": "", "key": "", "local": True, "name": "The Pi's own brain", "own": True}
    model = (cfg.get("assistant_model") or "").strip()
    local = is_local(url)
    name = model.split("/")[-1].replace("-", " ").strip() or "your brain"
    return {"url": url, "model": model, "key": (cfg.get("assistant_key") or "").strip(), "local": local, "own": False,
            "name": name + ("" if local else " (online)")}


def endpoint(url):
    url = url.rstrip("/")
    return url + "/chat/completions" if url.endswith("/v1") else url + "/v1/chat/completions"


def clean(text):
    """Thinking models sometimes leave their working in the reply; keep only the answer."""
    text = re.sub(r"<think(?:ing)?>.*?</think(?:ing)?>", "", text or "", flags=re.S | re.I)
    return re.sub(r"^.*?</think(?:ing)?>", "", text, flags=re.S | re.I).strip()


async def chat(app, cfg, messages, tools=None, timeout=240, max_tokens=1500):
    """One turn with the chosen brain. Returns (message, usage). Raises AssistantError with a reason a person can act on."""
    b = brain_cfg(cfg)
    if not b["url"]:
        raise AssistantError("No brain is set up yet. Pick one first.")
    body = {"messages": messages, "temperature": 0.3, "stream": False, "max_tokens": max_tokens}
    if b["model"]:
        body["model"] = b["model"]
    if tools:
        body["tools"] = tools
    headers = {"Authorization": "Bearer " + b["key"]} if b["key"] else {}
    try:
        async with app["http"].post(endpoint(b["url"]), json=body, headers=headers, timeout=ClientTimeout(total=timeout)) as r:
            data = await r.json(content_type=None)
            if r.status in (401, 403):
                raise AssistantError(f"{b['name']} refused the key. Check it in the brain settings.")
            if r.status == 402:
                raise AssistantError(f"{b['name']} says the account is out of credit.")
            if r.status == 429:
                raise AssistantError(f"{b['name']} is busy or over its limit. Try again in a minute.")
            if r.status != 200:
                why = data.get("error") if isinstance(data, dict) else ""
                why = why.get("message") if isinstance(why, dict) else why
                raise AssistantError(f"{b['name']} answered with an error ({r.status}){': ' + str(why)[:160] if why else ''}")
            return data["choices"][0]["message"], data.get("usage") or {}
    except AssistantError:
        raise
    except Exception as e:
        where = "It may still be loading; try again in a minute." if b["own"] else "Is it running, and is the address right?"
        raise AssistantError(f"{b['name']} isn't answering ({type(e).__name__}). {where}")


# ---------------- memory: things you told it to keep ----------------

def memory(c):
    return [dict(r) for r in c.execute("SELECT id, text, project, created FROM assistant_memory ORDER BY id DESC LIMIT 200")]


def remember(c, text, project=""):
    text = " ".join(str(text or "").split())[:400]
    if not text:
        raise AssistantError("There's nothing to remember")
    same = c.execute("SELECT id FROM assistant_memory WHERE lower(text) = lower(?)", (text,)).fetchone()
    return same["id"] if same else c.execute("INSERT INTO assistant_memory (text, project, created) VALUES (?,?,?)", (text, (project or "").strip(), time.time())).lastrowid


def forget(c, mid):
    c.execute("DELETE FROM assistant_memory WHERE id = ?", (int(mid),))


def memory_block(c, project="", budget=2400):
    """What goes to the brain: facts for the class on screen first, then the rest, newest first."""
    rows = memory(c)
    rows.sort(key=lambda r: (r["project"] != project if project else False, -r["id"]))
    out, used = [], 0
    for r in rows:
        line = f"- {r['text']}" + (f" ({r['project']})" if r["project"] else "")
        if used + len(line) > budget:
            break
        out.append(line); used += len(line)
    return "\n".join(out)


# ---------------- tools the assistant has on top of the Organizer's ----------------

def _fn(name, desc, props=None, required=()):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props or {}, "required": list(required)}}}


_S = {"type": "string"}
TOOLS = [
    _fn("whats_due", "Deadlines and school work due soon or late, soonest first.", {"days": {"type": "integer", "description": "How many days ahead (default 7)"}, "project": _S}),
    _fn("add_deadline", "Add a deadline. due is the local date, YYYY-MM-DD or YYYY-MM-DD HH:MM. The user confirms on screen.",
        {"title": _S, "due": _S, "project": _S, "kind": {"type": "string", "enum": list(planner.KINDS)}}, ["title", "due"]),
    _fn("grades", "The newest grade the hub has read for each class."),
    _fn("goals", "The user's goals and their steps.", {"project": _S}),
    _fn("study_status", "How many flashcards are due for review, class by class."),
    _fn("remember", "Keep a fact the user told you for later (a rule, a preference, how a class works).", {"text": _S, "project": _S}, ["text"]),
    _fn("open_screen", "Offer a button that opens a screen. realm is home, school, research, office or coding. project is a class or project name. "
        "tab is notes, study or deadlines for a class; memory or ask for a research project.", {"realm": _S, "project": _S, "tab": _S}, ["realm"]),
]
REALMS = ("home", "school", "research", "office", "coding")

SYSTEM = (
    "You are the assistant on the user's own hub, a small touchscreen computer that holds their school classes, research "
    "projects, notes, deadlines, grades and goals. The user is a high school student. Write the way a helpful friend talks: "
    "short, plain words, no headings, no filler. Plain text only: no markdown, no tables, no LaTeX. "
    "Use the tools to look things up before you answer anything about their notes, deadlines, grades or projects. Never make up "
    "a note, a date or a grade: if the tools return nothing, say you have nothing saved on that. "
    "When the user asks you to do something on the hub, call the tool for it. Some actions wait for the user to tap a button on "
    "screen; when a tool says so, tell them in one line what is waiting. Do only what was asked. "
    "When the user tells you a lasting fact about a class, a teacher or how they like things, call remember. "
    "You can draft things, but you never send, post or hand anything in; the user does that. For graded work, help them plan, "
    "understand and check their own work rather than writing it for them to hand in. "
    "When you used saved notes, say which project they came from."
)


def parse_due(text, now=None):
    """'2026-11-27' or '2026-11-27 14:30' in local time -> seconds. A day alone means the end of that day."""
    m = re.fullmatch(r"\s*(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::\d{2})?)?\s*", str(text or ""))
    if not m:
        raise AssistantError("due must look like 2026-11-27 or 2026-11-27 14:30")
    y, mo, d, hh, mm = (int(x) if x else None for x in m.groups())
    try:
        when = datetime.datetime(y, mo, d, 23 if hh is None else hh, 59 if hh is None else mm)
    except ValueError:
        raise AssistantError("That date doesn't exist")
    return when.timestamp()


def day_words(ts, now=None):
    d, today = datetime.datetime.fromtimestamp(ts), datetime.datetime.fromtimestamp(now or time.time()).date()
    days = (d.date() - today).days
    day = "today" if days == 0 else "tomorrow" if days == 1 else "yesterday" if days == -1 else d.strftime("%a %d %b")
    clock = "" if (d.hour, d.minute) == (23, 59) else " " + d.strftime("%I:%M %p").lstrip("0").lower()
    return day + clock


def due_list(c, days=7, project=None, now=None):
    """Your own deadlines plus the work the hub found on school pages, one list, soonest first."""
    now = now or time.time()
    out, seen = [], set()
    for d in planner.deadlines(c, project or None):
        if d["due"] and d["due"] < now + days * 86400:
            out.append({"title": d["title"], "project": d["project"], "due": d["due"], "late": d["late"], "kind": d["kind"]})
            seen.add(d["title"].lower())
    for i in pages.coming_up(c, now, days=days):
        if i["title"].lower() in seen or (project and i.get("course") != project):
            continue
        out.append({"title": i["title"], "project": i.get("course") or "", "due": i["due"], "late": i["late"], "kind": i["kind"], "found": i["id"]})
    out.sort(key=lambda x: x["due"])
    for x in out:
        x["when"] = day_words(x["due"], now)
    return out


def office_projects(c):
    return {r["project"] for r in c.execute("SELECT DISTINCT project FROM mystuff WHERE place = 'office'")}


def label(c, tool, args):
    a = args or {}
    if tool == "add_deadline":
        return f'Add "{str(a.get("title", "")).strip()[:80]}" to {a.get("project") or "General"}, due {day_words(parse_due(a.get("due")))}'
    if tool == "create_project":
        kind = {"school": "class", "research": "research project"}.get(a.get("kind"), "project")
        return f'Make a new {kind} called {str(a.get("name", "")).strip()[:60]}'
    if tool == "file_inbox":
        r = c.execute("SELECT title FROM inbox WHERE id = ?", (int(a.get("id") or 0),)).fetchone()
        if not r:
            raise AssistantError(f"There is no inbox item {a.get('id')}")
        return f'File "{(r["title"] or "inbox item")[:60]}" in {a.get("project")}'
    return tool


def propose(c, tool, args, project):
    if tool == "add_deadline":                        # a deadline goes in a class or project that exists, never a made-up one
        want = str(args.get("project") or project or "General").strip()
        real = c.execute("SELECT name FROM projects WHERE lower(name) = lower(?)", (want,)).fetchone()
        if not real and want != "General":
            names = ", ".join(r["name"] for r in c.execute("SELECT name FROM projects ORDER BY name LIMIT 40"))
            raise AssistantError(f'There is no class or project called "{want}". The ones that exist: {names or "none yet"}')
        args = {**args, "project": real["name"] if real else "General"}
    text = label(c, tool, args)                       # raises if it can't be done, so the brain hears about it now
    if tool == "add_deadline" and not str(args.get("title") or "").strip():
        raise AssistantError("Give the deadline a title")
    if tool == "create_project" and not str(args.get("name") or "").strip():
        raise AssistantError("Give the project a name")
    if tool == "file_inbox" and not str(args.get("project") or "").strip():
        raise AssistantError("Say which project to file it in")
    aid = c.execute("INSERT INTO assistant_actions (tool, args, label, project, created) VALUES (?,?,?,?,?)",
                    (tool, json.dumps(args), text, project, time.time())).lastrowid
    return {"id": aid, "label": text}


def take_action(c, aid):
    """The action you tapped, once. Returns (tool, args, project, label)."""
    r = c.execute("SELECT * FROM assistant_actions WHERE id = ?", (int(aid),)).fetchone()
    if not r or r["status"] != "new":
        raise AssistantError("That one was already done or dropped")
    c.execute("UPDATE assistant_actions SET status = 'done' WHERE id = ?", (r["id"],))
    return r["tool"], json.loads(r["args"]), r["project"], r["label"]


def drop_action(c, aid):
    c.execute("UPDATE assistant_actions SET status = 'dropped' WHERE id = ? AND status = 'new'", (int(aid),))


def own_tool(c, name, args, project, state):
    """The tools defined here. Returns None when the tool belongs to the Organizer."""
    p = (args.get("project") or project or "").strip()
    if name == "whats_due":
        try:
            days = max(1, min(int(args.get("days") or 7), 60))
        except (TypeError, ValueError):
            days = 7
        rows = due_list(c, days, (args.get("project") or "").strip() or None)
        return [{k: x[k] for k in ("title", "project", "when", "late", "kind")} for x in rows[:25]] or f"Nothing is due in the next {days} days."
    if name == "grades":
        return [{k: g[k] for k in ("course", "words")} for g in sites.grades(c)] or "No grades have been read yet. School pages need to be connected and checked first."
    if name == "goals":
        return [{"goal": g.get("goal"), "project": g.get("project"), "steps": [{"step": s.get("q"), "state": s.get("state")} for s in g.get("steps", [])][:12]}
                for g in extras.goals(c, (args.get("project") or "").strip() or None)][:10] or "No goals are saved yet."
    if name == "study_status":
        return study.review_everywhere(c) or "No flashcards are due."
    if name == "remember":
        remember(c, args.get("text"), p)
        state["remembered"].append(" ".join(str(args.get("text")).split())[:400])
        return {"remembered": True}
    if name == "open_screen":
        realm = str(args.get("realm") or "").strip().lower()
        if realm not in REALMS:
            raise AssistantError("realm must be one of " + ", ".join(REALMS))
        route = [] if realm == "home" else [realm]
        proj = (args.get("project") or "").strip()
        if proj and realm in ("school", "research"):
            real = c.execute("SELECT name FROM projects WHERE lower(name) = lower(?)", (proj,)).fetchone()
            if not real:
                raise AssistantError(f'There is no class or project called "{proj}"')
            route.append(real["name"])
            tab = str(args.get("tab") or "").strip().lower()
            if tab in ("notes", "study", "deadlines", "memory", "ask"):
                route.append(tab)
        state["go"].append({"label": "Open " + (" › ".join(x.capitalize() if i == 0 else x for i, x in enumerate(route)) or "Home"), "route": route})
        return {"button_shown": True}
    return None


def context_line(c, project, screen, now=None):
    d = datetime.datetime.fromtimestamp(now or time.time())
    line = f"[Now: {d.strftime('%A %d %B %Y, %I:%M %p')}. On screen: {screen or 'Home'}." + (f" Current class or project: {project!r}." if project else "") + "]"
    facts = memory_block(c, project)
    return line + (f"\n[Things the user asked you to remember:\n{facts}]" if facts else "") + "\n"


async def run(app, cfg, db, base_tool, base_tools, text, project="", screen="", history=None, tabs=None, max_rounds=6):
    """One question. base_tool(name, args, project, tabs) runs the Organizer's tools; base_tools is their list."""
    b = brain_cfg(cfg)
    with db() as c:
        office = set() if b["local"] else office_projects(c)
        lead = context_line(c, project, screen)
    messages = [{"role": "system", "content": SYSTEM}]
    for m in (history or [])[-6:]:
        if isinstance(m, dict) and m.get("role") in ("user", "assistant") and str(m.get("content") or "").strip():
            messages.append({"role": m["role"], "content": str(m["content"])[:1500]})
    messages.append({"role": "user", "content": lead + str(text)[:4000]})
    state = {"go": [], "remembered": [], "proposals": [], "sources": {}, "did": [], "left_out": 0, "tin": 0, "tout": 0, "prepared": False}
    tools = list(base_tools) + TOOLS
    reply = ""
    for _ in range(max_rounds):
        msg, usage = await chat(app, cfg, messages, tools=tools)
        state["tin"] += int(usage.get("prompt_tokens") or 0); state["tout"] += int(usage.get("completion_tokens") or 0)
        calls = msg.get("tool_calls") or []
        if not calls:
            reply = clean(msg.get("content"))
            break
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        for call in calls:
            fn = call.get("function") or {}
            name, args = fn.get("name"), fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args or "{}")
                except json.JSONDecodeError:
                    args = {}
            if not isinstance(args, dict):
                args = {}
            try:
                result = await one_tool(db, base_tool, name, args, project, tabs or [], state, office)
            except Exception as e:                       # the brain hears what went wrong and can try again or tell you
                result = {"error": str(e) or type(e).__name__}
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": json.dumps(result, default=str)[:6000]})
        if state["prepared"]:
            break
    with db() as c:
        c.execute("INSERT INTO assistant_log (ts, brain, tokens_in, tokens_out) VALUES (?,?,?,?)", (time.time(), b["name"], state["tin"], state["tout"]))
    if not reply:
        bits = []
        if state["proposals"]:
            bits.append("Tap below to go ahead.")
        if state["prepared"]:
            bits.append("A send is ready for you to check. Tap Send if it looks right.")
        if state["did"]:
            bits.append("Done: " + "; ".join(state["did"]) + ".")
        reply = " ".join(bits) or "I couldn't work that one out. Try saying it another way."
    return {"reply": reply, "proposals": state["proposals"], "go": state["go"], "remembered": state["remembered"],
            "sources": list(state["sources"].values())[:8], "left_out": OFFICE_NOTE if state["left_out"] else "",
            "prepared": state["prepared"], "brain": b["name"]}


async def one_tool(db, base_tool, name, args, project, tabs, state, office):
    if name in ASK_FIRST:
        with db() as c:
            p = propose(c, name, args, project or "General")
        state["proposals"].append(p)
        return {"waiting": "Shown to the user. It happens when they tap the button.", "what": p["label"]}
    with db() as c:
        own = own_tool(c, name, args, project, state)
    if own is not None:
        return own
    if office and name == "get_brief" and (args.get("project") or project) in office:
        state["left_out"] += 1
        return {"error": "That project is the Kind Koalas office's memory. It can't be read by an online brain."}
    result = await base_tool(name, args, project or "General", tabs)
    if name == "search_memory" and isinstance(result, list):
        kept = [h for h in result if h.get("project") not in office]
        state["left_out"] += len(result) - len(kept)
        for h in kept:
            state["sources"][h["id"]] = {"id": h["id"], "project": h["project"], "snippet": " ".join(h["text"].split())[:140]}
        return kept or "Nothing saved matches that."
    if name == "save_note":
        state["did"].append(f"saved a note in {args.get('project') or project or 'General'}")
    if name in ("prepare_relay", "prepare_message"):
        state["prepared"] = True
    return result


# ---------------- the rundown: plain rules, no brain ----------------

def rundown(c, now=None):
    now = now or time.time()
    hour = datetime.datetime.fromtimestamp(now).hour
    soon = due_list(c, 2, now=now)
    week = due_list(c, 7, now=now)
    changed = [{"text": f"{g['course']}: {g['was'] or 'no grade'} to {g['now']}"} for g in sites.changes(c)][:4] if _has(c, "grade_changes") else []
    cards = sum(int(r.get("due") or 0) for r in (study.review_everywhere(c) or []) if isinstance(r, dict))
    inbox = c.execute("SELECT COUNT(*) FROM inbox WHERE status = 'new' AND NOT (COALESCE(ext_id, '') LIKE 'rss:%' OR COALESCE(ext_id, '') LIKE 'json:%')").fetchone()[0]
    asks = nextup.asks(c, now=now, limit=1)
    return {"title": "This morning" if hour < 12 else "This afternoon" if hour < 17 else "This evening",
            "due": [{k: x[k] for k in ("title", "project", "when", "late")} for x in soon[:6]],
            "later": max(0, len(week) - len(soon)), "changed": changed, "cards": cards, "inbox": inbox,
            "ask": asks[0] if asks else None}


def _has(c, table):
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone())


def today_use(c, now=None):
    start = datetime.datetime.combine(datetime.datetime.fromtimestamp(now or time.time()).date(), datetime.time()).timestamp()
    r = c.execute("SELECT COUNT(*) n, COALESCE(SUM(tokens_in), 0) i, COALESCE(SUM(tokens_out), 0) o FROM assistant_log WHERE ts >= ?", (start,)).fetchone()
    return {"questions": r["n"], "tokens_in": r["i"], "tokens_out": r["o"]}
