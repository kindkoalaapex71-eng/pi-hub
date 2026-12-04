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
from urllib.parse import urlsplit

from aiohttp import ClientSession, ClientTimeout, WSMsgType, web

import brains
import coding
import pctasks
import t3code
import factory_pc
import activity_pc
import ccusage_pc      # Claude Code usage from the PC's own logs (hub/ccusage_pc.py)
import ccsessions_pc   # Claude Code sessions board, read only (hub/ccsessions_pc.py)
import nightjobs       # the night jobs list and last run (hub/nightjobs.py)
import apianything_pc  # api-anything bridge for the Pi's Any site app (hub/apianything_pc.py)
import cocolink_pc    # PC control: the Pi's signed requests to CocoClicky, and the saved Windows PIN (hub/cocolink_pc.py)
import connects_pc    # pages connected from Chrome's Coco bubble, and saved sign-ins (hub/connects_pc.py)
import learn_pc        # LearnHarness, one tutor per realm, started on demand (hub/learn_pc.py)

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
# Relay robustness (extension 0.4.1). Every send attempt carries a request id ("req") to the extension and into its
# watch; a reply that belongs to an older or cancelled request is dropped, never attached to a newer question.
# A watch that fails (tab closed, no finished reply) is held for HOLD_SECONDS so Hari can pick Retry, Skip or Cancel;
# consumers (flows, factory) just keep seeing "waiting" until he picks, or until the hold runs out and the original
# failure goes through. 0 turns holding off. A send whose delivery is uncertain (typed, submit not confirmed, or the
# extension never answered) is never sent again by itself: it's marked "uncertain" and only Hari can resend it.
HOLD_SECONDS = float(os.environ.get("HUB_HOLD_SECONDS", "600"))
RELAY_SAFE_MIN = (0, 4, 1)
CHOICES = ("retry", "skip", "cancel", "sent", "wait")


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
cancelled_reqs = {}   # request id -> when it was cancelled/superseded; late results for these are dropped


class HubError(Exception):
    pass


class UncertainError(HubError):
    """A send that may or may not have gone into the tab (the extension never answered in time)."""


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
    except (pctasks.TaskError, brains.BrainError, coding.CodeError, t3code.T3Error, factory_pc.FactoryError, GroupError) as e:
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
                fut = waiting.pop(data.get("id"), None)          # a result nobody waits for any more (timed out) is dropped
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
    req = extra.get("req")
    if action == "send" and req:
        extra.setdefault("deadline", int((time.time() + COMMAND_TIMEOUT) * 1000))   # the extension won't type it after this
    await conn["ws"].send_json({"type": "cmd", "id": cmd_id, "action": action, **extra})
    try:
        result = await asyncio.wait_for(fut, COMMAND_TIMEOUT)
    except asyncio.TimeoutError:
        waiting.pop(cmd_id, None)
        if action == "send":
            if req:
                await cancel_req(req, profile)
            raise UncertainError(f"{target} did not answer within {COMMAND_TIMEOUT}s, so it may or may not have been typed. Check the tab.")
        raise HubError(f"{target} did not answer within {COMMAND_TIMEOUT}s")
    if req and result.get("req") not in (None, req):
        raise HubError(f"{target} answered an older request; that answer was dropped")
    if not result.get("ok"):
        raise HubError(result.get("error") or "unknown error from the tab")
    return result


def new_req():
    return uuid.uuid4().hex[:12]


async def cancel_req(req, profile=None):
    """Mark a request id dead: its late results are dropped here, and the extension refuses to type it if it hasn't yet."""
    if not req:
        return
    cancelled_reqs[req] = time.time()
    while len(cancelled_reqs) > 500:
        cancelled_reqs.pop(next(iter(cancelled_reqs)))
    for name, conn in list(profiles.items()):
        if (profile and name != profile) or not can_read(conn, RELAY_SAFE_MIN):
            continue                                   # older extensions don't know "cancel"
        try:
            await conn["ws"].send_json({"type": "cancel", "req": req})
        except Exception:
            pass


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
    return (await current_turn(target))[0]


async def current_turn(target):
    """(newest reply text, how many replies the tab shows or None if the extension doesn't say)."""
    try:
        r = await command(target, "grab")
    except HubError:
        return "", None
    return r.get("text") or "", r.get("count") if isinstance(r.get("count"), int) else None


