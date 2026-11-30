# api-anything bridge on the PC hub (the "Any site" app on the Pi).
#
# api-anything (github.com/goodnight000/api-anything, MIT) turns a website's own data requests into
# operations. Its local server ("api-anything serve", started by hub\start_apianything.cmd) listens on
# 127.0.0.1:8787 and wants a bearer token kept in ~/.api-anything/serve-token. The hub reads that token
# and adds it itself: the Pi only ever talks to the hub with the hub's own token and never sees it.
#
# Routes (all behind the hub token, like every /api/ route):
#   GET  /api/aa/status                  {ok, up, version}
#   GET  /api/aa/sites[?fresh=1]         {ok, sites: [{name, description, ops: [{name, summary, args, write, allowed}]}]}
#   POST /api/aa/allow  {site, op, on}   tick or untick one op; {ok, allowed: {site: [ops]}}
#   POST /api/aa/call   {site, op, args, fields?}   only ticked, read-only ops; a tidied result (see shape())
#   POST /api/aa/revert {site, op}       undoes that op's last self-repair (runs "api-anything revert")
#
# Read-only, three ways: the hub only ever calls POST /v1/call (reads; /v1/write is never used), the
# start script runs serve without --allow-writes, and an op the server's own site list marks as a write
# ("write": true) can't be ticked or called. If that list can't be had, ops whose names start with a
# changing verb (post, send, delete, buy...) are refused by name.
# The ticked list lives in hub/apianything_allow.json.

import asyncio
import json
import os
import re
import shutil
import time
from pathlib import Path

from aiohttp import ClientConnectionError, ClientSession, ClientTimeout, web

HERE = Path(__file__).parent
BASE = os.environ.get("API_ANYTHING_URL", "http://127.0.0.1:8787")   # tests point this at a stand-in
ALLOW_FILE = HERE / "apianything_allow.json"
TOKEN_FILE = Path(os.environ.get("API_ANYTHING_HOME") or Path.home() / ".api-anything") / "serve-token"
CLI_JS = HERE / "apianything" / "node_modules" / "api-anything" / "dist" / "cli.js"
START = r"hub\start_apianything.cmd"
DOWN = f"Start api-anything on the PC: {START}"
CATALOG_SECONDS = 600
CALL_TIMEOUT = 60            # one request to serve; a call still running after ~25 s answers "pending"
CALL_BUDGET = 110            # how long one call may take in total, pending polls included
MAX_FIELDS = 30
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
# Used only when the server's site list can't say whether an op writes.
WRITE_WORDS = ("post", "create", "add", "delete", "remove", "update", "edit", "set", "send", "submit", "reply",
               "comment", "like", "unlike", "follow", "unfollow", "vote", "buy", "order", "book", "reserve", "cancel",
               "pay", "checkout", "purchase", "upload", "share", "publish", "rate", "review", "subscribe", "join",
               "save", "write", "put", "patch", "mark", "move", "rename", "archive", "hold", "renew", "register",
               "place", "claim", "redeem", "apply", "invite", "block", "report", "transfer", "accept", "decline")

cache = {"at": 0.0, "sites": None}
site_ops = {}                # site -> (when fetched, {op name: op info}) from GET /v1/sites/{site}


class AAError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


# ---------------- the token, the ticked list ----------------

def _token():
    env = os.environ.get("API_ANYTHING_TOKEN")
    if env:
        return env.strip()
    try:
        token = Path(TOKEN_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        token = ""
    if not token:
        raise AAError(f"api-anything hasn't been started on this PC yet. {DOWN}", 503)
    return token


def load_allowed():
    try:
        raw = json.loads(Path(ALLOW_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    allowed = raw.get("allowed") if isinstance(raw, dict) else None
    if not isinstance(allowed, dict):
        return {}
    return {s: sorted({o for o in ops if isinstance(o, str)}) for s, ops in allowed.items()
            if isinstance(s, str) and isinstance(ops, list) and ops}


def save_allowed(allowed):
    path = Path(ALLOW_FILE)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"allowed": {s: sorted(set(o)) for s, o in sorted(allowed.items()) if o},
                               "note": "Sites and ops the Pi's Any site app may call. Ticked on the Pi."}, indent=2),
                   encoding="utf-8")
    os.replace(tmp, path)


def is_allowed(site, op):
    return op in load_allowed().get(site, [])


