# Research Hub - runs on your PC.
#
# Chrome profiles connect to it through the Relay extension. It passes text
# between them: grab the latest reply from one registered tab, type it into
# another. Control it from the web page it serves (PC, phone, or the Pi).
#
# Setup:
#   pip install aiohttp
#   python hub.py
# It prints a link with your hub token. The token is saved in hub_token.txt
# next to this file. Delete that file and restart to get a new token.

import asyncio
import json
import os
import secrets
import sys
import time
import uuid
from pathlib import Path

import re

from aiohttp import ClientSession, ClientTimeout, WSMsgType, web

import brains
import coding
import pctasks
import t3code

HERE = Path(__file__).parent
if sys.stdout is None:
    # Started with pythonw (Windows Startup shortcut): no console, so write to hub.log instead.
    sys.stdout = sys.stderr = open(HERE / "hub.log", "a", encoding="utf-8", buffering=1)
TOKEN_FILE = HERE / "hub_token.txt"
LOG_FILE = HERE / "relays.jsonl"
HOST = os.environ.get("HUB_HOST", "127.0.0.1")
PORT = int(os.environ.get("HUB_PORT", "8794"))
COMMAND_TIMEOUT = 30
# Reply watching: after a relay goes out, the hub checks each destination every
# WATCH_INTERVAL seconds until a new reply has stopped changing, then marks it done.
WATCH_INTERVAL = float(os.environ.get("HUB_WATCH_INTERVAL", "4"))
WATCH_TIMEOUT = float(os.environ.get("HUB_WATCH_TIMEOUT", "600"))
WATCH_KEEP = 30


def load_token():
    env = os.environ.get("HUB_TOKEN")
    if env:
        return env
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text().strip()
    token = secrets.token_urlsafe(24)
    TOKEN_FILE.write_text(token)
    return token


TOKEN = load_token()
profiles = {}   # profile name -> {"ws": ws, "tabs": [...]}
waiting = {}    # command id -> Future
pending = {}    # relay id -> relay waiting for confirmation
watches = {}    # watch id -> {target, status, reply, ...}; newest last


class HubError(Exception):
    pass


def authed(request):
    header = request.headers.get("Authorization", "")
    given = header[7:] if header.startswith("Bearer ") else ""
    return secrets.compare_digest(given, TOKEN)


@web.middleware
async def auth_middleware(request, handler):
    if request.path.startswith("/api/") and not authed(request):
        return web.json_response({"error": "bad or missing token"}, status=401)
    try:
        return await handler(request)
    except HubError as e:
        return web.json_response({"error": str(e)}, status=502)
    except (pctasks.TaskError, brains.BrainError, coding.CodeError, t3code.T3Error) as e:
        return web.json_response({"error": str(e)}, status=400)
    except (KeyError, json.JSONDecodeError) as e:
        return web.json_response({"error": f"bad request: {e}"}, status=400)


async def ws_handler(request):
    if not secrets.compare_digest(request.query.get("token", ""), TOKEN):
        return web.Response(status=401, text="bad token")
    profile = request.query.get("profile", "").strip()
    if not profile or "/" in profile:
        return web.Response(status=400, text="profile name missing or contains /")
    ws = web.WebSocketResponse(heartbeat=30)
    await ws.prepare(request)
    profiles[profile] = {"ws": ws, "tabs": [], "open": [], "version": ""}
    print(f"[hub] profile connected: {profile}")
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            data = json.loads(msg.data)
            if data.get("type") == "tabs":
                profiles[profile]["tabs"] = data.get("tabs", [])
                profiles[profile]["open"] = data.get("open") or []       # other web tabs that could be connected
                profiles[profile]["version"] = str(data.get("version") or "")
            elif data.get("type") == "result":
                fut = waiting.pop(data.get("id"), None)
                if fut and not fut.done():
                    fut.set_result(data)
    finally:
        if profiles.get(profile, {}).get("ws") is ws:
            profiles.pop(profile, None)
            print(f"[hub] profile disconnected: {profile}")
    return ws


async def command(target, action, **extra):
    """Send a command to 'profile/tab name' and wait for the result."""
    if "/" not in target:
        raise HubError(f"target must look like profile/tab, got {target!r}")
    profile, tab = target.split("/", 1)
    return await profile_command(profile, action, tab=tab, _label=target, **extra)