def start_watch(target, baseline, relay_id=None, project="", req=None, text=None, submit=True, delivery="sent", base_count=None):
    wid = uuid.uuid4().hex[:8]
    watches[wid] = {"id": wid, "target": target, "relay_id": relay_id, "project": project, "status": "waiting",
                    "reply": "", "error": "", "started": time.time(), "finished": None, "_baseline": baseline,
                    "req": req or new_req(), "attempt": 1, "delivery": delivery, "needs": None, "problem": "", "choices": [],
                    "_text": text, "_submit": submit, "_seen": [baseline] if baseline else [], "_base_count": base_count, "_busy_seen": False}
    if delivery == "uncertain":
        hold(watches[wid], "uncertain", "It was typed but Chrome couldn't confirm it was sent. Check the tab before sending again.")
    while len(watches) > WATCH_KEEP:
        watches.pop(next(iter(watches)))
    asyncio.get_running_loop().create_task(run_watch(wid))
    return watches[wid]


def watch_choices(w):
    if w.get("needs") == "uncertain":
        return ["sent", "retry", "skip", "cancel"] if w.get("_text") is not None else ["sent", "skip", "cancel"]
    if w.get("needs") == "choice":
        return ["retry", "skip", "cancel"] if w.get("_text") is not None else ["wait", "skip", "cancel"]
    return []


def hold(w, needs, problem):
    """Ask Hari: the watch stays 'waiting' for consumers, with what went wrong and what he can pick."""
    w.update(needs=needs, problem=problem, held_at=time.time())
    w["choices"] = watch_choices(w)


def fail_or_hold(w, status, error):
    if HOLD_SECONDS > 0:
        hold(w, "choice" if w.get("needs") != "uncertain" else "uncertain", error)
        w["_failed_as"] = status
        asyncio.get_running_loop().create_task(hold_expiry(w["id"], w["req"]))
    else:
        w.update(status=status, error=error, finished=time.time(), needs=None, choices=[])


async def hold_expiry(wid, req):
    """Nobody picked within HOLD_SECONDS: the original failure goes through, so nothing waits forever."""
    end = time.monotonic() + HOLD_SECONDS
    while time.monotonic() < end:
        await asyncio.sleep(min(WATCH_INTERVAL, max(0.01, end - time.monotonic())))
        w = watches.get(wid)
        if not w or w["status"] != "waiting" or w["req"] != req or not w.get("needs"):
            return
    w = watches.get(wid)
    if w and w["status"] == "waiting" and w["req"] == req and w.get("needs"):
        w.update(status=w.pop("_failed_as", "timeout"), error=w["problem"] + " (no choice was made in time)", finished=time.time(), choices=[])


async def run_watch(wid):
    """Wait for a new reply in the watched tab to finish: not busy, different from before, and unchanged across two checks.
    The loop belongs to one request id: once a watch is retried, skipped or cancelled, whatever this loop reads is dropped."""
    w = watches.get(wid)
    if not w:
        return
    req = w["req"]
    alive = lambda: watches.get(wid) is w and w["status"] == "waiting" and w["req"] == req   # noqa: E731
    last = None
    deadline = time.monotonic() + WATCH_TIMEOUT
    while time.monotonic() < deadline:
        await asyncio.sleep(WATCH_INTERVAL)
        if not alive() or w.get("needs") == "choice":
            return  # dismissed, retried, skipped, cancelled or waiting on Hari
        try:
            res = await command(w["target"], "grab", req=req)
        except HubError as e:
            if not alive():
                return
            # A reply box that doesn't exist yet is normal right after sending; a closed tab or profile is not.
            if "not open" in str(e) or "not connected" in str(e) or "No tab is registered" in str(e):
                fail_or_hold(w, "error", str(e))
                return
            continue
        if not alive() or req in cancelled_reqs:
            return  # a late answer for an old request: never attached to the newer question
        text = res.get("text", "")
        if res.get("busy"):
            w["_busy_seen"] = True                # the chat started writing after this request: a new turn is coming
        # A new turn is told apart by position, not by text: more replies than before this request, or the chat was seen
        # writing since. Then even a word-for-word repeat of an earlier answer ("OK") is this request's reply. Only when the
        # extension gives neither signal does it fall back to "different text from before".
        count, base = res.get("count"), w.get("_base_count")
        new_turn = (isinstance(count, int) and isinstance(base, int) and count > base) or w["_busy_seen"]
        if not res.get("busy") and text and text == last and (new_turn or (text != w["_baseline"] and text not in w["_seen"])):
            w.update(status="done", reply=text, finished=time.time(), needs=None, choices=[], problem="")
            if w.get("delivery") == "uncertain":
                w["delivery"] = "sent"            # a new reply came back, so it did go
            write_log({"kind": "reply", "watch": wid, "relay": w["relay_id"], "req": req, "from": w["target"], "project": w["project"],
                       "text": text, "at": w["finished"]})
            return
        last = text
    if alive():
        fail_or_hold(w, "timeout", f"no finished reply within {int(WATCH_TIMEOUT)}s")


