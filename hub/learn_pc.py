# Research Hub - LearnHarness, started by the hub: one tutor per realm, so nobody has to start it by hand.
#
# LearnHarness (https://github.com/amosblomqvist/learnharness, AGPL-3.0) is an AI tutor: it finds where your
# understanding stops, shows a plan, teaches one step at a time and keeps a knowledge map. A copy of its code lives in
# learn/app (built once with tools/build_learn.cmd). The hub starts it when the Pi asks and stops it when it isn't used.
#
# Each realm gets its own copy of the running app, with its own colours and its own knowledge map and sessions:
#   school 3010   research 3011   coding 3012   office 3013
#   learn/data/<realm>/   settings.json, themes/, chats/, graph/      learn/data/auth.json   the keys, shared by all four
# Models and providers are set once, in any realm's Settings; a realm with no models yet copies them from one that has.
# A new realm starts with the tutor's file reading switched to "chosen folders only" with no folders chosen, because
# the app has no login: any device on the tailnet can open it. Hari can add folders in Settings > Agent > Tools.
#
# Reaching it from the Pi: the app listens on 127.0.0.1 only, and the hub shares each port on the tailnet with
#   tailscale serve --bg --http=<port> http://127.0.0.1:<port>          (undo: tailscale serve --http=<port> off)
# the same way port 3000 was shared before. Set SHARE = False to do that by hand instead.
#
# POST /api/learn/open {realm}  -> {ok, realm, port, up, starting, error}   starts it if needed; never waits for it
# GET  /api/learn/status        -> {ok, built, realms: [{realm, port, up, ours}]}
# POST /api/learn/stop {realm}  -> {ok}                                     only stops one this hub started
# At most MAX_RUNNING are kept running; opening another stops the one opened longest ago.

import asyncio
import json
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout, web

HERE = Path(__file__).parent
APP = HERE.parent / "learn" / "app"
DATA = HERE.parent / "learn" / "data"
PORTS = {"school": 3010, "research": 3011, "coding": 3012, "office": 3013}
MAX_RUNNING = 2
SHARE = True
NODE = None          # tests set a stand-in program here: [exe, script]; it gets the port as its last argument

# One look per realm, matched to the Pi Hub screens. The twelve colours are LearnHarness's theme file format.
THEMES = {
    "school": {"name": "Pi Hub School", "mode": "light", "colors": {
        "background": "#fbf8ef", "surface": "#ffffff", "border": "#d9d2bf", "text": "#1f2a44", "textMuted": "#5d6780",
        "accent": "#2456d6", "bold": "#16307a", "italic": "#8a4b12", "code": "#a23a2a", "error": "#c62828",
        "success": "#1f7a3d", "warning": "#a86400"}},
    "research": {"name": "Pi Hub Research", "mode": "dark", "colors": {
        "background": "#07130f", "surface": "#0e2019", "border": "#1d3a2f", "text": "#d7f5e8", "textMuted": "#86b3a0",
        "accent": "#2ee6a0", "bold": "#9dfbd6", "italic": "#f2d27a", "code": "#7fd4ff", "error": "#ff7b7b",
        "success": "#5cf2a8", "warning": "#f5c451"}},
    "coding": {"name": "Pi Hub Coding", "mode": "dark", "colors": {
        "background": "#120e1f", "surface": "#1d1731", "border": "#33284f", "text": "#e9e3fb", "textMuted": "#a79bc9",
        "accent": "#b99cf5", "bold": "#d9c8ff", "italic": "#f5a8d4", "code": "#8fd3ff", "error": "#ff8097",
        "success": "#8be3a4", "warning": "#f3cf7a"}},
    "office": {"name": "Pi Hub Office", "mode": "dark", "colors": {
        "background": "#1a1309", "surface": "#261c0f", "border": "#45331a", "text": "#f7ead3", "textMuted": "#c2a983",
        "accent": "#f5a524", "bold": "#ffd28a", "italic": "#f0b8a0", "code": "#9fd6c2", "error": "#ff8a70",
        "success": "#a6d98a", "warning": "#ffc857"}},
}

running = {}         # realm -> {"proc": Popen, "opened": time}
shared = set()       # ports already handed to tailscale serve by this hub
_names = {"at": 0.0, "hosts": []}


def theme_id(name):
    return "-".join("".join(ch if ch.isalnum() else " " for ch in name.lower()).split())


def built():
    return (APP / ".next" / "BUILD_ID").is_file()


def _read(path):
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def seed(realm):
    """The realm's folder, its theme file and its settings. Never changes a choice Hari made in the app."""
    home = DATA / realm
    (home / "themes").mkdir(parents=True, exist_ok=True)
    theme = THEMES[realm]
    tid = theme_id(theme["name"])
    (home / "themes" / f"{tid}.json").write_text(json.dumps(theme, indent="\t"), encoding="utf-8")
    path = home / "settings.json"
    old = _read(path)
    new = json.loads(json.dumps(old))
    if not path.exists():
        new["appearance"] = {"theme": tid}
        new["agent"] = {"fileAccess": {"restricted": True, "folders": []}}
    if not new.get("models"):
        for other in PORTS:
            theirs = _read(DATA / other / "settings.json") if other != realm else {}
            if theirs.get("models"):
                for key, value in theirs.items():
                    if key not in ("appearance", "agent") and key not in new:
                        new[key] = value
                break
    if new != old or not path.exists():
        path.write_text(json.dumps(new, indent="\t"), encoding="utf-8")
    return home


