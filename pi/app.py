# Research Hub - Pi touchscreen app.
#
# Runs on the Raspberry Pi and serves the full-screen touch page at
# http://localhost:8800. It talks to:
#   - the hub on your PC (relays between chat tabs)
#   - the Kind Koala office on your PC (Coco chat)
#   - Groq (voice to text)
#   - the local brain: llama.cpp's llama-server on this Pi (understands commands, calls tools, writes notebooks)
#   - a Bluetooth speaker, if one is connected (spoken replies; silent otherwise)
#   - connectors (Gmail, feeds, calendar, webhook, Telegram) set up on the /connectors page
# and is the second brain: projects, teams, playbooks and memory live here in
# memory.db, written out as markdown in brain/ (see brain.py).
#
# The touch screen uses it directly. From anywhere else (phone, laptop) it is
# reached through "tailscale serve" and needs pi_token.
#
# Settings live in config.json next to this file (install.sh creates it).

import asyncio
import json
import random
import re
import secrets
import base64
import shutil
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlencode

from aiohttp import ClientSession, ClientTimeout, FormData, web

import brain
import flows
import flowx
import planner
import connectors
import ideas
import study
import pages
import logins
import worldmap
import missions
import vault
import vault_import   # Resource Vault: import every link in a pasted summary
import mystuff
import nextup
import submits
import extras
import sites
import devices
import assistant
import quick
import nfc
import daily
import deck
import hardware
import patterns
import cards
import lessons
import lessonplay
import watchlist
import talkbutton
import sparequota
import apianything     # Any site: website reads through api-anything on the PC (pi/apianything.py)
import screencare
import photomarks
import photoread
import hdmihands      # HDMI eyes and Pico hands: see and work another computer (pi/hdmihands.py)
import connects
import pclink
import papers
import blocks
import kits
import uiprompt       # rich answers in the office's UI language (pi/uiprompt.py)
import trash
import pilot
import watcher
import factory
import workspace
import ahead, heartbeat, pulses  # noqa: E401  (Ready for you, Coco's check-ins, the heartbeat list)
import smarts  # Coco learns: when help is welcome, what you're doing now, lessons overnight, better ideas (pi/smarts.py)

HERE = Path(__file__).parent
CONFIG_FILE = HERE / "config.json"
DB_FILE = HERE / "memory.db"

DEFAULTS = {
    "hub_url": "http://YOUR-PC.YOUR-TAILNET.ts.net:8794",
    "hub_token": "",
    "office_url": "http://YOUR-PC.YOUR-TAILNET.ts.net:8792",
    "office_token": "",
    "learn_url": "",                # LearnHarness on the PC; blank = the hub's PC on port 3000
    "groq_api_key": "",
    "assistant_url": "",      # the assistant's brain; blank = the model on this Pi (llm_url)
    "stt_url": "http://127.0.0.1:8081",   # speech-to-text on this Pi (whisper.cpp's server), used when Groq can't be reached
    "talk_button_pin": "",                # GPIO number of the push-to-talk button, blank for none (Apps > Talk button sets it)
    "voice_words": "",        # extra words for speech-to-text (commas between); class and project names are added by themselves
    "assistant_relay": False,  # True: the address is a free pool (FreeLLMAPI) that passes questions on to online companies
    "assistant_fallback": True,  # the chosen brain is down or over its limit: the Pi's own brain answers instead
    "assistant_model": "",
    "assistant_key": "",
    "assistant_daily_tokens": 200000,     # an online brain stops for the day after this many tokens; 0 = no limit
    "llm_url": "http://127.0.0.1:8080",   # llama-server on this Pi (install.sh sets it up)
    "llm_vision": False,                  # true once a vision model is loaded, to read photos
    "photo_ocr": True,                    # read the words on photos on the Pi with indra-ocr, when it is installed (pi/photoread.py)
    "ocr_threads": 4,                     # cores the photo reader may use
    "port": 8800,
    "pi_token": "",                 # needed for any access that isn't the Pi's own screen
    "brain_dir": "",                # where the markdown copy goes; default: brain/ next to this file
}


def load_config():
    cfg = dict(DEFAULTS)
    if CONFIG_FILE.exists():
        cfg.update(json.loads(CONFIG_FILE.read_text()))
    return cfg


CFG = load_config()


STUFF_FILE = None          # set to ui/mystuff.json when the app is really started (never in tests)


def brain_dir():
    return Path(CFG.get("brain_dir") or HERE / "brain")


class AppError(Exception):
    pass


# ---------------- memory (SQLite) ----------------

@contextmanager
def db():
    """One connection per use: commits on success, rolls back on error, always closes."""
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    conn = sqlite3.connect(DB_FILE)
    conn.execute("PRAGMA journal_mode=WAL")  # gentler on the SD card and safe if power is cut mid-write
    conn.close()
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS projects (name TEXT PRIMARY KEY)")
        c.execute("CREATE TABLE IF NOT EXISTS filed_replies (watch_id TEXT PRIMARY KEY, note_id INTEGER)")
        c.execute("CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, project TEXT, kind TEXT, text TEXT, created REAL)")
        c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(text, content='notes', content_rowid='id')")
        c.execute("CREATE TRIGGER IF NOT EXISTS notes_ai AFTER INSERT ON notes BEGIN INSERT INTO notes_fts(rowid, text) VALUES (new.id, new.text); END")
        c.execute("CREATE TRIGGER IF NOT EXISTS notes_ad AFTER DELETE ON notes BEGIN INSERT INTO notes_fts(notes_fts, rowid, text) VALUES ('delete', old.id, old.text); END")
        brain.init_brain(c)
        connectors.init(c)
        study.init(c)
        pages.init(c)
        logins.init(c)
        ideas.init(c)
        flows.init(c)
        planner.init(c)
        missions.init(c)
        vault.init(c)
        mystuff.init(c)
        nextup.init(c)
        submits.init(c)
        extras.init(c)
        sites.init(c)
        devices.init(c)
        assistant.init(c)
        nfc.init(c)
        deck.init(c)
        patterns.init(c)
        watcher.init(c)
        papers.init(c)
        blocks.init(c)
        kits.init(c)
        trash.init(c)        # last: it hooks the delete of every table above (pi/trash.py)


MATERIAL = {"reply", "note", "photo", "email", "voice", "link", "source"}


def add_note(project, kind, text):
    project = (project or "General").strip() or "General"
    with db() as c:
        c.execute("INSERT OR IGNORE INTO projects (name) VALUES (?)", (project,))
        cur = c.execute("INSERT INTO notes (project, kind, text, created) VALUES (?,?,?,?)", (project, kind, text, time.time()))
        if kind in MATERIAL:
            brain.after_new_material(c, project)
        brain.export_project(c, project, brain_dir())
        return cur.lastrowid


def link_note_in(c, project, text):
    """add_note for code that already holds a database connection: saves a link note."""
    c.execute("INSERT INTO notes (project, kind, text, created) VALUES (?,?,?,?)", (project, "link", text, time.time()))
    brain.after_new_material(c, project)
    brain.export_project(c, project, brain_dir())


def search_notes(query, project=None, limit=6):
    words = re.findall(r"\w+", query or "")
    # Skip filler words so a spoken question matches on the words that matter.
    stop = {"what", "did", "the", "a", "an", "about", "say", "said", "was", "is", "in", "of", "on", "for", "to", "my", "me", "i", "and", "last", "week"}
    keep = [w for w in words if w.lower() not in stop] or words
    with db() as c:
        if not keep:
            sql, args = "SELECT * FROM notes", []
            if project:
                sql += " WHERE project = ?"; args.append(project)
            return [dict(r) for r in c.execute(sql + " ORDER BY created DESC LIMIT ?", (*args, limit))]
        match = " OR ".join(f'"{w}"' for w in keep)
        sql = "SELECT notes.* FROM notes_fts JOIN notes ON notes.id = notes_fts.rowid WHERE notes_fts MATCH ?"
        args = [match]
        if project:
            sql += " AND notes.project = ?"; args.append(project)
        return [dict(r) for r in c.execute(sql + " ORDER BY rank LIMIT ?", (*args, limit))]


def file_finished_replies(state):
    """Save each reply the hub reports as finished into its project's memory, once. Returns the newly filed ones."""
    new = []
    for w in state.get("watches") or []:
        if w.get("status") != "done" or not w.get("reply"):
            continue
        with db() as c:
            if c.execute("SELECT 1 FROM filed_replies WHERE watch_id = ?", (w["id"],)).fetchone():
                continue
        note_id = add_note(w.get("project"), "reply", f"[reply from {w['target']}]\n{w['reply']}")
        with db() as c:
            c.execute("INSERT OR IGNORE INTO filed_replies (watch_id, note_id, relay_id) VALUES (?, ?, ?)", (w["id"], note_id, w.get("relay_id")))
        new.append(w["id"])
    # Disagreement check: once every chat in a fan-out has answered, compare the answers.
    watches = state.get("watches") or []
    for rid in {w.get("relay_id") for w in watches if w["id"] in new and w.get("relay_id")}:
        group = [w for w in watches if w.get("relay_id") == rid]
        if len(group) >= 2 and all(w["status"] != "waiting" for w in group):
            with db() as c:
                ids = [r["note_id"] for r in c.execute("SELECT note_id FROM filed_replies WHERE relay_id = ?", (rid,))]
                if len(ids) >= 2:
                    brain.queue_job(c, "compare", group[0].get("project") or "General", {"notes": sorted(ids), "relay_id": rid})
    return new


def as_targets(to):
    return [to] if isinstance(to, str) else [str(t) for t in (to or [])]


# ---------------- outside services ----------------

async def hub(app, method, path, body=None, timeout=45):
    if not CFG["hub_token"]:
        raise AppError("The hub token isn't set in config.json")
    try:
        async with app["http"].request(method, CFG["hub_url"].rstrip("/") + path, json=body,
                                       headers={"Authorization": "Bearer " + CFG["hub_token"]},
                                       timeout=ClientTimeout(total=timeout)) as r:
            data = await r.json(content_type=None)
            if r.status >= 400:
                raise AppError(data.get("error") or f"Hub error {r.status}")
            return data
    except AppError:
        raise
    except Exception as e:
        raise AppError(f"Can't reach the hub on your PC ({type(e).__name__}). Is the PC on and is this Pi on Tailscale?")


async def llm_json(app, system, user):
    """Ask the local model for a JSON object. Returns None if the model isn't available."""
    out = await brain.organizer(app, CFG, system, user, as_json=True, timeout=90)
    return out if isinstance(out, dict) else None


async def llm_text(app, system, user):
    return await brain.organizer(app, CFG, system, user, timeout=180)


# ---------------- spoken replies (Bluetooth only) ----------------

async def run(*cmd, data=None, timeout=10):
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdin=asyncio.subprocess.PIPE if data is not None else None,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(data), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        raise
    return proc.returncode, out


async def bluetooth_sink():
    """Name of the connected Bluetooth audio output, or None. Sound is only ever sent there."""
    if not shutil.which("pactl"):
        return None
    try:
        code, out = await run("pactl", "list", "short", "sinks", timeout=4)
    except Exception:
        return None
    for line in out.decode(errors="replace").splitlines():
        parts = line.split("\t")
        if len(parts) > 1 and parts[1].startswith("bluez"):
            return parts[1]
    return None


async def say_aloud(app, text, sink):
    try:
        code, wav = await run("espeak-ng", "-s", "165", "--stdout", text, timeout=30)
        if code != 0 or not wav:
            return
        proc = await asyncio.create_subprocess_exec(
            "paplay", f"--device={sink}", stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        app["speaking"] = proc
        await proc.communicate(wav)
    except Exception:
        pass
    finally:
        app["speaking"] = None


def stop_speaking(app):
    proc = app.get("speaking")
    if proc and proc.returncode is None:
        proc.kill()


# ---------------- command understanding ----------------

ACTIONS = {"relay", "watch", "coco", "note", "ask", "unknown"}


QUICK_PREFIX = {
    "audit": "Audit this for factual errors, weak methodology and unsupported claims. List each problem with a fix:",
    "fact-check": "Fact-check every claim below. Mark each as supported, unsupported or wrong, with a source:",
    "factcheck": "Fact-check every claim below. Mark each as supported, unsupported or wrong, with a source:",
    "check": "Check this for mistakes and say what you'd change:",
    "review": "Review this and point out what's strong and what's weak:",
    "critique": "Critique this honestly. What's wrong or missing?",
    "simplify": "Rewrite this so a high school student can follow it, keeping every key point:",
    "explain": "Explain this clearly, step by step:",
    "continue": "Here is another model's answer. Build on it and fill any gaps:",
}


TAB_HOSTS = {}   # "profile/tab" -> site, refreshed whenever the hub state is read


def remember_hosts(state):
    TAB_HOSTS.clear()
    TAB_HOSTS.update({f"{p}/{t['name']}": (t.get("host") or "") for p, ts in state.get("profiles", {}).items() for t in ts})


def brand(host):
    """claude.ai -> claude, gemini.google.com -> gemini, www.perplexity.ai -> perplexity, 127.0.0.1:8000 -> ''"""
    parts = [x for x in re.split(r"[.:]", (host or "").lower()) if x and not x.isdigit() and x not in ("www", "com", "ai", "org", "net", "google", "chat", "app")]
    return parts[0] if parts else ""


def mentioned_tabs(part, tabs):
    """Chat tabs named in some words, in the order mentioned. A tab can be called by its full name,
    its first word ("claude" for "Claude Science Brain Imaging") or its site ("gemini"); when a word
    fits several tabs, the one whose name it is wins over the one whose site it is."""
    part = part.lower()
    found = {}  # keyword -> list of (score, position, tab)
    for t in tabs:
        name = t.split("/", 1)[1].lower()
        words = re.findall(r"[a-z0-9]+", name)
        keys = [(name, 3)] + ([(words[0], 2)] if words else []) + ([(brand(TAB_HOSTS.get(t)), 1)] if brand(TAB_HOSTS.get(t)) else [])
        for k, score in keys:
            m = re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", part)
            if m:
                found.setdefault(k, []).append((score, m.start(), t))
    picks = {}
    for k, hits in found.items():
        top = max(h[0] for h in hits)
        best = [h for h in hits if h[0] == top]
        if len(best) == 1:
            score, pos, t = best[0]
            if t not in picks or pos < picks[t]:
                picks[t] = pos
    # a longer keyword that contains a shorter one (full name vs first word) is the same mention
    return [t for t, _ in sorted(picks.items(), key=lambda kv: kv[1])]


def rule_based(text, tabs):
    """Fallback when the local model isn't running. Deliberately strict."""
    t = text.strip()
    low = t.lower()
    m = re.match(r"(note|remember|save)\b[:,]?\s*(?:to\s+|that\s+)?(.+)", low)
    if m:
        return {"action": "note", "text": t[m.start(2):]}
    # "get Claude to audit what Gemini said" / "have Perplexity fact-check gemini"
    m = re.search(r"\b(?:get|have|ask|tell)\s+(.+?)\s+(?:to\s+)?(audit|fact[- ]?check|check|review|simplify|explain|critique|continue)\b(.*)", low)
    if m:
        dests, srcs = mentioned_tabs(m.group(1), tabs), mentioned_tabs(m.group(3), tabs)
        srcs = [x for x in srcs if x not in dests]
        if dests and len(srcs) == 1:
            verb = m.group(2).replace(" ", "-")
            return {"action": "relay", "from": srcs[0], "to": dests, "prefix": QUICK_PREFIX.get(verb, QUICK_PREFIX["review"])}
    m = re.match(r"(ask|tell)\s+coco\b[:,]?\s*(.+)|coco[:,]\s*(.+)", low)
    if m:
        start = m.start(2) if m.group(2) else m.start(3)
        return {"action": "coco", "text": t[start:]}
    if re.search(r"\b(relay|send|forward)\b", low):
        hits = mentioned_tabs(low, tabs)
        if len(hits) >= 2:
            return {"action": "relay", "from": hits[0], "to": hits[1:]}
    m = re.match(r"(watch|wait for|tell me when)\s+(.+)", low)
    if m:
        hits = mentioned_tabs(m.group(2), tabs)
        if len(hits) == 1:
            return {"action": "watch", "target": hits[0]}
    if re.match(r"(what|when|find|search|did|which|how)\b", low):
        return {"action": "ask", "text": t}
    return {"action": "unknown"}


def pc_quick_task(text):
    """'how much disk space is on my PC', 'PC battery?', 'screenshot my computer' -> the built-in task to run."""
    low = text.lower()
    if not re.search(r"\b(pc|computer|laptop|desktop)\b", low):
        return None
    if re.search(r"\b(screenshot|screen ?shot|what'?s on (the |my )?screen)\b", low):
        return "screenshot"
    if re.search(r"\b(disk|storage|space|battery|charge|charging|memory|ram|uptime|status|on for|is .* on)\b", low) \
            and not re.search(r"\b(lock|sleep|shut ?down|restart|open)\b", low):
        return "status"
    return None


STEP_VERBS = r"(save|note|remember|send|relay|forward|create|make|start|file|watch|tell|ask|get|add|summari[sz]e|check|find|search|put|move)"


def several_steps(text):
    """'save X and get Claude to Y' is two jobs; 'send Gemini to Claude and Perplexity' is one."""
    return bool(re.search(r"(\band\b|\bthen\b|;|,)\s*(also\s+)?" + STEP_VERBS + r"\b", text.lower()))


async def understand(app, text, tabs, use_model=True):
    """One quick action from a command. The /api/command route uses rules only (use_model=False);
    multi-step requests go to the tool-calling Organizer instead (run_agent)."""
    system = (
        "You turn a spoken command into exactly one JSON action. Allowed actions:\n"
        '{"action":"relay","from":"<tab>","to":["<tab>", ...]}  move the latest reply from one chat tab to one or more others\n'
        '{"action":"watch","target":"<tab>"}  say when the reply in that tab is finished\n'
        '{"action":"coco","text":"<message>"}  send a message to Coco, the office assistant\n'
        '{"action":"note","text":"<note>"}  save a note\n'
        '{"action":"ask","text":"<question>"}  answer a question from saved notes and past relays\n'
        '{"action":"unknown"}  anything else or if unsure\n'
        f"Tabs you may use, copied exactly: {json.dumps(tabs)}\n"
        "Reply with the JSON object only."
    )
    out = await llm_json(app, system, text) if use_model else None
    source = "model"
    if not isinstance(out, dict) or out.get("action") not in ACTIONS:
        out, source = rule_based(text, tabs), "rules"
    # Never trust the model with targets it invented.
    if out["action"] == "relay":
        to = as_targets(out.get("to"))
        if out.get("from") not in tabs or not to or any(t not in tabs for t in to) or out.get("from") in to:
            out = {"action": "unknown"}
        else:
            out["to"] = list(dict.fromkeys(to))
    if out["action"] == "watch" and out.get("target") not in tabs:
        out = {"action": "unknown"}
    if out["action"] in ("coco", "note", "ask") and not str(out.get("text", "")).strip():
        out = {"action": "unknown"}
    out["source"] = source
    return out


# ---------------- routes ----------------

PROXY_HEADERS = ("X-Forwarded-For", "X-Forwarded-Host", "Tailscale-User-Login")


def is_local(request):
    """The Pi's own screen. Anything coming through tailscale serve carries proxy headers."""
    return request.remote in ("127.0.0.1", "::1") and not any(h in request.headers for h in PROXY_HEADERS)


@web.middleware
async def errors(request, handler):
    if request.path.startswith("/api/") and not is_local(request):
        if not CFG.get("pi_token"):
            return web.json_response({"error": "Remote access is off. Set pi_token in config.json on the Pi."}, status=403)
        given = request.headers.get("Authorization", "")[7:]
        if not secrets.compare_digest(given, CFG["pi_token"]):
            return web.json_response({"error": "bad or missing token"}, status=401)
    try:
        return await handler(request)
    except AppError as e:
        return web.json_response({"error": str(e)}, status=502)
    except (brain.BrainError, connectors.ConnectorError, study.StudyError, ideas.IdeaError, flows.FlowError, planner.PlanError, missions.MissionError) as e:
        return web.json_response({"error": str(e)}, status=400)
    except (KeyError, json.JSONDecodeError) as e:
        return web.json_response({"error": f"bad request: {e}"}, status=400)


UI = HERE / "ui"          # the touchscreen: Home plus the School, Research, Office and Coding realms
UI_FILE = re.compile(r"(pi-hub-[a-z0-9-]+\.html|pihub-live\.(js|css)|hub(?:-[a-z0-9]+)*\.(js|css)|art-[a-z]+\.(webp|jpg|png))")


async def index(request):
    return web.FileResponse(UI / "hub.html", headers={"Cache-Control": "no-cache"})


async def v6_home(request):
    return web.FileResponse(UI / "pi-hub-home-v6.html")


async def classic(request):
    return web.FileResponse(HERE / "index.html")


VENDOR_FILE = re.compile(r"(katex|diff2html|simple-keyboard|canvas-confetti|jsxgraph|perfect-freehand)/(fonts/)?[A-Za-z0-9_-]+(\.[a-z]+)?\.(js|mjs|css|woff2)|radiant/[a-z-]+\.html|uilang/uilang\.(js|css)")   # third-party browser libraries, plus the office's UI language (tools/sync_uilang.py); see ui/vendor/README.md


async def vendor_file(request):
    name = request.match_info["name"]
    if not VENDOR_FILE.fullmatch(name) or not (UI / "vendor" / name).is_file():
        raise web.HTTPNotFound()
    headers = {"Cache-Control": "max-age=86400"}
    if name.endswith(".mjs"):
        headers["Content-Type"] = "text/javascript"
    return web.FileResponse(UI / "vendor" / name, headers=headers)


async def ui_file(request):
    name = request.match_info["name"]
    if not UI_FILE.fullmatch(name) or not (UI / name).is_file():
        raise web.HTTPNotFound()
    return web.FileResponse(UI / name, headers={"Cache-Control": "no-cache"})


async def status(request):
    app = request.app
    out = {"hub": False, "office": False, "brain": False, "voice": bool(CFG["groq_api_key"]) or await stt_up(app), "office_url": CFG["office_url"],
           "bluetooth": bool(await bluetooth_sink())}
    try:
        await hub(app, "GET", "/api/state"); out["hub"] = True
    except AppError:
        pass
    try:
        async with app["http"].get(CFG["office_url"], timeout=ClientTimeout(total=4)) as r:
            out["office"] = r.status < 500
    except Exception:
        pass
    out["brain"] = await llm_up(app)
    out["system"] = await pi_stats()
    with db() as c:
        out["jobs_waiting"] = c.execute("SELECT COUNT(*) FROM jobs WHERE status='pending'").fetchone()[0]
        out["inbox_new"] = c.execute("SELECT COUNT(*) FROM inbox WHERE status='new' AND NOT (COALESCE(ext_id, '') LIKE 'rss:%' OR COALESCE(ext_id, '') LIKE 'json:%')").fetchone()[0]
        out["connector_problems"] = c.execute("SELECT COUNT(*) FROM connectors WHERE enabled=1 AND last_error IS NOT NULL").fetchone()[0]
    return web.json_response(out)


async def pi_stats():
    """Temperature, memory, disk and power warnings on a Raspberry Pi. Empty on other computers."""
    out = {}
    try:
        out["temp_c"] = round(int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000, 1)
    except (OSError, ValueError):
        pass
    try:
        mem = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines() if ":" in line)
        total, avail = (int(mem[k].split()[0]) for k in ("MemTotal", "MemAvailable"))
        out["ram_used_pct"] = round(100 * (total - avail) / total)
    except (OSError, KeyError, ValueError):
        pass
    try:
        du = shutil.disk_usage(HERE)
        out["disk_free_gb"] = round(du.free / 1e9, 1)
    except OSError:
        pass
    if shutil.which("vcgencmd"):
        try:
            _, raw = await run("vcgencmd", "get_throttled", timeout=3)
            bits = int(raw.decode().strip().split("=")[1], 16)
            # bit 0 under-voltage now, bit 2 throttled now, bit 16 under-voltage has happened
            out["power_problem"] = bool(bits & 0x1 or bits & 0x10000)
            out["throttled"] = bool(bits & 0x4)
        except Exception:
            pass
    return out


async def llm_up(app):
    """llama-server answers /health with 200 once the model is loaded."""
    try:
        async with app["http"].get(CFG["llm_url"].rstrip("/") + "/health", timeout=ClientTimeout(total=3)) as r:
            return r.status == 200
    except Exception:
        return False


async def hub_state(request):
    state = await hub(request.app, "GET", "/api/state")
    with db() as c:
        state["study_made"] = study.on_watches(c, state.get("watches"))
        mine = {r["watch_id"] for r in c.execute("SELECT watch_id FROM study_jobs WHERE watch_id IS NOT NULL")}
    state["flows_done"] = await flows.tick(request.app, state)
    state["newly_filed"] = file_finished_replies({**state, "watches": [w for w in state.get("watches") or [] if w["id"] not in mine]})
    extra = request.app["agent_pending"]
    for item in state["pending"]:
        item["agents"] = [a["name"] for a in extra.get(item["id"], {}).get("agents", [])]
    state["pending"] += [p for p in extra.values() if p.get("local")]
    state["pc_pending"] = list(request.app["pc_pending"].values())
    return web.json_response(state)