async def profile_command(profile, action, _label=None, **extra):
    """Send a command to one Chrome profile's extension and wait for the result."""
    target = _label or profile
    conn = profiles.get(profile)
    if not conn:
        raise HubError(f'Chrome profile "{profile}" is not connected to the hub')
    cmd_id = uuid.uuid4().hex
    fut = asyncio.get_running_loop().create_future()
    waiting[cmd_id] = fut
    await conn["ws"].send_json({"type": "cmd", "id": cmd_id, "action": action, **extra})
    try:
        result = await asyncio.wait_for(fut, COMMAND_TIMEOUT)
    except asyncio.TimeoutError:
        waiting.pop(cmd_id, None)
        raise HubError(f"{target} did not answer within {COMMAND_TIMEOUT}s")
    if not result.get("ok"):
        raise HubError(result.get("error") or "unknown error from the tab")
    return result


def write_log(entry):
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def targets_of(to):
    """'to' may be one target or a list (fan-out). Returns a clean, de-duplicated list."""
    items = [to] if isinstance(to, str) else list(to or [])
    out = []
    for t in items:
        t = str(t).strip()
        if t and t not in out:
            out.append(t)
    if not out:
        raise HubError("pick at least one destination")
    return out


async def current_reply(target):
    """The newest reply text in a tab, or "" if there isn't one yet."""
    try:
        return (await command(target, "grab"))["text"]
    except HubError:
        return ""


def start_watch(target, baseline, relay_id=None, project=""):
    wid = uuid.uuid4().hex[:8]
    watches[wid] = {"id": wid, "target": target, "relay_id": relay_id, "project": project, "status": "waiting",
                    "reply": "", "error": "", "started": time.time(), "finished": None, "_baseline": baseline}
    while len(watches) > WATCH_KEEP:
        watches.pop(next(iter(watches)))
    asyncio.get_running_loop().create_task(run_watch(wid))
    return watches[wid]


async def run_watch(wid):
    """Wait for a new reply in the watched tab to finish: not busy, different from before, and unchanged across two checks."""
    w = watches.get(wid)
    if not w:
        return
    last = None
    deadline = time.monotonic() + WATCH_TIMEOUT
    while time.monotonic() < deadline:
        await asyncio.sleep(WATCH_INTERVAL)
        if watches.get(wid) is not w or w["status"] != "waiting":
            return  # dismissed
        try:
            res = await command(w["target"], "grab")
        except HubError as e:
            # A reply box that doesn't exist yet is normal right after sending; a closed tab or profile is not.
            if "not open" in str(e) or "not connected" in str(e) or "No tab is registered" in str(e):
                w.update(status="error", error=str(e), finished=time.time())
                return
            continue
        text = res.get("text", "")
        if not res.get("busy") and text and text != w["_baseline"] and text == last:
            w.update(status="done", reply=text, finished=time.time())
            write_log({"kind": "reply", "watch": wid, "relay": w["relay_id"], "from": w["target"], "project": w["project"],
                       "text": text, "at": w["finished"]})
            return
        last = text
    w.update(status="timeout", error=f"no finished reply within {int(WATCH_TIMEOUT)}s", finished=time.time())


def public_watch(w):
    return {k: v for k, v in w.items() if not k.startswith("_")}


async def deliver(item):
    """Send to every destination. One failing destination doesn't stop the others."""
    results = []
    for target in item["to"]:
        try:
            baseline = await current_reply(target) if item.get("watch", True) else ""
            r = await command(target, "send", text=(item.get("texts") or {}).get(target, item["text"]), submit=item["submit"])
            res = {"to": target, "ok": True, "submitted": r.get("submitted")}
            if item.get("watch", True) and item["submit"]:
                res["watch"] = start_watch(target, baseline, item["id"], item.get("project", ""))["id"]
        except HubError as e:
            res = {"to": target, "ok": False, "error": str(e)}
        results.append(res)
    entry = {**item, "sent_at": time.time(), "results": results}
    write_log(entry)
    if not any(r["ok"] for r in results):
        raise HubError("; ".join(f'{r["to"]}: {r["error"]}' for r in results))
    return entry


async def api_state(request):
    return web.json_response({
        "profiles": {name: conn["tabs"] for name, conn in profiles.items()},
        "open_tabs": {name: conn.get("open", []) for name, conn in profiles.items()},
        "versions": {name: conn.get("version", "") for name, conn in profiles.items()},
        "pending": list(pending.values()),
        "watches": [public_watch(w) for w in watches.values()],
    })