def public_watch(w):
    return {k: v for k, v in w.items() if not k.startswith("_")}


async def send_one(target, text, submit, req):
    """One send attempt. Returns (submitted, delivery): delivery is 'sent', or 'uncertain' when the text went in but
    Chrome couldn't confirm the message left the box. Raises UncertainError when the extension never answered,
    HubError when it plainly wasn't typed (safe to try again)."""
    r = await command(target, "send", text=text, submit=submit, req=req)
    confirmed = r.get("confirmed")
    return r.get("submitted"), ("uncertain" if submit and confirmed is False else "sent")


async def deliver(item):
    """Send to every destination. One failing destination doesn't stop the others. Nothing is ever re-sent here."""
    results = []
    for target in item["to"]:
        req, text, watching = new_req(), (item.get("texts") or {}).get(target, item["text"]), item.get("watch", True) and item["submit"]
        baseline, base_count = "", None
        try:
            baseline, base_count = await current_turn(target) if item.get("watch", True) else ("", None)
            submitted, delivery = await send_one(target, text, item["submit"], req)
            res = {"to": target, "ok": True, "submitted": submitted, "req": req, "delivery": delivery}
        except UncertainError as e:
            res = {"to": target, "ok": bool(watching), "req": req, "delivery": "uncertain", "error": str(e)}
            delivery = "uncertain"
        except HubError as e:
            res = {"to": target, "ok": False, "req": req, "delivery": "failed", "error": str(e)}
        if res["ok"] and watching:
            res["watch"] = start_watch(target, baseline, item["id"], item.get("project", ""), req, text, item["submit"], delivery, base_count)["id"]
        results.append(res)
    entry = {**item, "sent_at": time.time(), "results": results}
    write_log(entry)
    if not any(r["ok"] for r in results):
        if any(r.get("delivery") == "uncertain" for r in results):
            pending.pop(item["id"], None)       # may already be in the tab: no blind second Send from the same item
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
        base_count = now.get("count") if isinstance(now.get("count"), int) and not now.get("busy") else None
    except HubError as e:
        if "not open" in str(e) or "not connected" in str(e) or "No tab is registered" in str(e):
            raise
        baseline, base_count = "", None
    return web.json_response(public_watch(start_watch(target, baseline, None, body.get("project", ""), base_count=base_count)))


async def api_watch_dismiss(request):
    w = watches.pop(request.match_info["id"], None)
    if w and w["status"] == "waiting":
        w["status"] = "dismissed"
        await cancel_req(w.get("req"), w["target"].split("/", 1)[0])
    return web.json_response({"status": "dismissed"})


