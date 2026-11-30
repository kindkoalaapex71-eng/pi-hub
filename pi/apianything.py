"""Any site: read a website through api-anything on the PC (hub/apianything_pc.py), and keep saved calls fresh.

The PC runs api-anything (hub\\start_apianything.cmd). The Pi never talks to it and never sees its token: every
call goes through the PC hub, which only runs ops you ticked here, and only ops that read.

Saved calls ("cards") are a call with fixed args, like "library: my holds". They re-run on their own every
`every` minutes (default 30). The card keeps the last good answer and when it came (as_of), so an old answer is
never passed off as new. A failed refresh keeps the old answer, says how old it is, and says what's needed
("sign in again on the PC"). When api-anything repaired a reader by itself, the card says so and offers Undo.

Routes:
  GET  /api/aa/sites[?fresh=1]            the PC's sites and ops, with what's ticked
  POST /api/aa/allow   {site, op, on}     tick / untick one op
  POST /api/aa/call    {site, op, args, fields?}   run it once (the Try box)
  POST /api/aa/revert  {site, op}         undo that op's last self-repair
  GET  /api/aa/saved                      the cards
  POST /api/aa/saved   {name, site, op, args, fields?, every?}   save a card
  POST /api/aa/saved/{id}/run             refresh one now
  POST /api/aa/saved/{id}/set   {every?, name?, keep_repair?}
  POST /api/aa/saved/{id}/delete
"""

import asyncio
import json
import time

from aiohttp import web

EVERY = 30                 # minutes between refreshes, unless a card says otherwise
MIN_EVERY, MAX_EVERY = 5, 24 * 60
MAX_CARDS = 30
TICK = 60                  # the loop looks for due cards this often (seconds)
CALL_TIMEOUT = 150         # the hub may wait on a slow site (pending polls) for up to ~110 s


class AAError(Exception):
    pass