async def api_grab(request):
    result = await command(request.query["from"], "grab")
    return web.json_response({"text": result["text"], "busy": result.get("busy", False)})


def with_prefixes(to, raw, prefix, prefixes):
    """Each destination can get its own text on top (a member's standing orders); 'prefix' goes on all of them."""
    prefixes = prefixes or {}
    texts = {}
    for t in to:
        top = "\n\n".join(x for x in ((prefixes.get(t) or "").strip(), (prefix or "").strip()) if x)
        texts[t] = f"{top}\n\n{raw}" if top else raw
    return texts


async def api_send(request):
    """Send your own text (no source tab). With confirm, it waits as a pending item like a relay."""
    body = await request.json()
    to = targets_of(body["to"])
    texts = with_prefixes(to, body["text"], body.get("prefix"), body.get("prefixes"))
    item = {"id": uuid.uuid4().hex[:8], "from": None, "to": to, "text": texts[to[0]], "texts": texts, "raw": body["text"],
            "submit": bool(body.get("submit", True)), "project": body.get("project", ""), "watch": bool(body.get("watch", True)),
            "busy": False, "created": time.time()}
    if body.get("confirm", False):
        pending[item["id"]] = item
        return web.json_response({"status": "pending", **item})
    return web.json_response(await deliver(item))


async def api_relay(request):
    body = await request.json()
    to = targets_of(body["to"])
    if body["from"] in to:
        raise HubError("the source tab can't also be a destination")
    grabbed = await command(body["from"], "grab")
    texts = with_prefixes(to, grabbed["text"], body.get("prefix"), body.get("prefixes"))
    item = {"id": uuid.uuid4().hex[:8], "from": body["from"], "to": to, "text": texts[to[0]], "texts": texts, "raw": grabbed["text"],
            "submit": bool(body.get("submit", True)), "project": body.get("project", ""), "watch": bool(body.get("watch", True)),
            "busy": grabbed.get("busy", False), "created": time.time()}
    if body.get("confirm", True):
        pending[item["id"]] = item
        return web.json_response({"status": "pending", **item})
    return web.json_response({"status": "sent", **(await deliver(item))})


async def api_confirm(request):
    item = pending.get(request.match_info["id"])
    if not item:
        raise HubError("no pending relay with that id")
    sent = await deliver(item)
    pending.pop(item["id"], None)
    return web.json_response({"status": "sent", **sent})


async def api_cancel(request):
    pending.pop(request.match_info["id"], None)
    return web.json_response({"status": "cancelled"})


async def api_watch(request):
    """Watch a tab you started yourself: tells you when its next reply is finished."""
    body = await request.json()
    target = body["target"]
    try:
        now = await command(target, "grab")
        # If it's writing right now, the reply being written is the one to wait for.
        baseline = "" if now.get("busy") else now["text"]
    except HubError as e:
        if "not open" in str(e) or "not connected" in str(e) or "No tab is registered" in str(e):
            raise
        baseline = ""
    return web.json_response(public_watch(start_watch(target, baseline, None, body.get("project", ""))))


async def api_watch_dismiss(request):
    w = watches.pop(request.match_info["id"], None)
    if w and w["status"] == "waiting":
        w["status"] = "dismissed"
    return web.json_response({"status": "dismissed"})


# ---------------- PC tasks (only the ones listed in tasks.json; see pctasks.py) ----------------

async def api_tasks(request):
    return web.json_response({"tasks": [pctasks.public(t) for t in pctasks.load_tasks() if t.get("enabled") is not False]})


async def api_task_run(request):
    body = await request.json() if request.can_read_body else {}
    run = pctasks.start(request.match_info["id"], body.get("inputs"), confirmed=bool(body.get("confirmed")))
    return web.json_response(run)


async def api_task_runs(request):
    return web.json_response({"runs": list(reversed(list(pctasks.runs.values())))})


async def api_task_shot(request):
    return web.FileResponse(pctasks.shot_path(request.match_info["id"]), headers={"Content-Type": "image/png"})


# ---------------- subscription brains: Claude / ChatGPT / Gemini command-line apps on this PC ----------------

async def api_brains(request):
    return web.json_response({"brains": brains.available()})