async def api_watch_choose(request):
    """Hari's pick for a held or uncertain watch: retry, skip (this teammate), cancel (the whole relay), sent, wait."""
    w = watches.get(request.match_info["id"])
    body = await request.json() if request.can_read_body else {}
    choice = str(body.get("choice") or request.match_info.get("choice") or "")
    if not w:
        raise HubError("That reply isn't being watched any more")
    if choice not in CHOICES or choice not in watch_choices(w) or w["status"] != "waiting":
        raise HubError(f"{choice or 'That'} isn't one of the choices for this reply right now")
    profile = w["target"].split("/", 1)[0]
    if choice == "sent" and "_failed_as" not in w:   # Hari checked the tab: it did go. Keep waiting for its reply.
        w.update(needs=None, problem="", choices=[], delivery="sent (checked)")
        return web.json_response(public_watch(w))
    if choice in ("skip", "cancel"):
        group = [x for x in watches.values() if x["status"] == "waiting" and (x is w or (choice == "cancel" and w["relay_id"] and x["relay_id"] == w["relay_id"]))]
        for x in group:
            x.update(status="error", error="Skipped by Hari" if choice == "skip" else "Cancelled by Hari", resolution=choice,
                     finished=time.time(), needs=None, choices=[])
            await cancel_req(x.get("req"), x["target"].split("/", 1)[0])
        if choice == "cancel" and w["relay_id"]:
            pending.pop(w["relay_id"], None)
        write_log({"kind": "choice", "choice": choice, "watch": w["id"], "relay": w["relay_id"], "watches": [x["id"] for x in group], "at": time.time()})
        return web.json_response({**public_watch(w), "affected": [x["id"] for x in group]})
    # retry / wait (or "sent" after the watch already gave up): a fresh request id, so anything the old attempt still reads is dropped
    if w.get("delivery") == "uncertain" and choice == "retry" and body.get("sure") is not True:
        raise HubError("It may already be in that tab. Look first; send it again only if it isn't there.")
    try:
        now = await command(w["target"], "grab")
    except HubError as e:
        if "not open" in str(e) or "not connected" in str(e) or "No tab is registered" in str(e):
            w.update(problem=str(e))
            raise
        now = {"text": "", "busy": False}
    if now.get("busy") and choice == "retry":
        raise HubError("That chat is still writing. Wait for it to finish, or pick Skip.")
    old, req = w["req"], new_req()
    await cancel_req(old, profile)
    if choice == "retry" and now.get("text") and now["text"] not in w["_seen"]:
        w["_seen"].append(now["text"])          # whatever the old attempt produced is never this attempt's reply
    delivery = "sent (checked)" if choice == "sent" else w.get("delivery")
    if choice == "retry":
        try:
            _, delivery = await send_one(w["target"], w["_text"], w.get("_submit", True), req)
        except UncertainError as e:
            delivery = "uncertain"
            w.update(problem=str(e))
        except HubError as e:
            w.update(problem=str(e))
            raise
    if choice == "retry":
        w["_baseline"] = now.get("text") or ""
        w["_base_count"] = now.get("count") if isinstance(now.get("count"), int) else None
        w["_busy_seen"] = False               # only writing seen after the resend counts as a new turn
    w.update(req=req, attempt=w.get("attempt", 1) + (choice == "retry"), delivery=delivery,
             needs=None, problem="", choices=[], started=time.time())
    w.pop("_failed_as", None)
    if delivery == "uncertain":
        hold(w, "uncertain", "It was typed again but Chrome couldn't confirm it was sent. Check the tab.")
    write_log({"kind": "choice", "choice": choice, "watch": w["id"], "relay": w["relay_id"], "req": req, "replaces": old, "at": time.time()})
    asyncio.get_running_loop().create_task(run_watch(w["id"]))
    return web.json_response(public_watch(w))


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
        if res["signed_out"] and await sign_back_in(name, str(body["url"])):     # 0.5.0: a saved sign-in got it back
            try:
                again = await profile_command(name, "read", url=str(body["url"]), tab_mode=bool(body.get("tab_mode")))
                res = {**{k: v for k, v in again.items() if k not in ("ok", "id", "type")}, "profile": name, "signed_back_in": True}
                res["signed_out"] = signed_out(res)
            except HubError:
                pass
        if not res["signed_out"]:
            return web.json_response(res)
        last = res
    return web.json_response(last)


SIGNIN_MIN = (0, 5, 0)
SIGNIN_WAIT = 600                 # one try per site every 10 minutes, so a wrong password can't lock the account
signin_tried = {}


