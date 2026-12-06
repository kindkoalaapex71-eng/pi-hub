# The assistant: one conversation that knows what is saved on this Pi and can do things on the hub.
#
# - The brain is a setting. Anything that speaks the OpenAI chat format works: Inkling 2 Mini (online with a key, or on a
#   computer you own), Ollama, llama-server, or the small model already on this Pi (the fallback when nothing is set).
# - It only runs when you ask it something. Nothing here calls the brain by itself, so an online brain can't spend
#   money in the background. The rundown is plain rules, no brain.
# - Things that change the hub (a new deadline, a new project, filing an inbox item) are shown first and only happen
#   when you tap. Notes and "remember this" are saved straight away and can be deleted.
# - An online brain never gets the Kind Koalas office's notes.

import ast
import datetime
import ipaddress
import json
import math
import operator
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
import workspace
import pulses
import blocks
import uiprompt
import cards
import loopguard
import secretish

PRESETS = {
    "inkling": {"name": "Inkling 2 Mini (online)", "url": "https://openrouter.ai/api", "model": "thinkingmachines/inkling-2-mini"},
}
FELL_BACK = {}          # the last time the chosen brain failed and the Pi's own brain answered instead: {"at", "why"}
ASK_FIRST = {"add_deadline", "create_project", "file_inbox", "study_plan", "finish_deadline"}          # shown to you before they happen
OFFICE_NOTE = "Notes from the Kind Koalas office were left out, because this brain is online."