def brain_usage(now=None):
    """What the hub itself has asked each subscription AI, from its own log. The AIs don't report what's left on a plan."""
    now = now or time.time()
    day = now - (now - time.timezone) % 86400            # local midnight
    out = {b["id"].replace("cli:", ""): {"id": b["id"], "name": b["name"], "today": 0, "week": 0, "chars_today": 0, "last": None, "limit_at": None, "limit_says": "", "last_problem": ""} for b in brains.available()}
    try:
        lines = LOG_FILE.read_text(encoding="utf-8").splitlines()[-4000:]
    except OSError:
        lines = []
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        b = out.get(e.get("brain")) if e.get("kind") == "brain" else None
        at = e.get("at") or 0
        if not b or at < now - 7 * 86400:
            continue
        if e.get("failed"):
            b["last_problem"] = e["failed"] if at >= day else b["last_problem"]
            if e.get("limit"):
                b["limit_at"], b["limit_says"] = at, e["failed"]
            continue
        b["week"] += 1
        b["last"] = max(b["last"] or 0, at)
        if at >= day:
            b["today"] += 1
            b["chars_today"] += int(e.get("chars_in") or 0) + int(e.get("chars_out") or 0)
        if b["limit_at"] and at > b["limit_at"]:
            b["limit_at"], b["limit_says"] = None, ""        # it answered again after the limit: the limit has lifted
    return list(out.values())


async def api_brain_usage(request):
    return web.json_response({"brains": brain_usage(), "chats": sorted({t.get("name") or t.get("site") or "" for c in profiles.values() for t in c.get("tabs", [])} - {""})})


async def api_github_repo(request):
    """Public facts about one GitHub repo (name, description, stars). Only the repo's name is sent to GitHub."""
    name = request.query.get("name", "")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}", name):
        raise HubError("That isn't a repo name")
    try:
        async with ClientSession(timeout=ClientTimeout(total=15)) as http:
            async with http.get("https://api.github.com/repos/" + name, headers={"Accept": "application/vnd.github+json", "User-Agent": "pi-hub"}) as r:
                if r.status == 404:
                    raise HubError("GitHub has no public repo with that name")
                if r.status >= 400:
                    raise HubError(f"GitHub didn't answer ({r.status}). Try again in a bit.")
                d = await r.json()
    except HubError:
        raise
    except Exception as e:
        raise HubError(f"Can't reach GitHub ({type(e).__name__})")
    return web.json_response({k: d.get(k) for k in ("full_name", "html_url", "description", "stargazers_count", "language", "topics")})


async def api_brain_ask(request):
    """One question in, text out. Can take a few minutes for long material."""
    body = await request.json()
    key = str(body.get("brain", "")).replace("cli:", "")
    try:
        text = await brains.ask(key, str(body["prompt"]))
    except brains.BrainError as e:
        write_log({"kind": "brain", "brain": key, "failed": str(e)[:240], "limit": "usage limit" in str(e), "at": time.time()})
        raise
    write_log({"kind": "brain", "brain": key, "chars_in": len(body["prompt"]), "chars_out": len(text), "at": time.time()})
    return web.json_response({"text": text})


# ---------------- coding: repos on this PC, their changes, allowed commands, and the agent (see coding.py) ----------------

async def api_code_repos(request):
    return web.json_response({"repos": await coding.repos(), "agents": coding.agents()})


async def api_code_changes(request):
    return web.json_response(await coding.changes(request.match_info["name"]))


async def api_code_diff(request):
    return web.json_response(await coding.diff(request.match_info["name"], request.query.get("commit", "")))


async def api_code_commands(request):
    name = request.match_info["name"]
    coding.repo_path(name)
    return web.json_response({"commands": [{"label": k, "line": " ".join(v)} for k, v in coding.commands(name).items()], "agents": coding.agents()})


async def api_code_run(request):
    body = await request.json()
    return web.json_response(coding.run_command(request.match_info["name"], str(body.get("command", ""))))


async def api_code_agent(request):
    body = await request.json()
    run = coding.run_agent(request.match_info["name"], str(body.get("task", "")), str(body.get("agent") or "claude"))
    write_log({"kind": "code_agent", "repo": run["repo"], "agent": run["label"], "task": run["task"], "run": run["id"], "at": time.time()})
    return web.json_response(run)


# ---------------- T3 Code: read its threads and send them messages (hub/t3code.py) ----------------