async def sign_back_in(profile, url):
    """A page came back signed out. If you saved a sign-in, ask Chrome to open it and let the saved sign-in run."""
    host = (urlsplit(url).hostname or "").lower()
    if not host or not connects_pc.signins.hosts() or not can_read(profiles.get(profile) or {}, SIGNIN_MIN):
        return False
    if time.time() - signin_tried.get((profile, host), 0) < SIGNIN_WAIT:
        return False
    signin_tried[(profile, host)] = time.time()
    try:
        conn = profiles[profile]
        cmd_id = uuid.uuid4().hex                              # its own longer wait: signing in takes a while
        fut = asyncio.get_running_loop().create_future()
        waiting[cmd_id] = fut
        await conn["ws"].send_json({"type": "cmd", "id": cmd_id, "action": "signin_refresh", "url": url})
        res = await asyncio.wait_for(fut, 40)
    except (KeyError, asyncio.TimeoutError, ConnectionError):
        waiting.pop(locals().get("cmd_id"), None)
        return False
    ok = bool(res.get("ok") and res.get("signed_in"))
    write_log({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "event": "sign_back_in", "profile": profile, "host": host, "ok": ok})
    return ok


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


# ---------------- task tab groups (extension 0.4.0) ----------------
# The Pi asks for the pages a task needs to be opened in one named, coloured tab group in a Chrome profile.
# Chrome only opens and arranges them: nothing is typed, clicked or sent in those tabs. Same token as every /api/ route.

GROUP_MIN = (0, 4, 0)
GROUP_MAX = 12
GROUP_PREFIX = "PiHub · "
GROUP_COLORS = ("grey", "blue", "red", "yellow", "green", "pink", "purple", "cyan", "orange")


class GroupError(Exception):
    pass


def group_url(raw):
    """An http(s) address, or GroupError. file:, chrome:, javascript:, data: and the like are refused."""
    from urllib.parse import urlsplit
    text = str(raw or "").strip()
    try:
        u = urlsplit(text)
    except ValueError:
        raise GroupError("That isn't a web address")
    if u.scheme.lower() not in ("http", "https") or not u.hostname:
        raise GroupError(f"Only http and https pages can be opened (not {u.scheme or 'that'}:)")
    if u.username or u.password:
        raise GroupError("Addresses with a sign-in inside them aren't opened")
    return text


def group_items(urls):
    """(items for the extension, refused). Items are an address, or {url, name} for a chat tab to register as name."""
    items, refused = [], []
    for it in urls if isinstance(urls, list) else []:
        raw = it.get("url") if isinstance(it, dict) else it
        name = str(it.get("name") or "").strip()[:60] if isinstance(it, dict) else ""
        try:
            if "/" in name:
                raise GroupError("A chat name can't contain a /")
            url = group_url(raw)
        except GroupError as e:
            refused.append({"url": str(raw or "")[:200], "why": str(e)})
            continue
        items.append({"url": url, "name": name} if name else url)
    if not items:
        raise GroupError("None of those pages can be opened: " + refused[0]["why"] if refused else "There are no pages to open")
    return items[:GROUP_MAX], refused, len(items) > GROUP_MAX


def group_title(title):
    t = " ".join(str(title or "").split())
    return GROUP_PREFIX + ((t[len(GROUP_PREFIX):].strip() if t.startswith(GROUP_PREFIX) else t)[:60] or "Task")


def group_profiles(wanted=""):
    names = [n for n, c in profiles.items() if can_read(c, GROUP_MIN) and (not wanted or n == wanted)]
    if not names:
        if wanted and wanted not in profiles:
            raise HubError(f'Chrome profile "{wanted}" is not connected to the hub')
        if profiles:
            raise HubError("Reload the Research Hub Relay extension in Chrome (chrome://extensions, the round arrow) so it can open tab groups")
        raise HubError("Chrome isn't connected to the hub. Open Chrome on the PC.")
    return names


def _clean_result(res):
    return {k: v for k, v in res.items() if k not in ("type", "id", "ok")}


async def api_group_open(request):
    body = await request.json()
    name = group_profiles(str(body.get("profile") or ""))[0]
    items, refused, cut = group_items(body.get("urls"))
    color = body.get("color") if body.get("color") in GROUP_COLORS else "blue"
    res = await profile_command(name, "open_group", title=group_title(body.get("title")), color=color, urls=items, focus=bool(body.get("focus")))
    out = _clean_result(res)
    out["refused"] = refused + list(out.get("refused") or [])
    out["profile"], out["cut"] = name, cut
    write_log({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "event": "open_group", "profile": name, "title": out.get("title"), "tabs": len(items)})
    return web.json_response(out)