def _names(body):
    site, op = str(body.get("site") or "").strip(), str(body.get("op") or "").strip()
    if not NAME.match(site) or not NAME.match(op):
        raise AAError("Pick a site and one of its operations")
    return site, op


def looks_like_write(op):
    first = re.split(r"(?<=[a-z])(?=[A-Z])|[_\-.\s]", op.strip())[0].lower()
    return first in WRITE_WORDS


# ---------------- talking to api-anything serve ----------------

async def _serve(method, path, body=None, timeout=CALL_TIMEOUT):
    """(status, json or None) from the local server. Never puts the token anywhere but the header."""
    headers = {"Authorization": "Bearer " + _token()}
    try:
        async with ClientSession(timeout=ClientTimeout(total=timeout)) as s:
            async with s.request(method, BASE.rstrip("/") + path, json=body, headers=headers) as r:
                try:
                    data = await r.json(content_type=None)
                except (ValueError, UnicodeDecodeError):
                    data = None
    except asyncio.TimeoutError:
        raise AAError("api-anything on the PC didn't answer in time. Try again in a minute.", 504)
    except (ClientConnectionError, OSError):
        raise AAError(DOWN, 503)
    if r.status == 401:
        raise AAError(f"api-anything on the PC turned down the hub's key. Close it and run {START} again.", 502)
    if r.status == 403:
        raise AAError("api-anything on the PC refused the hub (it only answers 127.0.0.1).", 502)
    return r.status, data


async def health():
    try:
        async with ClientSession(timeout=ClientTimeout(total=5)) as s:
            async with s.get(BASE.rstrip("/") + "/v1/health") as r:
                data = await r.json(content_type=None)
                return {"ok": True, "up": bool(data.get("ok")), "version": str(data.get("version") or "")}
    except Exception:
        return {"ok": True, "up": False, "version": "", "error": DOWN}


def _arg_list(schema):
    schema = schema if isinstance(schema, dict) else {}
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    need = set(schema.get("required") or [])
    out = []
    for name, p in list(props.items())[:20]:
        p = p if isinstance(p, dict) else {}
        ex = (p.get("examples") or [None])[0] if isinstance(p.get("examples"), list) else None
        kind = p.get("type") if isinstance(p.get("type"), str) else "string"
        out.append({"name": str(name), "type": kind, "required": name in need,
                    "description": str(p.get("description") or "")[:160],
                    "example": "" if ex is None else str(ex)[:120],
                    "choices": [str(x) for x in p.get("enum") or []][:30]})
    return out


def _op_info(o):
    return {"name": str(o.get("name")), "summary": str(o.get("description") or "")[:240],
            "args": _arg_list(o.get("inputSchema")), "write": bool(o.get("write")) or o.get("readOnly") is False}


async def ops_for(site, fresh=False):
    """{op: info} for one site from GET /v1/sites/{site}, which says per op whether it writes. None if unknown."""
    got = site_ops.get(site)
    if got and not fresh and time.time() - got[0] < CATALOG_SECONDS:
        return got[1]
    status, data = await _serve("GET", f"/v1/sites/{site}")
    if status != 200 or not isinstance(data, dict) or not isinstance(data.get("operations"), list):
        return None
    ops = {str(o["name"]): _op_info(o) for o in data["operations"] if isinstance(o, dict) and o.get("name")}
    site_ops[site] = (time.time(), ops)
    return ops


async def catalog(fresh=False):
    """Every site and its read ops: the OpenAPI document's per-op paths, and the server's site list for any
    site the document left out (it holds at most 300 ops)."""
    if cache["sites"] is not None and not fresh and time.time() - cache["at"] < CATALOG_SECONDS:
        return cache["sites"]
    status, doc = await _serve("GET", "/openapi.json")
    if status != 200 or not isinstance(doc, dict):
        raise AAError("api-anything on the PC sent back a list the hub couldn't read", 502)
    sites = {}
    for path, item in (doc.get("paths") or {}).items():
        m = re.match(r"^/v1/call/([^/{}]+)/([^/{}]+)$", path)
        post = (item or {}).get("post") if isinstance(item, dict) else None
        if not m or not isinstance(post, dict):
            continue
        schema = (((post.get("requestBody") or {}).get("content") or {}).get("application/json") or {}).get("schema") or {}
        args = ((schema.get("properties") or {}).get("args")) or {}
        sites.setdefault(m.group(1), {})[m.group(2)] = {
            "name": m.group(2), "summary": str(post.get("description") or post.get("summary") or "").split(" Notes:")[0][:240],
            "args": _arg_list(args), "write": False}           # the document lists reads only
    status, listed = await _serve("GET", "/v1/sites")
    about = {}
    if status == 200 and isinstance(listed, list):
        about = {str(s.get("name")): s for s in listed if isinstance(s, dict) and s.get("name")}
    missing = [s for s in about if s not in sites and NAME.match(s)]
    for name, ops in zip(missing, await asyncio.gather(*(ops_for(s) for s in missing), return_exceptions=True)):
        if isinstance(ops, dict):
            sites[name] = ops
    out = [{"name": name, "description": str((about.get(name) or {}).get("description") or "")[:200],
            "ops": sorted(ops.values(), key=lambda o: o["name"])} for name, ops in sorted(sites.items())]
    cache.update(at=time.time(), sites=out)
    return out


