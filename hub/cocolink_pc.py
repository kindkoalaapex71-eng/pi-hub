"""PC control, PC side: passes the Pi's signed requests to CocoClicky, and keeps the Windows PIN for unlocking.

- /api/coco/remote/... goes to CocoClicky's control API on 127.0.0.1:48999 unchanged (body and X-Remote-Sign).
  CocoClicky checks the signature itself; this hub can't approve anything on its own.
- The Windows PIN is saved here, locked to your Windows account (signins.py's DPAPI lock), only from the Pi's own
  screen. It's handed to the Pi only for an Unlock you tapped, at most once a minute, and every release is logged.
"""
import json
import time
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout, web

import signins

COCO = "http://127.0.0.1:48999"
HERE = Path(__file__).resolve().parent
LOG = HERE / "unlock_log.jsonl"
PIN_KEY = "windows-unlock.local"
RELEASE_EVERY = 60
_last = {"at": 0.0}


async def api_coco(request):
    tail = request.match_info["tail"]
    if not tail.startswith("remote/") or ".." in tail:
        return web.json_response({"error": "Only CocoClicky's remote routes"}, status=404)
    body = await request.read() if request.method == "POST" else None
    headers = {"Content-Type": "application/json"}
    if request.headers.get("X-Remote-Sign"):
        headers["X-Remote-Sign"] = request.headers["X-Remote-Sign"]
    try:
        async with ClientSession(timeout=ClientTimeout(total=25)) as s:
            async with s.request(request.method, f"{COCO}/{tail}", data=body, headers=headers) as r:
                data = await r.json(content_type=None)
                return web.json_response(data, status=r.status)
    except Exception as e:
        return web.json_response({"error": f"CocoClicky isn't running on the PC ({type(e).__name__})"}, status=502)


def _log(event, by=""):
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "event": event, "by": by}) + "\n")


async def api_pin_save(request):
    pin = str((await request.json()).get("pin") or "").strip()
    if not pin:
        signins.forget(PIN_KEY)
        _log("pin-forgotten")
        return web.json_response({"saved": False})
    if len(pin) > 64 or "\n" in pin:
        return web.json_response({"error": "That doesn't look like a Windows PIN or password"}, status=400)
    signins.save(PIN_KEY, "windows", pin)
    _log("pin-saved")
    return web.json_response({"saved": True})


async def api_pin_release(request):
    by = str((await request.json()).get("by") or "")[:20]
    if time.time() - _last["at"] < RELEASE_EVERY:
        return web.json_response({"error": "It just tried to unlock. Wait a minute so a wrong PIN can't lock you out."}, status=429)
    got = signins.get(PIN_KEY)
    if not got:
        return web.json_response({"pin": ""})
    _last["at"] = time.time()
    _log("pin-released", by)
    return web.json_response({"pin": got[1]})


async def api_pin_state(request):
    return web.json_response({"saved": PIN_KEY in signins.hosts()})


ROUTES = [
    web.route("*", "/api/coco/{tail:.*}", api_coco),
    web.post("/api/pc-unlock/save", api_pin_save), web.post("/api/pc-unlock/release", api_pin_release), web.get("/api/pc-unlock", api_pin_state),
]