async def api_group_close(request):
    body = await request.json()
    mode = "collapse" if body.get("mode") == "collapse" else "close"
    done = []
    for name in group_profiles(str(body.get("profile") or "")):
        try:
            done.append({**_clean_result(await profile_command(name, "close_group", title=group_title(body.get("title")), mode=mode)), "profile": name})
        except HubError as e:
            done.append({"profile": name, "error": str(e)})
    write_log({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "event": "close_group", "title": group_title(body.get("title")), "mode": mode})
    return web.json_response({"done": done, "mode": mode})


async def api_groups(request):
    found = []
    try:
        names = group_profiles(request.query.get("profile", ""))
    except HubError:
        return web.json_response({"groups": []})
    for name in names:
        try:
            found += [{**g, "profile": name} for g in (await profile_command(name, "list_groups")).get("groups", [])]
        except HubError:
            pass
    return web.json_response({"groups": found})


# ---------------- tab tools (extension 0.4.1): rules, sessions, sleep, lock, spotlight ----------------
# The Pi decides (its rules, its saved sessions); Chrome only lists, groups, discards ("sleeps"), locks and focuses
# http(s) tabs. Only a tab's title and address come back. Nothing is typed, clicked or sent into any tab.

TABS_MIN = (0, 4, 1)


def tab_profiles(wanted=""):
    names = [n for n, c in profiles.items() if can_read(c, TABS_MIN) and (not wanted or n == wanted)]
    if not names:
        if wanted and wanted not in profiles:
            raise HubError(f'Chrome profile "{wanted}" is not connected to the hub')
        if profiles:
            raise HubError("Reload the Research Hub Relay extension in Chrome (chrome://extensions, the round arrow) to get version 0.4.1")
        raise HubError("Chrome isn't connected to the hub. Open Chrome on the PC.")
    return names


async def api_tabs_list(request):
    found = []
    for name in tab_profiles(request.query.get("profile", "")):
        try:
            found += [{**t, "profile": name} for t in (await profile_command(name, "list_tabs")).get("tabs", [])
                      if re.match(r"^https?://", str(t.get("url") or ""))]
        except HubError:
            pass
    return web.json_response({"tabs": found})