async def watch(request):
    body = await request.json()
    return web.json_response(await hub(request.app, "POST", "/api/watch", {"target": body["target"], "project": body.get("project", "")}))


async def watch_dismiss(request):
    return web.json_response(await hub(request.app, "POST", f"/api/watches/{request.match_info['id']}/dismiss", {}))


async def make_pending(app, project, source=None, text=None, to=(), prefix="", members=()):
    """One pending item to confirm: from a chat tab (source) or your own text, to tabs and/or team members."""
    with db() as c:
        mem = brain.get_members(c, members) if members else []
    tabs, prefixes, agents = brain.split_members(mem, prefix)
    for t in as_targets(to):
        if t not in tabs:
            tabs.append(t)
    if not tabs and not agents:
        raise AppError("Pick at least one destination")
    if source and source in tabs:
        raise AppError("The source chat can't also be a destination")
    if tabs:
        body = {"to": tabs, "prefix": prefix, "prefixes": prefixes, "confirm": True, "project": project, "submit": True}
        data = await hub(app, "POST", "/api/relay" if source else "/api/send", {**body, "from": source} if source else {**body, "text": text})
        if agents:
            app["agent_pending"][data["id"]] = {"agents": agents, "project": project}
        data["agents"] = [a["name"] for a in agents]
        return data
    raw = (await hub(app, "GET", f"/api/grab?from={source}"))["text"] if source else text
    item = {"id": "local-" + uuid.uuid4().hex[:8], "local": True, "status": "pending", "from": source, "to": [], "raw": raw,
            "text": raw, "agents": [a["name"] for a in agents], "_agents": agents, "project": project, "created": time.time()}
    app["agent_pending"][item["id"]] = {**item, "agents": agents}
    return {k: v for k, v in item.items() if k != "_agents"}


async def relay(request):
    body = await request.json()
    if not body.get("from") and not (body.get("text") or "").strip():
        raise AppError("Pick a chat to take the reply from, or type the text to send")
    return web.json_response(await make_pending(request.app, body.get("project", ""), source=body.get("from"),
                                                text=body.get("text"), to=body.get("to") or [], prefix=body.get("prefix", ""),
                                                members=body.get("members") or []))


async def relay_confirm(request):
    body = await request.json() if request.can_read_body else {}
    pid = request.match_info["id"]
    extra = request.app["agent_pending"].pop(pid, None)
    if extra and extra.get("local"):
        project = body.get("project") or extra["project"] or "General"
        with db() as c:
            for a in extra["agents"]:
                brain.queue_job(c, "agent", project, {**a, "text": extra["raw"]})
        add_note(project, "relay", f"[{extra.get('from') or 'your text'} -> {', '.join(a['name'] for a in extra['agents'])}]\n{extra['raw']}")
        return web.json_response({"status": "sent", "results": [], "agents": [a["name"] for a in extra["agents"]]})
    data = await hub(request.app, "POST", f"/api/pending/{pid}/confirm", {})
    with db() as c:
        is_study = bool(c.execute("SELECT 1 FROM study_jobs WHERE pending_id = ?", (pid,)).fetchone())
        if is_study:
            study.on_sent(c, pid, data.get("results"))
    if is_study:  # a study request isn't a note-worthy relay; its reply becomes the study material
        return web.json_response(data)
    if extra:
        with db() as c:
            for a in extra["agents"]:
                brain.queue_job(c, "agent", body.get("project") or extra["project"] or "General", {**a, "text": data.get("raw") or data.get("text", "")})
    # Every relay that goes out is also filed in this project's memory.
    to = ", ".join(r["to"] for r in data.get("results", []) if r.get("ok")) or ", ".join(as_targets(data.get("to")))
    add_note(body.get("project") or data.get("project"), "relay", f"[{data.get('from')} -> {to}]\n{data.get('text', '')}")
    return web.json_response(data)


async def relay_cancel(request):
    pid = request.match_info["id"]
    with db() as c:
        study.on_cancel(c, pid)
    with db() as c:  # cancelling a playbook step rewinds the run, so that step can be prepared again
        c.execute("UPDATE runs SET step = step - 1, status = 'running', pending_id = NULL WHERE pending_id = ? AND step > 0", (pid,))
    extra = request.app["agent_pending"].pop(pid, None)
    if extra and extra.get("local"):
        return web.json_response({"status": "cancelled"})
    return web.json_response(await hub(request.app, "POST", f"/api/pending/{pid}/cancel", {}))


def hotwords():
    """The names you say most (classes, research projects, repos, plus your own list), given to the speech-to-text as a hint.
    Office names are left out, since the audio goes to an online service."""
    try:
        with db() as c:
            office = assistant.office_projects(c)
            names = [r["name"] for r in c.execute("SELECT name FROM projects WHERE kind IN ('school', 'research') ORDER BY name") if r["name"] not in office]
    except Exception:
        names = []
    extra = [w.strip() for w in str(CFG.get("voice_words") or "").split(",") if w.strip()]
    out = ", ".join(dict.fromkeys(extra + names))
    return out[:600].rsplit(",", 1)[0] if len(out) > 600 else out


STT_SEEN = {"at": 0.0, "up": False}


async def stt_up(app):
    """Is the speech-to-text program on this Pi answering? (whisper.cpp's server; install.sh sets it up.) Asked at most once a minute."""
    url = (CFG.get("stt_url") or "").strip()
    if not url:
        return False
    if time.time() - STT_SEEN["at"] < 60:
        return STT_SEEN["up"]
    up = False
    try:
        async with app["http"].get(url.rstrip("/") + "/", timeout=ClientTimeout(total=2)) as r:
            up = r.status < 500
    except Exception:
        pass
    STT_SEEN.update(at=time.time(), up=up)
    return up


async def transcribe_here(app, audio, content_type, words):
    """Speech to text on the Pi itself, with no internet. Returns the text, or raises AppError."""
    url = (CFG.get("stt_url") or "").strip()
    if not url:
        raise AppError("Offline voice isn't set up on this Pi")
    form = FormData()
    form.add_field("file", audio, filename="speech.webm", content_type=content_type or "audio/webm")
    form.add_field("response_format", "json")
    form.add_field("temperature", "0.0")
    if words:
        form.add_field("prompt", words)
    try:
        async with app["http"].post(url.rstrip("/") + "/inference", data=form, timeout=ClientTimeout(total=90)) as r:
            data = await r.json(content_type=None)
            if r.status != 200 or not isinstance(data, dict) or data.get("error"):
                raise AppError(f"The Pi's own voice program refused the audio ({r.status})")
            STT_SEEN.update(at=time.time(), up=True)
            return " ".join((data.get("text") or "").split())
    except AppError:
        raise
    except Exception as e:
        STT_SEEN.update(at=time.time(), up=False)
        raise AppError(f"The Pi's own voice program isn't answering ({type(e).__name__})")


async def transcribe(request):
    """Speech to text. Groq when there is a key and internet (fast and accurate); otherwise the small model on this Pi."""
    audio = await request.read()
    if not audio:
        raise AppError("No audio was recorded")
    words, why = hotwords(), ""
    if CFG["groq_api_key"]:
        form = FormData()
        form.add_field("file", audio, filename="speech.webm", content_type=request.content_type or "audio/webm")
        form.add_field("model", "whisper-large-v3-turbo")
        if words:                                # your own names, so "AP Chem" isn't heard as "a p come"
            form.add_field("prompt", words)
        try:
            async with request.app["http"].post("https://api.groq.com/openai/v1/audio/transcriptions", data=form,
                                                headers={"Authorization": "Bearer " + CFG["groq_api_key"]},
                                                timeout=ClientTimeout(total=45)) as r:
                data = await r.json(content_type=None)
                if r.status == 200:
                    return web.json_response({"text": (data.get("text") or "").strip(), "by": "groq"})
                why = f"Groq refused the audio ({r.status}): {str(data)[:160]}"
        except Exception as e:
            why = f"Couldn't reach Groq ({type(e).__name__})."
    else:
        why = "The Groq key isn't set, so online voice is off."
    try:                                         # no key, no internet, or Groq said no: the Pi does it itself
        return web.json_response({"text": await transcribe_here(request.app, audio, request.content_type, words), "by": "pi"})
    except AppError as e:
        raise AppError(f"{why} {e}.")


async def coco(request):
    text = (await request.json())["text"].strip()
    if not CFG["office_token"]:
        raise AppError("The office token isn't set in config.json")
    try:
        async with request.app["http"].post(CFG["office_url"].rstrip("/") + "/api/agents/coco/chat", json={"text": text},
                                            headers={"Authorization": "Bearer " + CFG["office_token"]},
                                            timeout=ClientTimeout(total=100)) as r:
            data = await r.json(content_type=None)
            if r.status != 200:
                raise AppError(f"The office answered {r.status}")
    except AppError:
        raise
    except Exception as e:
        raise AppError(f"Can't reach the office on your PC ({type(e).__name__})")
    plan = data.get("plan") if isinstance(data, dict) else None
    reply = (plan or {}).get("message") or (data.get("message") if isinstance(data, dict) else None) or json.dumps(data)[:1000]
    return web.json_response({"reply": reply})


async def projects(request):
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT name, kind FROM projects ORDER BY name")]
    return web.json_response({"projects": [r["name"] for r in rows] or ["General"],
                              "kinds": {r["name"]: r["kind"] or "general" for r in rows}})


async def project_add(request):
    body = await request.json()
    name = body["name"].strip()
    kind = body.get("kind") or "general"
    if not name:
        raise AppError("Give the project a name")
    if kind not in brain.PROJECT_KINDS:
        raise AppError("A project is general, research or school")
    with db() as c:
        c.execute("INSERT INTO projects (name, kind) VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET kind = excluded.kind", (name, kind))
        brain.export_project(c, name, brain_dir())
    return web.json_response({"ok": True})


async def notes_list(request):
    return web.json_response({"notes": search_notes(request.query.get("q", ""), request.query.get("project") or None, limit=30)})


async def notes_add(request):
    body = await request.json()
    text = body["text"].strip()
    if not text:
        raise AppError("The note is empty")
    return web.json_response({"id": add_note(body.get("project"), "note", text)})


def vault_call(fn, *args):
    try:
        return fn(*args)
    except vault.VaultError as e:
        raise AppError(str(e)) from e


async def vault_links(request):
    if request.method == "GET":
        with db() as c:
            rows = vault.list_links(c, request.query.get("q", ""), request.query.get("project", ""), request.query.get("status", ""))
        return web.json_response({"links": rows})
    body = await request.json()
    with db() as c:
        link_id = vault_call(vault.add_link, c, body)
    return web.json_response({"id": link_id})


async def vault_import_paste(request):
    """A pasted summary: every link in it into the vault, the whole paste as a notebook page (pi/vault_import.py)."""
    body = await request.json()
    with db() as c:
        out = vault_call(vault_import.run, c, body.get("text", ""), body.get("source", ""), body.get("project", ""),
                         body.get("date", ""), bool(body.get("dry_run")))
    return web.json_response(out)


async def vault_link_update(request):
    body = await request.json()
    with db() as c:
        vault_call(vault.update_link, c, int(request.match_info["id"]), body)
    return web.json_response({"ok": True})


async def vault_link_delete(request):
    with db() as c:
        ok = vault.delete_link(c, int(request.match_info["id"]))
    return web.json_response({"ok": ok})


async def notebook_pages(request):
    if request.method == "GET":
        with db() as c:
            pages = vault.list_pages(c, request.query.get("q", ""), request.query.get("project", ""))
        return web.json_response({"pages": pages})
    body = await request.json()
    with db() as c:
        page_id = vault_call(vault.save_page, c, body)
    return web.json_response({"id": page_id})


async def notebook_page_delete(request):
    with db() as c:
        ok = vault.delete_page(c, int(request.match_info["id"]))
    return web.json_response({"ok": ok})


async def page_watches(request):
    if request.method == "GET":
        with db() as c:
            watches = vault.list_watches(c)
        return web.json_response({"watches": watches})
    body = await request.json()
    with db() as c:
        watch_id = vault_call(vault.add_watch, c, body)
    return web.json_response({"id": watch_id})


async def page_watch_check(request):
    with db() as c:
        try:
            result = await vault.check_watch(c, int(request.match_info["id"]), force=True)
        except vault.VaultError as e:
            raise AppError(str(e)) from e
    return web.json_response(result)


async def page_watch_delete(request):
    with db() as c:
        ok = vault.delete_watch(c, int(request.match_info["id"]))
    return web.json_response({"ok": ok})


async def answer_question(app, text, project=None, engine=None):
    """Answer from saved notes. engine "cli:claude" asks your subscription first (a class's Ask page does this);
    otherwise only the model on this Pi is used, so nothing leaves the house unless a screen asks for it."""
    hits = search_notes(text, project)
    if not hits:
        return "Nothing saved matches that yet.", []
    system = "Answer the question using only the numbered notes. Cite note numbers like [1]. If the notes don't answer it, say so."
    user = "Notes:\n" + "\n\n".join(f"[{i + 1}] ({h['project']}) {h['text'][:1500]}" for i, h in enumerate(hits)) + f"\n\nQuestion: {text}"
    answer = None
    if str(engine or "").startswith("cli:"):
        try:
            answer = await ideas.think(app, CFG, engine, system, user, as_json=False)
        except Exception:
            answer = None                      # PC off or not signed in: fall back to the Pi
    answer = answer or await llm_text(app, system, user)
    if not answer:
        closest = "\n\n".join(f"[{i + 1}] {' '.join(h['text'].split())[:260]}" for i, h in enumerate(hits[:3]))
        answer = f"No brain is available right now (the PC is off and the model on this Pi isn't running), so here is the closest thing you saved:\n\n{closest}"
    return answer, hits


async def ask(request):
    body = await request.json()
    answer, hits = await answer_question(request.app, body["text"], body.get("project") or None, body.get("engine") if body.get("project") else None)
    return web.json_response({"answer": answer, "sources": hits})


async def command(request):
    body = await request.json()
    tabs = []
    try:
        state = await hub(request.app, "GET", "/api/state")
        tabs = [f"{p}/{t['name']}" for p, ts in state["profiles"].items() for t in ts]
        remember_hosts(state)
    except AppError:
        pass
    # Clear-cut commands ("send Gemini to Claude", "note ...", "ask Coco ...") go by strict word rules: instant and exact.
    pc = pc_quick_task(body["text"])
    if pc and not several_steps(body["text"]):
        # Common PC questions: run the matching task straight away, no model needed.
        try:
            res = await agent_run_pc_task(request.app, {"task": pc})
            out = (res.get("output") or "").strip()
            reply = f"{res.get('task')}: " + (out if out else res.get("status", "")) if not res.get("waiting_for_tap") else \
                f"{res['waiting_for_tap']} is waiting for you to tap Run"
            return web.json_response({"action": "agent", "reply": reply, "actions": ["run_pc_task"], "source": "rules"})
        except AppError as e:
            return web.json_response({"action": "unknown", "source": "rules", "why": str(e)})
    quick = rule_based(body["text"], tabs)
    if quick["action"] in ("relay", "watch", "note", "coco") and not several_steps(body["text"]):
        return web.json_response(await understand(request.app, body["text"], tabs, use_model=False))
    # Everything else goes to the Organizer, which works it out with tools (several steps if needed).
    try:
        res = await run_agent(request.app, body["text"], body.get("project") or "General", tabs)
        return web.json_response({"action": "agent", **res})
    except AppError as e:
        # Model not up: a question can still be answered from saved notes by plain search.
        return web.json_response({**quick, "source": "rules", "why": str(e) if quick["action"] == "unknown" else ""})


async def speak(request):
    text = re.sub(r"\s+", " ", uiprompt.plain((await request.json())["text"])).strip()[:1500]   # a UI script is drawn, never read out (pi/uiprompt.py)
    sink = await bluetooth_sink()
    if not sink:
        return web.json_response({"spoken": False, "reason": "No Bluetooth speaker is connected"})
    if not shutil.which("espeak-ng") or not shutil.which("paplay"):
        return web.json_response({"spoken": False, "reason": "The speech tools aren't installed. Run install.sh again."})
    if not text:
        return web.json_response({"spoken": False, "reason": "Nothing to say"})
    stop_speaking(request.app)
    asyncio.create_task(say_aloud(request.app, text, sink))
    return web.json_response({"spoken": True})


async def speak_stop(request):
    stop_speaking(request.app)
    return web.json_response({"ok": True})


# ---------------- team (who does what in each project) ----------------

async def team_list(request):
    project = request.query.get("project") or "General"
    with db() as c:
        return web.json_response({"members": brain.member_rows(c, project)})


async def team_save(request):
    """Add a member, or update one when an id is given."""
    m = await request.json()
    kind = brain.check_member(m)
    project = (m.get("project") or "General").strip()
    target = m.get("target") if kind in ("tab", "brain") else ("organizer" if kind == "agent" else "")
    vals = (m["name"].strip(), kind, target, (m.get("role") or "").strip(), (m.get("orders") or "").strip())
    with db() as c:
        c.execute("INSERT OR IGNORE INTO projects (name) VALUES (?)", (project,))
        if m.get("id"):
            c.execute("UPDATE members SET name=?, kind=?, target=?, role=?, orders=? WHERE id=? AND project=?", (*vals, int(m["id"]), project))
            mid = int(m["id"])
        else:
            mid = c.execute("INSERT INTO members (project, name, kind, target, role, orders, created) VALUES (?,?,?,?,?,?,?)",
                            (project, *vals, time.time())).lastrowid
        brain.export_project(c, project, brain_dir())
    return web.json_response({"id": mid})


async def team_delete(request):
    with db() as c:
        row = c.execute("SELECT project FROM members WHERE id = ?", (int(request.match_info["id"]),)).fetchone()
        c.execute("DELETE FROM members WHERE id = ?", (int(request.match_info["id"]),))
        if row:
            brain.export_project(c, row["project"], brain_dir())
    return web.json_response({"ok": True})


# ---------------- playbooks (saved chains, one tap per step) ----------------

async def playbooks_list(request):
    project = request.query.get("project") or "General"
    with db() as c:
        out = []
        for r in c.execute("SELECT * FROM playbooks WHERE project = ? ORDER BY name", (project,)):
            steps = json.loads(r["steps"])
            try:
                labels = [brain.describe_step(c, st) for st in steps]
            except brain.BrainError:
                labels = ["(a member on this step was removed)"]
            out.append({"id": r["id"], "name": r["name"], "steps": steps, "labels": labels})
    return web.json_response({"playbooks": out})


async def playbook_save(request):
    body = await request.json()
    project = (body.get("project") or "General").strip()
    name = (body.get("name") or "").strip()
    if not name:
        raise AppError("Give the playbook a name")
    with db() as c:
        steps = brain.check_steps(c, project, body.get("steps"))
        pid = c.execute("INSERT INTO playbooks (project, name, steps, created) VALUES (?,?,?,?)",
                        (project, name, json.dumps(steps), time.time())).lastrowid
    return web.json_response({"id": pid})


async def playbook_delete(request):
    with db() as c:
        c.execute("DELETE FROM playbooks WHERE id = ?", (int(request.match_info["id"]),))
    return web.json_response({"ok": True})


def run_view(c, r):
    pb = c.execute("SELECT * FROM playbooks WHERE id = ?", (r["playbook_id"],)).fetchone()
    steps = json.loads(pb["steps"]) if pb else []
    nxt = None
    if r["status"] == "running" and r["step"] < len(steps):
        try:
            nxt = brain.describe_step(c, steps[r["step"]])
        except brain.BrainError:
            nxt = "(a member on this step was removed)"
    return {"id": r["id"], "playbook": pb["name"] if pb else "?", "project": r["project"], "step": r["step"],
            "total": len(steps), "status": r["status"], "next": nxt}


async def runs_list(request):
    project = request.query.get("project") or "General"
    with db() as c:
        rows = list(c.execute("SELECT * FROM runs WHERE project = ? AND status = 'running' ORDER BY id DESC", (project,)))
        return web.json_response({"runs": [run_view(c, r) for r in rows]})


async def advance(app, run_id):
    """Prepare the run's next step as a pending item (you still tap Send)."""
    with db() as c:
        r = c.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if not r or r["status"] != "running":
            raise AppError("That playbook run isn't active")
        steps = json.loads(c.execute("SELECT steps FROM playbooks WHERE id = ?", (r["playbook_id"],)).fetchone()["steps"])
        if r["step"] >= len(steps):
            c.execute("UPDATE runs SET status='done', updated=? WHERE id=?", (time.time(), run_id))
            raise AppError("That playbook is finished")
        step = steps[r["step"]]
        source, text = None, None
        if r["step"] == 0:
            source, text = r["source"] or None, r["question"] or None
        else:
            prev = brain.get_members(c, steps[r["step"] - 1]["members"])
            tab = next((m["target"] for m in prev if m["kind"] == "tab"), None)
            if tab:
                source = tab
            else:  # the last step was the Organizer: pass on what it wrote
                last = c.execute("SELECT text FROM notes WHERE project=? AND kind='agent' ORDER BY id DESC LIMIT 1", (r["project"],)).fetchone()
                if not last:
                    raise AppError("The Organizer hasn't finished the last step yet")
                text = last["text"]
    item = await make_pending(app, r["project"], source=source, text=text, prefix=step["instruction"], members=step["members"])
    with db() as c:
        done = r["step"] + 1 >= len(steps)
        c.execute("UPDATE runs SET step=?, status=?, pending_id=?, updated=? WHERE id=?",
                  (r["step"] + 1, "done" if done else "running", item["id"], time.time(), run_id))
    return item


async def run_start(request):
    body = await request.json()
    with db() as c:
        pb = c.execute("SELECT * FROM playbooks WHERE id = ?", (int(body["playbook"]),)).fetchone()
        if not pb:
            raise AppError("No such playbook")
        if not body.get("source") and not (body.get("question") or "").strip():
            raise AppError("Start from a chat's latest reply, or type a question")
        rid = c.execute("INSERT INTO runs (playbook_id, project, step, status, source, question, created, updated) VALUES (?,?,0,'running',?,?,?,?)",
                        (pb["id"], pb["project"], body.get("source") or "", (body.get("question") or "").strip(), time.time(), time.time())).lastrowid
    try:
        item = await advance(request.app, rid)
    except AppError:
        with db() as c:
            c.execute("UPDATE runs SET status='stopped' WHERE id=?", (rid,))
        raise
    return web.json_response({"run": rid, "pending": item})


async def run_next(request):
    return web.json_response({"pending": await advance(request.app, int(request.match_info["id"]))})


async def run_stop(request):
    with db() as c:
        c.execute("UPDATE runs SET status='stopped', updated=? WHERE id=?", (time.time(), int(request.match_info["id"])))
    return web.json_response({"ok": True})


# ---------------- flows: a question sent through the team in a set order (see flows.py) ----------------

async def flow_tick(app):
    """Read the hub's state and move any running flow along. Quietly does nothing if the PC can't be reached."""
    try:
        state = await hub(app, "GET", "/api/state", timeout=15)
    except AppError:
        return
    await flows.tick(app, state)


async def flows_list(request):
    project = request.query.get("project") or "General"
    with db() as c:
        mates = [m for m in brain.member_rows(c, project) if m["kind"] in ("tab", "brain")]
        active = flows.team(c, project)
        rows = flows.listing(c, project, request.query.get("closed") == "1")
        return web.json_response({"flows": rows, "kinds": [{"id": k, **v} for k, v in flows.KINDS.items()], "team": mates, "active": len(active),
                                  "rules": flows.saved_rules(c, project), "summarizer": flows.default_engine(c, project)})


async def flow_recommend(request):
    body = await request.json()
    with db() as c:
        count = len(flows.team(c, body.get("project") or "General"))
    kind, why = flows.recommend(body.get("question"), count)
    return web.json_response({"kind": kind, "name": flows.KINDS[kind]["name"], "why": why})


async def flow_create(request):
    body = await request.json()
    project = (body.get("project") or "General").strip()
    with db() as c:
        fid = flows.create(c, project, body.get("question"), body.get("kind"), body.get("picks"), body.get("steps"), body.get("rules") or "", body.get("facts") or "")
        flow = flows.get(c, fid)
        return web.json_response({"flow": flow, "preview": flows.preview(c, flow)})


async def flow_get(request):
    with db() as c:
        flow = flows.get(c, request.match_info["id"])
        if request.query.get("seen") and flow["status"] in ("done", "failed", "stopped"):
            c.execute("UPDATE flows SET seen = 1 WHERE id = ?", (flow["id"],))
        out = {"flow": flow}
        if flow["status"] == "review":
            out["preview"] = flows.preview(c, flow)
    return web.json_response(out)


async def flow_go(request):
    return web.json_response({"flow": await flows.go(request.app, int(request.match_info["id"]))})


async def flow_stop(request):
    with db() as c:
        flows.stop(c, request.match_info["id"])
        return web.json_response({"flow": flows.get(c, request.match_info["id"])})


async def flow_delete(request):
    fid = int(request.match_info["id"])
    with db() as c:
        flows.stop(c, fid)
        c.execute("DELETE FROM flow_replies WHERE flow_id = ?", (fid,))
        c.execute("DELETE FROM flows WHERE id = ?", (fid,))
    return web.json_response({"ok": True})


