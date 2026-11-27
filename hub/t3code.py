# Research Hub - T3 Code: see and steer the coding threads in T3 Code on this PC.
#
# It uses T3 Code's own connection: you create a one-time pairing link in T3 Code (Settings > Authorized clients >
# Create link), paste it once, and the hub swaps it for an access token that can read threads and send messages.
# You can cut it off any time in T3 Code under Authorized clients. The token is kept in t3code.json next to this file
# (never in git, never sent to the Pi). Nothing is sent to a thread unless you press Send on the touchscreen.

import datetime
import json
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import ClientSession, ClientTimeout

HERE = Path(__file__).parent
STORE = HERE / "t3code.json"
RUNTIME = Path.home() / ".t3" / "userdata" / "server-runtime.json"      # T3 Code writes its address here when it starts
SCOPES = "orchestration:read orchestration:operate"                    # read threads and send messages; no terminal, no settings
TEXT_CAP = 6000


class T3Error(Exception):
    pass


def _load():
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def base_url(saved=None):
    saved = saved if saved is not None else _load()
    if saved.get("base"):
        return saved["base"]
    try:
        return json.loads(RUNTIME.read_text(encoding="utf-8"))["origin"].rstrip("/")
    except (OSError, ValueError, KeyError):
        return "http://127.0.0.1:3773"


def _local(url):
    host = urlsplit(url).hostname or ""
    return host in ("127.0.0.1", "localhost", "::1")


def split_link(text):
    """A pairing link (…/pair#token=XYZ) or a bare token -> (base or None, token)."""
    text = str(text or "").strip()
    if "#token=" in text:
        link, token = text.split("#token=", 1)
        u = urlsplit(link)
        base = f"{u.scheme}://{u.netloc}" if u.scheme in ("http", "https") and u.netloc else None
        return base, token.split("&")[0].strip()
    if not text or " " in text or "/" in text:
        raise T3Error("Paste the pairing link from T3 Code. It looks like http://…/pair#token=…")
    return None, text


async def _call(method, path, *, token=None, form=None, body=None, query=None, base=None, timeout=20):
    url = (base or base_url()) + path
    headers = {"Authorization": "Bearer " + token} if token else {}
    try:
        async with ClientSession(timeout=ClientTimeout(total=timeout)) as http:
            async with http.request(method, url, headers=headers, data=form, json=body, params=query) as r:
                data = await r.json(content_type=None)
                if r.status == 401:
                    raise T3Error("T3 Code no longer accepts this connection. Pair again on the T3 Code page in Projects.")
                if r.status >= 400:
                    why = (data or {}).get("reason") or (data or {}).get("message") or (data or {}).get("_tag") if isinstance(data, dict) else ""
                    raise T3Error(f"T3 Code said no ({r.status}{': ' + str(why) if why else ''})")
                return data
    except T3Error:
        raise
    except Exception as e:
        raise T3Error(f"Can't reach T3 Code on this PC ({type(e).__name__}). Is it open?")


async def pair(text):
    base, token = split_link(text)
    base = base or base_url({})
    if not _local(base):
        raise T3Error("That link points somewhere other than this PC. Create the link in T3 Code on this PC.")
    got = await _exchange(base, token)
    if not isinstance(got, dict) or not got.get("access_token"):
        raise T3Error("T3 Code didn't hand back a token. Create a fresh link and try again.")
    STORE.write_text(json.dumps({"base": base, "token": got["access_token"], "scope": got.get("scope", ""),
                                 "expires": time.time() + float(got.get("expires_in") or 0), "paired": time.time()}), encoding="utf-8")
    return status()


async def _exchange(base, token):
    try:
        return await _swap(base, token)
    except T3Error as e:
        if "no longer accepts" in str(e):
            raise T3Error("That link didn't work. Each link works once and they run out, so create a fresh one in T3 Code and paste it.")
        raise


async def _swap(base, token):
    return await _call("POST", "/oauth/token", base=base, form={
        "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange", "subject_token": token,
        "subject_token_type": "urn:t3:params:oauth:token-type:environment-bootstrap",
        "requested_token_type": "urn:ietf:params:oauth:token-type:access_token", "scope": SCOPES, "client_label": "Pi Hub"})


def unpair():
    STORE.unlink(missing_ok=True)
    return status()


def status():
    s = _load()
    left = (s.get("expires") or 0) - time.time()
    return {"paired": bool(s.get("token")) and left > 0, "expired": bool(s.get("token")) and left <= 0, "days_left": round(left / 86400, 1) if s.get("token") else None,
            "scope": s.get("scope", ""), "base": base_url(s)}


def _token():
    s = _load()
    if not s.get("token"):
        raise T3Error("NOT_PAIRED")
    if (s.get("expires") or 0) <= time.time():
        raise T3Error("The connection to T3 Code ran out. Pair again on the T3 Code page in Projects.")
    return s["token"], s.get("base") or base_url(s)


def _when(iso):
    try:
        return datetime.datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        return None


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