async def check_read_only(site, op):
    """Raises unless op is a read. Uses the server's own word for it, else the op's name."""
    try:
        ops = await ops_for(site)
    except AAError as e:
        if e.status in (503, 504):
            raise
        ops = None
    if ops is not None:
        if op not in ops:
            raise AAError(f"api-anything doesn't have {op} on {site}")
        if ops[op]["write"]:
            raise AAError(f"{site} {op} changes things on the site. Any site only reads, so it can't be used here.")
    elif looks_like_write(op):
        raise AAError(f"{op} sounds like it changes something on {site}. Any site only reads, so it isn't allowed.")


# ---------------- results in plain words ----------------

def explain(site, op, cls, reason, r):
    if cls == "auth":
        return f"{site} wants you signed in. Sign in again on the PC: api-anything login {site} --window"
    if cls == "blocked":
        return f"{site} put up a bot check, so nothing came back. Open {site} once in Chrome on the PC, then try again later."
    if cls == "stale":
        return (f"The {site} reader broke again right after a repair, so it's paused for now and tries again by itself later. "
                f"To force it, on the PC: api-anything heal {site} {op}")
    if cls == "drift":
        return f"{site} changed and its reader couldn't repair itself. It needs teaching again on the PC (api-anything learn)."
    if cls == "rate":
        wait = r.get("retryAfterMs")
        mins = max(1, round(float(wait) / 60000)) if isinstance(wait, (int, float)) and wait > 0 else None
        return f"{site} asked for a break. Try again in {mins} min." if mins else f"{site} asked for a break. Try again in a few minutes."
    if cls == "input":
        return f"Check what you typed: {reason}" if reason else "Check what you typed."
    if cls in ("refused", "duplicate"):
        return f"api-anything wouldn't send that: {reason}" if reason else "api-anything wouldn't send that."
    if cls == "pending":
        return "Still working on the PC. Try again in a minute."
    return f"{site} didn't answer properly: {reason}" if reason else f"{site} didn't answer properly."


def shape(site, op, r):
    """The server's answer, tidied for the Pi: {ok, class, data, needs, healed, reason, tier, ms, at, truncated}."""
    r = r if isinstance(r, dict) else {}
    ok = bool(r.get("ok"))
    cls = str(r.get("class") or ("ok" if ok else "error"))
    reason = str(r.get("reason") or r.get("error") or "")[:400]
    if cls == "drift" and "stale" in reason.lower():
        cls = "stale"
    out = {"ok": ok, "class": cls, "site": site, "op": op, "data": r.get("data") if ok else None,
           "reason": reason, "tier": r.get("tier"), "ms": r.get("ms"), "at": time.time(),
           "truncated": bool(r.get("truncated") or r.get("hasMore"))}
    if r.get("healed"):
        heal = r.get("heal") if isinstance(r.get("heal"), dict) else {}
        out["healed"] = {"strategy": str(heal.get("strategy") or ""), "at": out["at"],
                         "changes": [str(c)[:200] for c in (heal.get("changes") or [])[:10]]}
    if not ok:
        out["needs"] = explain(site, op, cls, reason, r)
    return out