async def flow_digest(request):
    """Write (or rewrite) the summary. Runs in the background; the flow's digest_state says how it's going."""
    body = await request.json() if request.can_read_body else {}
    fid = int(request.match_info["id"])
    with db() as c:
        flow = flows.get(c, fid)
        engine = body.get("engine") or flows.default_engine(c, flow["project"])
        c.execute("INSERT OR REPLACE INTO docs VALUES (?, 'summarizer', ?, ?)", (flow["project"], engine, time.time()))
        c.execute("UPDATE flows SET digest_state = 'working' WHERE id = ?", (fid,))
    app = request.app
    app["flow_tasks"].add(t := asyncio.create_task(flows.digest(app, fid, engine)))
    t.add_done_callback(app["flow_tasks"].discard)
    return web.json_response({"ok": True})


async def explain(request):
    body = await request.json()
    text = await flows.explain(request.app, body.get("text"), body.get("engine") or "cli:claude")
    if body.get("reply"):
        with db() as c:
            c.execute("UPDATE flow_replies SET simple = ? WHERE id = ?", (text, int(body["reply"])))
    return web.json_response({"text": text})


async def team_toggle(request):
    with db() as c:
        c.execute("UPDATE members SET active = CASE WHEN COALESCE(active, 1) = 1 THEN 0 ELSE 1 END WHERE id = ?", (int(request.match_info["id"]),))
    return web.json_response({"ok": True})


async def project_cards(request):
    """Every project of one kind with what a card needs: last thing that happened, what's waiting, what's due."""
    kind = request.query.get("kind") or "research"
    with db() as c:
        out = []
        for p in c.execute("SELECT name FROM projects WHERE COALESCE(kind, 'general') = ? ORDER BY name", (kind,)):
            n = p["name"]
            last = c.execute("SELECT kind, text, created FROM notes WHERE project = ? ORDER BY id DESC LIMIT 1", (n,)).fetchone()
            card = {"name": n, "last": " ".join((last["text"] or "").split())[:110] if last else "", "last_kind": last["kind"] if last else "", "when": last["created"] if last else None,
                    "notes": c.execute("SELECT COUNT(*) FROM notes WHERE project = ?", (n,)).fetchone()[0]}
            if kind == "research":
                card["team"] = c.execute("SELECT COUNT(*) FROM members WHERE project = ? AND kind = 'tab'", (n,)).fetchone()[0]
                card["waiting"] = c.execute("SELECT COUNT(*) FROM flow_replies r JOIN flows f ON f.id = r.flow_id WHERE f.project = ? AND r.status = 'waiting'", (n,)).fetchone()[0]
                card["unread"] = c.execute("SELECT COUNT(*) FROM flows WHERE project = ? AND status = 'done' AND seen = 0", (n,)).fetchone()[0]
                card["questions"] = c.execute("SELECT COUNT(*) FROM flows WHERE project = ?", (n,)).fetchone()[0]
            if kind == "school":
                due = planner.deadlines(c, n)
                card["next"] = due[0] if due else None
                card["due"] = len(due)
            out.append(card)
    return web.json_response({"projects": out})


async def project_delete(request):
    """Remove a project card. Its notes stay in memory.db under the old name; nothing is erased."""
    body = await request.json()
    with db() as c:
        c.execute("DELETE FROM projects WHERE name = ?", (body["name"],))
    return web.json_response({"ok": True})


# ---------------- planner: deadlines, tasks, home, search, recap (see planner.py) ----------------

async def deadlines_list(request):
    with db() as c:
        return web.json_response({"deadlines": planner.deadlines(c, request.query.get("project"), include_done=bool(request.query.get("done"))), "kinds": planner.KINDS})


async def deadline_add(request):
    b = await request.json()
    with db() as c:
        return web.json_response({"id": planner.add_deadline(c, (b.get("project") or "").strip() or "General", b.get("title"), b.get("due"), b.get("kind"))})


async def deadline_done(request):
    with db() as c:
        c.execute("UPDATE deadlines SET done = CASE WHEN done IS NULL THEN ? ELSE NULL END WHERE id = ?", (time.time(), int(request.match_info["id"])))
    return web.json_response({"ok": True})


async def deadline_delete(request):
    with db() as c:
        c.execute("DELETE FROM deadlines WHERE id = ?", (int(request.match_info["id"]),))
    return web.json_response({"ok": True})


async def tasks_list(request):
    with db() as c:
        return web.json_response({"board": planner.tasks(c)})


async def task_add(request):
    b = await request.json()
    with db() as c:
        return web.json_response({"id": planner.add_task(c, b.get("title"), b.get("col") or "next")})


async def task_move(request):
    b = await request.json()
    with db() as c:
        planner.move_task(c, request.match_info["id"], b.get("col"))
    return web.json_response({"ok": True})


async def task_delete(request):
    with db() as c:
        c.execute("DELETE FROM tasks WHERE id = ?", (int(request.match_info["id"]),))
    return web.json_response({"ok": True})


async def missions_list(request):
    with db() as c:
        return web.json_response({"missions": missions.list_missions(c)})


async def mission_get(request):
    with db() as c:
        return web.json_response(missions.get(c, request.query.get("project")))


async def mission_create(request):
    b = await request.json()
    with db() as c:
        missions.create(c, b.get("project"), b.get("goal"))
    return web.json_response({"ok": True})


async def mission_update(request):
    b = await request.json()
    with db() as c:
        missions.update(c, b.get("project"), b.get("goal"), b.get("status"))
    return web.json_response({"ok": True})


async def mission_item_add(request):
    b = await request.json()
    with db() as c:
        item_id = missions.add_item(c, b.get("project"), b.get("title"), b.get("kind", "task"))
    return web.json_response({"id": item_id})


async def mission_item_update(request):
    b = await request.json()
    with db() as c:
        missions.update_item(c, request.match_info["id"], b.get("status"), b.get("reason"))
    return web.json_response({"ok": True})


async def mission_update_add(request):
    b = await request.json()
    with db() as c:
        missions.add_update(c, b.get("project"), b.get("text"))
    return web.json_response({"ok": True})


async def habits_list(request):
    with db() as c:
        return web.json_response({"habits": planner.habits(c, request.query.get("day"))})


async def habit_add(request):
    b = await request.json()
    with db() as c:
        return web.json_response({"id": planner.add_habit(c, b.get("title"))})


async def habit_toggle(request):
    b = await request.json()
    with db() as c:
        return web.json_response({"done": planner.toggle_habit(c, request.match_info["id"], b.get("day"))})


async def habit_delete(request):
    with db() as c:
        planner.delete_habit(c, request.match_info["id"])
    return web.json_response({"ok": True})


async def now(request):
    with db() as c:
        view = planner.now_view(c, connectors.today_events(c))
        soon = pages.coming_up(c, days=3, late_days=2)
        view["school_due"] = {"count": len(soon), "next": soon[0]["title"] if soon else ""}
        return web.json_response(view)


async def search_all(request):
    with db() as c:
        q = (request.query.get("q") or "").strip()
        return web.json_response({"results": planner.search(c, q, search_notes) + (pages.search(c, q) if len(q) >= 2 else [])})


async def recap(request):
    with db() as c:
        return web.json_response(planner.recap(c))


# ---------------- school pages: Canvas, schedule docs and class pages, read through Chrome on the PC ----------------

def school_profile():
    """The one Chrome profile the hub may read school pages and turn work in through. '' = any connected profile."""
    return str(CFG.get("school_profile") or "")


async def page_read(app, url, tab_mode=False):
    return await hub(app, "POST", "/api/read", {"url": url, "tab_mode": tab_mode, **({"profile": school_profile()} if school_profile() else {})}, timeout=50)


async def school_profile_get(request):
    names = []
    try:
        names = sorted((await hub(request.app, "GET", "/api/state", timeout=10)).get("versions") or {})
    except AppError:
        pass
    return web.json_response({"profile": school_profile(), "profiles": names})


async def school_profile_set(request):
    name = str((await request.json()).get("profile") or "")[:80]
    write_config({"school_profile": name})
    return web.json_response({"profile": name})


async def school_grades(request):
    with db() as c:
        return web.json_response({"grades": sites.grades(c), "changes": sites.changes(c)})


async def school_grades_seen(request):
    with db() as c:
        c.execute("UPDATE grade_changes SET seen = 1")
    return web.json_response({"ok": True})


async def page_check(app, sid):
    with db() as c:
        row = c.execute("SELECT url FROM school_sources WHERE id = ?", (sid,)).fetchone()
    if not row:
        return
    check = pages.Check(lambda url, tab_mode=False: page_read(app, url, tab_mode))
    try:
        kind, title = await check.run(row["url"])
        with db() as c:
            sites.note_grade_changes(c, sid, check.items.values())
            pages.save(c, sid, kind, title, check.items.values(), check.notes)
            for site, form in check.shapes.items():
                c.execute("INSERT OR REPLACE INTO site_shapes (site, shape, at) VALUES (?,?,?)", (site, json.dumps(form)[:20000], time.time()))
    except (pages.PageError, AppError) as e:
        with db() as c:                                    # what was found last time stays; only the status changes
            c.execute("UPDATE school_sources SET status = 'error', error = ? WHERE id = ?", (str(e)[:300], sid))
    except Exception as e:
        with db() as c:
            c.execute("UPDATE school_sources SET status = 'error', error = ? WHERE id = ?", (f"That check broke ({type(e).__name__}). Tap Check to try again.", sid))
        raise


def page_check_start(app, sid):
    jobs = app["page_jobs"]
    if sid in jobs and not jobs[sid].done():
        return False
    with db() as c:
        c.execute("UPDATE school_sources SET status = 'checking', error = '' WHERE id = ?", (sid,))
    jobs[sid] = asyncio.create_task(page_check(app, sid))
    return True


async def school_pages(request):
    with db() as c:
        work = c.execute("SELECT COUNT(*), COALESCE(SUM(done), 0) FROM school_items WHERE kind = 'assignment'").fetchone()
        return web.json_response({"sources": pages.sources(c), "coming_up": pages.coming_up(c), "work": {"total": work[0], "done": work[1]}})


async def school_page_add(request):
    try:
        with db() as c:
            sid = pages.add_source(c, (await request.json()).get("url"))
    except pages.PageError as e:
        raise AppError(str(e))
    page_check_start(request.app, sid)
    return web.json_response({"id": sid})


async def school_page_check(request):
    """One source, or with id 'all' every source (stale=1: only the ones not checked for a while)."""
    which = request.match_info["id"]
    with db() as c:
        rows = pages.sources(c)
    todo = [r["id"] for r in rows if (which == "all" and (r["stale"] or request.query.get("stale") != "1") and r["status"] != "checking") or str(r["id"]) == which]
    return web.json_response({"started": [sid for sid in todo if page_check_start(request.app, sid)]})


async def school_page_delete(request):
    sid = int(request.match_info["id"])
    job = request.app["page_jobs"].pop(sid, None)
    if job:
        job.cancel()
    with db() as c:
        pages.delete_source(c, sid)
    return web.json_response({"ok": True})


async def school_items(request):
    with db() as c:
        return web.json_response({"items": pages.items(c, request.query.get("kind") or None, request.query.get("source") or None)})


async def school_item(request):
    with db() as c:
        it = pages.item(c, request.match_info["id"])
    if not it:
        raise AppError("That isn't saved any more. Tap Check to refresh.")
    return web.json_response(it)


# ---------------- your own devices, and Ink pages ----------------