class AssistantError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS assistant_memory (id INTEGER PRIMARY KEY, text TEXT, project TEXT DEFAULT '', created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS assistant_actions (id INTEGER PRIMARY KEY, tool TEXT, args TEXT, label TEXT, project TEXT, status TEXT DEFAULT 'new', created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS assistant_reminders (id INTEGER PRIMARY KEY, text TEXT, due REAL, done REAL, created REAL)")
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
    relay = bool(cfg.get("assistant_relay"))                 # a pool on your own computer that passes questions on to online companies
    local = is_local(url) and not relay
    name = "Free pool" if relay else model.split("/")[-1].replace("-", " ").strip() or "your brain"
    return {"url": url, "model": model, "key": (cfg.get("assistant_key") or "").strip(), "local": local, "own": False,
            "name": name + ("" if local else " (online)")}


def endpoint(url):
    url = url.rstrip("/")
    return url + "/chat/completions" if url.endswith("/v1") else url + "/v1/chat/completions"


def clean(text):
    """Thinking models sometimes leave their working in the reply; keep only the answer."""
    text = re.sub(r"<think(?:ing)?>.*?</think(?:ing)?>", "", text or "", flags=re.S | re.I)
    return re.sub(r"^.*?</think(?:ing)?>", "", text, flags=re.S | re.I).strip()


async def chat(app, cfg, messages, tools=None, timeout=240, max_tokens=1500, on_delta=None):
    """One turn with the chosen brain. Returns (message, usage). Raises AssistantError with a reason a person can act on.
    With on_delta, the answer is streamed: on_delta(text so far) is awaited as the words arrive."""
    b = brain_cfg(cfg)
    if not b["url"]:
        raise AssistantError("No brain is set up yet. Pick one first.")
    if b["own"] or not cfg.get("llm_url") or cfg.get("assistant_fallback") is False:
        return await chat_once(app, b, messages, tools, timeout, max_tokens, on_delta)
    try:
        return await chat_once(app, b, messages, tools, timeout, max_tokens, on_delta)
    except AssistantError as e:
        # The chosen brain is down, over its limit or out of credit: the Pi's own brain answers instead, so the hub keeps
        # working with no internet. What was going to an online brain is safe to keep on the Pi.
        own = {"url": cfg["llm_url"], "model": "", "key": "", "local": True, "name": "The Pi's own brain", "own": True}
        try:
            out = await chat_once(app, own, messages, tools, timeout, max_tokens, on_delta)
        except AssistantError:
            raise e
        FELL_BACK.update(at=time.time(), why=str(e))
        return out


async def chat_once(app, b, messages, tools=None, timeout=240, max_tokens=1500, on_delta=None):
    """One turn with one brain (b is a brain_cfg). chat() is the one to call."""
    body = {"messages": messages, "temperature": 0.3, "stream": bool(on_delta), "max_tokens": max_tokens}
    if on_delta:
        body["stream_options"] = {"include_usage": True}
    if b["model"]:
        body["model"] = b["model"]
    if tools:
        body["tools"] = tools
    headers = {"Authorization": "Bearer " + b["key"]} if b["key"] else {}
    try:
        async with app["http"].post(endpoint(b["url"]), json=body, headers=headers, timeout=ClientTimeout(total=timeout, sock_read=timeout)) as r:
            if r.status != 200:
                try:
                    data = await r.json(content_type=None)
                except Exception:
                    data = {}
                if r.status in (401, 403):
                    raise AssistantError(f"{b['name']} refused the key. Check it in the brain settings.")
                if r.status == 402:
                    raise AssistantError(f"{b['name']} says the account is out of credit.")
                if r.status == 429:
                    raise AssistantError(f"{b['name']} is busy or over its limit. Try again in a minute.")
                why = data.get("error") if isinstance(data, dict) else ""
                why = why.get("message") if isinstance(why, dict) else why
                raise AssistantError(f"{b['name']} answered with an error ({r.status}){': ' + str(why)[:160] if why else ''}")
            if on_delta and "event-stream" in r.headers.get("Content-Type", ""):
                return await read_stream(r, on_delta)
            data = await r.json(content_type=None)                 # a brain that doesn't stream answers in one piece
            return data["choices"][0]["message"], data.get("usage") or {}
    except AssistantError:
        raise
    except Exception as e:
        where = "It may still be loading; try again in a minute." if b["own"] else "Is it running, and is the address right?"
        raise AssistantError(f"{b['name']} isn't answering ({type(e).__name__}). {where}")


async def read_stream(r, on_delta):
    """Put a streamed answer back together: the words, and any tool calls (which arrive in pieces too)."""
    text, calls, usage = "", {}, {}
    async for raw in r.content:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            break
        try:
            chunk = json.loads(payload)
        except ValueError:
            continue
        if chunk.get("usage"):
            usage = chunk["usage"]
        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or {}
            if delta.get("content"):
                text += delta["content"]
                await on_delta(text)
            for tc in delta.get("tool_calls") or []:
                slot = calls.setdefault(tc.get("index", 0), {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                fn = tc.get("function") or {}
                slot["id"] = tc.get("id") or slot["id"]
                slot["function"]["name"] = fn.get("name") or slot["function"]["name"]
                args = fn.get("arguments")
                slot["function"]["arguments"] += json.dumps(args) if isinstance(args, dict) else (args or "")
    msg = {"role": "assistant", "content": text}
    if calls:
        msg["tool_calls"] = [calls[i] for i in sorted(calls)]
    return msg, usage


def visible(raw):
    """What to show while an answer is still arriving: nothing while a thinking model is still thinking."""
    low = (raw or "").lower()
    if "<think" in low and "</think" not in low:
        return ""
    return clean(raw)


STEP_WORDS = {"search_memory": "Searching your notes", "get_brief": "Reading the project's brief", "list_projects": "Looking at your classes and projects", "whats_due": "Checking what's due",
              "grades": "Reading your grades", "goals": "Looking at your goals", "study_status": "Checking your flashcards", "read_note": "Reading a note", "class_overview": "Looking over your classes",
              "list_tasks": "Reading your to-do list", "list_reminders": "Checking your reminders", "habits": "Checking your habits", "calculate": "Working out the sum", "grade_needed": "Working out the grade you need",
              "todays_calendar": "Checking today's calendar", "list_inbox": "Looking in your inbox", "remember": "Remembering that", "add_deadline": "Getting a deadline ready", "set_reminder": "Setting a reminder",
              "study_plan": "Planning study sessions", "add_task": "Adding a to-do", "save_note": "Saving a note", "list_chats": "Looking at your open chats", "list_pc_tasks": "Seeing what your PC can do", "run_pc_task": "Asking your PC"}


def step_words(name, args):
    words = STEP_WORDS.get(name, "Working on it")
    q = str((args or {}).get("query") or "").strip()
    return f'{words} for "{q[:40]}"' if name == "search_memory" and q else words


# ---------------- memory: things you told it to keep ----------------

def memory(c):
    return [dict(r) for r in c.execute("SELECT id, text, project, created FROM assistant_memory ORDER BY id DESC LIMIT 200")]


def remember(c, text, project=""):
    text = " ".join(str(text or "").split())[:400]
    if not text:
        raise AssistantError("There's nothing to remember")
    what = secretish.why_secret(text)                 # card numbers, passwords, keys and SSNs never go in memory
    if what:
        raise AssistantError(secretish.refusal(what))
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
    _fn("open_screen", "Offer a button that opens a screen. realm is home, school, research, office or coding (coding is the realm shown as Projects: software and hardware builds). project is a class or project name. "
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
            out.append({"title": d["title"], "project": d["project"], "due": d["due"], "late": d["due"] < now, "kind": d["kind"]})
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
    if tool == "study_plan":
        days = ", ".join(datetime.datetime.fromtimestamp(t).strftime("%a %d %b") for t in a.get("times") or [])
        n = len(a.get("times") or [])
        return f'Plan {n} study session{"" if n == 1 else "s"} for "{a.get("title")}": {days} (5 pm reminders)'
    if tool == "finish_deadline":
        return f'Mark "{a.get("title")}" as done'
    return tool


def propose(c, tool, args, project):
    if tool == "add_deadline":                        # a deadline goes in a class or project that exists, never a made-up one
        want = str(args.get("project") or project or "General").strip()
        real = c.execute("SELECT name FROM projects WHERE lower(name) = lower(?)", (want,)).fetchone()
        if not real and want != "General":
            names = ", ".join(r["name"] for r in c.execute("SELECT name FROM projects ORDER BY name LIMIT 40"))
            raise AssistantError(f'There is no class or project called "{want}". The ones that exist: {names or "none yet"}')
        args = {**args, "project": real["name"] if real else "General", "due": iso(any_due(args.get("due")))}
    if tool == "study_plan":                          # worked out now, so the card shows the real days
        d = find_deadline(c, args.get("deadline"))
        args = {"title": d["title"], "times": plan_days(d["due"], args.get("sessions") or 3)}
    if tool == "finish_deadline":
        d = find_deadline(c, args.get("words"))
        args = {"id": d["id"], "title": d["title"]}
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
    if name == "show_blocks":                     # the brain lays out its own answer from checked blocks (pi/blocks.py)
        return blocks.from_assistant(args, state)
    if name == "show_card":                       # a ready-made card, filled in by the hub; the brain never sees what's on it (pi/cards.py)
        return cards.from_assistant(c, args, project, state)
    if name == "open_screen":
        realm = str(args.get("realm") or "").strip().lower()
        realm = "coding" if realm == "projects" else realm          # the Coding realm is shown as Projects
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


STYLES = {"short": " Answer in one or two sentences.", "detailed": " The user wants a fuller answer this time: explain step by step."}


def context_line(c, project, screen, now=None, style=""):
    d = datetime.datetime.fromtimestamp(now or time.time())
    line = (f"[Now: {d.strftime('%A %d %B %Y, %I:%M %p')}. On screen: {screen or 'Home'}." + (f" Current class or project: {project!r}." if project else "")
            + STYLES.get(style, "") + "]")
    import smarts  # lessons Hari approved and what he's working on now (pi/smarts.py; never a window title, fails quietly)
    line += ("\n" + smarts.context_text(c, project)).rstrip()
    facts = memory_block(c, project)
    return line + (f"\n[Things the user asked you to remember:\n{facts}]" if facts else "") + "\n"


async def run(app, cfg, db, base_tool, base_tools, text, project="", screen="", history=None, tabs=None, max_rounds=6, style="", on_event=None,
              auto=False, only=None, system=None, wrap=None):
    """One question. base_tool(name, args, project, tabs) runs the Organizer's tools; base_tools is their list.
    auto: changes happen without a tap. only: the tool names allowed this turn. system: a different briefing.
    wrap(name, args, call): awaited around every tool, so the caller can log what changed."""
    b = brain_cfg(cfg)
    with db() as c:
        office = set() if b["local"] else office_projects(c)
        lead = context_line(c, project, screen, style=style)
        cap, used = daily_cap(cfg), today_use(c)
        if cap and not b["local"] and used["tokens_in"] + used["tokens_out"] >= cap:
            raise AssistantError(f"You've reached today's limit for the online brain ({cap // 1000}k tokens). The instant commands still work (type help), "
                                 "and you can raise the limit in the Brain sheet.")
    # Rich answers (tables, charts, short forms) in the office's UI language, drawn by ui/hub-uilang.js (pi/uiprompt.py).
    rich = only is None and uiprompt.wanted(cfg, b)
    messages = [{"role": "system", "content": (system or SYSTEM) + (uiprompt.system_part() if rich else "")}]
    for m in (history or [])[-6:]:
        if isinstance(m, dict) and m.get("role") in ("user", "assistant") and str(m.get("content") or "").strip():
            messages.append({"role": m["role"], "content": str(m["content"])[:1500]})
    messages.append({"role": "user", "content": lead + str(text)[:4000]})
    state = {"go": [], "remembered": [], "proposals": [], "sources": {}, "did": [], "left_out": 0, "tin": 0, "tout": 0, "prepared": False,
             "workspaces": [], "cards": [], "blocks": [], "app": app}
    # Answer blocks need a brain that writes structured calls well: not offered to the Pi's own small model unless turned on.
    ui = [blocks.TOOL] if (not b["own"] or cfg.get("blocks_local")) else []
    tools = [t for t in list(base_tools) + TOOLS + MORE_TOOLS + [workspace.TOOL, pulses.TOOL, cards.TOOL] + ui if only is None or t["function"]["name"] in only]
    reply = ""
    wait = 900 if b["local"] else 240                       # a brain on your own computer can be slow to start; an online one that's silent this long is stuck
    async def on_delta(raw):                                 # the answer so far, as it's being written
        await on_event({"type": "text", "text": visible(raw)})

    guard = loopguard.Guard()                                # the same call a third time with the same answer stops the loop
    for _ in range(max_rounds):
        if guard.stopped:
            break
        msg, usage = await (chat(app, cfg, messages, tools=tools, timeout=wait, on_delta=on_delta) if on_event else chat(app, cfg, messages, tools=tools, timeout=wait))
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
            if guard.blocked(name, args, step_words(name, args)):
                if on_event:
                    await on_event({"type": "step", "text": "Stopped: it kept asking for the same thing"})
                break
            if on_event:
                await on_event({"type": "step", "text": step_words(name, args)})
            try:
                if only is not None and name not in only:
                    raise AssistantError("That tool isn't available on this turn")
                call_it = lambda n=name, a=args: one_tool(db, base_tool, n, a, project, tabs or [], state, office, auto)
                result = await (wrap(name, args, call_it) if wrap else call_it())
            except Exception as e:                       # the brain hears what went wrong and can try again or tell you
                result = {"error": str(e) or type(e).__name__}
            guard.saw(name, args, result)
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
        reply = " ".join(bits) or ("" if guard.stopped else "I couldn't work that one out. Try saying it another way.")
    if guard.stopped:                                        # never quietly: the stop is always in the reply
        reply = (reply + " " if reply else "") + guard.stopped
    return {"reply": reply, "loop_stopped": guard.stopped, "proposals": state["proposals"], "go": state["go"], "remembered": state["remembered"],
            "sources": list(state["sources"].values())[:8], "left_out": OFFICE_NOTE if state["left_out"] else "",
            "prepared": state["prepared"], "brain": b["name"], "did": state["did"], "workspaces": state["workspaces"], "cards": state["cards"], "blocks": state["blocks"],
            "blocks_text": "\n\n".join(blocks.as_text(x) for x in state["blocks"])[:3000]}


async def one_tool(db, base_tool, name, args, project, tabs, state, office, auto=False):
    if name == "open_workspace" and state.get("app") is not None:      # tabs for a task: shown with an Open them tap (pi/workspace.py)
        card, said = await workspace.from_assistant(state["app"], db, args, project)
        state["workspaces"].append(card)
        return said
    if name == "schedule_checkin":                                    # "I'll check Thursday": really put on the list (pi/pulses.py)
        with db() as c:
            return pulses.from_assistant(c, args, state)
    if name in ASK_FIRST:
        with db() as c:
            p = propose(c, name, args, project or "General")
        if auto:                                             # the user switched the tap off: it happens now, and the caller logs it
            with db() as c:
                tool, a, proj, text = take_action(c, p["id"])
                mine = do_action(c, tool, a, proj)
            if not mine:
                await base_tool(tool, a, proj, tabs)
            state["did"].append(text)
            return {"done": text}
        state["proposals"].append(p)
        return {"waiting": "Shown to the user. It happens when they tap the button.", "what": p["label"]}
    with db() as c:
        own = own_tool(c, name, args, project, state)
        if own is None:
            own = more_tool(c, name, args, project, state, office)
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


def daily_cap(cfg):
    try:
        return max(0, int(cfg.get("assistant_daily_tokens") or 0))
    except (TypeError, ValueError):
        return 0


def _has(c, table):
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone())


def today_use(c, now=None):
    start = datetime.datetime.combine(datetime.datetime.fromtimestamp(now or time.time()).date(), datetime.time()).timestamp()
    r = c.execute("SELECT COUNT(*) n, COALESCE(SUM(tokens_in), 0) i, COALESCE(SUM(tokens_out), 0) o FROM assistant_log WHERE ts >= ?", (start,)).fetchone()
    return {"questions": r["n"], "tokens_in": r["i"], "tokens_out": r["o"]}


# ---------------- dates the way people say them ----------------

MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
WEEKDAYS = {d: i for i, d in enumerate(("mon", "tue", "wed", "thu", "fri", "sat", "sun"))}
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_WDAY = r"(mon(?:day)?|tue(?:s|sday)?|wed(?:nesday)?|thu(?:r|rs|rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)"


def when(text, now=None, default_hour=None):
    """Find a day and/or time in plain words ("tomorrow at 5pm", "friday", "in 20 minutes", "nov 30", "12/3").
    Returns (seconds, the words left over, True if a clock time was given), or None if there is no date in it.
    A day with no time lands at default_hour, or at the end of that day when default_hour is None."""
    now = now or time.time()
    base = datetime.datetime.fromtimestamp(now)
    s = " " + " ".join(str(text or "").split()) + " "
    day, clock, moved = None, None, None

    def cut(m):
        nonlocal s
        s = s[:m.start()] + " " + s[m.end():]

    m = re.search(r"\bin\s+(\d+|an?|half an)\s*(minutes?|mins?|hours?|hrs?|days?|weeks?)\b", s, re.I)
    if m:
        n = 0.5 if m.group(1).lower() == "half an" else 1 if m.group(1).lower() in ("a", "an") else int(m.group(1))
        unit = m.group(2).lower()
        secs = n * (60 if unit.startswith("m") else 3600 if unit.startswith("h") else 86400 if unit.startswith("d") else 7 * 86400)
        moved = base + datetime.timedelta(seconds=secs)
        if unit.startswith(("d", "w")):
            day, moved = moved.date(), None
        cut(m)
    m = re.search(r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)(?=\W)", s, re.I) or re.search(r"\bat\s+(\d{1,2}):(\d{2})()\b", s, re.I)
    if m:
        hh, mm, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower().replace(".", "")
        if ap == "pm" and hh < 12:
            hh += 12
        if ap == "am" and hh == 12:
            hh = 0
        if hh < 24 and mm < 60:
            clock = (hh, mm); cut(m)
    for word, hm in (("noon", (12, 0)), ("midnight", (23, 59)), ("tonight", (20, 0)), ("this evening", (18, 0)), ("this morning", (8, 0)), ("this afternoon", (15, 0))):
        m = re.search(rf"\b(?:at\s+)?{word}\b", s, re.I)
        if m and clock is None:
            clock = hm; day = day or base.date(); cut(m)
    if day is None:
        m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", s)
        if m:
            day = _date(int(m.group(1)), int(m.group(2)), int(m.group(3))); cut(m)
    if day is None:
        m = re.search(rf"\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?(?=\W)", s, re.I)
        if m:
            day = _date(int(m.group(3)) if m.group(3) else None, MONTHS[m.group(1).lower()], int(m.group(2)), base); cut(m)
        else:
            m = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}(?:\s+(\d{{4}}))?(?=\W)", s, re.I)
            if m:
                day = _date(int(m.group(3)) if m.group(3) else None, MONTHS[m.group(2).lower()], int(m.group(1)), base); cut(m)
    if day is None:
        m = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", s)
        if m:
            y = int(m.group(3)) if m.group(3) else None
            day = _date(y + 2000 if y is not None and y < 100 else y, int(m.group(1)), int(m.group(2)), base); cut(m)
    if day is None:
        m = re.search(r"\b(today|tomorrow|tmrw)\b", s, re.I)
        if m:
            day = base.date() + datetime.timedelta(days=0 if m.group(1).lower() == "today" else 1); cut(m)
    if day is None:
        m = (re.search(r"\b(?:(?:next|this)\s+)?((?:mon|tues|wednes|thurs|fri|satur|sun)day)\b", s, re.I)
             or re.search(r"\b(?:(?:next|this)\s+)?(mon|tues?|wed|thur?s?|fri)\b", s, re.I))
        if m:                                           # "sat" and "sun" alone are words (SAT prep), so those two need the full name
            ahead = (WEEKDAYS[m.group(1).lower()[:3]] - base.weekday()) % 7 or 7
            day = base.date() + datetime.timedelta(days=ahead); cut(m)
    if moved is None and day is None and clock is None:
        return None
    if moved is not None:
        out = moved
    else:
        d = day or base.date()
        hm = clock or ((23, 59) if default_hour is None else (default_hour, 0))
        out = datetime.datetime(d.year, d.month, d.day, hm[0], hm[1])
        if day is None and out <= base:                 # only a time, and it has passed today: tomorrow
            out += datetime.timedelta(days=1)
    rest = " " + " ".join(s.split()) + " "
    for _ in range(3):
        rest = re.sub(r"\s(by|on|due|at|before|until)\s*$", " ", rest, flags=re.I)
        rest = re.sub(r"^\s*(by|on|at)\s", " ", rest, flags=re.I)
    return out.timestamp(), " ".join(rest.split()).strip(" ,.-:"), clock is not None or moved is not None


def _date(y, mo, d, base=None):
    try:
        if y:
            return datetime.date(y, mo, d)
        out = datetime.date(base.year, mo, d)
        return out if out >= base.date() else datetime.date(base.year + 1, mo, d)      # "nov 3" said in December means next year
    except ValueError:
        raise AssistantError("That date doesn't exist")


def iso(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def any_due(text, now=None, default_hour=None):
    """A due time from the brain or a person: 2026-11-27, 2026-11-27 14:30, or plain words."""
    try:
        return parse_due(text)
    except AssistantError:
        got = when(text, now, default_hour)
        if not got:
            raise AssistantError("Say when, like tomorrow at 5pm, friday, nov 30 or 2026-11-27")
        return got[0]


# ---------------- reminders: the hub taps you on the shoulder at a time you chose ----------------

def remind(c, text, due):
    text = " ".join(str(text or "").split())[:200]
    if not text:
        raise AssistantError("Say what to remind you about")
    return c.execute("INSERT INTO assistant_reminders (text, due, created) VALUES (?,?,?)", (text, float(due), time.time())).lastrowid


def reminders(c, now=None):
    now = now or time.time()
    rows = [dict(r) for r in c.execute("SELECT id, text, due FROM assistant_reminders WHERE done IS NULL ORDER BY due LIMIT 100")]
    for r in rows:
        r["when"], r["now"] = day_words(r["due"], now), r["due"] <= now
    return rows


def reminder_act(c, rid, act, minutes=10, now=None):
    now = now or time.time()
    if act == "done":
        c.execute("UPDATE assistant_reminders SET done = ? WHERE id = ?", (now, int(rid)))
    elif act == "snooze":
        c.execute("UPDATE assistant_reminders SET due = ? WHERE id = ? AND done IS NULL", (now + max(1, min(int(minutes), 7 * 1440)) * 60, int(rid)))
    elif act == "delete":
        c.execute("DELETE FROM assistant_reminders WHERE id = ?", (int(rid),))
    else:
        raise AssistantError("Unknown reminder action")


# ---------------- small maths ----------------

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow,
        ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv, ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {"sqrt": math.sqrt, "abs": abs, "round": round, "sin": math.sin, "cos": math.cos, "tan": math.tan, "log": math.log10, "ln": math.log, "min": min, "max": max}
_NAMES = {"pi": math.pi, "e": math.e}


def calc(expr):
    """Work out a sum. Only numbers, + - * / ^ % ( ) and a few functions; nothing else is run."""
    src = str(expr or "").strip().rstrip("=?").replace("^", "**").replace("×", "*").replace("÷", "/").replace(",", "")
    src = re.sub(r"(\d+(?:\.\d+)?)\s*%\s*of\s*", r"(\1/100)*", src, flags=re.I)
    src = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", src)
    src = re.sub(r"(?<=[\d)\s])x(?=[\d(\s])", "*", src)
    if not src or len(src) > 200:
        raise AssistantError("That isn't a sum I can work out")

    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and (abs(b) > 200 or abs(a) > 1e6):
                raise AssistantError("That number is too big")
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS and not n.keywords:
            return _FUNCS[n.func.id](*[ev(a) for a in n.args])
        if isinstance(n, ast.Name) and n.id in _NAMES:
            return _NAMES[n.id]
        raise AssistantError("That isn't a sum I can work out")

    try:
        out = ev(ast.parse(src, mode="eval").body)
    except ZeroDivisionError:
        raise AssistantError("You can't divide by zero")
    except (SyntaxError, ValueError, TypeError, OverflowError):
        raise AssistantError("That isn't a sum I can work out")
    return num(out)


def num(x):
    if isinstance(x, float):
        x = round(x, 6)
        if x == int(x) and abs(x) < 1e15:
            x = int(x)
    return x


def grade_needed(have, want, weight):
    """What you need on something worth `weight` percent of the grade to finish with `want`, starting from `have`."""
    try:
        have, want, weight = float(have), float(want), float(weight)
    except (TypeError, ValueError):
        raise AssistantError("I need three numbers: the grade you have, the grade you want, and what the test is worth")
    if not 0 < weight <= 100:
        raise AssistantError("What it's worth should be between 1 and 100 percent")
    need = (want - have * (1 - weight / 100)) / (weight / 100)
    words = f"You need {num(round(need, 1))}% on it to finish with {num(want)}% (you have {num(have)}%, and it's worth {num(weight)}% of the grade)."
    if need > 100:
        best = have * (1 - weight / 100) + weight
        words += f" That's more than 100%, so {num(want)}% is out of reach; the best you can finish with is {num(round(best, 1))}%."
    elif need <= 0:
        words += " So you'd get there even with a zero."
    return {"need": num(round(need, 1)), "words": words}


# ---------------- study plans and finishing deadlines ----------------

def find_deadline(c, words, project=None):
    """The one open deadline that matches these words. Raises with the choices when it isn't clear."""
    all_words = re.findall(r"\w+", str(words or "").lower())
    want = [w for w in all_words if w not in ("the", "my", "a", "for", "on")] or all_words
    rows = [d for d in planner.deadlines(c, project or None) if all(w in d["title"].lower() for w in want)] if want else []
    if not rows:
        raise AssistantError(f'No open deadline matches "{words}"')
    if len({d["title"].lower() for d in rows}) > 1:
        raise AssistantError("More than one deadline matches: " + ", ".join(f'"{d["title"]}"' for d in rows[:6]))
    return rows[0]


def plan_days(due, sessions=3, now=None):
    """Study sessions spread over the days before something is due, at 5 pm, the last one the day before."""
    now = now or time.time()
    today, last = datetime.datetime.fromtimestamp(now).date(), datetime.datetime.fromtimestamp(due).date() - datetime.timedelta(days=1)
    first = today if datetime.datetime.fromtimestamp(now).hour < 16 else today + datetime.timedelta(days=1)
    span = (last - first).days
    if span < 0:
        raise AssistantError("It's due too soon to spread study sessions out. Start now.")
    try:
        n = max(1, min(int(sessions or 3), 7, span + 1))
    except (TypeError, ValueError):
        n = min(3, span + 1)
    days = [first + datetime.timedelta(days=round(i * span / (n - 1))) for i in range(n)] if n > 1 else [last]
    return [datetime.datetime(d.year, d.month, d.day, 17, 0).timestamp() for d in days]


def do_action(c, tool, args, project):
    """The actions this file carries out itself once you tap. Returns False for the Organizer's own."""
    if tool == "add_deadline":
        name = args.get("project") or project or "General"
        c.execute("INSERT OR IGNORE INTO projects (name) VALUES (?)", (name,))
        planner.add_deadline(c, name, args.get("title"), any_due(args.get("due")), args.get("kind") or "assignment")
    elif tool == "study_plan":
        times = [float(t) for t in args.get("times") or []]
        for i, t in enumerate(times):
            remind(c, f'Study for {args.get("title")} ({i + 1} of {len(times)})', t)
    elif tool == "finish_deadline":
        c.execute("UPDATE deadlines SET done = ? WHERE id = ? AND done IS NULL", (time.time(), int(args.get("id"))))
    else:
        return False
    return True


def class_overview(c, now=None):
    now = now or time.time()
    out = []
    for p in c.execute("SELECT name, kind FROM projects WHERE kind IN ('school', 'research') ORDER BY kind DESC, name").fetchall():
        notes = c.execute("SELECT COUNT(*) FROM notes WHERE project = ?", (p["name"],)).fetchone()[0]
        nxt = next((d for d in planner.deadlines(c, p["name"]) if d["due"]), None)
        out.append({"name": p["name"], "kind": "class" if p["kind"] == "school" else "research", "notes": notes,
                    "next": f'{nxt["title"]}, {"late, was due " if nxt["late"] else "due "}{day_words(nxt["due"], now)}' if nxt else ""})
    return out


MORE_TOOLS = [
    _fn("add_task", "Add a to-do to the user's task list.", {"title": _S}, ["title"]),
    _fn("list_tasks", "The user's to-do list."),
    _fn("finish_task", "Tick off a to-do. words are a few words from its title.", {"words": _S}, ["words"]),
    _fn("habits", "Today's habits with streaks. Give tick to mark one as done today (a few words from its name).", {"tick": _S}),
    _fn("calculate", "Work out a sum exactly, e.g. 0.15*240 or sqrt(2)*3.", {"expression": _S}, ["expression"]),
    _fn("grade_needed", "The score needed on a test to end with a wanted grade. All three are percents.", {"have": {"type": "number"}, "want": {"type": "number"}, "weight": {"type": "number"}}, ["have", "want", "weight"]),
    _fn("read_note", "Read one saved note in full, by the id search_memory gave.", {"id": {"type": "integer"}}, ["id"]),
    _fn("class_overview", "Every class and research project with its note count and next deadline."),
    _fn("set_reminder", "Remind the user at a time. when is plain words or a date: 'tomorrow at 5pm', 'in 20 minutes', '2026-11-27 16:00'.", {"text": _S, "when": _S}, ["text", "when"]),
    _fn("list_reminders", "Reminders that are waiting."),
    _fn("study_plan", "Spread study sessions over the days before a deadline (as reminders). deadline is a few words from its title. The user confirms on screen.",
        {"deadline": _S, "sessions": {"type": "integer"}}, ["deadline"]),
    _fn("finish_deadline", "Mark a deadline as done. words are a few words from its title. The user confirms on screen.", {"words": _S}, ["words"]),
    _fn("forget", "Remove something you were asked to remember. words are a few words from it.", {"words": _S}, ["words"]),
]


def match_one(rows, words, key, what):
    want = re.findall(r"\w+", str(words or "").lower())
    hits = [r for r in rows if want and all(w in str(r[key]).lower() for w in want)]
    if not hits:
        raise AssistantError(f'No {what} matches "{words}"')
    if len(hits) > 1:
        raise AssistantError(f"More than one {what} matches: " + ", ".join(f'"{r[key]}"' for r in hits[:6]))
    return hits[0]


def more_tool(c, name, args, project, state, office=()):
    """The second batch of tools. Returns None when the tool isn't one of them."""
    if name == "add_task":
        planner.add_task(c, args.get("title"))
        state["did"].append(f'added "{str(args.get("title")).strip()[:60]}" to your tasks')
        return {"added": True}
    if name == "list_tasks":
        t = planner.tasks(c)
        return {col: [x["title"] for x in t[col]] for col in ("now", "next", "later") if t[col]} or "The task list is empty."
    if name == "finish_task":
        t = planner.tasks(c)
        hit = match_one([x for col in ("now", "next", "later") for x in t[col]], args.get("words"), "title", "task")
        planner.move_task(c, hit["id"], "done")
        state["did"].append(f'ticked off "{hit["title"]}"')
        return {"done": hit["title"]}
    if name == "habits":
        day = datetime.date.today().isoformat()
        if str(args.get("tick") or "").strip():
            hit = match_one(planner.habits(c, day), args.get("tick"), "title", "habit")
            if not hit["done"]:
                planner.toggle_habit(c, hit["id"], day)
                state["did"].append(f'ticked "{hit["title"]}" for today')
        return [{"habit": h["title"], "done_today": h["done"], "streak_days": h["streak"]} for h in planner.habits(c, day)] or "No habits are set up."
    if name == "calculate":
        return {"result": calc(args.get("expression"))}
    if name == "grade_needed":
        return grade_needed(args.get("have"), args.get("want"), args.get("weight"))
    if name == "read_note":
        r = c.execute("SELECT id, project, text FROM notes WHERE id = ?", (int(args.get("id") or 0),)).fetchone()
        if not r:
            raise AssistantError("There is no note with that id")
        if r["project"] in office:
            state["left_out"] += 1
            raise AssistantError("That note is the Kind Koalas office's. It can't be read by an online brain.")
        state["sources"][r["id"]] = {"id": r["id"], "project": r["project"], "snippet": " ".join(r["text"].split())[:140]}
        return {"project": r["project"], "text": r["text"][:5000]}
    if name == "class_overview":
        return class_overview(c) or "There are no classes or research projects yet."
    if name == "set_reminder":
        due = any_due(args.get("when"), default_hour=9)
        remind(c, args.get("text"), due)
        state["did"].append(f'set a reminder for {day_words(due)}: {" ".join(str(args.get("text")).split())[:80]}')
        return {"reminder_set_for": day_words(due)}
    if name == "list_reminders":
        return [{"text": r["text"], "when": r["when"]} for r in reminders(c)] or "No reminders are waiting."
    if name == "forget":
        hit = match_one(memory(c), args.get("words"), "text", "remembered fact")
        forget(c, hit["id"])
        state["did"].append(f'forgot "{hit["text"][:80]}"')
        return {"forgot": hit["text"]}
    return None