def host_names():
    """Names the Pi may use for this PC; LearnHarness refuses any host name it wasn't told about."""
    if time.time() - _names["at"] < 600 and _names["hosts"]:
        return _names["hosts"]
    hosts = {socket.gethostname().lower()}
    exe = shutil.which("tailscale")
    if exe:
        try:
            out = subprocess.run([exe, "status", "--json"], capture_output=True, text=True, timeout=8,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
            me = json.loads(out).get("Self") or {}
            for name in (me.get("DNSName") or "").rstrip(".").lower(), (me.get("HostName") or "").lower():
                if name:
                    hosts.add(name)
                    hosts.add(name.split(".")[0])
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    _names.update(at=time.time(), hosts=sorted(hosts))
    return _names["hosts"]


async def is_up(port):
    try:
        async with ClientSession(timeout=ClientTimeout(total=3)) as s:
            async with s.get(f"http://127.0.0.1:{port}/") as r:
                return r.status < 500
    except Exception:
        return False


def _alive(realm):
    r = running.get(realm)
    if r and r["proc"].poll() is None:
        return True
    running.pop(realm, None)
    return False


def _stop(realm):
    r = running.pop(realm, None)
    if not r or r["proc"].poll() is not None:
        return
    if os.name == "nt":        # next start runs a child of its own; take the whole tree
        subprocess.run(["taskkill", "/PID", str(r["proc"].pid), "/T", "/F"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        r["proc"].terminate()


def _share(port):
    if not SHARE or port in shared:
        return
    exe = shutil.which("tailscale")
    if not exe:
        return
    try:
        subprocess.run([exe, "serve", "--bg", f"--http={port}", f"http://127.0.0.1:{port}"], capture_output=True,
                       timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        shared.add(port)
    except (OSError, subprocess.SubprocessError):
        pass


def _start(realm):
    port = PORTS[realm]
    home = seed(realm)
    if NODE:
        argv = [*NODE, str(port)]
    else:
        node = shutil.which("node")
        if not node:
            raise LearnError("Node.js isn't installed on the PC, so LearnHarness can't start. Install Node.js LTS from nodejs.org.")
        argv = [node, str(APP / "node_modules" / "next" / "dist" / "bin" / "next"), "start", "-H", "127.0.0.1", "-p", str(port)]
    env = {**os.environ, "LH_DATA_DIR": str(home), "LH_AUTH_FILE": str(DATA / "auth.json"), "NEXT_TELEMETRY_DISABLED": "1",
           "LH_ALLOWED_HOSTS": ",".join(host_names()), "PORT": str(port)}
    log = open(DATA / f"{realm}.log", "ab")
    proc = subprocess.Popen(argv, cwd=str(APP if APP.is_dir() else HERE), env=env, stdout=log, stderr=log,
                            stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    log.close()
    running[realm] = {"proc": proc, "opened": time.time()}


class LearnError(Exception):
    pass


async def open_realm(realm):
    if realm not in PORTS:
        raise LearnError("Pick a realm: school, research, coding or office.")
    port = PORTS[realm]
    out = {"ok": True, "realm": realm, "port": port, "up": False, "starting": False, "error": ""}
    if await is_up(port):
        if realm in running:
            running[realm]["opened"] = time.time()
        await asyncio.to_thread(_share, port)
        return {**out, "up": True}
    if _alive(realm):
        return {**out, "starting": True}
    if not NODE and not built():
        return {**out, "ok": False, "error": "LearnHarness isn't built on the PC yet. Run tools\\build_learn.cmd in the pi-hub folder once (it takes a few minutes), then try again."}
    live = sorted((r for r in list(running) if _alive(r)), key=lambda r: running[r]["opened"])
    while len(live) >= MAX_RUNNING:
        await asyncio.to_thread(_stop, live.pop(0))
    try:
        await asyncio.to_thread(_start, realm)
    except (LearnError, OSError) as e:
        return {**out, "ok": False, "error": str(e)}
    await asyncio.to_thread(_share, port)
    return {**out, "starting": True}


async def api_open(request):
    try:
        body = await request.json()
    except ValueError:
        body = {}
    try:
        return web.json_response(await open_realm(str((body or {}).get("realm") or "school")))
    except LearnError as e:
        return web.json_response({"ok": False, "error": str(e)}, status=400)


async def api_status(request):
    ups = await asyncio.gather(*(is_up(p) for p in PORTS.values()))
    return web.json_response({"ok": True, "built": built(), "realms": [
        {"realm": r, "port": p, "up": up, "ours": _alive(r)} for (r, p), up in zip(PORTS.items(), ups)]})


async def api_stop(request):
    try:
        body = await request.json()
    except ValueError:
        body = {}
    realm = str((body or {}).get("realm") or "")
    if realm not in PORTS:
        return web.json_response({"ok": False, "error": "Pick a realm: school, research, coding or office."}, status=400)
    await asyncio.to_thread(_stop, realm)
    return web.json_response({"ok": True})


async def _cleanup(app):
    for realm in list(running):
        _stop(realm)


def setup(app):
    app.on_cleanup.append(_cleanup)


def routes():
    return [web.post("/api/learn/open", api_open), web.get("/api/learn/status", api_status),
            web.post("/api/learn/stop", api_stop)]