def dev_call(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except devices.DeviceError as e:
        raise AppError(str(e)) from e


def lan_address():
    """This Pi's address on your Wi-Fi, for a device's starter code. No packet is sent to find it."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def devices_view(c):
    port = int(CFG.get("device_port") or 0)
    return {"devices": devices.listing(c), "events": devices.fresh_events(c), "kinds": devices.KINDS, "door": port, "address": f"http://{lan_address()}:{port}" if port else ""}


async def devices_get(request):
    with db() as c:
        return web.json_response(devices_view(c))


async def devices_add(request):
    body = await request.json()
    if not CFG.get("device_port"):
        raise AppError("Open the device door first, so the device has a way in.")
    with db() as c:
        did, key = dev_call(devices.add, c, body.get("name"), body.get("kind"))
        view = devices_view(c)
    return web.json_response({**view, "new": {"id": did, "key": key, "code": devices.starter(body.get("kind"), view["address"], key)}})


async def devices_delete(request):
    with db() as c:
        devices.remove(c, request.match_info["id"])
        return web.json_response(devices_view(c))


async def devices_say(request):
    with db() as c:
        dev_call(devices.queue, c, request.match_info["id"], (await request.json()).get("text"))
        return web.json_response(devices_view(c))


async def devices_seen(request):
    with db() as c:
        devices.fresh_events(c, mark=True)
        return web.json_response(devices_view(c))


async def devices_door(request):
    """Open or close the separate door devices use. Only the device routes are reachable through it."""
    on = (await request.json()).get("on") is not False
    await device_door_stop(request.app)
    write_config({"device_port": 8801 if on else 0})
    if on:
        await device_door_start(request.app)
    with db() as c:
        return web.json_response(devices_view(c))


BAD_KEYS = {}                                         # address -> recent wrong-key times, to slow down guessing


def device_from(request):
    ip = request.remote or "?"
    recent = [t for t in BAD_KEYS.get(ip, []) if t > time.time() - 600]
    if len(recent) >= 20:
        raise web.HTTPTooManyRequests(text="too many wrong keys; wait ten minutes")
    try:
        with db() as c:
            return devices.who(c, request.headers.get("X-Device-Key", ""))
    except devices.DeviceError:
        BAD_KEYS[ip] = recent + [time.time()]
        raise web.HTTPUnauthorized(text="unknown device key")


async def device_event(request):
    dev = device_from(request)
    try:
        body = await request.json()
        with db() as c:
            return web.json_response({"ok": True, "did": devices.event(c, dev, body if isinstance(body, dict) else {})})
    except (devices.DeviceError, ValueError) as e:
        return web.json_response({"ok": False, "error": str(e)}, status=400)


async def device_poll(request):
    dev = device_from(request)
    with db() as c:
        return web.json_response({"messages": devices.take(c, dev)})


def device_app():
    app = web.Application(client_max_size=1024 * 1024)
    app.add_routes([web.post("/api/device/event", device_event), web.get("/api/device/poll", device_poll)])
    return app


async def device_door_start(app):
    port = int(CFG.get("device_port") or 0)
    if not port or app.get("device_runner"):
        return
    runner = web.AppRunner(device_app())
    await runner.setup()
    try:
        await web.TCPSite(runner, CFG.get("device_host") or "0.0.0.0", port).start()
    except OSError as e:
        print(f"[devices] couldn't open the device door on port {port}: {e}")
        await runner.cleanup()
        return
    app["device_runner"] = runner
    print(f"[devices] device door open on port {port}")


async def device_door_stop(app):
    runner = app.pop("device_runner", None) if "device_runner" in app else None
    if runner:
        await runner.cleanup()


async def ink_list(request):
    with db() as c:
        return web.json_response({"pages": devices.ink_list(c)})


async def ink_new(request):
    with db() as c:
        did = devices.ink_new(c, (await request.json()).get("title") if request.can_read_body else "")
        return web.json_response({"page": devices.ink_get(c, did), "pages": devices.ink_list(c)})


async def ink_get(request):
    with db() as c:
        return web.json_response({"page": dev_call(devices.ink_get, c, request.match_info["id"])})


async def ink_save(request):
    body = await request.json()
    with db() as c:
        doc = dev_call(devices.ink_save, c, request.match_info["id"], body.get("strokes"), body.get("title"))
        return web.json_response({"page": {k: v for k, v in doc.items() if k != "strokes"}})


async def ink_restore(request):
    with db() as c:
        return web.json_response({"page": dev_call(devices.ink_restore, c, request.match_info["id"], (await request.json()).get("version"))})


async def ink_delete(request):
    with db() as c:
        devices.ink_delete(c, request.match_info["id"])
        return web.json_response({"pages": devices.ink_list(c)})


# ---------------- extras: AI usage, repo library, goals, competitions ----------------

def extra_call(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except extras.ExtraError as e:
        raise AppError(str(e)) from e


async def ai_usage(request):
    """Every AI the hub can use and what it has used. Plans don't report what's left, so this is the hub's own count."""
    out = {"brains": [], "chats": [], "pc": True, "office": None, "local": {"on": False}}
    try:
        got = await hub(request.app, "GET", "/api/brains/usage", timeout=15)
        out["brains"], out["chats"] = got.get("brains", []), got.get("chats", [])
    except AppError:
        out["pc"] = False
    with db() as c:
        out["plans"] = {k[5:]: v for k, v in nextup.setup(c).items() if k.startswith("plan:")}
        out["jobs_today"] = c.execute("SELECT COUNT(*) FROM jobs WHERE created > ?", (time.time() - 86400,)).fetchone()[0]
    return web.json_response(out)


async def ai_plan_note(request):
    body = await request.json()
    with db() as c:
        c.execute("INSERT OR REPLACE INTO next_setup (key, value, at) VALUES (?,?,?)", ("plan:" + str(body.get("id") or "")[:60], str(body.get("note") or "")[:200], time.time()))
    return web.json_response({"ok": True})


def repo_out(c):
    try:
        extras.repo_export(c, brain_dir())
    except OSError as e:
        print(f"[repos] couldn't write the doc: {e}")
    return {"repos": extras.repos(c), "doc": str(brain_dir() / "Repo library.docx")}


async def repos_get(request):
    with db() as c:
        return web.json_response({"repos": extras.repos(c), "doc": str(brain_dir() / "Repo library.docx")})


async def repos_add(request):
    body = await request.json()
    name = extra_call(extras.repo_name, body.get("repo"))
    try:
        meta = await hub(request.app, "GET", "/api/github/repo?name=" + name, timeout=20)
    except AppError as e:
        if "no public repo" in str(e):
            raise
        meta = {}                                  # PC off: keep the name now, the details can come later
    with db() as c:
        extra_call(extras.repo_add, c, name, meta)
        return web.json_response(repo_out(c))


async def repos_note(request):
    body = await request.json()
    with db() as c:
        extras.repo_note(c, request.match_info["id"], body.get("why"), body.get("ideas"))
        return web.json_response(repo_out(c))


async def repos_ideas(request):
    """Ask your AI for things to try with one repo. Suggestions, not facts: they're saved as ideas you can edit."""
    with db() as c:
        r = c.execute("SELECT * FROM repo_library WHERE id = ?", (int(request.match_info["id"]),)).fetchone()
    if not r:
        raise AppError("That repo isn't in your library any more")
    prompt = (f"The GitHub repo {r['full_name']} is described as: {r['about'] or 'no description'}. Topics: {r['topics'] or 'none'}. Language: {r['language'] or 'unknown'}.\n"
              "List 5 concrete, different things a high school student who builds hardware and research tools could make with it. One line each, start each line with a dash. "
              "Only use what the description supports. If you are not sure what the repo does, say so in one line instead.")
    got = await hub(request.app, "POST", "/api/brains/ask", {"brain": (await request.json()).get("brain") or "cli:claude", "prompt": prompt}, timeout=300)
    with db() as c:
        extras.repo_note(c, r["id"], ideas=(got.get("text") or "").strip())
        return web.json_response(repo_out(c))


async def repos_delete(request):
    with db() as c:
        c.execute("DELETE FROM repo_library WHERE id = ?", (int(request.match_info["id"]),))
        return web.json_response(repo_out(c))


async def repos_doc(request):
    with db() as c:
        data = extras.docx_bytes(extras.repo_markdown(c))
    return web.Response(body=data, content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document", headers={"Content-Disposition": 'attachment; filename="Repo library.docx"'})


async def goals_get(request):
    with db() as c:
        return web.json_response({"goals": extras.goals(c, request.query.get("project") or None)})


async def goals_save(request):
    body = await request.json()
    with db() as c:
        extra_call(extras.goal_save, c, body.get("project"), body.get("goal"), body.get("steps"), body.get("id"))
        return web.json_response({"goals": extras.goals(c, body.get("project"))})


async def goals_plan(request):
    """Ask your AI to break a goal into questions. You see and edit them before anything runs."""
    body = await request.json()
    goal = " ".join(str(body.get("goal") or "").split())
    if not goal:
        raise AppError("Say what the goal is first")
    with db() as c:
        notes = "\n\n".join(r["text"][:900] for r in c.execute("SELECT text FROM notes WHERE project = ? ORDER BY id DESC LIMIT 6", (body.get("project") or "",)))
    got = await hub(request.app, "POST", "/api/brains/ask", {"brain": body.get("brain") or "cli:claude", "prompt": extras.plan_prompt(goal, notes)}, timeout=300)
    steps = extras.plan_parse(got.get("text"))
    if not steps:
        raise AppError("The AI didn't give a usable plan. Type the questions yourself, one per line.")
    return web.json_response({"steps": steps})


async def goals_done(request):
    with db() as c:
        c.execute("UPDATE goals SET status = 'closed' WHERE id = ?", (int(request.match_info["id"]),))
        return web.json_response({"goals": extras.goals(c)})


async def competitions_get(request):
    with db() as c:
        return web.json_response({"competitions": extras.competitions(c)})


async def competitions_track(request):
    body = await request.json()
    with db() as c:
        extra_call(extras.track, c, body.get("key"), body.get("project") or "", body.get("note") or "", body.get("on") is not False)
        return web.json_response({"competitions": extras.competitions(c)})


# ---------------- turn it in: Canvas, now or at a time you set ----------------

def submit_item(c, item_id):
    r = c.execute("SELECT * FROM school_items WHERE id = ?", (int(item_id),)).fetchone()
    if not r:
        raise AppError("That assignment isn't saved any more. Tap Check to refresh.")
    item = dict(r)
    src = c.execute("SELECT url FROM school_sources WHERE id = ?", (item["source_id"],)).fetchone()
    if src and item.get("url") and not urlsplit(item["url"]).scheme:          # some Canvas answers give the address without the site in front
        item["url"] = urljoin(src["url"], item["url"])
    return item


async def submit_send(app, sid):
    """Send one. -> (ok, words). A scheduled one that can't reach the PC yet stays waiting until it's too late."""
    with db() as c:
        r = c.execute("SELECT * FROM submits WHERE id = ?", (sid,)).fetchone()
    if not r or r["status"] not in ("scheduled", "sending"):
        return False, "That one isn't waiting any more"
    try:
        res = await hub(app, "POST", "/api/canvas-submit", {**submits.payload(r), **({"profile": school_profile()} if school_profile() else {})}, timeout=60)
        ok, words = submits.judge(res)
    except AppError as e:
        ok, words = False, plain_reason(e)
        if r["status"] == "scheduled" and time.time() < (r["when_at"] or 0) + submits.LATE:
            with db() as c:
                c.execute("UPDATE submits SET result = ? WHERE id = ?", ("Waiting for your PC: " + words, sid))
            return False, words
    with db() as c:
        submits.finish(c, sid, ok, words)
    print(f"[submit] {r['title']!r}: {'sent' if ok else 'failed'} - {words}")
    return ok, words


def plain_reason(e):
    return str(e)[:200] or "the PC didn't answer"


async def school_submit_about(request):
    """Ask Canvas, through Chrome, what this assignment takes. Reading only."""
    with db() as c:
        item = submit_item(c, request.match_info["id"])
        waiting = [submits.row(r) for r in c.execute("SELECT * FROM submits WHERE item_id = ? ORDER BY id DESC LIMIT 5", (item["id"],))]
    try:
        base, api = submits.target(item)
    except submits.SubmitError as e:
        return web.json_response({"title": item["title"], "course": item["course"], "due": item["due"], "can": [], "why": str(e), "history": waiting})
    res = await page_read(request.app, api + "?include[]=submission")
    data = submits.as_json(res.get("body")) if res.get("status") == 200 and not res.get("signed_out") else None
    if not isinstance(data, dict):
        return web.json_response({"title": item["title"], "course": item["course"], "due": item["due"], "can": [], "history": waiting,
                                  "why": "Chrome isn't signed in to Canvas. Sign in on the PC, then open this again." if res.get("signed_out") or res.get("status") in (401, 403) else "Canvas didn't answer about this assignment. Try again in a moment."})
    info = submits.about(data)
    why = ""
    if info["locked"]:
        info["can"], why = [], "Canvas has this one locked. " + info["why_locked"]
    elif not info["can"]:
        why = "This one wants " + (", ".join(t.replace("online_", "").replace("_", " ") for t in info["other"]) or "something else") + ", which can't be turned in from here yet. Typed text and links can."
    return web.json_response({"title": item["title"], "course": item["course"], "due": item["due"], **info, "why": why, "history": waiting})


async def school_submit(request):
    body = await request.json()
    if body.get("sure") is not True:
        raise AppError("Nothing was sent. Press Submit twice to confirm.")
    try:
        with db() as c:
            item = submit_item(c, body.get("item"))
            sid = submits.create(c, item, body.get("kind"), body.get("body"), body.get("when"))
    except submits.SubmitError as e:
        raise AppError(str(e))
    if body.get("when"):
        with db() as c:
            return web.json_response({"scheduled": True, "said": "Scheduled. It goes at that time if your PC and Chrome are on.", "list": submits.listing(c)})
    ok, words = await submit_send(request.app, sid)
    with db() as c:
        return web.json_response({"sent": ok, "said": words, "list": submits.listing(c)})


async def school_submits(request):
    with db() as c:
        return web.json_response({"list": submits.listing(c)})


async def school_submit_cancel(request):
    try:
        with db() as c:
            submits.cancel(c, request.match_info["id"])
            return web.json_response({"list": submits.listing(c)})
    except submits.SubmitError as e:
        raise AppError(str(e))


async def submit_loop(app):
    """Send scheduled ones when their time comes. Only ones you scheduled yourself are ever here."""
    while True:
        try:
            with db() as c:
                waiting = submits.due(c)
            for r in waiting:
                if time.time() > r["when_at"] + submits.LATE:
                    with db() as c:
                        submits.finish(c, r["id"], False, "It couldn't be sent in time: " + (r["result"] or "your PC was off"))
                else:
                    await submit_send(app, r["id"])
        except Exception as e:
            print(f"[submit] problem: {type(e).__name__}: {e}")
        await asyncio.sleep(float(CFG.get("submit_tick", 20)))


async def school_find(request):
    """School-looking tabs that are open in Chrome right now, so a page can be added with one tap."""
    found = (await hub(request.app, "GET", "/api/school-tabs")).get("tabs", [])
    with db() as c:
        have = {r["url"] for r in c.execute("SELECT url FROM school_sources")}
    out, seen = [], set(have)
    for t in found:
        u = urlsplit(t["url"])
        canvas = (u.hostname or "").endswith(".instructure.com")
        url = f"https://{u.netloc}" if canvas else t["url"].split("#")[0].split("?")[0]
        if url not in seen and (u.hostname != "docs.google.com" or pages.google_export(url)):
            seen.add(url)
            out.append({"url": url, "title": "Canvas" if canvas else t["title"], "host": u.hostname})
    return web.json_response({"tabs": out[:12]})


async def school_ask(request):
    text = (await request.json())["text"].strip()
    with db() as c:
        notes, n = pages.context(c, text)
        have = c.execute("SELECT COUNT(*) FROM school_items").fetchone()[0]
    if not have:
        return web.json_response({"answer": "Nothing from your school pages is saved yet. Add your Canvas or a schedule doc first.", "used": 0})
    system = ("You answer a student's question about their own school work using only the notes given, which were copied from their class pages. "
              "Be short and exact with dates. If the notes don't say, say so plainly.")
    user = notes + "\n\nQuestion: " + text
    answer = None
    try:
        answer = await ideas.think(request.app, CFG, "cli:claude", system, user, as_json=False)
    except Exception:
        answer = None                                      # PC brain not available: use the model on this Pi
    answer = answer or await llm_text(request.app, system, user)
    if not answer:
        answer = "No brain is available right now, so here is what's saved:\n\n" + notes[:1500]
    return web.json_response({"answer": answer, "used": n})


# ---------------- logins: which accounts Chrome on the PC is signed in to (no passwords are kept here) ----------------

async def logins_view(app, check=False):
    try:
        state = await hub(app, "GET", "/api/state")
        profiles, problem = sorted(state.get("versions", {})), ""
    except AppError as e:
        profiles, problem = [], str(e)
    with db() as c:
        rows = logins.all_logins(c)
    seen = app["login_state"]
    if check and profiles:
        async def one(row, profile):
            try:
                res = await hub(app, "POST", "/api/read", {"url": row["check"], "profile": profile}, timeout=40)
            except AppError as e:
                return row["key"], profile, "unknown", str(e)
            return row["key"], profile, logins.verdict(res), res.get("error") or ""
        results = await asyncio.gather(*(one(r, p) for r in rows for p in profiles))
        seen.clear()
        for key, profile, state_, why in results:
            seen.setdefault(key, {})[profile] = state_
            if why and "Reload the Research Hub Relay" in why:
                problem = why
        seen["_checked"] = time.time()
    out = [{"key": r["key"], "id": r.get("id"), "name": r["name"], "what": r["what"], "custom": r["custom"], "status": seen.get(r["key"], {})} for r in rows]
    return {"profiles": profiles, "logins": out, "checked": seen.get("_checked"), "problem": problem}


async def logins_get(request):
    return web.json_response(await logins_view(request.app))


async def logins_check(request):
    return web.json_response(await logins_view(request.app, check=True))


async def logins_add(request):
    body = await request.json()
    try:
        with db() as c:
            logins.add(c, body.get("name"), body.get("url"))
    except pages.PageError as e:
        raise AppError(str(e))
    return web.json_response(await logins_view(request.app))


async def logins_delete(request):
    with db() as c:
        logins.delete(c, request.match_info["id"])
    request.app["login_state"].pop("custom:" + request.match_info["id"], None)
    return web.json_response({"ok": True})


def keeper_here(request):
    if not is_local(request):           # locked boxes never leave the Pi's own screen: a short PIN can be guessed by a machine
        raise AppError("Saved passwords open only on the Pi's own screen.")


async def keeper_get(request):
    keeper_here(request)
    with db() as c:
        return web.json_response(logins.keeper(c))


async def keeper_put(request):
    keeper_here(request)
    body = await request.json()
    try:
        with db() as c:
            if body.get("drop"):
                logins.keeper_drop(c, None if body["drop"] == "all" else body.get("key"))
            else:
                logins.keeper_put(c, body.get("key"), body.get("box"))
            return web.json_response(logins.keeper(c))
    except pages.PageError as e:
        raise AppError(str(e))


async def logins_open(request):
    body = await request.json()
    with db() as c:
        row = next((r for r in logins.all_logins(c) if r["key"] == body.get("key")), None)
    if not row:
        raise AppError("That login isn't on the list any more")
    return web.json_response(await hub(request.app, "POST", "/api/open", {"url": row["open"], "profile": body.get("profile") or ""}))


# ---------------- the Kind Koalas office (HQ): a fixed list of office routes the touchscreen may use ----------------
# Reads: what needs you, the team, outreach, grants, volunteer hours, impact. Writes: only what you tap yourself
# (answer a question, approve or turn down one action, tick a Today item, give Coco a job, set a grant's status,
# confirm volunteer hours, pause or resume the office). Nothing here sends anything on its own.

OFFICE_GET = re.compile(r"(today|inbox|outreach/progress|grants|hours|impact|agents|activity|pause|safe-mode|ops|briefing/latest|asks|todo|pulse|issues|outbox|approvals"
                        r"|outreach|outreach/sent|calendar/entries|spend-watch|janitor|today/held-emails|projects|artifacts/art_\w+)")
OFFICE_POST = re.compile(r"(team/answer|approvals/apr_\w+/decide|today/done|todo|pause|grants/status|hours/confirm)")


def load_my_stuff():
    """Files gathered on the PC (hub/mystuff.py) become notes here. Safe to run every start."""
    if not STUFF_FILE:
        return None
    with db() as c:
        got = mystuff.load(c, STUFF_FILE)
        for name in got["projects"]:
            brain.export_project(c, name, brain_dir())
    if got["added"] or got["updated"]:
        print(f"My stuff: {got['added']} new and {got['updated']} changed files in {len(got['projects'])} places")
    return got


async def note_get(request):
    with db() as c:
        r = c.execute("SELECT id, project, kind, text, created FROM notes WHERE id = ?", (int(request.match_info["id"]),)).fetchone()
    if not r:
        raise AppError("That note isn't saved here any more")
    return web.json_response(dict(r))


def next_call(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except nextup.NextError as e:
        raise AppError(str(e)) from e


async def next_get(request):
    """What the hub wants to ask you, and where every feature stands."""
    with db() as c:
        asks = nextup.asks(c)
        done = c.execute("SELECT 1 FROM next_answers WHERE key = 'school_profile' AND answer = 'never'").fetchone()
    if not school_profile() and not done:              # more than one Chrome profile is connected: ask which one is yours for school
        try:
            names = sorted((await hub(request.app, "GET", "/api/state", timeout=6)).get("versions") or {})
        except AppError:
            names = []
        if len(names) > 1:
            asks.insert(0, {"key": "school_profile", "realm": "school", "kind": "setup", "q": "Which Chrome profile is yours for school?",
                            "why": "More than one Chrome profile is connected to the hub. It will read school pages and turn work in only through the one you pick.",
                            "options": [{"label": n, "main": i == 0, "act": {"post": "/api/school/profile", "body": {"profile": n}, "said": f"School pages now go only through {n}"}} for i, n in enumerate(names[:4])] + [{"label": "Any of them", "act": {"answer": "never"}}]})
    with db() as c:
        return web.json_response({"asks": asks, "features": nextup.features(c), "sections": nextup.sections(c), "section_names": list(nextup.SECTIONS)})


async def next_answer(request):
    body = await request.json()
    with db() as c:
        said = next_call(nextup.answer, c, body.get("key"), body.get("answer"), body.get("value") or "")
    if body.get("answer") == "text" and str(body.get("key") or "").startswith("stale:") and (body.get("value") or "").strip():
        add_note(str(body["key"]).split(":")[1], "note", "Next step: " + body["value"].strip())      # after the answer is saved: add_note opens the database itself
        said = "Saved in the project"
    with db() as c:
        return web.json_response({"said": said or "", "asks": nextup.asks(c)})


async def next_section(request):
    body = await request.json()
    with db() as c:
        next_call(nextup.set_section, c, body.get("cls"), body.get("section"))
        return web.json_response({"sections": nextup.sections(c)})


async def class_needs_get(request):
    with db() as c:
        return web.json_response({"needs": nextup.class_needs(c, request.query.get("project") or "")})


async def class_needs_give(request):
    body = await request.json()
    with db() as c:
        label, note = next_call(nextup.give, c, body.get("project"), body.get("slot"), body.get("value"))
    add_note(body["project"], "note", note)             # into the class's memory, so Ask and Study can use it
    with db() as c:
        return web.json_response({"needs": nextup.class_needs(c, body["project"]), "said": f"{label} saved in {body['project']}"})


async def activities_get(request):
    with db() as c:
        return web.json_response({"activities": nextup.activities(c)})


async def activities_save(request):
    with db() as c:
        next_call(nextup.save_activity, c, await request.json())
        return web.json_response({"activities": nextup.activities(c)})


async def activities_delete(request):
    with db() as c:
        c.execute("DELETE FROM activities WHERE id = ?", (int(request.match_info["id"]),))
        return web.json_response({"activities": nextup.activities(c)})


async def world_map(request):
    with db() as c:
        return web.json_response({"realms": worldmap.towns(c)})


async def office_link(request):
    """The office's one-time login link, for the full office page inside the hub. Only this Pi's own screen gets it:
    the link carries the office's main key, and a phone using pi_token must not be able to read it."""
    if not is_local(request):
        raise AppError("The full office opens only on the Pi's own screen.")
    if not CFG["office_token"]:
        raise AppError("NO_TOKEN")
    return web.json_response({"url": CFG["office_url"].rstrip("/") + "/#token=" + CFG["office_token"] + "&go=" + (request.query.get("go") or "today")})


async def office_proxy(request):
    tail = request.match_info["tail"]
    if not (OFFICE_GET if request.method == "GET" else OFFICE_POST).fullmatch(tail):
        raise AppError("The touchscreen can't do that in the office. Use the office page on the PC.")
    if not CFG["office_token"]:
        raise AppError("NO_TOKEN")
    body = await request.json() if request.can_read_body else None
    query = ("?" + request.query_string) if request.query_string else ""
    try:
        async with request.app["http"].request(request.method, CFG["office_url"].rstrip("/") + "/api/" + tail + query, json=body,
                                               headers={"Authorization": "Bearer " + CFG["office_token"]}, timeout=ClientTimeout(total=60)) as r:
            data = await r.json(content_type=None)
    except Exception as e:
        raise AppError(f"Can't reach the office on your PC ({type(e).__name__})")
    if r.status == 401:
        raise AppError("NOT_OWNER")
    if r.status == 421:
        raise AppError("The office doesn't accept this Pi's address yet. On the PC, add the Pi's address to KK_ALLOWED_HOSTS and restart the office.")
    if r.status >= 400:
        raise AppError((data or {}).get("error") if isinstance(data, dict) else f"The office answered {r.status}")
    return web.json_response(data)


# ---------------- coding: everything is done on the PC; the Pi just passes it on ----------------

async def code_proxy(request):
    body = await request.json() if request.can_read_body else None
    if ".." in request.match_info["tail"] or "\\" in request.match_info["tail"]:     # never step out of /api/code/ on the PC (e.g. to Factory's merge)
        raise AppError("Bad path")
    path = "/api/code/" + request.match_info["tail"] + (("?" + request.query_string) if request.query_string else "")
    return web.json_response(await hub(request.app, request.method, path, body, timeout=60))


# ---------------- brain view: brief, notebook, disagreements ----------------

async def brain_view(request):
    project = request.query.get("project") or "General"
    with db() as c:
        brief = c.execute("SELECT text, updated FROM docs WHERE project=? AND kind='brief'", (project,)).fetchone()
        flags = [{**dict(r), "conflicts": json.loads(r["conflicts"])}
                 for r in c.execute("SELECT * FROM flags WHERE project=? AND resolved=0 ORDER BY id DESC", (project,))]
        kind = brain.project_kind(c, project)
        return web.json_response({
            "project": project, "kind": kind,
            "brief": brief["text"] if brief else "", "brief_updated": brief["updated"] if brief else None,
            "notebook": brain.notebook_markdown(c, project) if kind in ("research", "school") else "",
            "flags": flags,
            "jobs_waiting": c.execute("SELECT COUNT(*) FROM jobs WHERE status='pending' AND project=?", (project,)).fetchone()[0],
            "folder": str(brain_dir() / brain.safe_name(project)),
        })


async def project_briefing(request):
    project = (request.query.get("project") or "General").strip()
    with db() as c:
        kind = brain.project_kind(c, project)
        brief = c.execute("SELECT text, updated FROM docs WHERE project=? AND kind='brief'", (project,)).fetchone()
        notes = [dict(r) for r in c.execute(
            "SELECT kind, text, created FROM notes WHERE project=? ORDER BY id DESC LIMIT 6", (project,))]
        deadlines = planner.deadlines(c, project)[:5]
        deadline_count = c.execute("SELECT COUNT(*) FROM deadlines WHERE project=? AND done IS NULL", (project,)).fetchone()[0]
        mission = c.execute("SELECT goal, status, updated FROM missions WHERE project=?", (project,)).fetchone()
        items = [dict(r) for r in c.execute(
            "SELECT id, title, kind, status, blocked_reason FROM mission_items WHERE project=? AND status!='done' "
            "ORDER BY CASE status WHEN 'blocked' THEN 0 ELSE 1 END, CASE kind WHEN 'milestone' THEN 0 ELSE 1 END, id LIMIT 8", (project,))]
        item_counts = {r["status"]: r["n"] for r in c.execute(
            "SELECT status, COUNT(*) AS n FROM mission_items WHERE project=? AND status!='done' GROUP BY status", (project,))}
        events = [dict(r) for r in c.execute(
            "SELECT text, created FROM mission_events WHERE project=? ORDER BY id DESC LIMIT 5", (project,))]
        flags = c.execute("SELECT COUNT(*) FROM flags WHERE project=? AND resolved=0", (project,)).fetchone()[0]
        notes_count = c.execute("SELECT COUNT(*) FROM notes WHERE project=?", (project,)).fetchone()[0]
        flows = [dict(r) for r in c.execute(
            "SELECT question, status, updated FROM flows WHERE project=? ORDER BY id DESC LIMIT 3", (project,))]
        if items and items[0]["status"] == "blocked":
            next_step = f"Unblock: {items[0]['title']}"
        elif deadlines:
            next_step = f"{'Overdue' if deadlines[0]['late'] else 'Due next'}: {deadlines[0]['title']}"
        elif items:
            next_step = f"Next: {items[0]['title']}"
        elif mission and mission["status"] == "done":
            next_step = "Mission complete. Review the activity and capture what you learned."
        elif mission and mission["status"] == "paused":
            next_step = "Mission paused. Resume it when you're ready to continue."
        elif mission:
            next_step = "Add the first milestone to turn the goal into a plan."
        else:
            next_step = "Add a note or start a mission to give this project a next step."
        return web.json_response({
            "project": project, "kind": kind, "brief": brief["text"] if brief else "",
            "brief_updated": brief["updated"] if brief else None,
            "goal": mission["goal"] if mission else "", "mission_status": mission["status"] if mission else "",
            "items": items, "events": events, "deadlines": deadlines, "notes": notes, "flows": flows,
            "counts": {"notes": notes_count, "open_items": item_counts.get("open", 0),
                       "blocked": item_counts.get("blocked", 0), "deadlines": deadline_count, "flags": flags},
            "next_step": next_step,
        })


async def brain_refresh(request):
    project = (await request.json()).get("project") or "General"
    with db() as c:
        brain.after_new_material(c, project)
    return web.json_response({"ok": True})


async def flag_resolve(request):
    with db() as c:
        c.execute("UPDATE flags SET resolved = 1 WHERE id = ?", (int(request.match_info["id"]),))
    return web.json_response({"ok": True})


# ---------------- inbox: photos, voice notes, starred mail ----------------

async def inbox_list(request):
    with db() as c:
        feed = request.query.get("reading") == "1"
        rows = [dict(r) for r in c.execute(f"SELECT id, kind, title, text, suggested, status, created FROM inbox WHERE status='new' AND {'' if feed else 'NOT '}(COALESCE(ext_id, '') LIKE 'rss:%' OR COALESCE(ext_id, '') LIKE 'json:%') ORDER BY id DESC LIMIT 50")]
        reading = c.execute("SELECT COUNT(*) FROM inbox WHERE status='new' AND (COALESCE(ext_id, '') LIKE 'rss:%' OR COALESCE(ext_id, '') LIKE 'json:%')").fetchone()[0]
    return web.json_response({"items": rows, "reading": reading})


async def inbox_photo(request):
    data = await request.read()
    if not data:
        raise AppError("No photo came through")
    ext = {"image/png": "png", "image/webp": "webp", "image/heic": "heic"}.get(request.content_type, "jpg")
    folder = brain_dir() / "_inbox"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}.{ext}"
    path.write_bytes(data)
    caption = (request.query.get("caption") or "").strip()
    with db() as c:
        iid = c.execute("INSERT INTO inbox (kind, title, text, file, status, created) VALUES ('photo', ?, ?, ?, 'new', ?)",
                        (caption[:120], caption, str(path), time.time())).lastrowid
        brain.queue_job(c, "vision", "", {"inbox": iid})
        if caption:
            brain.queue_job(c, "classify", "", {"inbox": iid})
    return web.json_response({"id": iid})


async def inbox_text(request):
    body = await request.json()
    text = (body.get("text") or "").strip()
    kind = body.get("kind") if body.get("kind") in ("voice", "text") else "text"
    if not text:
        raise AppError("Nothing to add")
    with db() as c:
        iid = c.execute("INSERT INTO inbox (kind, title, text, status, created) VALUES (?, ?, ?, 'new', ?)",
                        (kind, text[:60], text, time.time())).lastrowid
        brain.queue_job(c, "classify", "", {"inbox": iid})
    return web.json_response({"id": iid})


async def inbox_gmail(request):
    """'Check connectors now' on the Inbox screen: runs every connector straight away."""
    with db() as c:
        c.execute("UPDATE connectors SET last_run = 0")
    return web.json_response({"added": await connectors.poll_due(request.app, db, answer=telegram_answer(request.app))})


async def inbox_file(request):
    body = await request.json()
    return web.json_response({"note": file_inbox_item(int(request.match_info["id"]), body.get("project"), body.get("title"))})


def file_inbox_item(iid, project, title=None):
    project = (project or "").strip()
    if not project:
        raise AppError("Pick a project to file it in")
    body = {"title": title}
    with db() as c:
        item = c.execute("SELECT * FROM inbox WHERE id = ? AND status = 'new'", (int(iid),)).fetchone()
        if not item:
            raise AppError("That inbox item is already handled")
        c.execute("INSERT OR IGNORE INTO projects (name) VALUES (?)", (project,))
    title = (body.get("title") or item["title"] or "").strip()
    text = (item["text"] or "").strip()
    if item["file"]:
        dest = brain_dir() / brain.safe_name(project) / "files"
        dest.mkdir(parents=True, exist_ok=True)
        src = Path(item["file"])
        if src.exists():
            src = Path(shutil.move(str(src), str(dest / src.name)))
        text += f"\n\n![[{src.name}]]"
    kind = {"photo": "photo", "email": "email", "voice": "voice", "link": "link"}.get(item["kind"], "note")
    nid = add_note(project, kind, (f"{title}\n\n" if title else "") + text)
    with db() as c:
        c.execute("UPDATE inbox SET status = 'filed', suggested = ? WHERE id = ?", (project, item["id"]))
    return nid


async def reading_clear(request):
    """Clear the Reading list: every feed item you haven't filed."""
    with db() as c:
        n = c.execute("UPDATE inbox SET status = 'dropped' WHERE status = 'new' AND (COALESCE(ext_id, '') LIKE 'rss:%' OR COALESCE(ext_id, '') LIKE 'json:%')").rowcount
    return web.json_response({"cleared": n})


def tidy_reading(c, now=None, days=14):
    """Feed items nobody filed in two weeks are dropped, so Reading never piles up."""
    return c.execute("UPDATE inbox SET status = 'dropped' WHERE status = 'new' AND (COALESCE(ext_id, '') LIKE 'rss:%' OR COALESCE(ext_id, '') LIKE 'json:%') AND created < ?", ((now or time.time()) - days * 86400,)).rowcount


async def inbox_drop(request):
    with db() as c:
        c.execute("UPDATE inbox SET status = 'dropped' WHERE id = ?", (int(request.match_info["id"]),))
    return web.json_response({"ok": True})


# ---------------- morning card + what the Organizer is doing ----------------

async def morning(request):
    since = float(request.query.get("since") or time.time() - 86400)
    with db() as c:
        out = []
        for p in [r["name"] for r in c.execute("SELECT name FROM projects ORDER BY name")]:
            counts = {r["kind"]: r["n"] for r in c.execute(
                "SELECT kind, COUNT(*) AS n FROM notes WHERE project=? AND created>? GROUP BY kind", (p, since))}
            flags = c.execute("SELECT COUNT(*) FROM flags WHERE project=? AND resolved=0 AND created>?", (p, since)).fetchone()[0]
            found = c.execute("SELECT COUNT(*) FROM notebook WHERE project=? AND created>? AND section='finding'", (p, since)).fetchone()[0]
            if not counts and not flags and not found:
                continue
            brief = c.execute("SELECT text FROM docs WHERE project=? AND kind='brief'", (p,)).fetchone()
            line = next((ln.strip("-* ").strip() for ln in (brief["text"] if brief else "").splitlines()
                         if ln.strip() and not ln.lstrip().startswith("#")), "")
            out.append({"project": p, "counts": counts, "flags": flags, "findings": found, "brief_line": line[:200]})
        inbox = c.execute("SELECT COUNT(*) FROM inbox WHERE status='new' AND NOT (COALESCE(ext_id, '') LIKE 'rss:%' OR COALESCE(ext_id, '') LIKE 'json:%')").fetchone()[0]
        events = connectors.today_events(c)
    return web.json_response({"since": since, "projects": out, "inbox": inbox, "events": events})


async def jobs_list(request):
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT id, kind, project, status, tries, error, result, created, finished FROM jobs ORDER BY id DESC LIMIT 25")]
    return web.json_response({"jobs": rows})


# ---------------- the Organizer as a tool-calling assistant ----------------
# Anything that isn't a quick command goes here. The local model picks tools;
# relays are only ever *prepared* - you still tap Send on the screen.

def _fn(name, desc, props=None, required=()):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props or {}, "required": list(required)}}}


_S = {"type": "string"}
AGENT_TOOLS = [
    _fn("search_memory", "Search saved notes, replies and filed items.", {"query": _S, "project": _S}, ["query"]),
    _fn("save_note", "Save a note in a project.", {"text": _S, "project": _S}, ["text"]),
    _fn("get_brief", "Get a project's brief and research notebook.", {"project": _S}, ["project"]),
    _fn("list_projects", "List projects and their type."),
    _fn("create_project", "Create a project.", {"name": _S, "kind": {"type": "string", "enum": list(brain.PROJECT_KINDS)}}, ["name"]),
    _fn("list_chats", "List the chat tabs that are open on the PC (Gemini, Claude, ...)."),
    _fn("list_team", "List a project's team members and their roles.", {"project": _S}, ["project"]),
    _fn("prepare_relay", "Prepare sending the latest reply of one chat to other chats or team members. The user confirms on screen.",
        {"source": _S, "to": {"type": "array", "items": _S}, "instruction": _S}, ["source", "to"]),
    _fn("prepare_message", "Prepare sending your own text (e.g. a research question) to chats or team members. The user confirms on screen.",
        {"text": _S, "to": {"type": "array", "items": _S}}, ["text", "to"]),
    _fn("watch_chat", "Say when a chat's reply is finished.", {"chat": _S}, ["chat"]),
    _fn("list_inbox", "List inbox items waiting to be filed."),
    _fn("file_inbox", "File an inbox item into a project.", {"id": {"type": "integer"}, "project": _S}, ["id", "project"]),
    _fn("todays_calendar", "Today's calendar events."),
    _fn("list_pc_tasks", "List the tasks the user's PC allows (status, open a web page, screenshot, ...)."),
    _fn("run_pc_task", "Run one of the PC's allowed tasks. inputs holds values the task asks for, e.g. {\"url\": \"https://...\"}.",
        {"task": _S, "inputs": {"type": "object"}}, ["task"]),
]