async def api_t3(request):
    st = t3code.status()
    if not st["paired"]:
        return web.json_response({**st, "projects": [], "threads": []})
    return web.json_response({**st, **await t3code.shell()})


async def api_t3_pair(request):
    body = await request.json()
    st = t3code.unpair() if body.get("unpair") else await t3code.pair(body.get("link"))
    write_log({"kind": "t3_pair", "paired": st["paired"], "at": time.time()})
    return web.json_response(st)


async def api_t3_thread(request):
    return web.json_response(await t3code.thread(request.match_info["id"]))


async def api_t3_send(request):
    """Only ever called from a Send tap on the touchscreen. Every send is written to the log."""
    body = await request.json()
    text = str(body.get("text") or "")
    if body.get("stop"):
        out = await t3code.stop(str(body["thread"]))
    elif body.get("thread"):
        out = await t3code.send(str(body["thread"]), text)
    else:
        out = await t3code.start(str(body.get("project") or ""), text)
    write_log({"kind": "t3_stop" if body.get("stop") else "t3_send", "thread": out.get("thread") or body.get("thread"), "text": text[:400], "at": time.time()})
    return web.json_response(out)


async def api_code_runs(request):
    return web.json_response({"runs": coding.list_runs(request.query.get("repo"))})


async def api_code_stop(request):
    return web.json_response(coding.stop(request.match_info["id"]))


# ---------------- connecting tabs from the Connect page (no extension popup) ----------------

async def api_tab_connect(request):
    body = await request.json()
    name = str(body.get("name") or "").strip()
    if not name or "/" in name:
        raise HubError("Give the chat a short name without a /")
    taken = {t["name"].lower() for t in profiles.get(body["profile"], {}).get("tabs", [])}
    if name.lower() in taken:
        raise HubError(f'"{name}" is already used in that Chrome profile. Pick another name.')
    await profile_command(body["profile"], "register", tabId=int(body["tab_id"]), name=name)
    return web.json_response({"connected": f'{body["profile"]}/{name}'})


async def api_tab_disconnect(request):
    target = (await request.json())["target"]
    await command(target, "unregister")
    return web.json_response({"disconnected": target})


# ---------------- reading school pages through Chrome (read only) ----------------
# The Pi asks for one page at a time when you tap Check. Chrome fetches it with the sign-in it already has.

READ_MIN = (0, 3, 0)
OPEN_MIN = (0, 3, 1)        # opening a sign-in page for Logins
SUBMIT_MIN = (0, 3, 2)      # turning in a Canvas assignment you pressed Submit on (or scheduled)
SIGN_IN = ("/login", "accounts.google.com", "signin", "/saml", "/sso", "servicelogin")


def can_read(conn, least=READ_MIN):
    try:
        return tuple(int(x) for x in str(conn.get("version") or "0").split(".")[:3]) >= least
    except ValueError:
        return False


def readers(wanted=None):
    names = [n for n, c in profiles.items() if can_read(c) and (not wanted or n == wanted)]
    if not names:
        if profiles:
            raise HubError("Reload the Research Hub Relay extension in Chrome (chrome://extensions, the round arrow) so it can read pages")
        raise HubError("Chrome isn't connected to the hub. Open Chrome on the PC.")
    return names


def signed_out(res):
    where = str(res.get("url") or "").lower()
    return res.get("status") in (401, 403) or any(k in where for k in SIGN_IN)


async def api_read(request):
    body = await request.json()
    last = None
    for name in readers(body.get("profile")):
        try:
            res = await profile_command(name, "read", url=str(body["url"]), tab_mode=bool(body.get("tab_mode")))
        except HubError as e:
            last = last or {"status": 0, "error": str(e), "profile": name}
            continue
        res = {k: v for k, v in res.items() if k not in ("ok", "id", "type")}
        res["profile"] = name
        res["signed_out"] = signed_out(res)
        if not res["signed_out"]:
            return web.json_response(res)
        last = res
    return web.json_response(last)


