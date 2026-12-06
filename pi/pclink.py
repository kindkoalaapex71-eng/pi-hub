"""PC control: approve what Coco does on the PC, watch the PC's screen, stop everything, and tell Coco what to do,
from the touchscreen or your phone. (Ideas from screen-aware AI boxes, built from scratch for this hub.)

Two ways to see and act on a computer:
- Software (works now): CocoClicky on the PC sees the screen and clicks. The Pi pairs with it once (the PC shows a
  Windows "Allow?" box with a code the Pi shows too) and from then on signs every request with a shared secret
  (HMAC-SHA256, 60 s window, one-time nonce). The requests go through the PC hub to CocoClicky on 127.0.0.1.
- Parts (pi/hdmihands.py): an HDMI capture stick for eyes and a Pico for hands. Works on any computer with nothing
  installed on it, and it can wake and unlock a locked PC (software can't type on the Windows lock screen).

Approvals: the card's exact content hash goes back with every OK, so a card that changed after you saw it is void.
Unlocking types your saved Windows PIN with the Pico. The PIN is kept on the PC, locked to your Windows account, and
is only handed over for an unlock you just approved here.
"""
import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import time

from aiohttp import web

_hooks = {}


class LinkError(Exception):
    pass


# ---------------- signing (CocoClicky's overlay/src/remote.js checks the same string) ----------------

def signing_string(method, path, ts, nonce, body):
    return f"{method.upper()}\n{path}\n{ts}\n{nonce}\n{hashlib.sha256(body).hexdigest()}"


def sign_header(secret_hex, method, path, body=b"", now=None):
    ts, nonce = str(int((now or time.time()) * 1000)), secrets.token_hex(12)
    mac = hmac.new(bytes.fromhex(secret_hex), signing_string(method, path, ts, nonce, body).encode(), hashlib.sha256).hexdigest()
    return f"{ts}.{nonce}.{mac}"


def _cfg():
    return _hooks["cfg"]


async def coco(app, method, path, body=None, signed=True, timeout=20):
    """One request to CocoClicky through the PC hub. path is CocoClicky's own, e.g. /remote/state."""
    secret = _cfg().get("pc_link_secret") or ""
    if signed and not secret:
        raise LinkError("Not paired with the PC yet. Tap Pair.")
    raw = json.dumps(body).encode() if body is not None else b""
    headers = {"Authorization": "Bearer " + (_cfg().get("hub_token") or ""), "Content-Type": "application/json"}
    if signed:
        headers["X-Remote-Sign"] = sign_header(secret, method, path, raw)
    url = (_cfg().get("hub_url") or "").rstrip("/") + "/api/coco" + path
    try:
        async with app["http"].request(method, url, data=raw if method == "POST" else None, headers=headers, timeout=_timeout(timeout)) as r:
            data = await r.json(content_type=None)
    except Exception as e:
        raise LinkError(f"Can't reach the PC ({type(e).__name__}). Is it on, with the hub and CocoClicky running?")
    if r.status >= 400:
        raise LinkError((data or {}).get("error") or f"The PC answered {r.status}")
    if isinstance(data, dict) and data.get("ok") is False:
        raise LinkError(data.get("error") or "CocoClicky said no")
    return data


def _timeout(s):
    from aiohttp import ClientTimeout
    return ClientTimeout(total=s)


def by(request):
    return "pi-touchscreen" if _hooks["is_local"](request) else "phone"


def hands():
    """The parts (HDMI stick + Pico), or None when pi/hdmihands.py isn't there."""
    try:
        import hdmihands
        return hdmihands
    except ImportError:
        return None


# ---------------- routes ----------------

def _err(e, status=400):
    return web.json_response({"error": str(e)}, status=status)


async def api_pair(request):
    secret = secrets.token_hex(32)
    try:
        out = await coco(request.app, "POST", "/remote/pair", {"device": "Pi Hub", "secret": secret}, signed=False)
    except LinkError as e:
        return _err(e)
    _hooks["write_config"]({"pc_link_secret": secret})          # useless until the PC's Allow box is clicked
    return web.json_response({"code": out.get("code"), "message": "Check the code on the PC matches, then click Allow there."})


async def api_state(request):
    out = {"paired": bool(_cfg().get("pc_link_secret")), "software": None, "parts": None, "error": ""}
    h = hands()
    if h:
        try:
            out["parts"] = h.status(_cfg())
        except Exception as e:
            out["parts"] = {"ready": False, "error": str(e)[:200]}
    if out["paired"]:
        try:
            out["software"] = await coco(request.app, "GET", "/remote/state")
        except LinkError as e:
            out["error"] = str(e)
            if "Not paired" in str(e) or "Bad signature" in str(e):
                try:
                    p = await coco(request.app, "GET", "/remote/paired", signed=False)
                    out["paired"] = bool(p.get("paired"))
                    out["waiting"] = bool(p.get("waiting"))
                except LinkError:
                    pass
    out["saved"] = (_hooks.get("savings") or (lambda: None))()
    return web.json_response(out)


async def api_screen(request):
    """The PC's screen as a JPEG: through the parts if they're plugged in, else through CocoClicky."""
    want = request.query.get("from", "")
    h = hands()
    if h and want != "software":
        try:
            jpeg = await asyncio.to_thread(lambda: h.driver(_cfg()).screenshot())
            return web.Response(body=jpeg, content_type="image/jpeg", headers={"Cache-Control": "no-store"})
        except Exception as e:
            if want == "parts":
                return _err(e)
    try:
        out = await coco(request.app, "GET", "/remote/screen")
    except LinkError as e:
        return _err(e)
    return web.Response(body=base64.b64decode(out["jpeg"]), content_type="image/jpeg", headers={"Cache-Control": "no-store"})