def resolve_tab(name, tabs):
    name = (name or "").strip().lower()
    for t in tabs:
        if t.lower() == name or t.split("/", 1)[1].lower() == name:
            return t
    hits = mentioned_tabs(name, tabs)
    return hits[0] if len(hits) == 1 else None


def strip_context(text):
    """Small models sometimes copy the [Current project ...] line into what they send. Never let it out."""
    text = str(text or "").strip()
    while text.startswith("[Current project:"):
        text = text.split("\n", 1)[1].strip() if "\n" in text else ""
    return text


def as_list(v):
    """Small models sometimes send a list as text: "['work/claude']" or "claude and perplexity"."""
    if isinstance(v, list):
        return [str(x) for x in v]
    v = str(v or "").strip()
    if v.startswith("["):
        try:
            return [str(x) for x in json.loads(v.replace("'", '"'))]
        except json.JSONDecodeError:
            pass
    return [x.strip(" '\"[]") for x in re.split(r",|\band\b", v) if x.strip(" '\"[]")]


def resolve_destinations(names, tabs, project):
    """Each name may be a chat tab or a team member of this project."""
    with db() as c:
        team = brain.member_rows(c, project)
    to, members = [], []
    for n in as_list(names):
        m = next((m for m in team if m["name"].lower() == str(n).strip().lower() and m["kind"] != "person"), None)
        if m:
            members.append(m["id"])
        elif resolve_tab(n, tabs):
            to.append(resolve_tab(n, tabs))
        else:
            raise AppError(f'"{n}" is not an open chat or a team member. Use list_chats or list_team.')
    return to, members


async def run_tool(app, name, args, project, tabs):
    p = (args.get("project") or project or "General").strip()
    if name == "search_memory":
        return [{"id": h["id"], "project": h["project"], "kind": h["kind"], "text": h["text"][:500]}
                for h in search_notes(args.get("query", ""), args.get("project") or None)]
    if name == "save_note":
        return {"saved_note": add_note(p, "note", str(args["text"]))}
    if name == "get_brief":
        with db() as c:
            b = c.execute("SELECT text FROM docs WHERE project=? AND kind='brief'", (p,)).fetchone()
            return {"brief": b["text"] if b else "", "notebook": brain.notebook_markdown(c, p)[:3000]}
    if name == "list_projects":
        with db() as c:
            return [dict(r) for r in c.execute("SELECT name, kind FROM projects ORDER BY name")]
    if name == "create_project":
        kind = args.get("kind") if args.get("kind") in brain.PROJECT_KINDS else "general"
        with db() as c:
            c.execute("INSERT OR IGNORE INTO projects (name, kind) VALUES (?, ?)", (str(args["name"]).strip(), kind))
        return {"created": args["name"], "kind": kind}
    if name == "list_chats":
        return tabs or "No chats are connected (is the PC hub running?)"
    if name == "list_team":
        with db() as c:
            return [{k: m[k] for k in ("name", "kind", "target", "role")} for m in brain.member_rows(c, p)]
    if name == "prepare_relay":
        src = resolve_tab(args.get("source"), tabs)
        if not src:
            raise AppError(f'"{args.get("source")}" is not an open chat')
        to, members = resolve_destinations(args.get("to"), tabs, p)
        item = await make_pending(app, p, source=src, to=to, prefix=args.get("instruction", ""), members=members)
        return {"prepared": item["id"], "note": "Waiting for the user to tap Send on screen."}
    if name == "prepare_message":
        to, members = resolve_destinations(args.get("to"), tabs, p)
        text = strip_context(args["text"])
        if not text:
            raise AppError("There's no text to send")
        item = await make_pending(app, p, text=text, to=to, members=members)
        return {"prepared": item["id"], "note": "Waiting for the user to tap Send on screen."}
    if name == "watch_chat":
        t = resolve_tab(args.get("chat"), tabs)
        if not t:
            raise AppError(f'"{args.get("chat")}" is not an open chat')
        return await hub(app, "POST", "/api/watch", {"target": t, "project": p})
    if name == "list_inbox":
        with db() as c:
            return [dict(r) for r in c.execute("SELECT id, kind, title, suggested FROM inbox WHERE status='new' AND NOT (COALESCE(ext_id, '') LIKE 'rss:%' OR COALESCE(ext_id, '') LIKE 'json:%') ORDER BY id DESC LIMIT 20")]
    if name == "file_inbox":
        return {"note": file_inbox_item(int(args["id"]), args.get("project"))}
    if name == "todays_calendar":
        with db() as c:
            return connectors.today_events(c)
    if name == "list_pc_tasks":
        return [{k: t[k] for k in ("id", "name", "description", "inputs", "confirm")} for t in (await hub(app, "GET", "/api/tasks"))["tasks"]]
    if name == "run_pc_task":
        return await agent_run_pc_task(app, args)
    raise AppError(f"No tool called {name}")


WRITE_TOOLS = {"save_note", "create_project", "prepare_relay", "prepare_message", "watch_chat", "file_inbox", "run_pc_task"}


def describe(name, args, result, project):
    """Plain words for what a tool did, so the reply never depends on the small model's wording."""
    a = args or {}
    if name == "save_note":
        return f"saved a note in {a.get('project') or project}"
    if name == "create_project":
        return f"made the project {result.get('created')} ({result.get('kind')})"
    if name in ("prepare_relay", "prepare_message"):
        return "got a send ready for you to check below. Tap Send if it looks right"
    if name == "watch_chat":
        return f"watching {a.get('chat')}; I'll say when it's done"
    if name == "file_inbox":
        return f"filed inbox item {a.get('id')} in {a.get('project')}"
    if name == "run_pc_task":
        if result.get("waiting_for_tap"):
            return f"{result['waiting_for_tap']} is waiting for you to tap Run"
        out = (result.get("output") or "").strip()
        return f"ran {result.get('task')} on the PC ({result.get('status')})" + (f":\n{out[:600]}" if out else "")
    return name


def agent_context(project, tabs):
    # The parts that change go in the user message, so the long fixed part (instructions + tool list)
    # stays identical between requests and llama-server can reuse it instead of re-reading it.
    return f"[Current project: {project!r}. Open chats: {json.dumps(tabs)}]\n"


AGENT_SYSTEM_TEXT = (
    "You are the Organizer on the user's Raspberry Pi. You manage their projects, notes, inbox and AI chat tabs "
    "by calling tools. Do exactly what the user asked and nothing more: never send or prepare anything they "
    "didn't ask for, and only use chat and member names you were given. "
    "To pass a chat's answer to other chats (audit, check, review), use prepare_relay with source = the chat whose answer "
    "is passed on; prepare_message is only for new text the user wrote for the chats. "
    "For questions about the PC (disk space, battery, what's on screen), run the matching PC task with run_pc_task "
    "and report what it returned; never lock or sleep the PC unless asked. "
    "Lists must be JSON lists, like [\"work/claude\"]. "
    "If the user asked a question, answer it briefly from what the tools returned."
)


async def run_agent(app, text, project, tabs, max_rounds=5):
    system = AGENT_SYSTEM_TEXT
    messages = [{"role": "system", "content": system}, {"role": "user", "content": agent_context(project, tabs) + text}]
    actions, done = [], []
    import loopguard
    guard = loopguard.Guard()             # the same call a third time with the same answer stops it, and says so
    for _ in range(max_rounds):
        if guard.stopped:
            return {"reply": ("Done: " + "; ".join(done) + ". " if done else "") + guard.stopped, "actions": actions, "loop_stopped": guard.stopped}
        msg = await brain.llm_chat(app, CFG, messages, tools=AGENT_TOOLS, timeout=300)
        if msg is None:
            raise AppError("The local brain model isn't answering. It may still be loading; try again in a minute.")
        calls = msg.get("tool_calls") or []
        if not calls:
            answer = (msg.get("content") or "").strip()
            if done:  # it changed things: say exactly what, in our words
                return {"reply": "Done: " + "; ".join(done) + ".", "actions": actions}
            return {"reply": answer or "Done.", "actions": actions}
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        prepared = False
        for call in calls:
            fn = call.get("function") or {}
            name = fn.get("name")
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args or "{}")
                except json.JSONDecodeError:
                    args = {}
            if guard.blocked(name, args, name):
                break
            if prepared and name in ("prepare_relay", "prepare_message"):
                result = {"error": "One send is already prepared for this request."}
            else:
                try:
                    result = await run_tool(app, name, args, project, tabs)
                    actions.append(name)
                    if name in WRITE_TOOLS:
                        done.append(describe(name, args, result if isinstance(result, dict) else {}, project))
                    prepared = prepared or name in ("prepare_relay", "prepare_message")
                except (AppError, brain.BrainError, KeyError, ValueError, TypeError) as e:
                    result = {"error": str(e)}
                    actions.append(f"{name} (failed)")
            guard.saw(name, args, result)
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": json.dumps(result, default=str)[:4000]})
        if prepared:  # a send is waiting for your tap: stop here rather than let it keep going
            return {"reply": "Done: " + "; ".join(done) + ".", "actions": actions}
    if guard.stopped:
        return {"reply": ("Done: " + "; ".join(done) + ". " if done else "") + guard.stopped, "actions": actions, "loop_stopped": guard.stopped}
    if done:
        return {"reply": "Done: " + "; ".join(done) + ". (I stopped there.)", "actions": actions}
    return {"reply": "I couldn't work that one out. Try saying it more simply.", "actions": actions}


async def agent(request):
    body = await request.json()
    tabs = []
    try:
        state = await hub(request.app, "GET", "/api/state")
        tabs = [f"{p}/{t['name']}" for p, ts in state["profiles"].items() for t in ts]
        remember_hosts(state)
    except AppError:
        pass
    return web.json_response(await run_agent(request.app, body["text"], body.get("project") or "General", tabs))


def telegram_answer(app):
    async def answer(question):
        text, _ = await answer_question(app, question)
        return text
    return answer


# ---------------- connectors page ----------------

async def connectors_page(request):
    return web.FileResponse(HERE / "connectors.html")


# ---------------- chats: connect browser tabs from the Connect page ----------------

CHAT_SITES = {"gemini.google.com": "gemini", "claude.ai": "claude", "chatgpt.com": "chatgpt", "chat.openai.com": "chatgpt", "www.perplexity.ai": "perplexity",
              "perplexity.ai": "perplexity", "copilot.microsoft.com": "copilot", "grok.com": "grok", "chat.deepseek.com": "deepseek", "notebooklm.google.com": "notebooklm",
              "aistudio.google.com": "aistudio", "chat.mistral.ai": "mistral", "www.meta.ai": "meta", "poe.com": "poe", "huggingface.co": "huggingface"}


async def chats(request):
    """Connected chats, plus every other tab open in your Chrome profiles that could be connected."""
    st = await hub(request.app, "GET", "/api/state")
    used = {t["name"].lower() for ts in st["profiles"].values() for t in ts}
    out = []
    for profile, tabs in st["profiles"].items():
        cands = []
        for t in st.get("open_tabs", {}).get(profile, []):
            site = CHAT_SITES.get(t.get("host", ""))
            base = site or (brand(t.get("host")) or "tab")
            name, n = base, 2
            while name.lower() in used:
                name, n = f"{base}{n}", n + 1
            used.add(name.lower())
            cands.append({"id": t["id"], "title": t.get("title") or t.get("host"), "host": t.get("host", ""), "suggest": name, "chat": bool(site)})
        cands.sort(key=lambda c: (not c["chat"], c["host"]))
        out.append({"profile": profile, "connected": tabs, "open": cands, "old_extension": not st.get("versions", {}).get(profile)})
    return web.json_response({"profiles": out})


async def chat_connect(request):
    b = await request.json()
    return web.json_response(await hub(request.app, "POST", "/api/tabs/connect", {"profile": b["profile"], "tab_id": b["tab_id"], "name": b["name"]}))


async def chat_disconnect(request):
    return web.json_response(await hub(request.app, "POST", "/api/tabs/disconnect", {"target": (await request.json())["target"]}))


async def chat_test(request):
    from urllib.parse import quote
    target = (await request.json())["target"]
    r = await hub(request.app, "GET", f"/api/grab?from={quote(target)}")
    text = (r.get("text") or "").strip()
    if not text:
        return web.json_response({"message": "Connected, but there's no reply in that chat yet."})
    return web.json_response({"message": "Works. The latest reply starts: " + text[:120] + ("..." if len(text) > 120 else "")})


async def connectors_list(request):
    with db() as c:
        mine = [connectors.public(connectors.row(c, r["id"])) for r in c.execute("SELECT id FROM connectors ORDER BY id")]
    types = [{"type": k, **{x: v[x] for x in ("title", "icon", "blurb", "fields", "steps")}} for k, v in connectors.TYPES.items()]
    recipes = [{k: r.get(k) for k in ("id", "title", "icon", "ask", "example", "optional")} for r in connectors.RECIPES]
    return web.json_response({"types": types, "connectors": mine, "recipes": recipes})


async def connectors_detect(request):
    """Paste anything: returns a filled-in suggestion to check. Nothing is saved yet."""
    return web.json_response(await connectors.detect(request.app, (await request.json()).get("text", "")))


async def connectors_recipe(request):
    """One tap: build the feed from a recipe, save it and test it."""
    body = await request.json()
    sugg = connectors.recipe_config(body.get("recipe"), body.get("value"))
    with db() as c:
        cid = connectors.save(c, sugg)
        conn = connectors.row(c, cid)
    try:
        msg = await connectors.run(request.app, conn, db, test=True)
    except connectors.ConnectorError as e:
        msg = f"Saved, but the test failed: {e}"
    return web.json_response({"id": cid, "message": msg})


async def connectors_save(request):
    body = await request.json()
    with db() as c:
        cid = connectors.save(c, body)
        conn = connectors.row(c, cid)
    try:  # try it straight away so the card shows whether it works
        msg = await connectors.run(request.app, conn, db, test=True)
    except connectors.ConnectorError as e:
        msg = f"Saved, but the test failed: {e}"
    with db() as c:
        return web.json_response({"id": cid, "message": msg, "connector": connectors.public(connectors.row(c, cid))})


async def connectors_test(request):
    with db() as c:
        conn = connectors.row(c, request.match_info["id"])
    return web.json_response({"message": await connectors.run(request.app, conn, db, test=True)})


async def connectors_toggle(request):
    with db() as c:
        c.execute("UPDATE connectors SET enabled = 1 - enabled WHERE id = ?", (int(request.match_info["id"]),))
    return web.json_response({"ok": True})


async def connectors_delete(request):
    with db() as c:
        c.execute("DELETE FROM connectors WHERE id = ?", (int(request.match_info["id"]),))
    return web.json_response({"ok": True})


async def connectors_approve(request):
    with db() as c:
        connectors.approve_chat(c, request.match_info["id"])
    return web.json_response({"ok": True})


async def webhook_in(request):
    """Phone shortcuts and the like drop text into the inbox here. The private key in the link is the password."""
    with db() as c:
        cid = connectors.find_webhook(c, request.match_info["key"])
    if not cid:
        return web.json_response({"error": "unknown link"}, status=404)
    raw = await request.text()
    try:
        data = json.loads(raw)
        text = str(data.get("text", "")) if isinstance(data, dict) else raw
    except json.JSONDecodeError:
        text = raw
    text = text.strip()[:20000]
    if not text:
        return web.json_response({"error": "send some text"}, status=400)
    with db() as c:
        connectors.add_inbox(c, "text", text.splitlines()[0][:60], text, f"in:{cid}:{uuid.uuid4().hex}")
        c.execute("UPDATE connectors SET last_run=?, last_ok=? WHERE id=?", (time.time(), time.time(), cid))
    return web.json_response({"ok": True, "message": "Added to your inbox"})


# ---------------- basic settings (the same page) ----------------

# ---------------- the assistant (pi/assistant.py): one conversation that knows the hub and can do things on it ----------------

async def card_get(request):
    """One answer card, filled in from what is saved (pi/cards.py). The same cards the assistant can put in the chat."""
    q = request.query
    try:
        with db() as c:
            return web.json_response(cards.build(c, q.get("card"), q.get("project") or "", q.get("days")))
    except cards.CardError as e:
        raise AppError(str(e))


async def card_act(request):
    """Done (and Undo) on a card row: your own task or deadline. {what, id, undo?}"""
    body = await request.json()
    try:
        with db() as c:
            return web.json_response(cards.act(c, body.get("what"), body.get("id"), body.get("undo")))
    except cards.CardError as e:
        raise AppError(str(e))


def brain_public():
    b = assistant.brain_cfg(CFG)
    fell = assistant.FELL_BACK if not b["own"] and assistant.FELL_BACK.get("at", 0) > time.time() - 3600 else {}
    return {"name": b["name"], "local": b["local"], "own": b["own"], "model": b["model"], "url": "" if b["own"] else b["url"], "has_key": bool(b["key"]),
            "relay": bool(CFG.get("assistant_relay")), "fell_back": fell.get("why", "")}


async def open_tabs(app):
    try:
        state = await hub(app, "GET", "/api/state", timeout=6)
        remember_hosts(state)
        return [f"{p}/{t['name']}" for p, ts in state["profiles"].items() for t in ts]
    except AppError:
        return []


async def assistant_ask(request):
    body = await request.json()
    text = str(body.get("text") or "").strip()
    if not text:
        raise AppError("Ask something first")
    app = request.app
    project = str(body.get("project") or "").strip()
    if not body.get("brain_only"):                      # plain commands are answered by rules: instant, free, and they work with no brain at all
        fast = quick_answer(text, project)
        if fast:
            return web.json_response(fast)

    try:
        out = await assistant_turn(app, body, text, project)
    except assistant.AssistantError as e:
        raise AppError(str(e))
    return web.json_response(out)


async def assistant_stream(request):
    """The same question as /api/assistant, answered as it happens: one JSON line per event.
    step = what it's doing now, text = the answer so far, then done (the full result) or error."""
    body = await request.json()
    text = str(body.get("text") or "").strip()
    if not text:
        raise AppError("Ask something first")
    app = request.app
    project = str(body.get("project") or "").strip()
    resp = web.StreamResponse(headers={"Content-Type": "application/x-ndjson; charset=utf-8", "Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    await resp.prepare(request)

    async def send(event):
        await resp.write((json.dumps(event) + "\n").encode())

    try:
        fast = None if body.get("brain_only") else quick_answer(text, project)
        if fast:
            await send({"type": "done", "result": fast})
        else:
            await send({"type": "done", "result": await assistant_turn(app, body, text, project, on_event=send)})
    except (assistant.AssistantError, AppError) as e:
        await send({"type": "error", "error": str(e)})
    except (ConnectionResetError, ConnectionError):           # you tapped Stop or left the page: the brain call is dropped with it
        return resp
    await resp.write_eof()
    return resp


async def assistant_home(request):
    with db() as c:
        return web.json_response({"brain": brain_public(), "rundown": assistant.rundown(c), "memory": assistant.memory(c), "today": assistant.today_use(c),
                                  "reminders": assistant.reminders(c), "limit": assistant.daily_cap(CFG), "commands": quick.COMMANDS})


async def assistant_reminder(request):
    """Done, snooze or delete a reminder; or add one with text + when."""
    body = await request.json()
    try:
        with db() as c:
            if body.get("act") == "add":
                due = assistant.any_due(body.get("when"), default_hour=9)
                if due <= time.time():
                    raise AppError("That time has already passed")
                assistant.remind(c, body.get("text"), due)
            else:
                assistant.reminder_act(c, body.get("id") or 0, body.get("act"), body.get("minutes") or 10)
            return web.json_response({"reminders": assistant.reminders(c)})
    except assistant.AssistantError as e:
        raise AppError(str(e))


async def assistant_limit(request):
    try:
        n = max(0, min(int((await request.json()).get("tokens") or 0), 50_000_000))
    except (TypeError, ValueError):
        raise AppError("The limit should be a number")
    write_config({"assistant_daily_tokens": n})
    return web.json_response({"ok": True, "limit": n})


async def assistant_do(request):
    """You tapped a waiting action: now it happens."""
    body = await request.json()
    try:
        with db() as c:
            tool, args, project, label = assistant.take_action(c, body.get("id"))
            mine = assistant.do_action(c, tool, args, project)
        if not mine:
            await run_tool(request.app, tool, args, project, [])
    except (assistant.AssistantError, planner.PlanError) as e:
        raise AppError(str(e))
    return web.json_response({"ok": True, "said": "Done: " + label})


async def assistant_drop(request):
    with db() as c:
        assistant.drop_action(c, (await request.json()).get("id") or 0)
    return web.json_response({"ok": True})


async def assistant_forget(request):
    with db() as c:
        assistant.forget(c, (await request.json()).get("id") or 0)
        return web.json_response({"memory": assistant.memory(c)})


async def assistant_brain(request):
    """Pick the brain: 'own' (the model on this Pi), 'inkling' (Inkling 2 Mini online, needs a key) or 'custom' (address + model)."""
    body = await request.json()
    pick = body.get("pick")
    if pick == "own":
        changes = {"assistant_url": "", "assistant_model": "", "assistant_key": "", "assistant_relay": False}
    elif pick in assistant.PRESETS:
        key = str(body.get("key") or "").strip()
        if not key and not (CFG.get("assistant_key") and CFG.get("assistant_url") == assistant.PRESETS[pick]["url"]):
            raise AppError("Paste the key first")
        changes = {"assistant_url": assistant.PRESETS[pick]["url"], "assistant_model": assistant.PRESETS[pick]["model"], "assistant_relay": False}
        if key:
            changes["assistant_key"] = key
    elif pick == "custom":
        url = str(body.get("url") or "").strip()
        if not re.match(r"https?://[^\s/]+", url):
            raise AppError("The address should start with http:// or https://")
        changes = {"assistant_url": url, "assistant_model": str(body.get("model") or "").strip(), "assistant_key": str(body.get("key") or "").strip(), "assistant_relay": False}
    elif pick == "pool":
        # FreeLLMAPI on your own computer: many companies' free tiers behind one address. It is on your network, but what
        # you ask still goes out to those companies, so it is treated as an online brain (office notes are never sent).
        url, key = str(body.get("url") or "").strip(), str(body.get("key") or "").strip()
        if not re.match(r"https?://[^\s/]+", url):
            raise AppError("The address should start with http://, like http://your-pc:31415/v1")
        if not key and not (CFG.get("assistant_key") and CFG.get("assistant_relay") and CFG.get("assistant_url") == url):
            raise AppError("Paste the pool's key first (FreeLLMAPI shows it on its dashboard)")
        changes = {"assistant_url": url, "assistant_model": str(body.get("model") or "").strip() or "auto", "assistant_relay": True}
        if key:
            changes["assistant_key"] = key
    else:
        raise AppError("Pick a brain first")
    write_config(changes)
    return web.json_response({"ok": True, "brain": brain_public()})


async def assistant_test(request):
    try:
        msg, _ = await assistant.chat(request.app, CFG, [{"role": "user", "content": "Reply with the one word: ready"}], timeout=120, max_tokens=400)
    except assistant.AssistantError as e:
        raise AppError(str(e))
    said = assistant.clean(msg.get("content"))[:40] or "(it answered with no words)"
    return web.json_response({"message": f"{assistant.brain_cfg(CFG)['name']} is working. It said: {said}"})


# ---------------- NFC shortcuts (pi/nfc.py): tap a tag on the reader and something happens ----------------

def nfc_view(c):
    return {"tags": nfc.tags(c), "kinds": nfc.KINDS, "state": nfc.state(c), "commands": [x[0] for x in quick.COMMANDS],
            "places": [r["name"] for r in c.execute("SELECT name FROM projects WHERE kind IN ('school', 'research') ORDER BY kind DESC, name")]}


async def nfc_get(request):
    with db() as c:
        return web.json_response(nfc_view(c))


async def nfc_save(request):
    body = await request.json()
    try:
        with db() as c:
            nfc.save(c, body, quick.is_command)
            return web.json_response(nfc_view(c))
    except nfc.NfcError as e:
        raise AppError(str(e))


async def nfc_delete(request):
    with db() as c:
        nfc.delete(c, request.match_info["id"])
        return web.json_response(nfc_view(c))


async def nfc_link(request):
    try:
        with db() as c:
            nfc.link(c, request.match_info["id"], (await request.json()).get("uid"))
            return web.json_response(nfc_view(c))
    except nfc.NfcError as e:
        raise AppError(str(e))


def nfc_do(tag=None, uid=None):
    """One tap: work out what it means, do it, and leave a note for the screens. Commands run by rules, never the brain."""
    with db() as c:
        payload = nfc.tapped(c, tag) if tag else nfc.unknown(c, uid)
    if payload["kind"] == "command":
        result = quick_answer(payload["command"], "")
        if result and result.pop("ask", None):               # a tag never calls the brain: the macro's ask step is left out
            result["reply"] = result["reply"].rsplit("Now asking the brain:", 1)[0].rstrip() + "\n\n(The ask step was skipped: a tag never calls the brain. Run it from the Macros app for that.)"
        payload["result"] = result or quick.out("That command isn't one the hub knows any more. Edit this tag in NFC shortcuts.")
        payload["say"] = payload["result"]["reply"]
    if payload["kind"] == "wake":
        try:
            send_wake()
            payload["say"] = "Wake signal sent to the PC."
        except AppError as e:
            payload["say"], payload["bad"] = str(e), True
    with db() as c:
        nfc.event(c, tag, payload)
    return payload


async def nfc_try(request):
    """The Try button: the same thing a real tap does."""
    with db() as c:
        tag = nfc.find(c, tid=request.match_info["id"])
    if not tag:
        raise AppError("That shortcut is gone")
    return web.json_response(nfc_do(tag))


async def nfc_tap(request):
    """From the reader program on this Pi. Nothing off the Pi can pretend to be a tap."""
    if not is_local(request):
        raise web.HTTPForbidden(text="taps only come from the reader on the Pi itself")
    try:
        uid = nfc.clean_uid((await request.json()).get("uid"))
    except nfc.NfcError as e:
        raise AppError(str(e))
    if not uid:
        raise AppError("No tag id was sent")
    with db() as c:
        nfc.reader_seen(c)
        tag = nfc.find(c, uid=uid)
    hardware.buzz(CFG)                                       # a real tap gets a real buzz, when a motor is wired up
    return web.json_response(nfc_do(tag, uid))


async def nfc_reader_hello(request):
    if not is_local(request):
        raise web.HTTPForbidden(text="only the reader on the Pi itself")
    with db() as c:
        nfc.reader_seen(c)
    return web.json_response({"ok": True})


async def nfc_events(request):
    try:
        after = int(request.query.get("after", -1))
    except ValueError:
        after = -1
    with db() as c:
        return web.json_response(nfc.events(c, after))


# ---------------- the morning page, the weekly review, photo to notes, and the phone page (pi/daily.py) ----------------

async def daily_morning(request):
    with db() as c:
        return web.json_response(daily.morning(c))


async def daily_tonight(request):
    with db() as c:
        return web.json_response(daily.tonight(c, CFG))


async def daily_tonight_accept(request):
    body = await request.json()
    with db() as c:
        n = daily.tonight_accept(c, body.get("blocks"))
    return web.json_response({"set": n, "said": f"{n} reminder{'' if n == 1 else 's'} set, one at the start of each block." if n else "Those reminders are already set."})


async def daily_bedtime(request):
    """When the evening plan should stop."""
    t = str((await request.json()).get("time") or "").strip()
    if not re.fullmatch(r"(1[7-9]|2[0-3]):[0-5]\d", t):
        raise AppError("Pick a time between 5 pm and midnight, like 22:00")
    write_config({"bedtime": t})
    with db() as c:
        return web.json_response(daily.tonight(c, CFG))


async def daily_week(request):
    with db() as c:
        return web.json_response(daily.week(c))


async def daily_week_accept(request):
    body = await request.json()
    with db() as c:
        n = daily.accept(c, body.get("items"))
        return web.json_response({"set": n, "said": f"{n} reminder{'' if n == 1 else 's'} set." if n else "Nothing new to set: those were planned already.", "week": daily.week(c)})


PHOTO_TYPES = {"image/png": "png", "image/webp": "webp", "image/jpeg": "jpg", "image/jpg": "jpg"}


async def photo_note(request):
    """A photo of a worksheet or the board, read into words and saved in a class. The photo is always kept, read or not."""
    data = await request.read()
    if not data:
        raise AppError("No photo came through")
    if len(data) > 12_000_000:
        raise AppError("That photo is too big. Take it again a little further back.")
    project = (request.query.get("project") or "").strip() or "General"
    mime = request.content_type if request.content_type in PHOTO_TYPES else "image/jpeg"
    with db() as c:
        real = c.execute("SELECT name FROM projects WHERE lower(name) = lower(?)", (project,)).fetchone()
        if not real and project != "General":
            raise AppError(f'There is no class or project called "{project}"')
        project = real["name"] if real else "General"
        office = project in assistant.office_projects(c)
    b = assistant.brain_cfg(CFG)
    folder = brain_dir() / brain.safe_name(project) / "files"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}.{PHOTO_TYPES[mime]}"
    path.write_bytes(data)
    text, why = "", ""
    if office and not b["local"]:
        why = "office photos are never sent to an online brain"
    elif b["own"] and not CFG.get("llm_vision"):
        why = "the small brain on the Pi can't read photos. Pick a brain that can under Brain (Inkling 2 Mini can)"
    else:
        try:
            msg, usage = await assistant.chat(request.app, CFG, daily.photo_messages(base64.b64encode(data).decode(), mime, "" if project == "General" else project), timeout=300, max_tokens=2500)
            text = assistant.clean(msg.get("content"))
            with db() as c:
                c.execute("INSERT INTO assistant_log (ts, brain, tokens_in, tokens_out) VALUES (?,?,?,?)", (time.time(), b["name"], int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)))
        except assistant.AssistantError as e:
            why = str(e)
    words = None
    if not text and photoread.is_on(CFG):         # no brain looked: the Pi reads the words itself, so the note can be searched
        try:
            words = await photoread.read_file(CFG, path)
        except Exception as e:
            print("photo words:", e)
    title = f"Photo, {time.strftime('%d %b %I:%M %p').lstrip('0')}"
    if text:
        body = text
    elif words and words["text"].strip():
        body = photoread.HEAD + "\n" + words["text"]
    else:
        body = f"(This photo wasn't read: {why}.)"
    nid = add_note(project, "photo", f"{title}\n\n{body}\n\n![[{path.name}]]")
    if words:
        with db() as c:
            photoread.store(c, nid, words)
    return web.json_response({"note": nid, "project": project, "read": bool(text), "text": text or (words or {}).get("text", ""),
                              "words": bool(words and words["text"].strip()), "why": why, "brain": b["name"]})


