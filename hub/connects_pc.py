"""Pages you connect from Chrome with Coco's bubble (extension 0.5.0), and saved sign-ins.

How a connected page gets to the Pi: the extension sends it here, it waits in hub/connects.json, and the Pi picks it up
the next time it checks in (about once a minute). Each check-in also brings the Pi's list of classes, research and
projects, so the bubble can offer them.

Saved sign-ins (signins.py) are only ever handed to Chrome on this PC: they live on a separate port that only listens on
127.0.0.1 and that Tailscale doesn't forward, so the Pi can't reach them.
"""
import json
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web

import signins

HERE = Path(__file__).resolve().parent
FILE = HERE / "connects.json"
KINDS = {"school", "research", "general"}
MAX_WAITING = 50
KEEP_DONE = 30


def _read(path=None):
    try:
        data = json.loads((path or FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(data, path=None):
    path = path or FILE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(path)


def clean(body):
    """One connect from the bubble -> what gets queued. Raises ValueError with a plain reason."""
    url = str(body.get("url") or "").strip()
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("Only web pages can be connected")
    place = " ".join(str(body.get("place") or "").split())[:60]
    kind = str(body.get("kind") or "")
    if kind not in KINDS:
        kind = "general"
    if not place and not body.get("all_classes"):
        raise ValueError("Pick what it's for first")
    return {"url": url.split("#")[0][:1000], "title": " ".join(str(body.get("title") or "").split())[:140],
            "place": place, "kind": kind, "all_classes": bool(body.get("all_classes")), "keep": bool(body.get("keep"))}


def add(body, path=None, now=None):
    item = clean(body)
    data = _read(path)
    waiting = data.setdefault("waiting", [])
    waiting[:] = [w for w in waiting if w["url"] != item["url"]]          # connecting it again replaces the old answer
    if len(waiting) >= MAX_WAITING:
        raise ValueError("The Pi hasn't picked up the last pages yet. Is it on?")
    item.update(id=uuid.uuid4().hex[:12], at=now or time.time())
    waiting.append(item)
    _write(data, path)
    return item


def sync(places, path=None, now=None):
    """The Pi checking in: keep its list of places, hand it what's waiting."""
    data = _read(path)
    keep = []
    for p in places or []:
        name = " ".join(str((p or {}).get("name") or "").split())[:60]
        if name:
            keep.append({"name": name, "kind": p.get("kind") if p.get("kind") in KINDS else "general"})
    data["places"], data["pi_seen"] = keep[:200], now or time.time()
    _write(data, path)
    return data.get("waiting", [])


def done(results, path=None, now=None):
    """The Pi saying what it did with each page: {id: "what happened"}."""
    data = _read(path)
    results = {str(k): str(v)[:200] for k, v in (results or {}).items()}
    left, finished = [], data.setdefault("done", [])
    for w in data.get("waiting", []):
        if w["id"] in results:
            finished.append({**w, "result": results[w["id"]], "done_at": now or time.time()})
        else:
            left.append(w)
    data["waiting"], data["done"] = left, finished[-KEEP_DONE:]
    _write(data, path)
    return len(results)


def state(path=None, now=None):
    data = _read(path)
    seen = data.get("pi_seen") or 0
    return {"places": data.get("places", []), "pi_seen": seen, "pi_recent": (now or time.time()) - seen < 300,
            "waiting": len(data.get("waiting", [])), "done": data.get("done", [])[-5:]}


# ---------------- routes ----------------
# Pages: on the hub's normal port (the Pi reaches it over Tailscale). Sign-ins: on their own port, SIGNIN_PORT, bound to
# 127.0.0.1 and never forwarded by Tailscale, so the Pi can't reach them at all. They also need the hub token and a
# request from a Chrome extension.

SIGNIN_PORT = 8795


async def api_connect(request):
    try:
        item = add(await request.json())
    except ValueError as e:
        return web.json_response({"error": str(e)}, status=400)
    return web.json_response({"queued": item, **state()})


async def api_state(request):
    return web.json_response(state())


async def api_sync(request):
    body = await request.json()
    return web.json_response({"waiting": sync(body.get("places"))})


async def api_done(request):
    return web.json_response({"done": done((await request.json()).get("results"))})


def signin_ok(request, token):
    import secrets
    header = request.headers.get("Authorization", "")
    given = header[7:] if header.startswith("Bearer ") else ""
    return (request.remote in ("127.0.0.1", "::1") and secrets.compare_digest(given, token)
            and request.headers.get("Origin", "").startswith("chrome-extension://")
            and not request.headers.get("X-Forwarded-For") and not any(h.lower().startswith("tailscale-") for h in request.headers))


def signin_app(token):
    @web.middleware
    async def guard(request, handler):
        if not signin_ok(request, token):
            return web.json_response({"error": "Saved sign-ins are only for the Pi Hub extension in Chrome on this PC"}, status=403)
        try:
            return await handler(request)
        except signins.SigninError as e:
            return web.json_response({"error": str(e)}, status=400)

    async def hosts(request):
        return web.json_response({"hosts": signins.hosts()})

    async def save(request):
        b = await request.json()
        return web.json_response({"hosts": signins.save(b.get("host"), b.get("user"), b.get("pass"))})

    async def get(request):
        got = signins.get((await request.json()).get("host"))
        return web.json_response({"user": got[0], "pass": got[1]} if got else {"none": True})

    async def forget(request):
        return web.json_response({"hosts": signins.forget((await request.json()).get("host"))})

    app = web.Application(middlewares=[guard], client_max_size=64 * 1024)
    app.add_routes([web.post("/signins/list", hosts), web.post("/signins", save), web.post("/signins/get", get), web.post("/signins/forget", forget)])
    return app


def setup(app, token, port=SIGNIN_PORT):
    """Start the sign-in listener next to the hub (127.0.0.1 only) and stop it with the hub."""
    async def start(_):
        runner = web.AppRunner(signin_app(token))
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", port).start()
        except OSError as e:
            print(f"[hub] saved sign-ins are off: port {port} is busy ({e})")
        app["signin_runner"] = runner

    async def stop(_):
        if app.get("signin_runner"):
            await app["signin_runner"].cleanup()

    app.on_startup.append(start)
    app.on_cleanup.append(stop)


ROUTES = [
    web.post("/api/connects", api_connect), web.get("/api/connects", api_state),
    web.post("/api/connects/sync", api_sync), web.post("/api/connects/done", api_done),
]