def _tab_id(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        raise GroupError("Pick a tab")


async def api_tabs_focus(request):
    body = await request.json()
    name = tab_profiles(str(body.get("profile") or ""))[0]
    return web.json_response({**_clean_result(await profile_command(name, "focus_tab", tabId=_tab_id(body.get("tabId")))), "profile": name})


async def api_tabs_group(request):
    body = await request.json()
    name = tab_profiles(str(body.get("profile") or ""))[0]
    groups = []
    for g in (body.get("groups") or [])[:20]:
        ids = [_tab_id(x) for x in (g.get("tabIds") or [])][:100]
        if ids:
            groups.append({"title": group_title(g.get("title")), "color": g.get("color") if g.get("color") in GROUP_COLORS else "blue", "tabIds": ids})
    if not groups:
        raise GroupError("There are no tabs to group")
    out = _clean_result(await profile_command(name, "group_tabs", groups=groups))
    write_log({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "event": "group_tabs", "profile": name, "groups": [g["title"] for g in groups]})
    return web.json_response({**out, "profile": name})


async def _each_profile(request, action, extra):
    body = await request.json()
    done = []
    for name in tab_profiles(str(body.get("profile") or "")):
        try:
            done.append({**_clean_result(await profile_command(name, action, title=group_title(body.get("title")), **extra(body))), "profile": name})
        except HubError as e:
            done.append({"profile": name, "error": str(e)})
    return done


async def api_group_sleep(request):
    return web.json_response({"done": await _each_profile(request, "sleep_group", lambda b: {})})


async def api_group_lock(request):
    return web.json_response({"done": await _each_profile(request, "lock_group", lambda b: {"locked": b.get("locked") is not False})})


async def api_group_pages(request):
    pages = []
    for name in tab_profiles(request.query.get("profile", "")):
        try:
            pages += [p for p in (await profile_command(name, "group_pages", title=group_title(request.query.get("title")))).get("pages", [])
                      if re.match(r"^https?://", str(p.get("url") or ""))]
        except HubError:
            pass
    return web.json_response({"title": group_title(request.query.get("title")), "pages": pages[:GROUP_MAX]})


def github_page(remote):
    m = re.match(r"^(?:https?://(?:[^@/]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100}?)(?:\.git)?/?$", (remote or "").strip())
    return f"https://github.com/{m.group(1)}/{m.group(2)}" if m else ""


def preview_urls(name):
    """Local previews you listed for a repo in repos.json: {"previews": {"site": ["http://localhost:5173"]}}. Only this PC's own addresses."""
    out = []
    for u in ((coding.config().get("previews") or {}).get(name) or [])[:4]:
        try:
            u = group_url(u)
        except GroupError:
            continue
        from urllib.parse import urlsplit
        if urlsplit(u).hostname in ("localhost", "127.0.0.1"):
            out.append(u)
    return out


async def api_repo_links(request):
    """The pages a repo's work needs: its GitHub page (when its remote is on GitHub) and the previews you configured."""
    name = request.query.get("name", "")
    path = coding.repo_path(name)
    remote = await coding.git(path, "remote", "get-url", "origin")
    return web.json_response({"github": github_page(remote), "previews": preview_urls(name)})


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
        *connects_pc.ROUTES, *cocolink_pc.ROUTES,
        web.get("/ws", ws_handler),
        web.get("/api/state", api_state),
        web.get("/api/grab", api_grab),
        web.post("/api/send", api_send),
        web.post("/api/relay", api_relay),
        web.post("/api/pending/{id}/confirm", api_confirm),
        web.post("/api/pending/{id}/cancel", api_cancel),
        web.post("/api/watch", api_watch),
        web.post("/api/watches/{id}/dismiss", api_watch_dismiss),
        web.post("/api/watches/{id}/choose", api_watch_choose),
        web.get("/api/brains", api_brains),
        web.post("/api/brains/ask", api_brain_ask), web.get("/api/brains/usage", api_brain_usage), web.get("/api/github/repo", api_github_repo),
        web.post("/api/tabs/connect", api_tab_connect),
        web.post("/api/tabs/disconnect", api_tab_disconnect),
        web.post("/api/read", api_read), web.post("/api/canvas-submit", api_canvas_submit),
        web.post("/api/open", api_open),
        web.get("/api/school-tabs", api_school_tabs),
        web.post("/api/groups/open", api_group_open), web.post("/api/groups/close", api_group_close),
        web.get("/api/groups", api_groups), web.get("/api/repo-links", api_repo_links),
        web.get("/api/tabs/list", api_tabs_list), web.post("/api/tabs/focus", api_tabs_focus), web.post("/api/tabs/group", api_tabs_group),
        web.post("/api/groups/sleep", api_group_sleep), web.post("/api/groups/lock", api_group_lock), web.get("/api/groups/pages", api_group_pages),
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
        *factory_pc.routes(),                    # Factory worktrees (hub/factory_pc.py)
        *ccusage_pc.routes(),                    # GET /api/claude-usage
        *ccsessions_pc.routes(),                 # GET /api/claude-sessions (read only, metadata only)
        *nightjobs.routes(),                     # GET /api/night-jobs (read only)
        *apianything_pc.routes(),                # /api/aa/*: ticked, read-only api-anything calls
        *learn_pc.routes(),                      # /api/learn/*: start, status, stop
        web.post("/api/tasks/{id}/run", api_task_run),
        web.get("/api/task-runs", api_task_runs),
        web.get("/api/task-runs/{id}/screenshot", api_task_shot),
    ])
    learn_pc.setup(app)                          # stops the tutors it started when the hub closes
    connects_pc.setup(app, TOKEN)                # saved sign-ins on 127.0.0.1:8795 only (hub/connects_pc.py)
    activity_pc.setup(app)                       # the activity sensor, OFF until Hari turns it on (hub/activity_pc.py)
    return app


if __name__ == "__main__":
    print(f"[hub] control page: http://{HOST}:{PORT}/#token={TOKEN}")
    print("[hub] paste the same token into the Relay extension in each Chrome profile")
    web.run_app(make_app(), host=HOST, port=PORT, print=None)