async def phone_page(request):
    return web.FileResponse(UI / "pi-hub-phone.html", headers={"Cache-Control": "no-cache"})


async def phone_info(request):
    """What the Phone app on the hub shows: where to point your phone, and whether the remote door is on."""
    port = request.url.port or 8800
    return web.json_response({"remote_on": bool(CFG.get("pi_token")), "wifi": f"http://{lan_address()}:{port}/phone"})


# ---------------- macros, progress, things sent from the phone, and the pins (pi/deck.py, pi/hardware.py) ----------------

def quick_answer(text, project=""):
    """Instant commands, plus "run <macro>": each instant step runs by rules; an ask step is handed back for the screen to send."""
    env = {"search": search_notes, "add_note": add_note, "cfg": CFG}
    fast = quick.handle(db, text, project, env)
    if fast and patterns.is_on(CFG) and (fast.get("cmd") in patterns.COMMANDS):
        with db() as c:
            patterns.log(c, "cmd", fast["cmd"])
    if not fast or "macro_run" not in fast:
        return fast
    with db() as c:
        try:
            m = deck.find_macro(c, fast["macro_run"])
        except deck.DeckError as e:
            return quick.out(str(e)) if fast.get("strict") else None      # "run me through the chain rule" is a question, not a macro
    parts, ask = [], ""
    for step in m["steps"]:
        if re.match(r"ask\s*:", step, re.I):
            ask = step.split(":", 1)[1].strip()
            continue
        r = quick.handle(db, step, project, env)
        parts.append((step, r if r and "macro_run" not in r else quick.out("That step isn't a command the hub knows any more.")))
    with db() as c:
        deck.ran(c, m["id"])
        if patterns.is_on(CFG):
            patterns.log(c, "macro", m["name"])
    return deck.merge(m["name"], parts, ask)


def macros_view(c):
    return {"macros": deck.macros(c), "commands": [x[0] for x in quick.COMMANDS], "max_steps": deck.MAX_STEPS}


async def macros_get(request):
    with db() as c:
        return web.json_response(macros_view(c))


async def macros_save(request):
    body = await request.json()
    try:
        with db() as c:
            deck.save_macro(c, body, quick.is_command)
            return web.json_response(macros_view(c))
    except deck.DeckError as e:
        raise AppError(str(e))


async def macros_delete(request):
    with db() as c:
        deck.delete_macro(c, request.match_info["id"])
        return web.json_response(macros_view(c))


async def progress_get(request):
    with db() as c:
        return web.json_response(deck.progress(c))


async def focus_done(request):
    """A focus timer ran all the way to the end."""
    try:
        with db() as c:
            body = await request.json()
            deck.log_focus(c, body.get("mins"), title=body.get("title") or "")
            return web.json_response(deck.progress(c))
    except deck.DeckError as e:
        raise AppError(str(e))


DROPS = {"note": "a note", "link": "a link", "photo": "a photo"}


async def drop_ping(request):
    """The phone page just put something in the inbox: tell the hub's screens so they can show it arriving."""
    what = DROPS.get((await request.json()).get("what"))
    if not what:
        raise AppError("Unknown kind of drop")
    with db() as c:
        nfc.event(c, None, {"kind": "drop", "say": f"From your phone: {what}. It's in your inbox."})
    hardware.buzz(CFG)
    return web.json_response({"ok": True})


async def hardware_get(request):
    return web.json_response(hardware.state(CFG))


async def hardware_realm(request):
    """The Pi's own screen changed realm: the desk light follows (when one is wired up)."""
    if not is_local(request):
        return web.json_response({"ok": False})
    return web.json_response({"ok": hardware.light(CFG, str((await request.json()).get("realm") or ""))})


def send_wake():
    import socket
    packet = magic_packet(CFG.get("pc_mac"))
    target = CFG.get("pc_broadcast") or "255.255.255.255"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for port in (9, 7):
            sock.sendto(packet, (target, port))


# ---------------- patterns (pi/patterns.py): what you usually do, offered just before you'd do it ----------------

async def patterns_get(request):
    with db() as c:
        return web.json_response(patterns.overview(c, CFG))


async def patterns_now(request):
    """What you'd probably do next. A lookup comes with its answer already worked out, so it's there before you ask."""
    if not patterns.is_on(CFG):
        with db() as c:
            return web.json_response({"on": False, "suggestions": [], "chips": patterns.chips(c), "focus": 25})
    with db() as c:
        sug, chips, focus = patterns.suggest(c), patterns.chips(c), patterns.focus_default(c)
    for s in sug:
        if s["lookup"]:
            r = quick.handle(db, s["act"]["cmd"], "", {"search": search_notes, "add_note": add_note, "cfg": CFG})      # by rules, and not counted as you doing it
            s["answer"] = (r or {}).get("reply", "")
    return web.json_response({"on": True, "suggestions": sug, "chips": chips, "focus": focus})


async def patterns_seen(request):
    """The screen says which class, project or realm you opened."""
    body = await request.json()
    if not patterns.is_on(CFG) or body.get("kind") != "open":
        return web.json_response({"ok": False})
    key = str(body.get("key") or "")
    realm, _, name = key.partition("/")
    with db() as c:
        if realm == "app":                                   # an app from the Apps page, by its name (letters, digits and spaces only)
            return web.json_response({"ok": bool(re.fullmatch(r"[\w &'+-]{2,40}", name)) and patterns.log(c, "open", key)})
        if realm not in ("school", "research", "office", "coding") or (name and not c.execute("SELECT 1 FROM projects WHERE name = ?", (name,)).fetchone()):
            return web.json_response({"ok": False})
        return web.json_response({"ok": patterns.log(c, "open", key)})


async def patterns_feedback(request):
    body = await request.json()
    try:
        with db() as c:
            patterns.feedback(c, body.get("id"), body.get("answer"))
            return web.json_response(patterns.overview(c, CFG))
    except ValueError:
        raise AppError("Unknown answer")


async def patterns_switch(request):
    write_config({"patterns_on": bool((await request.json()).get("on"))})
    with db() as c:
        return web.json_response(patterns.overview(c, CFG))


async def patterns_forget(request):
    with db() as c:
        patterns.forget(c)
        return web.json_response(patterns.overview(c, CFG))


# ---------------- lookout (pi/watcher.py): checks, the brain's second look, your rules, the night shift, goals ----------------

def lookout_env(app):
    """What only the app can do, handed to the watcher: run a command, wake the PC, buzz, ask the brain, send a turn-in."""
    async def ask(question):
        b = assistant.brain_cfg(CFG)
        with db() as c:
            pic = watcher.picture(c, CFG, online=not b["local"])
        return await watcher.think(app, CFG, db, [{"role": "system", "content": "Answer the student's standing question in 2 to 4 plain sentences, using only this picture of his work.\n\n" + pic},
                                                   {"role": "user", "content": question}], 500)

    async def send_turnins(words):
        """Send, now, turn-ins that are waiting for their time. Only ones you typed and scheduled yourself are ever in that list."""
        with db() as c:
            rows = [dict(r) for r in c.execute("SELECT id, title FROM submits WHERE status = 'scheduled' ORDER BY when_at")]
        rows = [r for r in rows if not words or words.lower() in r["title"].lower() or r["title"].lower() in words.lower()]
        if not rows:
            return "Turn-in: none is waiting" + (f" for {words}" if words else "")
        out = []
        for r in rows[:3]:
            ok, said = await submit_send(app, r["id"])
            out.append(f"{r['title']}: {'sent' if ok else said}")
        return "Turn-in: " + "; ".join(out)

    def buzz(level):
        hardware.buzz(CFG, 300 if level == "urgent" else 80)
        hardware.wrist(CFG, level)

    def wake():
        if not CFG.get("pc_mac"):
            raise AppError("no PC network card address is set")
        send_wake()

    async def autopilot(now=None):
        return await autopilot_run(app, now)

    return {"db": db, "cfg": CFG, "quick": quick_answer, "wake": wake, "buzz": buzz, "ask": ask, "send_turnins": send_turnins, "is_command": quick.is_command, "autopilot": autopilot}


def pilot_kit(app, who, apps=None, self_run=False):
    """What lets the assistant run the hub: the tools from pi/pilot.py, and a wrapper that writes every change to the activity log.
    -> (base_tool, wrap, ui, did). ui is what the screen should do next; did is what changed, in words."""
    ui, did = [], []
    env = lookout_env(app)

    async def base(name, args, project, tabs):
        if name not in pilot.NAMES:
            return await run_tool(app, name, args, project, tabs)
        a = args
        if self_run and name in pilot.OUTWARD:
            raise AppError("That reaches outside the hub, so it only happens when the user asks.")
        try:
            if name == "run_command":
                text = " ".join(str(a.get("text") or "").split())
                r = quick_answer(text, project) if quick.is_command(text) else None
                if not r:
                    raise AppError("That isn't one of the instant commands: " + ", ".join(x[0] for x in quick.COMMANDS))
                if r.get("open"):
                    ui.append({"open": r["open"], "focus": r.get("focus")})
                if r.get("timer"):
                    ui.append({"timer": r["timer"]})
                return {"reply": str(r.get("reply") or "")[:1500]}
            if name == "open_app":
                words = str(a.get("name") or "").strip().lower()
                hit = [x for x in (apps or []) if isinstance(x, list) and len(x) == 2 and words and (words == str(x[0]).lower() or words in str(x[1]).lower())]
                if not hit:
                    raise AppError("No app matches that" + (". The apps: " + ", ".join(str(x[1]) for x in apps[:60]) if apps else ", and no screen is open to show one on."))
                ui.append({"app": hit[0][0]})
                return {"opened": hit[0][1]}
            if name == "show_screen":
                realm = str(a.get("realm") or "").strip().lower()
                realm = "coding" if realm == "projects" else realm          # the Coding realm is shown as Projects
                if realm not in assistant.REALMS:
                    raise AppError("realm must be one of " + ", ".join(assistant.REALMS))
                route, proj = ([] if realm == "home" else [realm]), str(a.get("project") or "").strip()
                if proj and realm in ("school", "research"):
                    with db() as c:
                        real = c.execute("SELECT name FROM projects WHERE lower(name) = lower(?)", (proj,)).fetchone()
                    if not real:
                        raise AppError(f'There is no class or project called "{proj}"')
                    route.append(real["name"])
                ui.append({"route": route})
                return {"showing": "/".join(route) or "home"}
            if name == "send_turnin":
                return {"result": await env["send_turnins"](str(a.get("words") or "").strip())}
            if name == "wake_pc":
                env["wake"]()
                return {"sent": True}
            if name == "change_setting":
                key, value = pilot.setting(a.get("key"), a.get("value"))
                write_config({key: value})
                return {"set": key, "to": value}
            with db() as c:
                if name == "make_rule":
                    steps = a.get("steps") if isinstance(a.get("steps"), list) else str(a.get("steps") or "").split("\n")
                    if self_run and not pilot.inward_steps(steps):
                        raise AppError("A rule you write by yourself can't send a turn-in or wake the PC.")
                    watcher.rule_save(c, {"name": a.get("name"), "when_kind": a.get("when_kind"), "when_arg": a.get("when_arg") or "", "steps": steps}, quick.is_command)
                    return {"made": a.get("name")}
                if name == "list_rules":
                    return [{"name": r["name"], "when": r["when_words"], "steps": r["steps"], "on": bool(r["is_on"])} for r in watcher.rules(c)] or "There are no rules yet."
                if name == "change_rule":
                    r = assistant.match_one(watcher.rules(c), a.get("words"), "name", "rule")
                    if a.get("to") == "remove":
                        watcher.rule_delete(c, r["id"])
                    else:
                        watcher.rule_switch(c, r["id"], a.get("to") == "on")
                    return {"rule": r["name"], "now": a.get("to")}
                if name == "set_goal":
                    watcher.goal_add(c, a.get("goal"), assistant.any_due(str(a.get("when") or ""), default_hour=20), a.get("steps") if isinstance(a.get("steps"), list) else [], made_by="the assistant")
                    return {"set": a.get("goal")}
                if name == "tick_goal_step":
                    flat = [{"gid": g["id"], "i": i, "text": s["text"]} for g in watcher.goals(c) for i, s in enumerate(g["steps"]) if not s["done"]]
                    s = assistant.match_one(flat, a.get("words"), "text", "goal step")
                    watcher.goal_step(c, s["gid"], s["i"], True)
                    return {"ticked": s["text"]}
                if name == "watch_page":
                    every = a.get("every_minutes") if a.get("every_minutes") in (15, 60, 360, 1440) else 60
                    vault.add_watch(c, {"url": a.get("url"), "title": a.get("title") or "", "interval_min": every})
                    return {"watching": a.get("title") or a.get("url")}
                if name == "lookout_alerts":
                    return [{"title": x["title"], "why": x["body"], "level": x["level"]} for x in watcher.alerts(c)[:12]] or "Nothing is flagged right now."
                if name == "settle_alert":
                    x = assistant.match_one(watcher.alerts(c), a.get("words"), "title", "alert")
                    watcher.answer(c, x["id"], "done" if a.get("to") == "done" else "later", 120)
                    return {"alert": x["title"], "now": a.get("to")}
                if name == "save_macro":
                    steps = a.get("steps") if isinstance(a.get("steps"), list) else str(a.get("steps") or "").split("\n")
                    deck.save_macro(c, {"name": a.get("name"), "steps": "\n".join(str(s) for s in steps)}, quick.is_command)
                    return {"saved": a.get("name")}
                if name == "recent_activity":
                    return [{"when": time.strftime("%a %H:%M", time.localtime(r["ts"])), "who": r["who"], "what": r["what"]} for r in watcher.activity(c, 15)] or "Nothing yet."
        except (watcher.WatchError, deck.DeckError, vault.VaultError, assistant.AssistantError, ValueError) as e:
            raise AppError(str(e))
        raise AppError("Unknown tool")

    async def wrap(name, args, call):
        with db() as c:
            before = watcher.marks(c)
        result = await call()
        if isinstance(result, dict) and (result.get("error") or result.get("waiting")):
            return result
        with db() as c:
            rows = watcher.new_rows(c, before)
            if rows or (name in pilot.ACTS and not (name == "habits" and not args.get("tick"))):
                words = pilot.step_words(name, args)
                watcher.log(c, who, words[:1].upper() + words[1:], undo={"t": "rows", "rows": rows} if rows else None)
                did.append(words)
        return result

    return base, wrap, ui, did


def assistant_auto():
    return CFG.get("assistant_auto", True) is not False


async def assistant_turn(app, body, text, project, on_event=None):
    """One question to the brain. With Does it itself on, it gets the whole hub as tools and nothing waits for a tap."""
    kw = dict(project=project, screen=str(body.get("screen") or "")[:120], history=body.get("history"), tabs=await open_tabs(app), style=str(body.get("style") or ""))
    if on_event:
        kw["on_event"] = on_event
    if not assistant_auto():
        async def plain(name, args, project, tabs):
            return await run_tool(app, name, args, project, tabs)
        return await assistant.run(app, CFG, db, plain, AGENT_TOOLS, text, **kw)
    base, wrap, ui, did = pilot_kit(app, "assistant", body.get("apps") if isinstance(body.get("apps"), list) else None)
    out = await assistant.run(app, CFG, db, base, AGENT_TOOLS + pilot.TOOLS, text, auto=True, wrap=wrap, system=assistant.SYSTEM + pilot.AUTO_NOTE, max_rounds=8, **kw)
    out["ui"], out["did"] = ui[:4], did
    if did:                                                  # the hub's own record of what changed, so the brain's account never has to be taken on trust
        out["reply"] = (out["reply"].rstrip() + "\n\nChanged on the hub: " + "; ".join(did) + ".").strip()
    return out


async def autopilot_run(app, now=None):
    """The assistant's own turn: nobody asked. It looks, does up to a few helpful things inside the hub, and says what."""
    now = now or time.time()
    b = assistant.brain_cfg(CFG)
    base, wrap, ui, did = pilot_kit(app, "autopilot", self_run=True)
    with db() as c:
        pic = watcher.picture(c, CFG, now, online=not b["local"])
    try:
        out = await assistant.run(app, CFG, db, base, AGENT_TOOLS + pilot.TOOLS, pic, auto=True, only=pilot.SELF_TOOLS, system=pilot.SELF_SYSTEM, wrap=wrap, max_rounds=5)
    except assistant.AssistantError as e:
        with db() as c:
            watcher.put(c, "pilot_said", {"at": now, "did": did, "said": "", "error": str(e)}, now)
        raise
    said = " ".join(str(out.get("reply") or "").split())[:500]
    with db() as c:
        watcher.put(c, "pilot_said", {"at": now, "did": did, "said": said, "error": ""}, now)
        if did:
            watcher.raise_alert(c, {"key": f"pilot:{now:.0f}", "kind": "pilot", "level": "info", "title": "I went ahead and " + "; ".join(did[:3]), "body": said, "act": {"app": "log", "label": "See it, or undo"}}, "autopilot", now)
        else:
            watcher.log(c, "autopilot", "Autopilot looked and left things as they are", said, now=now)
    return {"did": did, "said": said}


async def lookout_pilot(request):
    """Give the assistant its own turn now, instead of waiting for the next set time."""
    if not watcher.brain_on(CFG):
        raise AppError("Autopilot needs a brain. Pick one under Brain in the assistant.")
    try:
        res = await autopilot_run(request.app)
    except assistant.AssistantError as e:
        raise AppError(str(e))
    return lookout_reply({"pilot_ran": res})


async def lookout_loop(app):
    await asyncio.sleep(float(CFG.get("lookout_start", 25)))
    while True:
        try:
            await watcher.tick(app, lookout_env(app))
        except Exception as e:
            print(f"[lookout] problem: {type(e).__name__}: {e}")
        await asyncio.sleep(float(CFG.get("lookout_tick", 300)))


def lookout_view(c):
    d = watcher.overview(c, CFG)
    d.update(rules=watcher.rules(c), goals=watcher.goals(c), activity=watcher.activity(c, 150), pages=vault.list_watches(c),
             commands=[x[0] for x in quick.COMMANDS], max_steps=watcher.MAX_STEPS, wrist=hardware.wrist_state(CFG), phone=bool(CFG.get("pi_token")),
             pilot={"auto": assistant_auto(), "autopilot": CFG.get("autopilot_on", True) is not False, "said": watcher.get(c, "pilot_said")})
    return d


def lookout_reply(extra=None):
    with db() as c:
        return web.json_response({**lookout_view(c), **(extra or {})})


async def lookout_get(request):
    return lookout_reply()


async def lookout_now(request):
    with db() as c:
        return web.json_response(watcher.now_view(c, CFG))


async def lookout_alert(request):
    body = await request.json()
    try:
        with db() as c:
            watcher.answer(c, body.get("id"), body.get("answer"), body.get("mins") or 30)
    except (watcher.WatchError, TypeError, ValueError) as e:
        raise AppError(str(e) or "That one is gone")
    if body.get("full"):
        return lookout_reply()
    with db() as c:
        return web.json_response(watcher.now_view(c, CFG))