async def call(site, op, args=None, fields=None):
    if not is_allowed(site, op):
        raise AAError(f"{site} {op} isn't ticked. Tick it in Any site first.", 403)
    await check_read_only(site, op)
    args = args if isinstance(args, dict) else {}
    body = {"args": args}
    fields = [str(f).strip()[:200] for f in (fields or []) if str(f).strip()][:MAX_FIELDS]
    body["view"] = {"maxChars": 20000} | ({"fields": fields} if fields else {})
    deadline = time.monotonic() + CALL_BUDGET
    status, data = await _serve("POST", f"/v1/call/{site}/{op}", body)
    while (status == 200 and isinstance(data, dict) and data.get("class") == "pending" and data.get("job")
           and NAME.match(str(data["job"])) and time.monotonic() < deadline):
        status, data = await _serve("GET", f"/v1/jobs/{data['job']}")       # never sends the call again
    if status == 404:
        raise AAError(f"api-anything doesn't have {op} on {site}", 404)
    if status == 429 and isinstance(data, dict):
        return shape(site, op, data | {"class": "rate"})
    if status != 200 or not isinstance(data, dict):
        msg = (data or {}).get("error") if isinstance(data, dict) else ""
        return shape(site, op, {"ok": False, "class": "input" if status == 400 else "error",
                                "reason": str(msg or f"the PC's api-anything said {status}")})
    return shape(site, op, data)


# ---------------- undoing a self-repair ----------------

async def _cli(args, timeout=60):
    """(exit code, first JSON line or {}) from the api-anything CLI. Tests swap this out."""
    node = shutil.which("node")
    if not node:
        raise AAError("Node.js isn't installed on the PC. Install Node 22.13 or newer.", 503)
    if not CLI_JS.exists():
        raise AAError(f"api-anything isn't installed on the PC yet. Run {START} once.", 503)
    env = dict(os.environ, API_ANYTHING_LOCAL_ONLY="1")
    proc = await asyncio.create_subprocess_exec(node, str(CLI_JS), *args, stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.PIPE, stdin=asyncio.subprocess.DEVNULL, env=env)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        raise AAError("api-anything took too long to undo the repair", 504)
    for line in out.decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                return proc.returncode, json.loads(line)
            except ValueError:
                break
    return proc.returncode, {}


async def revert(site, op):
    if not is_allowed(site, op):
        raise AAError(f"{site} {op} isn't ticked in Any site", 403)
    code, out = await _cli(["revert", site, op])
    if code != 0 or not out.get("ok"):
        raise AAError(str(out.get("error") or "api-anything couldn't undo that repair")[:300])
    site_ops.pop(site, None)
    return {"ok": True, "site": site, "op": op,
            "message": f"Put {site} {op} back the way it was before the repair. The next call uses the old reader."}


# ---------------- routes ----------------

def _answer(fn):
    async def handler(request):
        try:
            body = {}
            if request.method == "POST":
                try:
                    body = await request.json()
                except (ValueError, UnicodeDecodeError):
                    body = {}
                body = body if isinstance(body, dict) else {}
            return web.json_response(await fn(request, body))
        except AAError as e:
            return web.json_response({"error": str(e)}, status=e.status)
    return handler


async def _status(request, body):
    return await health()


async def _sites(request, body):
    fresh = bool(request.query.get("fresh"))
    allowed = load_allowed()
    sites = await catalog(fresh)
    out = [{**s, "ops": [{**o, "allowed": o["name"] in allowed.get(s["name"], [])} for o in s["ops"]]} for s in sites]
    return {"ok": True, "sites": out, "allowed": allowed, "checked": cache["at"]}


async def _allow(request, body):
    site, op = _names(body)
    allowed = load_allowed()
    if body.get("on", True):
        await check_read_only(site, op)
        allowed.setdefault(site, [])
        if op not in allowed[site]:
            allowed[site].append(op)
    else:
        allowed[site] = [o for o in allowed.get(site, []) if o != op]
    allowed = {s: o for s, o in allowed.items() if o}
    save_allowed(allowed)
    return {"ok": True, "allowed": load_allowed()}


async def _call(request, body):
    site, op = _names(body)
    args = body.get("args") or {}
    if not isinstance(args, dict):
        raise AAError("args should be a set of name: value pairs")
    fields = body.get("fields") or []
    if isinstance(fields, str):
        fields = [f for f in fields.split(",")]
    return await call(site, op, args, fields if isinstance(fields, list) else [])


async def _revert(request, body):
    site, op = _names(body)
    return await revert(site, op)


def routes():
    return [web.get("/api/aa/status", _answer(_status)), web.get("/api/aa/sites", _answer(_sites)),
            web.post("/api/aa/allow", _answer(_allow)), web.post("/api/aa/call", _answer(_call)),
            web.post("/api/aa/revert", _answer(_revert))]