async def api_decide(request):
    b = await request.json()
    body = {"kind": str(b.get("kind") or ""), "id": str(b.get("id") or ""), "decision": "approve" if b.get("approve") else "cancel", "by": "phone" if by(request) == "phone" else "pi"}
    if b.get("hash") is not None:
        body["hash"] = str(b["hash"])
    try:
        return web.json_response(await coco(request.app, "POST", "/remote/decide", body))
    except LinkError as e:
        return _err(e)


async def api_stop(request):
    out = {}
    try:
        out = await coco(request.app, "POST", "/remote/stop", {"by": "phone" if by(request) == "phone" else "pi"})
    except LinkError as e:
        out = {"error": str(e)}
    _hooks["log"](request, "stop", "")
    return web.json_response(out)


async def api_away(request):
    """Turn Away mode on the PC on or off (the cover, no sleep, no idle lock). Signed, so no PIN is needed."""
    on = bool((await request.json()).get("on"))
    try:
        out = await coco(request.app, "POST", "/remote/away", {"on": on, "by": "phone" if by(request) == "phone" else "pi"})
    except LinkError as e:
        return web.json_response({"error": str(e)})
    _hooks["log"](request, "away-on" if on else "away-off", "")
    return web.json_response(out)


async def api_say(request):
    text = str((await request.json()).get("text") or "").strip()[:2000]
    if not text:
        return _err("Type something first")
    try:
        return web.json_response(await coco(request.app, "POST", "/remote/say", {"text": text, "by": "phone" if by(request) == "phone" else "pi"}))
    except LinkError as e:
        return _err(e)


async def api_workflows(request):
    try:
        return web.json_response(await coco(request.app, "GET", "/remote/workflows"))
    except LinkError as e:
        return _err(e)


async def api_workflow(request):
    b = await request.json()
    body = {"do": str(b.get("do") or ""), "id": str(b.get("id") or ""), "run": str(b.get("run") or ""), "name": str(b.get("name") or "")[:60]}
    try:
        return web.json_response(await coco(request.app, "POST", "/remote/workflow", body))
    except LinkError as e:
        return _err(e)


async def api_unpair(request):
    try:
        await coco(request.app, "POST", "/remote/unpair", {})
    except LinkError:
        pass
    _hooks["write_config"]({"pc_link_secret": ""})
    return web.json_response({"ok": True})


# ---- the parts: wake and unlock (software can't type on the Windows lock screen) ----

async def api_wake(request):
    h = hands()
    if not h:
        return _err("The HDMI stick and Pico aren't set up on this Pi yet (see pico/README.md)")
    try:
        await asyncio.to_thread(lambda: h.wake(h.Hands(_cfg())))
    except Exception as e:
        return _err(e)
    _hooks["log"](request, "wake", "")
    return web.json_response({"ok": True})


async def api_unlock(request):
    """Tapping Unlock here (or on your phone) is the approval. The PIN comes from the PC just for this, then is typed."""
    h = hands()
    if not h:
        return _err("Unlocking needs the Pico plugged into the PC: Windows doesn't let software type on its lock screen.")
    hub = _hooks["hub"]
    try:
        pin = (await hub(request.app, "POST", "/api/pc-unlock/release", {"by": by(request)}, timeout=10)).get("pin") or ""
    except Exception as e:
        return _err(e)
    if not pin:
        return _err("No Windows PIN is saved on the PC yet. Save it first.")
    try:
        await asyncio.to_thread(lambda: h.unlock(h.Hands(_cfg()), pin))
    except Exception as e:
        return _err(e)
    finally:
        pin = ""
    _hooks["log"](request, "unlock", "")
    return web.json_response({"ok": True})


async def api_unlock_save(request):
    """Saving the PIN only works from the Pi's own screen. It goes straight to the PC and isn't kept here."""
    if not _hooks["is_local"](request):
        return _err("Save the PIN on the Pi's own screen.", 403)
    pin = str((await request.json()).get("pin") or "")
    try:
        return web.json_response(await _hooks["hub"](request.app, "POST", "/api/pc-unlock/save", {"pin": pin}, timeout=10))
    except Exception as e:
        return _err(e)


def setup(app, db, cfg, hub, is_local, write_config, log=None, savings=None):
    _hooks.update(cfg=cfg, hub=hub, is_local=is_local, write_config=write_config, log=log or (lambda *a: None), savings=savings)
    app.add_routes([
        web.post("/api/pclink/pair", api_pair), web.get("/api/pclink/state", api_state), web.get("/api/pclink/screen.jpg", api_screen),
        web.post("/api/pclink/decide", api_decide), web.post("/api/pclink/stop", api_stop), web.post("/api/pclink/say", api_say),
        web.post("/api/pclink/away", api_away),
        web.post("/api/pclink/unpair", api_unpair), web.post("/api/pclink/wake", api_wake), web.post("/api/pclink/unlock", api_unlock),
        web.post("/api/pclink/unlock-pin", api_unlock_save),
        web.get("/api/pclink/workflows", api_workflows), web.post("/api/pclink/workflow", api_workflow),
    ])