async def lookout_act(request):
    """The button on an alert, for the kinds that change something here: remember a detail, add a deadline, run a rule that asked first."""
    aid = (await request.json()).get("id")
    with db() as c:
        r = c.execute("SELECT * FROM alerts WHERE id = ? AND state = 'new'", (int(aid or 0),)).fetchone()
    if not r:
        raise AppError("That one is gone")
    a = json.loads(r["act"] or "{}")
    if a.get("rule"):
        with db() as c:
            rule = next((x for x in watcher.rules(c) if x["id"] == a["rule"]), None)
            c.execute("UPDATE alerts SET state = 'done' WHERE id = ?", (r["id"],))
        if not rule:
            raise AppError("That rule was removed")
        said = "; ".join(await watcher.run_rule(lookout_env(request.app), rule, a.get("ctx") or {"key": "hand", "title": ""}, by_hand=True))
    else:
        try:
            with db() as c:
                said = watcher.act(c, aid)
        except (watcher.WatchError, planner.PlanError, assistant.AssistantError) as e:
            raise AppError(str(e))
    return lookout_reply({"said": said})


async def lookout_check(request):
    body = await request.json()
    new = await watcher.tick(request.app, lookout_env(request.app), force_brain=bool(body.get("brain")))
    return lookout_reply({"found": len(new)})


async def lookout_settings(request):
    body, changes = await request.json(), {}
    for key, name in (("on", "lookout_on"), ("brain", "lookout_brain"), ("night_on", "night_on"), ("auto", "assistant_auto"), ("autopilot", "autopilot_on")):
        if key in body:
            changes[name] = bool(body[key])
    if "night_at" in body:
        if not re.fullmatch(r"0?[0-6]:[0-5]\d", str(body["night_at"]).strip()):
            raise AppError("Pick a time between 0:00 and 6:59, like 2:30")
        changes["night_at"] = str(body["night_at"]).strip()
    if changes:
        write_config(changes)
        with db() as c:
            watcher.log(c, "you", "Changed lookout settings", ", ".join(f"{k}: {v}" for k, v in changes.items()))
    return lookout_reply()


async def lookout_unmute(request):
    with db() as c:
        watcher.unmute(c, (await request.json()).get("kind"))
    return lookout_reply()


async def lookout_rule_save(request):
    try:
        with db() as c:
            watcher.rule_save(c, await request.json(), quick.is_command)
    except watcher.WatchError as e:
        raise AppError(str(e))
    return lookout_reply()


async def lookout_rule_draft(request):
    """A sentence into a rule for you to look over. Common shapes by pattern; anything else by the brain. Nothing is saved here."""
    text = " ".join(str((await request.json()).get("text") or "").split())[:500]
    if not text:
        raise AppError("Say what the rule should do")
    rule, by = watcher.rule_from_words(text), "pattern"
    if rule:
        try:
            watcher.rule_clean(rule, quick.is_command)
        except watcher.WatchError:
            rule = None
    if not rule:
        if not watcher.brain_on(CFG):
            raise AppError("I couldn't turn that into a rule by pattern, and no brain is set up to help. Fill in the form below instead.")
        try:
            rule = watcher.pull_json(await watcher.think(request.app, CFG, db, watcher.rule_prompt(text, [x[0] for x in quick.COMMANDS]), 500))
            rule = watcher.rule_clean(rule if isinstance(rule, dict) else {}, quick.is_command)
            by = assistant.brain_cfg(CFG)["name"]
        except (assistant.AssistantError, watcher.WatchError) as e:
            raise AppError(f"The brain's draft didn't work ({e}). Fill in the form below instead.")
    return web.json_response({"rule": rule, "by": by})


async def lookout_rule_delete(request):
    with db() as c:
        watcher.rule_delete(c, request.match_info["id"])
    return lookout_reply()


async def lookout_rule_switch(request):
    with db() as c:
        watcher.rule_switch(c, request.match_info["id"], (await request.json()).get("on"))
    return lookout_reply()


async def lookout_rule_run(request):
    with db() as c:
        rule = next((x for x in watcher.rules(c) if x["id"] == int(request.match_info["id"])), None)
    if not rule:
        raise AppError("That rule was removed")
    said = await watcher.run_rule(lookout_env(request.app), rule, {"key": f"hand:{time.time():.0f}", "title": rule["name"], "class": "", "when": "now"}, by_hand=True)
    return lookout_reply({"said": said})


async def lookout_goal_add(request):
    body = await request.json()
    goal = " ".join(str(body.get("goal") or "").split())
    try:
        due = assistant.any_due(str(body.get("when") or ""), default_hour=20)
    except assistant.AssistantError:
        raise AppError("Say when it should be done, like dec 20 or in 6 weeks")
    raw = body.get("steps")
    texts = [x.strip() for x in (raw.split("\n") if isinstance(raw, str) else raw or []) if str(x).strip()]
    made_by = ""
    if goal and not texts and watcher.brain_on(CFG):                 # the brain splits it; if it can't, weekly check-ins are used instead
        try:
            got = watcher.pull_json(await watcher.think(request.app, CFG, db, watcher.goal_prompt(goal, due), 500))
            texts = [str(x) for x in got if isinstance(x, str)][:8] if isinstance(got, list) else []
            made_by = assistant.brain_cfg(CFG)["name"] if texts else ""
        except assistant.AssistantError:
            pass
    try:
        with db() as c:
            watcher.goal_add(c, goal, due, texts, body.get("project") or "", made_by)
    except watcher.WatchError as e:
        raise AppError(str(e))
    return lookout_reply()


async def lookout_goal_step(request):
    body = await request.json()
    try:
        with db() as c:
            watcher.goal_step(c, request.match_info["id"], body.get("i"), body.get("done"))
    except (watcher.WatchError, TypeError, ValueError) as e:
        raise AppError(str(e) or "That step is gone")
    return lookout_reply()


async def lookout_goal_delete(request):
    with db() as c:
        watcher.goal_delete(c, request.match_info["id"])
    return lookout_reply()


async def lookout_undo(request):
    try:
        with db() as c:
            watcher.undo(c, (await request.json()).get("id"))
    except (watcher.WatchError, TypeError, ValueError) as e:
        raise AppError(str(e) or "That one can't be undone")
    return lookout_reply()


async def lookout_night(request):
    """Run the night shift now instead of waiting for tonight."""
    res = await watcher.night(request.app, lookout_env(request.app))
    return lookout_reply({"ran": res})


async def lookout_phone(request):
    try:
        after = int(request.query.get("after", 0))
    except ValueError:
        after = 0
    with db() as c:
        return web.json_response(watcher.phone_feed(c, after))


SETTINGS = [
    {"key": "llm_url", "label": "Local brain address", "group": "Local brain", "help": "llama-server on this Pi. Leave as is unless you moved it."},
    {"key": "llm_vision", "label": "Read photos", "group": "Local brain", "type": "bool", "help": "Only if a vision model is loaded (see README). Slow on a Pi."},
    {"key": "photo_ocr", "label": "Read the words on photos on the Pi", "group": "Local brain", "type": "bool", "help": "Uses indra-ocr, a small reader that runs on the Pi with nothing sent anywhere. Photos no brain read still get their words, so search finds them."},
    {"key": "hub_url", "label": "PC hub address", "group": "PC hub (chat tabs)"},
    {"key": "hub_token", "label": "PC hub token", "group": "PC hub (chat tabs)", "secret": True, "help": "From hub_token.txt on the PC."},
    {"key": "pc_mac", "label": "PC network card address (optional, for Wake PC)", "group": "PC hub (chat tabs)",
     "help": "On the PC: open a terminal, type  getmac /v  and copy the Physical Address of the card it's connected with."},
    {"key": "workspace_auto", "label": "Open task tabs automatically", "group": "PC hub (chat tabs)", "type": "bool",
     "help": "Off: when the assistant suggests tabs for a task, you tap Open them. On: they open on the PC right away. Nothing is ever typed into them."},
    {"key": "office_url", "label": "Office address", "group": "Kind Koalas office (Coco)"},
    {"key": "office_token", "label": "Office token", "group": "Kind Koalas office (Coco)", "secret": True},
    {"key": "learn_url", "label": "LearnHarness address", "group": "LearnHarness (School)",
     "help": "Leave blank to use the PC hub's computer on port 3000 (shared with  tailscale serve --bg --http=3000 http://127.0.0.1:3000)."},
    {"key": "groq_api_key", "label": "Groq key", "group": "Voice", "secret": True, "help": "Free at console.groq.com. Turns speech into text."},
    {"key": "stt_url", "label": "Offline voice address", "group": "Voice",
     "help": "The small speech program on this Pi. It takes over when there is no Groq key or no internet. Slower and makes more mistakes. Blank turns it off."},
    {"key": "voice_words", "label": "Words it should know", "group": "Voice",
     "help": "Names and odd words you say a lot, with commas between them. Your class and project names are added by themselves."},
    {"key": "assistant_url", "label": "Assistant brain address", "group": "Assistant brain",
     "help": "Blank uses the model on this Pi. Anything that speaks the OpenAI chat format works. An online address means your questions and the notes it looks up go to that company."},
    {"key": "assistant_model", "label": "Model name", "group": "Assistant brain", "help": "For example thinkingmachines/inkling-2-mini."},
    {"key": "assistant_key", "label": "Key", "group": "Assistant brain", "secret": True, "help": "Only for an online brain."},
]


def write_config(changes):
    data = json.loads(CONFIG_FILE.read_text()) if CONFIG_FILE.exists() else {}
    data.update(changes)
    CONFIG_FILE.write_text(json.dumps(data, indent=2))
    try:
        CONFIG_FILE.chmod(0o600)
    except OSError:
        pass
    CFG.update(changes)


def learn_url():
    """Where LearnHarness lives: the setting, or the hub's PC on port 3000."""
    if CFG.get("learn_url"):
        return CFG["learn_url"].rstrip("/")
    u = urlsplit(CFG.get("hub_url") or "")
    if not u.hostname or "your-pc" in u.hostname.lower():
        return ""
    return f"{u.scheme or 'http'}://{u.hostname}:3000"


LEARN_REALMS = ("school", "research", "coding", "office")


async def learn(request):
    """Where to open LearnHarness. With ?realm= the hub starts that realm's own tutor (its colours, its knowledge map)
    and ?topic= is put in the tutor's box, not sent. An older hub, or the LearnHarness address setting, means the one
    tutor on port 3000 as before."""
    realm, topic = request.query.get("realm", ""), request.query.get("topic", "").strip()[:400]
    u = urlsplit(CFG.get("hub_url") or "")
    if realm in LEARN_REALMS and not CFG.get("learn_url") and u.hostname and "your-pc" not in u.hostname.lower():
        try:
            d = await hub(request.app, "POST", "/api/learn/open", {"realm": realm}, timeout=30)
        except AppError:
            d = None
        if isinstance(d, dict) and d.get("port"):
            base = f"http://{u.hostname}:{int(d['port'])}"
            return web.json_response({"url": base, "open": base + ("/chat/new?" + urlencode({"topic": topic}) if topic else "/"),
                                      "up": bool(d.get("up")), "starting": bool(d.get("starting")), "realm": realm,
                                      "error": str(d.get("error") or "")})
    url = learn_url()
    up = False
    if url:
        try:
            async with request.app["http"].get(url + "/", timeout=ClientTimeout(total=4)) as r:
                up = r.status < 500
        except Exception:
            pass
    return web.json_response({"url": url, "up": up})


async def settings_get(request):
    out = []
    for s in SETTINGS:
        v = CFG.get(s["key"])
        out.append({**s, "value": "" if s.get("secret") else v, "set": bool(v)})
    return web.json_response({"settings": out})


async def settings_save(request):
    body = await request.json()
    known = {s["key"]: s for s in SETTINGS}
    changes = {}
    for k, v in body.items():
        if k not in known:
            continue
        if known[k].get("type") == "bool":
            changes[k] = bool(v)
        elif known[k].get("secret") and not str(v).strip():
            continue  # blank secret = keep the old one
        else:
            changes[k] = str(v).strip()
    write_config(changes)
    return web.json_response({"ok": True, "saved": sorted(changes)})


async def settings_test(request):
    group = (await request.json()).get("group")
    app = request.app
    if group == "Local brain":
        if not await llm_up(app):
            raise AppError("The local brain isn't answering. On the Pi: systemctl --user status brain-llm")
        reply = await llm_text(app, "Reply with one word.", "Say ready.")
        return web.json_response({"message": f"Working. The model said: {(reply or '').strip()[:40]}"})
    if group == "PC hub (chat tabs)":
        st = await hub(app, "GET", "/api/state")
        n = sum(len(t) for t in st["profiles"].values())
        return web.json_response({"message": f"Connected. {n} chat tabs registered."})
    if group == "Kind Koalas office (Coco)":
        try:
            async with app["http"].get(CFG["office_url"], timeout=ClientTimeout(total=5)) as r:
                return web.json_response({"message": f"The office answered ({r.status})."})
        except Exception as e:
            raise AppError(f"Can't reach the office ({type(e).__name__}).")
    if group == "Assistant brain":
        return await assistant_test(request)
    if group == "Voice":
        if not CFG.get("groq_api_key"):
            raise AppError("No Groq key saved yet.")
        try:
            async with app["http"].get("https://api.groq.com/openai/v1/models", headers={"Authorization": "Bearer " + CFG["groq_api_key"]},
                                       timeout=ClientTimeout(total=10)) as r:
                if r.status != 200:
                    raise AppError(f"Groq refused the key ({r.status}).")
        except AppError:
            raise
        except Exception as e:
            raise AppError(f"Can't reach Groq ({type(e).__name__}).")
        return web.json_response({"message": "Groq accepted the key."})
    raise AppError("Nothing to test there")


# ---------------- PC tasks (run on the PC through the hub; only tasks listed in hub/tasks.json) ----------------

async def hub_bytes(app, path):
    try:
        async with app["http"].get(CFG["hub_url"].rstrip("/") + path, headers={"Authorization": "Bearer " + CFG["hub_token"]},
                                   timeout=ClientTimeout(total=30)) as r:
            if r.status != 200:
                raise AppError(f"The PC answered {r.status}")
            return await r.read()
    except AppError:
        raise
    except Exception as e:
        raise AppError(f"Can't reach the PC ({type(e).__name__})")


async def pc_tasks(request):
    return web.json_response(await hub(request.app, "GET", "/api/tasks"))


async def pc_task_run(request):
    """Tapped on the screen, so tasks that need confirming may run."""
    body = await request.json() if request.can_read_body else {}
    return web.json_response(await hub(request.app, "POST", f"/api/tasks/{request.match_info['id']}/run",
                                       {"inputs": body.get("inputs") or {}, "confirmed": True}))


async def pc_runs(request):
    return web.json_response(await hub(request.app, "GET", "/api/task-runs"))


async def pc_claude_usage(request):
    """Claude Code tokens and cost from the PC's own logs (hub/ccusage_pc.py). A fresh read can take a minute or two."""
    fresh = "?fresh=1" if request.query.get("fresh") else ""
    return web.json_response(await hub(request.app, "GET", "/api/claude-usage" + fresh, timeout=400))


async def pc_claude_sessions(request):
    """Claude Code sessions on the PC: project, last active, working / idle / needs you (hub/ccsessions_pc.py). Read only."""
    return web.json_response(await hub(request.app, "GET", "/api/claude-sessions"))


async def pc_night_jobs(request):
    """The night jobs list and how the last run went (hub/nightjobs.py). Read only: the jobs run from the PC's scheduler."""
    return web.json_response(await hub(request.app, "GET", "/api/night-jobs"))


async def pc_run_shot(request):
    data = await hub_bytes(request.app, f"/api/task-runs/{request.match_info['id']}/screenshot")
    return web.Response(body=data, content_type="image/png")


async def pc_run_to_inbox(request):
    """Keep a task's result: its output (or screenshot) goes into the inbox to file."""
    rid = request.match_info["id"]
    run = next((r for r in (await hub(request.app, "GET", "/api/task-runs"))["runs"] if r["id"] == rid), None)
    if not run:
        raise AppError("That PC task run is gone (the PC keeps the last 30)")
    with db() as c:
        if run.get("file"):
            folder = brain_dir() / "_inbox"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"pc-{run['file']}"
            path.write_bytes(await hub_bytes(request.app, f"/api/task-runs/{rid}/screenshot"))
            iid = c.execute("INSERT INTO inbox (kind, title, text, file, status, created) VALUES ('photo', ?, ?, ?, 'new', ?)",
                            (f"PC {run['name']}", "Screenshot of the PC", str(path), time.time())).lastrowid
        else:
            iid = c.execute("INSERT INTO inbox (kind, title, text, status, created) VALUES ('text', ?, ?, 'new', ?)",
                            (f"PC: {run['name']}", run.get("output") or "", time.time())).lastrowid
        brain.queue_job(c, "classify", "", {"inbox": iid})
    return web.json_response({"inbox": iid})


def magic_packet(mac):
    hexmac = re.sub(r"[^0-9a-fA-F]", "", mac or "")
    if len(hexmac) != 12:
        raise AppError("Set the PC's network card address (like 3C:52:82:AB:CD:EF) in Connectors > Basics first")
    return bytes.fromhex("FF" * 6 + hexmac * 16)


async def pc_wake(request):
    """Wake-on-LAN: works when the Pi and PC share a network and the PC allows it (often wired only)."""
    send_wake()
    return web.json_response({"message": "Wake signal sent. If the PC wakes, the PC hub dot turns green in a minute."})


async def pc_pending_run(request):
    item = request.app["pc_pending"].pop(request.match_info["id"], None)
    if not item:
        raise AppError("That PC task isn't waiting any more")
    return web.json_response(await hub(request.app, "POST", f"/api/tasks/{item['task']}/run",
                                       {"inputs": item["inputs"], "confirmed": True}))


async def pc_pending_cancel(request):
    request.app["pc_pending"].pop(request.match_info["id"], None)
    return web.json_response({"ok": True})


async def agent_run_pc_task(app, args):
    """The Organizer's way in: runs safe tasks and reports the result; tasks that need confirming wait for your tap."""
    task_id = str(args.get("task") or "").strip()
    inputs = args.get("inputs") or {}
    if isinstance(inputs, str):
        inputs = brain.parse_json(inputs) or {}
    tasks = (await hub(app, "GET", "/api/tasks"))["tasks"]
    t = next((t for t in tasks if t["id"] == task_id or t["name"].lower() == task_id.lower()), None)
    if not t:
        raise AppError(f'No PC task "{task_id}". The PC allows: ' + ", ".join(f'{t["id"]} ({t["name"]})' for t in tasks))
    if t["confirm"]:
        pid = uuid.uuid4().hex[:8]
        app["pc_pending"][pid] = {"id": pid, "task": t["id"], "name": t["name"], "inputs": inputs, "created": time.time()}
        return {"waiting_for_tap": t["name"], "note": "This one needs the user to tap Run on the screen."}
    run = await hub(app, "POST", f"/api/tasks/{t['id']}/run", {"inputs": inputs})
    for _ in range(50):  # wait up to ~25 s for a short task to finish, so the answer can include its result
        await asyncio.sleep(0.5)
        r = next((x for x in (await hub(app, "GET", "/api/task-runs"))["runs"] if x["id"] == run["id"]), None)
        if r and r["status"] != "running":
            return {"task": t["name"], "status": r["status"], "output": (r.get("output") or "")[:1500]}
    return {"task": t["name"], "status": "still running", "note": "Its result will show on the PC screen."}


# ---------------- Study: guides, flashcards, quizzes and answers from a project's sources ----------------

async def study_view(request):
    project = request.query.get("project") or "General"
    tabs, logins = [], []
    try:
        st = await hub(request.app, "GET", "/api/state")
        tabs = [f"{p}/{t['name']}" for p, ts in st["profiles"].items() for t in ts if t.get("open")]
        logins = (await hub(request.app, "GET", "/api/brains")).get("brains", [])
    except AppError:
        pass
    with db() as c:
        items, jobs = study.listing(c, project)
        return web.json_response({
            "sources": study.stats(c, project), "items": items, "jobs": jobs, "review": study.review(c, project),
            "engines": [{"id": b["id"], "label": b["name"]} for b in logins]
                       + [{"id": t, "label": f"{t.split('/', 1)[1]} (chat tab, you tap Send)"} for t in tabs]
                       + [{"id": "local", "label": "This Pi (quick, basic)"}],
        })


async def study_item(request):
    with db() as c:
        return web.json_response(study.item(c, request.match_info["id"]))