async def shell():
    """Projects and their open threads, newest first."""
    token, base = _token()
    d = await _call("GET", "/api/orchestration/shell", token=token, base=base)
    projects = [{"id": p["id"], "title": p.get("title") or "", "root": p.get("workspaceRoot") or ""} for p in d.get("projects", [])]
    names = {p["id"]: p["title"] for p in projects}
    threads = []
    for t in d.get("threads", []):
        if t.get("archivedAt"):
            continue
        turn = t.get("latestTurn") or {}
        threads.append({"id": t["id"], "project": t.get("projectId"), "project_title": names.get(t.get("projectId"), ""), "title": t.get("title") or "Untitled",
                        "state": turn.get("state") or "idle", "updated": _when(t.get("updatedAt")), "mode": t.get("runtimeMode"), "branch": t.get("branch")})
    threads.sort(key=lambda t: -(t["updated"] or 0))
    return {"projects": projects, "threads": threads[:80]}


async def _raw_shell(token, base):
    return await _call("GET", "/api/orchestration/shell", token=token, base=base)


async def thread(thread_id, turns=4):
    """The last few turns of one thread: who said what."""
    token, base = _token()
    d = await _call("GET", f"/api/orchestration/threads/{thread_id}", token=token, base=base, query={"turnLimit": str(int(turns))})
    t = d.get("thread") or {}
    msgs = [{"role": m.get("role"), "text": (m.get("text") or "")[-TEXT_CAP:], "streaming": bool(m.get("streaming")), "at": _when(m.get("createdAt"))}
            for m in t.get("messages", []) if m.get("role") in ("user", "assistant") and (m.get("text") or "").strip()]
    turn = t.get("latestTurn") or {}
    return {"id": t.get("id"), "title": t.get("title"), "state": turn.get("state") or "idle", "turn": turn.get("turnId"), "mode": t.get("runtimeMode"), "messages": msgs[-14:]}


async def send(thread_id, text):
    """Type a message into an existing thread. T3 Code runs it with that thread's own model and permission mode."""
    text = str(text or "").strip()
    if not text:
        raise T3Error("Type what you want it to do first")
    token, base = _token()
    me = next((t for t in (await _raw_shell(token, base)).get("threads", []) if t["id"] == thread_id), None)
    if not me:
        raise T3Error("That thread isn't in T3 Code any more")
    if (me.get("latestTurn") or {}).get("state") == "running":
        raise T3Error("That thread is still working. Wait for it to finish, or stop it first.")
    await _call("POST", "/api/orchestration/dispatch", token=token, base=base, timeout=30, body={
        "type": "thread.turn.start", "commandId": str(uuid.uuid4()), "threadId": thread_id,
        "message": {"messageId": str(uuid.uuid4()), "role": "user", "text": text[:20000], "attachments": []},
        "runtimeMode": me.get("runtimeMode") or "approval-required", "interactionMode": me.get("interactionMode") or "default", "createdAt": _now()})
    return {"sent": True, "thread": thread_id}


async def start(project_id, text):
    """A new thread in a project, started with your message. It copies the model and permission mode of that project's newest thread."""
    text = str(text or "").strip()
    if not text:
        raise T3Error("Type what you want it to do first")
    token, base = _token()
    raw = await _raw_shell(token, base)
    project = next((p for p in raw.get("projects", []) if p["id"] == project_id), None)
    if not project:
        raise T3Error("That project isn't in T3 Code any more")
    mine = sorted((t for t in raw.get("threads", []) if t.get("projectId") == project_id), key=lambda t: t.get("updatedAt") or "", reverse=True)
    model = (mine[0].get("modelSelection") if mine else None) or project.get("defaultModelSelection")
    if not model:
        raise T3Error("Start the first thread for this project in T3 Code itself, so it knows which model to use.")
    mode = (mine[0].get("runtimeMode") if mine else None) or "approval-required"
    tid, now = str(uuid.uuid4()), _now()
    await _call("POST", "/api/orchestration/dispatch", token=token, base=base, body={
        "type": "thread.create", "commandId": str(uuid.uuid4()), "threadId": tid, "projectId": project_id, "title": " ".join(text.split())[:60] or "From Pi Hub",
        "modelSelection": model, "runtimeMode": mode, "interactionMode": "default", "branch": None, "worktreePath": None, "createdAt": now})
    await _call("POST", "/api/orchestration/dispatch", token=token, base=base, timeout=30, body={
        "type": "thread.turn.start", "commandId": str(uuid.uuid4()), "threadId": tid,
        "message": {"messageId": str(uuid.uuid4()), "role": "user", "text": text[:20000], "attachments": []},
        "runtimeMode": mode, "interactionMode": "default", "createdAt": _now()})
    return {"sent": True, "thread": tid}


async def stop(thread_id):
    token, base = _token()
    await _call("POST", "/api/orchestration/dispatch", token=token, base=base, body={
        "type": "thread.turn.interrupt", "commandId": str(uuid.uuid4()), "threadId": thread_id, "createdAt": _now()})
    return {"stopped": True}