def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS aa_saved (
        id INTEGER PRIMARY KEY, name TEXT, site TEXT, op TEXT, args TEXT, fields TEXT, every INTEGER,
        added REAL, checked REAL, as_of REAL, status TEXT, needs TEXT, result TEXT, healed TEXT)""")


# ---------------- checking what's typed ----------------

def clean_args(args):
    if args in (None, ""):
        return {}
    if not isinstance(args, dict):
        raise AAError("The inputs should be name: value pairs")
    if len(args) > 20:
        raise AAError("That's too many inputs")
    out = {}
    for k, v in args.items():
        k = str(k).strip()
        if not k or len(k) > 60:
            raise AAError("An input name is missing or too long")
        if isinstance(v, str):
            v = v.strip()
            if v == "":
                continue
            if len(v) > 500:
                raise AAError(f"{k} is too long")
        elif v is None:
            continue
        elif not isinstance(v, (int, float, bool)):
            raise AAError(f"{k} should be text or a number")
        out[k] = v
    return out


def clean_fields(fields):
    if isinstance(fields, str):
        fields = fields.split(",")
    if not isinstance(fields, list):
        return []
    return [str(f).strip()[:200] for f in fields if str(f).strip()][:30]


def clean_every(every):
    try:
        every = int(every if every not in (None, "") else EVERY)
    except (TypeError, ValueError):
        raise AAError("How often should be a number of minutes")
    if not MIN_EVERY <= every <= MAX_EVERY:
        raise AAError(f"How often should be between {MIN_EVERY} minutes and a day")
    return every


def _names(body):
    site, op = str(body.get("site") or "").strip(), str(body.get("op") or "").strip()
    if not site or not op or len(site) > 80 or len(op) > 80:
        raise AAError("Pick a site and one of its operations")
    return site, op


# ---------------- the cards ----------------

def _load(s, default):
    try:
        return json.loads(s) if s else default
    except ValueError:
        return default


def card(row, now=None):
    now = now or time.time()
    result = _load(row["result"], None)
    healed = _load(row["healed"], None)
    every = row["every"] or EVERY
    return {"id": row["id"], "name": row["name"], "site": row["site"], "op": row["op"],
            "args": _load(row["args"], {}), "fields": _load(row["fields"], []), "every": every,
            "checked": row["checked"], "as_of": row["as_of"], "status": row["status"] or "new",
            "needs": row["needs"] or "", "data": (result or {}).get("data"),
            "truncated": bool((result or {}).get("truncated")), "healed": healed,
            # fresh: the last try worked. An older good answer stays, but it is never called fresh.
            "fresh": row["status"] == "ok" and bool(row["as_of"]) and row["as_of"] >= (row["checked"] or 0),
            "next": (row["checked"] or 0) + every * 60 if row["checked"] else now}


def cards(c, now=None):
    return [card(r, now) for r in c.execute("SELECT * FROM aa_saved ORDER BY id")]


def add(c, name, site, op, args, fields=None, every=None, now=None):
    name = str(name or "").strip()
    if not name:
        name = f"{site} {op}"
    if len(name) > 60:
        raise AAError("Keep the card name under 60 characters")
    args, fields, every = clean_args(args), clean_fields(fields), clean_every(every)
    if c.execute("SELECT COUNT(*) FROM aa_saved").fetchone()[0] >= MAX_CARDS:
        raise AAError(f"That's {MAX_CARDS} cards already. Delete one first.")
    cur = c.execute("INSERT INTO aa_saved (name, site, op, args, fields, every, added, status) VALUES (?,?,?,?,?,?,?, 'new')",
                    (name, site, op, json.dumps(args), json.dumps(fields), every, now or time.time()))
    return cur.lastrowid


def record(c, cid, result, now=None, error=None):
    """Store one refresh. A good answer replaces the old one and moves as_of; a bad one keeps both."""
    now = now or time.time()
    if error is not None:
        c.execute("UPDATE aa_saved SET checked = ?, status = 'down', needs = ? WHERE id = ?", (now, str(error)[:400], cid))
        return
    healed = result.get("healed")
    if result.get("ok"):
        keep = {"data": result.get("data"), "truncated": bool(result.get("truncated"))}
        c.execute("UPDATE aa_saved SET checked = ?, as_of = ?, status = 'ok', needs = '', result = ? WHERE id = ?",
                  (now, now, json.dumps(keep), cid))
    else:
        c.execute("UPDATE aa_saved SET checked = ?, status = ?, needs = ? WHERE id = ?",
                  (now, str(result.get("class") or "error")[:20], str(result.get("needs") or "")[:400], cid))
    if healed:
        c.execute("UPDATE aa_saved SET healed = ? WHERE id = ?", (json.dumps(healed | {"at": now}), cid))


def due(c, now=None):
    now = now or time.time()
    return [r["id"] for r in c.execute("SELECT id, checked, every FROM aa_saved ORDER BY id")
            if not r["checked"] or now - r["checked"] >= (r["every"] or EVERY) * 60]


# ---------------- the PC ----------------

async def _hub(app, method, path, body=None, timeout=45):
    return await app["hub_call"](app, method, path, body, timeout=timeout)


async def call(app, site, op, args, fields=None):
    return await _hub(app, "POST", "/api/aa/call", {"site": site, "op": op, "args": clean_args(args),
                                                     "fields": clean_fields(fields)}, timeout=CALL_TIMEOUT)


def _lock(app):
    return app["aa_lock"]           # made in _start, inside the running loop


async def refresh(app, cid, now=None):
    """Re-run one card. Never raises for a PC or site problem: the card says what went wrong."""
    with app["aa_db"]() as c:
        row = c.execute("SELECT * FROM aa_saved WHERE id = ?", (cid,)).fetchone()
    if not row:
        raise AAError("That card is gone")
    try:
        result, error = await call(app, row["site"], row["op"], _load(row["args"], {}), _load(row["fields"], [])), None
    except AAError:
        raise
    except Exception as e:          # the hub's own errors come back as app.AppError with a plain message
        result, error = None, str(e) or "The PC didn't answer"
    with app["aa_db"]() as c:
        record(c, cid, result, now, error)
        return card(c.execute("SELECT * FROM aa_saved WHERE id = ?", (cid,)).fetchone(), now)


async def refresh_due(app, now=None):
    async with _lock(app):
        with app["aa_db"]() as c:
            ids = due(c, now)
        return [await refresh(app, cid, now) for cid in ids]


# ---------------- routes ----------------

async def _body(request):
    try:
        body = await request.json()
    except (ValueError, UnicodeDecodeError):
        return {}
    return body if isinstance(body, dict) else {}


def _answer(fn):
    async def handler(request):
        try:
            return web.json_response(await fn(request))
        except AAError as e:
            return web.json_response({"error": str(e)}, status=400)
    return handler


async def api_sites(request):
    return await _hub(request.app, "GET", "/api/aa/sites" + ("?fresh=1" if request.query.get("fresh") else ""), timeout=90)


async def api_allow(request):
    body = await _body(request)
    site, op = _names(body)
    return await _hub(request.app, "POST", "/api/aa/allow", {"site": site, "op": op, "on": bool(body.get("on", True))})


async def api_call(request):
    body = await _body(request)
    site, op = _names(body)
    return await call(request.app, site, op, body.get("args"), body.get("fields"))


async def api_revert(request):
    body = await _body(request)
    site, op = _names(body)
    out = await _hub(request.app, "POST", "/api/aa/revert", {"site": site, "op": op}, timeout=90)
    with request.app["aa_db"]() as c:
        c.execute("UPDATE aa_saved SET healed = NULL WHERE site = ? AND op = ?", (site, op))
    return out


async def api_saved(request):
    with request.app["aa_db"]() as c:
        return {"ok": True, "cards": cards(c), "now": time.time(), "default_every": EVERY}


async def api_save(request):
    body = await _body(request)
    site, op = _names(body)
    with request.app["aa_db"]() as c:
        cid = add(c, body.get("name"), site, op, body.get("args"), body.get("fields"), body.get("every"))
    async with _lock(request.app):
        await refresh(request.app, cid)          # its first answer comes from the PC now, with the PC's time
    with request.app["aa_db"]() as c:
        return {"ok": True, "id": cid, "cards": cards(c), "now": time.time()}


def _cid(request):
    try:
        return int(request.match_info["id"])
    except ValueError:
        raise AAError("No such card")


async def api_run(request):
    cid = _cid(request)
    async with _lock(request.app):
        one = await refresh(request.app, cid)
    return {"ok": True, "card": one, "now": time.time()}


async def api_set(request):
    cid, body = _cid(request), await _body(request)
    with request.app["aa_db"]() as c:
        if not c.execute("SELECT 1 FROM aa_saved WHERE id = ?", (cid,)).fetchone():
            raise AAError("That card is gone")
        if "every" in body:
            c.execute("UPDATE aa_saved SET every = ? WHERE id = ?", (clean_every(body["every"]), cid))
        if "name" in body:
            name = str(body.get("name") or "").strip()
            if not name or len(name) > 60:
                raise AAError("Give the card a name under 60 characters")
            c.execute("UPDATE aa_saved SET name = ? WHERE id = ?", (name, cid))
        if body.get("keep_repair"):
            c.execute("UPDATE aa_saved SET healed = NULL WHERE id = ?", (cid,))
        return {"ok": True, "cards": cards(c), "now": time.time()}


async def api_delete(request):
    cid = _cid(request)
    with request.app["aa_db"]() as c:
        c.execute("DELETE FROM aa_saved WHERE id = ?", (cid,))
        return {"ok": True, "cards": cards(c), "now": time.time()}


async def loop(app):
    await asyncio.sleep(float(app["cfg"].get("aa_start", 90)))
    while True:
        try:
            if app["cfg"].get("aa_refresh", True):
                await refresh_due(app)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[aa] problem refreshing cards: {type(e).__name__}: {e}")
        await asyncio.sleep(TICK)


async def _start(app):
    app["aa_lock"] = asyncio.Lock()
    app["aa_loop"] = asyncio.create_task(loop(app))


async def _stop(app):
    task = app.get("aa_loop")
    if task:
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass


def setup(app, db):
    with db() as c:
        init(c)
    app["aa_db"] = db
    app.add_routes([
        web.get("/api/aa/sites", _answer(api_sites)),
        web.post("/api/aa/allow", _answer(api_allow)),
        web.post("/api/aa/call", _answer(api_call)),
        web.post("/api/aa/revert", _answer(api_revert)),
        web.get("/api/aa/saved", _answer(api_saved)),
        web.post("/api/aa/saved", _answer(api_save)),
        web.post("/api/aa/saved/{id}/run", _answer(api_run)),
        web.post("/api/aa/saved/{id}/set", _answer(api_set)),
        web.post("/api/aa/saved/{id}/delete", _answer(api_delete)),
    ])
    app.on_startup.append(_start)
    app.on_cleanup.append(_stop)