async def study_anki(request):
    """Download a flashcard set or quiz for Anki (tab-separated text, tagged with the project)."""
    with db() as c:
        it = study.item(c, request.match_info["id"])
    name = re.sub(r"[^A-Za-z0-9 _-]+", "", f"{it.get('project') or 'Hub'} {it.get('title') or it['kind']}").strip()[:60] or "cards"
    return web.Response(text=study.anki_text(it), content_type="text/plain", charset="utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.txt"'})


async def study_make(request):
    b = await request.json()
    project, kind = (b.get("project") or "General").strip(), b.get("kind")
    topic, engine = (b.get("topic") or "").strip(), b.get("engine") or "local"
    if kind not in study.KINDS:
        raise AppError("Pick a study guide, flashcards, a quiz or a question")
    with db() as c:
        if not study.stats(c, project)["count"]:
            raise AppError("This project has no sources yet. Add a note, a photo, or paste some text first.")
        study.prompt(kind, project, [], topic)  # checks a question was typed when one is needed
        if engine == "local" or engine.startswith("cli:"):
            who = "This Pi" if engine == "local" else {"cli:claude": "Claude", "cli:codex": "ChatGPT", "cli:gemini": "Gemini"}.get(engine, "your subscription")
            jid = study.new_job(c, project, kind, topic, who, "working")
            brain.queue_job(c, "study", project, {"study_job": jid, "engine": engine})
            return web.json_response({"status": "working"})
        sources = study.gather(c, project, study.CHAT_BUDGET)
    system, user = study.prompt(kind, project, sources, topic)
    item = await make_pending(request.app, project, text=f"{system}\n\n{user}", to=[engine])
    with db() as c:
        study.new_job(c, project, kind, topic, engine.split("/", 1)[-1], "confirm", item["id"])
    return web.json_response({"status": "confirm"})


async def study_source(request):
    """Add a source to study from: pasted text, or a link whose page text is fetched once."""
    b = await request.json()
    project, text = (b.get("project") or "General").strip(), (b.get("text") or "").strip()
    if not text:
        raise AppError("Paste some text or a link first")
    if re.fullmatch(r"https?://\S+", text):
        html = await connectors.fetch_text(request.app, text)
        lines = connectors.page_text(html)
        if not lines:
            raise AppError("That page had no readable text.")
        text = f"{connectors.page_title(html) or text}\n{text}\n\n" + "\n".join(lines)
    return web.json_response({"id": add_note(project, "source", text[:30000])})


async def study_file(request):
    """Upload a PDF, Word, PowerPoint or text file as a source; only its text is kept."""
    project = (request.query.get("project") or "General").strip()
    name = (request.query.get("name") or "file").strip()[:120]
    data = await request.read()
    if not data:
        raise AppError("No file came through")
    text = study.file_text(name, data)
    nid = add_note(project, "source", f"{name}\n\n{text[:400000]}")
    return web.json_response({"id": nid, "pages": max(1, round(len(text) / 1800))})


async def study_delete(request):
    with db() as c:
        study.delete_item(c, request.match_info["id"])
    return web.json_response({"ok": True})


async def study_rate(request):
    b = await request.json()
    with db() as c:
        return web.json_response(study.rate_card(c, request.match_info["id"], b.get("i", -1), str(b.get("rating") or "")))


async def study_due(request):
    """Cards due in one project (with the cards), or with no project, which projects have any due."""
    project = request.query.get("project")
    with db() as c:
        return web.json_response(study.review(c, project, with_cards=True) if project else {"projects": study.review_everywhere(c)})


async def study_job_dismiss(request):
    with db() as c:
        c.execute("DELETE FROM study_jobs WHERE id = ?", (int(request.match_info["id"]),))
    return web.json_response({"ok": True})


# ---------------- Ideas: a board per project (seed, branch, cross, a strict jury, briefs) ----------------

def idea_step(c, project, engine, payload):
    """Queue one step for the worker. Every step starts from a tap; nothing loops by itself."""
    if not ideas.goal_of(c, project):
        raise AppError("Set a goal for this board first, so the jury knows what to judge against.")
    brain.queue_job(c, "idea", project, {**payload, "engine": engine or "local", "at": time.time()})
    return web.json_response({"status": "working"})


async def ideas_view(request):
    project = request.query.get("project") or "General"
    logins = []
    try:
        logins = (await hub(request.app, "GET", "/api/brains")).get("brains", [])
    except AppError:
        pass
    with db() as c:
        working = c.execute("SELECT COUNT(*) FROM jobs WHERE kind='idea' AND project=? AND status='pending'", (project,)).fetchone()[0]
        bad = c.execute("SELECT id, error FROM jobs WHERE kind='idea' AND project=? AND status='failed' AND finished > ? ORDER BY id DESC LIMIT 1",
                        (project, time.time() - 600)).fetchone()
        return web.json_response({
            "goal": ideas.goal_of(c, project), "ideas": ideas.board(c, project), "working": working,
            "problem": re.sub(r"^[A-Za-z]+(Error|Exception): ", "", bad["error"]) if bad else "", "problem_id": bad["id"] if bad else None,
            "engines": [{"id": b["id"], "label": b["name"]} for b in logins] + [{"id": "local", "label": "This Pi (quick, basic)"}],
        })


async def ideas_goal(request):
    b = await request.json()
    goal = (b.get("goal") or "").strip()
    if not goal:
        raise AppError("Type the goal first")
    with db() as c:
        c.execute("INSERT OR IGNORE INTO projects (name) VALUES (?)", (b.get("project") or "General",))
        ideas.set_goal(c, b.get("project") or "General", goal)
    return web.json_response({"ok": True})


async def ideas_seed(request):
    b = await request.json()
    text = (b.get("text") or "").strip()
    if not text:
        raise AppError("Type an idea first")
    with db() as c:
        return idea_step(c, b.get("project") or "General", b.get("engine"), {"op": "seed", "text": text})


async def ideas_branch(request):
    b = await request.json()
    with db() as c:
        src = ideas.get(c, request.match_info["id"])
        return idea_step(c, src["project"], b.get("engine"), {"op": "branch", "id": src["id"]})


async def ideas_cross(request):
    b = await request.json()
    with db() as c:
        a, other = ideas.get(c, b["a"]), ideas.get(c, b["b"])
        if a["id"] == other["id"] or a["project"] != other["project"]:
            raise AppError("Pick two different ideas from the same board")
        return idea_step(c, a["project"], b.get("engine"), {"op": "cross", "a": a["id"], "b": other["id"]})


async def ideas_evolve(request):
    """One step of evolution: pick two strong parents by score and cross them (sometimes branch the best instead)."""
    b = await request.json()
    project = b.get("project") or "General"
    with db() as c:
        pair = ideas.pick_parents(ideas.board(c, project))
        if not pair:
            raise AppError("Add at least two ideas first, then I can breed them.")
        if random.random() < 0.25:
            return idea_step(c, project, b.get("engine"), {"op": "branch", "id": max(pair, key=lambda i: i["score"])["id"]})
        return idea_step(c, project, b.get("engine"), {"op": "cross", "a": pair[0]["id"], "b": pair[1]["id"]})


async def ideas_brief(request):
    b = await request.json() if request.can_read_body else {}
    with db() as c:
        src = ideas.get(c, request.match_info["id"])
        if request.method == "GET":
            return web.json_response({"title": src["title"], "brief": src["brief"] or ""})
        return idea_step(c, src["project"], b.get("engine"), {"op": "brief", "id": src["id"]})


async def ideas_delete(request):
    with db() as c:
        c.execute("DELETE FROM ideas WHERE id = ?", (int(request.match_info["id"]),))
    return web.json_response({"ok": True})


async def ideas_problem_dismiss(request):
    with db() as c:
        c.execute("DELETE FROM jobs WHERE id = ? AND kind = 'idea'", (int(request.match_info["id"]),))
    return web.json_response({"ok": True})


async def worker(app):
    """Runs Organizer jobs one at a time."""
    while True:
        try:
            ran = await brain.run_one_job(app, CFG, db, brain_dir())
        except Exception as e:  # keep the loop alive no matter what
            print(f"[brain] worker problem: {type(e).__name__}: {e}")
            ran = False
        await asyncio.sleep(0.05 if ran else float(CFG.get("worker_idle", 3)))


async def connector_loop(app):
    """Checks connectors whose time has come (each type has its own interval)."""
    while True:
        try:
            await connectors.poll_due(app, db, answer=telegram_answer(app))
        except Exception as e:
            print(f"[connectors] problem: {type(e).__name__}: {e}")
        await asyncio.sleep(float(CFG.get("connector_tick", 10)))


def backup_dir():
    return Path(CFG.get("backup_dir") or HERE / "backups")


def make_backup(keep=7):
    """Copy the brain (database) to backups/, keeping the last few. Safe while the app is running."""
    folder = backup_dir()
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"memory-{time.strftime('%Y%m%d-%H%M%S')}.db"
    src = sqlite3.connect(DB_FILE)
    out = sqlite3.connect(dest)
    try:
        src.backup(out)
    finally:
        out.close(); src.close()
    for old in sorted(folder.glob("memory-*.db"))[:-keep]:
        old.unlink()
    return dest


async def warm_up(app):
    """Have llama-server read the Organizer's fixed instructions once, so the first real request is quick."""
    await brain.llm_chat(app, CFG, [{"role": "system", "content": AGENT_SYSTEM_TEXT},
                                    {"role": "user", "content": agent_context("General", []) + "hi"}],
                         tools=AGENT_TOOLS, timeout=600, max_tokens=1)


async def flow_loop(app):
    """While a flow is running, keep it moving even if no screen is open. Idle otherwise; a flow always ends by itself."""
    while True:
        try:
            with db() as c:
                busy = flows.any_running(c) or c.execute("SELECT 1 FROM flow_replies WHERE status = 'waiting' LIMIT 1").fetchone()
            if busy:
                await flow_tick(app)
        except Exception as e:
            print(f"[flows] problem: {type(e).__name__}: {e}")
        await asyncio.sleep(float(CFG.get("flow_tick", 6)))


async def housekeeping(app):
    """Warms the model up whenever it (re)starts, and backs up the brain once a day."""
    was_up = False
    while True:
        try:
            up = await llm_up(app)
            if up and not was_up and CFG.get("warm_up", True):
                await warm_up(app)
            was_up = up
            with db() as c:
                tidy_reading(c)
            folder = backup_dir()
            last = max((f.stat().st_mtime for f in folder.glob("memory-*.db")), default=0) if folder.exists() else 0
            # The first automatic backup waits until the app has been up a few minutes (not during boot or shutdown).
            if time.time() - last > 86400 and time.time() - app["started"] > float(CFG.get("backup_after", 300)):
                await asyncio.to_thread(make_backup)
        except Exception as e:
            print(f"[housekeeping] problem: {type(e).__name__}: {e}")
        await asyncio.sleep(float(CFG.get("housekeeping_tick", 60)))


async def backup_now(request):
    dest = await asyncio.to_thread(make_backup)
    return web.json_response({"saved": dest.name, "folder": str(dest.parent)})


async def page_watch_loop(app):
    while True:
        now = time.time()
        with db() as c:
            due = [r["id"] for r in c.execute(
                "SELECT id FROM page_watches WHERE last_checked IS NULL OR (? - last_checked) >= interval_min * 60 ORDER BY COALESCE(last_checked, 0) LIMIT 4",
                (now,))]
        for watch_id in due:
            try:
                with db() as c:
                    await vault.check_watch(c, watch_id, force=True)
            except (vault.VaultError, sqlite3.Error):
                pass
        await asyncio.sleep(60)


async def on_startup(app):
    load_my_stuff()
    app["http"] = ClientSession()
    app["agent_pending"] = {}
    app["pc_pending"] = {}
    app["hub_call"] = hub
    app["db"], app["cfg"] = db, CFG
    app["flow_lock"], app["flow_tasks"] = asyncio.Lock(), set()
    app["started"] = time.time()
    app["worker"] = asyncio.create_task(worker(app))
    app["connectors"] = asyncio.create_task(connector_loop(app))
    app["housekeeping"] = asyncio.create_task(housekeeping(app))
    app["flowloop"] = asyncio.create_task(flow_loop(app))
    app["page_watch_loop"] = asyncio.create_task(page_watch_loop(app))
    app["submit_loop"] = asyncio.create_task(submit_loop(app))
    app["lookout_loop"] = asyncio.create_task(lookout_loop(app))
    await device_door_start(app)


async def on_cleanup(app):
    await device_door_stop(app)
    for k in ("worker", "connectors", "housekeeping", "flowloop", "page_watch_loop", "lookout_loop"):
        app[k].cancel()
    await app["http"].close()


def make_app():
    init_db()
    app = web.Application(middlewares=[errors], client_max_size=25 * 1024 * 1024)
    app["page_jobs"] = {}        # school page checks that are running
    app["login_state"] = {}      # what the last Logins check found (kept in memory only)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    factory.setup(app, db)       # Coding > Factory: tickets, its routes and its queue loop (pi/factory.py)
    workspace.setup(app, db)     # "Open my tabs": a task's pages in one Chrome tab group on the PC (pi/workspace.py)
    study.setup(app, db)         # Study: mistake notebook and recite mode routes (end of pi/study.py)
    for m in (ahead, pulses, heartbeat): m.setup(app, db)    # Coco works ahead: tray, own check-ins, heartbeat (pi/ahead.py, pulses.py, heartbeat.py)
    lessons.setup(app, db)       # Lessons: step-by-step lessons, class paths, wiring guides (pi/lessons.py)
    lessonplay.setup(app, db)    # Playing lessons hands-on: graded tries, practice sets, XP and streaks (pi/lessonplay.py)
    smarts.setup(app, db)        # Coco learns: welcome.py, nowdoing.py, dreams.py, ideatourney.py routes, loop and chat listener (pi/smarts.py)
    watchlist.setup(app, db)     # Watchlist: YouTube videos, notes, finds, followed channels (pi/watchlist.py)
    sparequota.setup(app, db, add_note)   # Spare allowance: queued jobs run on a plan's leftover asks just before it resets (pi/sparequota.py)
    apianything.setup(app, db)   # Any site: ticked read-only site calls via the PC, saved cards refresh on a schedule (pi/apianything.py)
    screencare.setup(app, db)    # Screen care and time bars: burn-in settings and the school year dates (pi/screencare.py)
    photomarks.setup(app, db, brain_dir)   # Marked-up photos: boxes on a photo note, drawn by you or the brain that sees photos (pi/photomarks.py)
    photoread.setup(app, db)     # Words on photos read on the Pi itself with indra-ocr: search, pointing, unread photos (pi/photoread.py)
    hdmihands.setup(app, db)     # HDMI eyes and Pico hands: status and screen picture only, no action routes (pi/hdmihands.py)
    connects.setup(app, db, hub, link_note_in, page_check_start)   # Pages connected from Chrome with Coco's bubble (pi/connects.py)
    papers.setup(app, db, add_note, watcher.raise_alert)   # Papers: DOI/arXiv/PubMed lookup, citations, retraction watch (pi/papers.py)
    blocks.setup(app, db)        # Answer blocks: Boards (pins), table to flashcards, checklist to tasks (pi/blocks.py)
    kits.setup(app, db)          # Tool kits: ten small tools per realm (pi/kits.py)
    trash.setup(app, db)         # Recycle bin: every delete keeps a copy you can restore (pi/trash.py)
    pclink.setup(app, db, CFG, hub, is_local, write_config)   # PC control: approve Coco's actions, watch the PC, stop, unlock (pi/pclink.py)
    app["after_note_change"] = lambda c, project: brain.export_project(c, project, brain_dir())
    app["photo_words"] = lambda path: photoread.read_file(CFG, path)
    talkbutton.setup(app, db)    # Talk button: a real push button on a GPIO pin starts and stops the mic (pi/talkbutton.py)
    app.add_routes([
        web.get("/", index),
        web.get("/classic", classic),
        web.get("/api/status", status),
        web.get("/api/learn", learn),
        web.get("/api/hub/state", hub_state),
        web.post("/api/relay", relay),
        web.post("/api/relay/{id}/confirm", relay_confirm),
        web.post("/api/relay/{id}/cancel", relay_cancel),
        web.post("/api/watch", watch),
        web.post("/api/watches/{id}/dismiss", watch_dismiss),
        web.post("/api/transcribe", transcribe),
        web.get("/api/card", card_get),
        web.post("/api/card/act", card_act),
        web.post("/api/coco", coco),
        web.get("/api/projects", projects),
        web.post("/api/projects", project_add),
        web.get("/api/notes", notes_list),
        web.post("/api/notes", notes_add),
        web.get("/api/vault/links", vault_links),
        web.post("/api/vault/links", vault_links),
        web.post("/api/vault/links/{id}", vault_link_update),
        web.post("/api/vault/links/{id}/delete", vault_link_delete),
        web.post("/api/vault/import", vault_import_paste),
        web.get("/api/pc/claude-usage", pc_claude_usage),
        web.get("/api/pc/claude-sessions", pc_claude_sessions),
        web.get("/api/pc/night-jobs", pc_night_jobs),
        web.get("/api/notebook/pages", notebook_pages),
        web.post("/api/notebook/pages", notebook_pages),
        web.post("/api/notebook/pages/{id}/delete", notebook_page_delete),
        web.get("/api/page-watches", page_watches),
        web.post("/api/page-watches", page_watches),
        web.post("/api/page-watches/{id}/check", page_watch_check),
        web.post("/api/page-watches/{id}/delete", page_watch_delete),
        web.post("/api/ask", ask),
        web.post("/api/command", command),
        web.post("/api/speak", speak),
        web.post("/api/speak/stop", speak_stop),
        web.get("/api/team", team_list),
        web.post("/api/team", team_save),
        web.post("/api/team/{id}/delete", team_delete),
        web.get("/api/playbooks", playbooks_list),
        web.post("/api/playbooks", playbook_save),
        web.post("/api/playbooks/{id}/delete", playbook_delete),
        web.get("/api/runs", runs_list),
        web.post("/api/runs", run_start),
        web.post("/api/runs/{id}/next", run_next),
        web.post("/api/runs/{id}/stop", run_stop),
        web.get("/api/brain", brain_view),
        web.get("/api/project-briefing", project_briefing),
        web.post("/api/brain/refresh", brain_refresh),
        web.post("/api/flags/{id}/resolve", flag_resolve),
        web.get("/api/inbox", inbox_list),
        web.post("/api/inbox/photo", inbox_photo),
        web.post("/api/inbox/text", inbox_text),
        web.post("/api/inbox/gmail", inbox_gmail),
        web.post("/api/inbox/{id}/file", inbox_file),
        web.post("/api/inbox/{id}/drop", inbox_drop),
        web.get("/api/morning", morning),
        web.get("/api/jobs", jobs_list),
        web.post("/api/agent", agent),
        web.get("/connectors", connectors_page),
        web.get("/api/ideas", ideas_view),
        web.post("/api/ideas/goal", ideas_goal),
        web.post("/api/ideas/seed", ideas_seed),
        web.post("/api/ideas/cross", ideas_cross),
        web.post("/api/ideas/evolve", ideas_evolve),
        web.post("/api/ideas/problem/{id}/dismiss", ideas_problem_dismiss),
        web.post("/api/ideas/{id}/branch", ideas_branch),
        web.get("/api/ideas/{id}/brief", ideas_brief),
        web.post("/api/ideas/{id}/brief", ideas_brief),
        web.post("/api/ideas/{id}/delete", ideas_delete),
        web.get("/api/study", study_view),
        web.get("/api/study/item/{id}", study_item),
        web.get("/api/study/item/{id}/anki.txt", study_anki),
        web.post("/api/study/make", study_make),
        web.post("/api/study/source", study_source),
        web.post("/api/study/file", study_file),
        web.post("/api/study/item/{id}/delete", study_delete),
        web.post("/api/study/item/{id}/rate", study_rate),
        web.get("/api/study/due", study_due),
        web.post("/api/study/job/{id}/dismiss", study_job_dismiss),
        web.get("/api/chats", chats),
        web.post("/api/chats/connect", chat_connect),
        web.post("/api/chats/disconnect", chat_disconnect),
        web.post("/api/chats/test", chat_test),
        web.get("/api/connectors", connectors_list),
        web.post("/api/connectors", connectors_save),
        web.post("/api/connectors/detect", connectors_detect),
        web.post("/api/connectors/recipe", connectors_recipe),
        web.post("/api/connectors/{id}/test", connectors_test),
        web.post("/api/connectors/{id}/toggle", connectors_toggle),
        web.post("/api/connectors/{id}/delete", connectors_delete),
        web.post("/api/connectors/{id}/approve", connectors_approve),
        web.get("/api/settings", settings_get),
        web.post("/api/settings", settings_save),
        web.post("/api/settings/test", settings_test),
        web.post("/in/{key}", webhook_in),
        web.post("/api/backup", backup_now),
        web.get("/api/pc/tasks", pc_tasks),
        web.post("/api/pc/tasks/{id}/run", pc_task_run),
        web.get("/api/pc/runs", pc_runs),
        web.get("/api/pc/runs/{id}/screenshot", pc_run_shot),
        web.post("/api/pc/runs/{id}/inbox", pc_run_to_inbox),
        web.post("/api/pc/wake", pc_wake),
        web.post("/api/pc/pending/{id}/run", pc_pending_run),
        web.post("/api/pc/pending/{id}/cancel", pc_pending_cancel),
        web.get("/api/flows", flows_list),
        web.post("/api/flows", flow_create),
        web.post("/api/flows/recommend", flow_recommend),
        web.get("/api/flows/{id}", flow_get),
        web.post("/api/flows/{id}/go", flow_go),
        web.post("/api/flows/{id}/stop", flow_stop),
        web.post("/api/flows/{id}/delete", flow_delete),
        web.post("/api/flows/{id}/digest", flow_digest),
        *flowx.routes(),
        web.post("/api/explain", explain),
        web.post("/api/team/{id}/toggle", team_toggle),
        web.get("/api/project-cards", project_cards),
        web.post("/api/projects/delete", project_delete),
        web.get("/api/deadlines", deadlines_list),
        web.post("/api/deadlines", deadline_add),
        web.post("/api/deadlines/{id}/done", deadline_done),
        web.post("/api/deadlines/{id}/delete", deadline_delete),
        web.get("/api/tasks", tasks_list),
        web.post("/api/tasks", task_add),
        web.post("/api/tasks/{id}/move", task_move),
        web.post("/api/tasks/{id}/delete", task_delete),
        web.get("/api/missions", missions_list),
        web.get("/api/mission", mission_get),
        web.post("/api/missions", mission_create),
        web.post("/api/mission/update", mission_update),
        web.post("/api/mission/items", mission_item_add),
        web.post("/api/mission/items/{id}", mission_item_update),
        web.post("/api/mission/updates", mission_update_add),
        web.get("/api/habits", habits_list),
        web.post("/api/habits", habit_add),
        web.post("/api/habits/{id}/toggle", habit_toggle),
        web.post("/api/habits/{id}/delete", habit_delete),
        web.get("/api/now", now),
        web.get("/api/search", search_all),
        web.get("/api/recap", recap),
        web.route("*", "/api/code/{tail:.*}", code_proxy),
        web.get("/v6", v6_home),
        web.get("/api/school/pages", school_pages), web.post("/api/school/pages", school_page_add),
        web.post("/api/school/pages/{id}/check", school_page_check), web.post("/api/school/pages/{id}/delete", school_page_delete),
        web.get("/api/school/items", school_items), web.get("/api/school/items/{id}", school_item),
        web.get("/api/school/find", school_find), web.get(r"/api/school/submit/{id:\d+}", school_submit_about), web.post("/api/school/submit", school_submit),
        web.get("/api/school/submits", school_submits),
        web.get("/api/devices", devices_get), web.post("/api/devices", devices_add), web.post("/api/devices/door", devices_door), web.post("/api/devices/seen", devices_seen),
        web.post(r"/api/devices/{id:\d+}/delete", devices_delete), web.post(r"/api/devices/{id:\d+}/say", devices_say),
        web.get("/api/ink", ink_list), web.post("/api/ink", ink_new), web.get(r"/api/ink/{id:\d+}", ink_get), web.post(r"/api/ink/{id:\d+}", ink_save),
        web.post(r"/api/ink/{id:\d+}/restore", ink_restore), web.post(r"/api/ink/{id:\d+}/delete", ink_delete), web.get("/api/school/profile", school_profile_get), web.post("/api/school/profile", school_profile_set),
        web.get("/api/school/grades", school_grades), web.post("/api/school/grades/seen", school_grades_seen), web.get("/api/ai-usage", ai_usage),
        web.post("/api/assistant", assistant_ask), web.post("/api/assistant/stream", assistant_stream), web.get("/api/assistant/home", assistant_home), web.post("/api/assistant/do", assistant_do), web.post("/api/assistant/drop", assistant_drop),
        web.post("/api/assistant/forget", assistant_forget), web.post("/api/assistant/brain", assistant_brain), web.post("/api/assistant/test", assistant_test),
        web.get("/api/assistant/morning", daily_morning), web.get("/api/assistant/week", daily_week), web.post("/api/assistant/week/accept", daily_week_accept),
        web.get("/api/assistant/tonight", daily_tonight), web.post("/api/assistant/tonight/accept", daily_tonight_accept), web.post("/api/assistant/bedtime", daily_bedtime),
        web.post("/api/assistant/photo", photo_note), web.get("/phone", phone_page), web.get("/api/phone", phone_info),
        web.get("/api/patterns", patterns_get), web.get("/api/patterns/now", patterns_now), web.post("/api/patterns/seen", patterns_seen), web.post("/api/patterns/feedback", patterns_feedback),
        web.post("/api/patterns/on", patterns_switch), web.post("/api/patterns/forget", patterns_forget),
        web.get("/api/lookout", lookout_get), web.get("/api/lookout/now", lookout_now), web.post("/api/lookout/alert", lookout_alert), web.post("/api/lookout/act", lookout_act),
        web.post("/api/lookout/check", lookout_check), web.post("/api/lookout/settings", lookout_settings), web.post("/api/lookout/unmute", lookout_unmute),
        web.post("/api/lookout/rules", lookout_rule_save), web.post("/api/lookout/rules/draft", lookout_rule_draft), web.post("/api/lookout/rules/{id}/delete", lookout_rule_delete),
        web.post("/api/lookout/rules/{id}/switch", lookout_rule_switch), web.post("/api/lookout/rules/{id}/run", lookout_rule_run),
        web.post("/api/lookout/goals", lookout_goal_add), web.post("/api/lookout/goals/{id}/step", lookout_goal_step), web.post("/api/lookout/goals/{id}/delete", lookout_goal_delete),
        web.post("/api/lookout/undo", lookout_undo), web.post("/api/lookout/pilot", lookout_pilot), web.post("/api/lookout/night", lookout_night), web.get("/api/lookout/phone", lookout_phone),
        web.get("/api/macros", macros_get), web.post("/api/macros", macros_save), web.post(r"/api/macros/{id:\d+}/delete", macros_delete),
        web.get("/api/progress", progress_get), web.post("/api/focus", focus_done), web.post("/api/drop/ping", drop_ping),
        web.get("/api/hardware", hardware_get), web.post("/api/hardware/realm", hardware_realm),
        web.get("/api/nfc", nfc_get), web.post("/api/nfc", nfc_save), web.post(r"/api/nfc/{id:\d+}/delete", nfc_delete), web.post(r"/api/nfc/{id:\d+}/link", nfc_link),
        web.post(r"/api/nfc/{id:\d+}/try", nfc_try), web.post("/api/nfc/tap", nfc_tap), web.post("/api/nfc/reader", nfc_reader_hello), web.get("/api/nfc/events", nfc_events),
        web.post("/api/assistant/reminder", assistant_reminder), web.post("/api/assistant/limit", assistant_limit), web.post("/api/ai-usage/plan", ai_plan_note),
        web.get("/api/repos", repos_get), web.post("/api/repos", repos_add), web.get("/api/repos/doc", repos_doc), web.post(r"/api/repos/{id:\d+}/note", repos_note),
        web.post(r"/api/repos/{id:\d+}/ideas", repos_ideas), web.post(r"/api/repos/{id:\d+}/delete", repos_delete),
        web.get("/api/goals", goals_get), web.post("/api/goals", goals_save), web.post("/api/goals/plan", goals_plan), web.post(r"/api/goals/{id:\d+}/done", goals_done),
        web.get("/api/competitions", competitions_get), web.post("/api/competitions/track", competitions_track), web.post(r"/api/school/submits/{id:\d+}/cancel", school_submit_cancel), web.post("/api/school/ask", school_ask),
        web.get("/api/map", world_map), web.get("/api/next", next_get), web.post("/api/next/answer", next_answer), web.post("/api/next/section", next_section),
        web.get("/api/class-needs", class_needs_get), web.post("/api/class-needs", class_needs_give), web.get("/api/activities", activities_get), web.post("/api/activities", activities_save), web.post(r"/api/activities/{id:\d+}/delete", activities_delete), web.get(r"/api/notes/{id:\d+}", note_get), web.get("/api/office-link", office_link), web.post("/api/inbox/reading/clear", reading_clear),
        web.get("/api/office/{tail:.+}", office_proxy), web.post("/api/office/{tail:.+}", office_proxy),
        web.get("/api/logins", logins_get), web.post("/api/logins", logins_add), web.post("/api/logins/check", logins_check),
        web.get("/api/logins/keeper", keeper_get), web.post("/api/logins/keeper", keeper_put),
        web.post("/api/logins/open", logins_open), web.post("/api/logins/{id}/delete", logins_delete),
        web.get("/vendor/{name:.+}", vendor_file),
        web.get("/{name}", ui_file),
    ])
    return app


if __name__ == "__main__":
    # Local only: the touch page runs on this same Pi.
    STUFF_FILE = UI / "mystuff.json"
    web.run_app(make_app(), host="127.0.0.1", port=int(CFG["port"]))