async def api_canvas_submit(request):
    """Turn in one Canvas assignment through the Chrome that is signed in. Only ever called for a submit you pressed or scheduled on the touchscreen."""
    body = await request.json()
    names = [n for n, c in profiles.items() if can_read(c, SUBMIT_MIN) and (not body.get("profile") or n == body["profile"])]
    if not names:
        raise HubError("Reload the Research Hub Relay extension in Chrome (chrome://extensions, the round arrow) so it can turn work in" if profiles else "Chrome isn't connected to the hub. Open Chrome on the PC.")
    last = None
    for name in names:
        try:
            res = await profile_command(name, "canvas_submit", url=str(body["url"]), kind=str(body["kind"]), body=str(body["body"]))
        except HubError as e:
            last = last or {"status": 0, "body": "", "error": str(e), "profile": name}
            continue
        res = {k: v for k, v in res.items() if k not in ("ok", "id", "type")}
        res["profile"] = name
        res["signed_out"] = signed_out(res)
        write_log({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "event": "canvas_submit", "profile": name, "url": str(body["url"]), "kind": str(body["kind"]), "status": res.get("status")})
        if res.get("status") in (200, 201) or not res["signed_out"]:      # it went, or Canvas refused for a real reason: don't try another profile
            return web.json_response(res)
        last = res
    return web.json_response(last)


async def api_open(request):
    """Show a sign-in page in Chrome so you can sign in yourself. The hub types nothing."""
    body = await request.json()
    name = body.get("profile") or next(iter(profiles), "")
    conn = profiles.get(name)
    if not conn:
        raise HubError("Chrome isn't connected to the hub. Open Chrome on the PC.")
    if not can_read(conn, OPEN_MIN):
        raise HubError("Reload the Research Hub Relay extension in Chrome (chrome://extensions, the round arrow) so it can open sign-in pages")
    await profile_command(name, "open", url=str(body["url"]))
    return web.json_response({"opened": name})


async def api_school_tabs(request):
    found = []
    for name in readers():
        try:
            found += [{**t, "profile": name} for t in (await profile_command(name, "school_tabs")).get("tabs", [])]
        except HubError:
            pass
    return web.json_response({"tabs": found})


async def index(request):
    return web.FileResponse(HERE / "index.html")


def make_app():
    app = web.Application(middlewares=[auth_middleware], client_max_size=8 * 1024 * 1024)
    app.add_routes([
        web.get("/", index),
        web.get("/ws", ws_handler),
        web.get("/api/state", api_state),
        web.get("/api/grab", api_grab),
        web.post("/api/send", api_send),
        web.post("/api/relay", api_relay),
        web.post("/api/pending/{id}/confirm", api_confirm),
        web.post("/api/pending/{id}/cancel", api_cancel),
        web.post("/api/watch", api_watch),
        web.post("/api/watches/{id}/dismiss", api_watch_dismiss),
        web.get("/api/brains", api_brains),
        web.post("/api/brains/ask", api_brain_ask), web.get("/api/brains/usage", api_brain_usage), web.get("/api/github/repo", api_github_repo),
        web.post("/api/tabs/connect", api_tab_connect),
        web.post("/api/tabs/disconnect", api_tab_disconnect),
        web.post("/api/read", api_read), web.post("/api/canvas-submit", api_canvas_submit),
        web.post("/api/open", api_open),
        web.get("/api/school-tabs", api_school_tabs),
        web.get("/api/tasks", api_tasks),
        web.get("/api/code/repos", api_code_repos),
        web.get("/api/code/repos/{name}/changes", api_code_changes),
        web.get("/api/code/repos/{name}/diff", api_code_diff),
        web.get("/api/code/repos/{name}/commands", api_code_commands),
        web.post("/api/code/repos/{name}/run", api_code_run),
        web.post("/api/code/repos/{name}/agent", api_code_agent),
        web.get("/api/code/t3", api_t3), web.post("/api/code/t3/pair", api_t3_pair),
        web.get("/api/code/t3/threads/{id}", api_t3_thread), web.post("/api/code/t3/send", api_t3_send),
        web.get("/api/code/runs", api_code_runs),
        web.post("/api/code/runs/{id}/stop", api_code_stop),
        web.post("/api/tasks/{id}/run", api_task_run),
        web.get("/api/task-runs", api_task_runs),
        web.get("/api/task-runs/{id}/screenshot", api_task_shot),
    ])
    return app


if __name__ == "__main__":
    print(f"[hub] control page: http://{HOST}:{PORT}/#token={TOKEN}")
    print("[hub] paste the same token into the Relay extension in each Chrome profile")
    web.run_app(make_app(), host=HOST, port=PORT, print=None)
