"""What Hari is doing on the PC right now: a tiny activity sensor inside the hub (no ActivityWatch install needed).

Every 15 seconds, only while the switch is ON and not paused, it asks Windows three things with ctypes:
  which window is in front (GetForegroundWindow), its title, and which program owns it; and how long since the last
  key press or mouse move (GetLastInputInfo), so it knows when the PC is idle.
Samples are stored as merged spans (app, title, start, end) in a small SQLite file next to this one (activity.db).

Privacy, enforced here at capture time, before anything is stored:
  - The switch is OFF until Hari turns it on. Pause stops capture for a while.
  - Notepad, password managers, banking pages, private/incognito windows and anything matching Hari's own block list
    are stored as the app name only: the title is never written down.
  - Spans older than 14 days are deleted.
  - Titles are never printed or written to any log. They only leave this PC to go to Hari's own Pi.
If an ActivityWatch server is already running at 127.0.0.1:5600 it may be read instead (same privacy rules); if not,
it's ignored.
"""

import asyncio
import json
import re
import sqlite3
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB_FILE = HERE / "activity.db"
SETTINGS_FILE = HERE / "activity_settings.json"
EVERY = 15                 # seconds between samples
MERGE_GAP = 45             # a sample this soon after the last one of the same window extends that span
IDLE_SECS = 300            # no input for 5 minutes = idle; idle time is not recorded as activity
KEEP_DAYS = 14
AW_URL = "http://127.0.0.1:5600"

# Stored as the app name only, never with a title.
BLOCK_APPS = {"notepad", "notepad++", "1password", "keepass", "keepassxc", "bitwarden", "lastpass", "dashlane", "enpass", "roboform",
              "nordpass", "protonpass", "keeper", "keeperpasswordmanager", "passwordmanager", "authy", "winauth"}
BLOCK_TITLE = re.compile(r"incognito|inprivate|private brows|private window|\bbank|banking|credit union|paypal|venmo|zelle|cash app|"
                         r"password|passcode|1password|bitwarden|lastpass|keepass|dashlane|login|sign in|log in|\bchase\b|wells fargo|"
                         r"bank of america|capital one|schwab|fidelity|vanguard|robinhood|coinbase", re.I)
DEFAULTS = {"on": False, "paused_until": 0, "block": [], "use_aw": True}


# ---------------- settings ----------------

def settings(path=None):
    p = Path(path or SETTINGS_FILE)
    try:
        got = json.loads(p.read_text()) if p.exists() else {}
    except (ValueError, OSError):
        got = {}
    return {**DEFAULTS, **{k: got[k] for k in DEFAULTS if k in got}}


def save_settings(changes, path=None):
    s = settings(path)
    s.update({k: v for k, v in changes.items() if k in DEFAULTS})
    s["block"] = clean_block(s.get("block"))
    Path(path or SETTINGS_FILE).write_text(json.dumps(s, indent=2))
    return s


def clean_block(words):
    out = []
    for w in words or []:
        w = " ".join(str(w or "").split()).lower()[:60]
        if w and w not in out:
            out.append(w)
    return out[:50]


def watching(s, now=None):
    return bool(s.get("on")) and float(s.get("paused_until") or 0) <= (now or time.time())


# ---------------- privacy ----------------

def app_name(exe):
    """'C:\\...\\Code.exe' -> 'code'."""
    name = re.split(r"[\\/]", str(exe or ""))[-1]
    return re.sub(r"\.exe$", "", name, flags=re.I).strip().lower()[:60] or "unknown"


def private(app, title, block=()):
    """True when the title must not be kept (only the app name is stored)."""
    a = app_name(app).replace(" ", "")
    if a in BLOCK_APPS or any(b in a for b in ("password", "keepass", "bitwarden", "1password", "lastpass")):
        return True
    t = str(title or "")
    if BLOCK_TITLE.search(t):
        return True
    low_t, low_a = t.lower(), app_name(app)
    return any(w and (w in low_t or w in low_a) for w in clean_block(block))


def clean(app, title, block=()):
    """-> (app, title) as it may be stored. Blocked windows keep only the app name."""
    a = app_name(app)
    t = " ".join(str(title or "").split())[:200]
    return (a, "") if private(a, t, block) else (a, t)


# ---------------- storage ----------------

def connect(path=None):
    c = sqlite3.connect(str(path or DB_FILE))
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS spans (id INTEGER PRIMARY KEY, app TEXT, title TEXT, start REAL, end REAL)")
    c.execute("CREATE INDEX IF NOT EXISTS spans_end ON spans (end)")
    return c


def record(c, app, title, now, block=()):
    """Store one sample, merged into the last span when it's the same window seen moments ago. -> span id."""
    a, t = clean(app, title, block)
    last = c.execute("SELECT * FROM spans ORDER BY id DESC LIMIT 1").fetchone()
    if last and last["app"] == a and last["title"] == t and now - last["end"] <= MERGE_GAP and now >= last["end"]:
        c.execute("UPDATE spans SET end = ? WHERE id = ?", (now, last["id"]))
        sid = last["id"]
    else:
        sid = c.execute("INSERT INTO spans (app, title, start, end) VALUES (?,?,?,?)", (a, t, now, now)).lastrowid
    c.commit()
    return sid


def purge(c, now=None, days=KEEP_DAYS):
    n = c.execute("DELETE FROM spans WHERE end < ?", ((now or time.time()) - days * 86400,)).rowcount
    c.commit()
    return n


def spans(c, since=0, limit=5000):
    return [dict(r) for r in c.execute("SELECT * FROM spans WHERE end >= ? ORDER BY start LIMIT ?", (float(since or 0), int(limit)))]


def today(c, now=None):
    """Minutes per app since midnight (local time)."""
    now = now or time.time()
    lt = time.localtime(now)
    midnight = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
    per = {}
    for r in c.execute("SELECT app, start, end FROM spans WHERE end >= ?", (midnight,)):
        per[r["app"]] = per.get(r["app"], 0) + max(0.0, r["end"] - max(r["start"], midnight)) + EVERY / 2
    return sorted(({"app": a, "minutes": round(s / 60, 1)} for a, s in per.items()), key=lambda x: -x["minutes"])


# ---------------- reading Windows (small functions so tests can stub them) ----------------

def foreground():
    """-> (process exe name, window title) of the window in front, or (None, None) when it can't be read."""
    try:
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        user32.GetForegroundWindow.restype = wintypes.HWND
        kernel32.OpenProcess.restype = wintypes.HANDLE
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None, None
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = ""
        h = kernel32.OpenProcess(0x1000, False, pid.value)          # PROCESS_QUERY_LIMITED_INFORMATION
        if h:
            try:
                size = wintypes.DWORD(1024)
                pbuf = ctypes.create_unicode_buffer(1024)
                if kernel32.QueryFullProcessImageNameW(h, 0, pbuf, ctypes.byref(size)):
                    exe = pbuf.value
            finally:
                kernel32.CloseHandle(h)
        return exe or "unknown", buf.value
    except Exception:
        return None, None


def idle_seconds():
    """Seconds since the last key press or mouse move, or None when it can't be read."""
    try:
        import ctypes
        from ctypes import wintypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(info)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        return max(0.0, ((ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF) - info.dwTime) / 1000.0)
    except Exception:
        return None


async def aw_current(session):
    """The newest window event from a running ActivityWatch, as (app, title), or None. Any problem -> None."""
    try:
        from aiohttp import ClientTimeout
        t = ClientTimeout(total=1.5)
        async with session.get(AW_URL + "/api/0/buckets/", timeout=t) as r:
            buckets = await r.json()
        win = next((b for b in buckets if str(b).startswith("aw-watcher-window")), None)
        if not win:
            return None
        async with session.get(f"{AW_URL}/api/0/buckets/{win}/events?limit=1", timeout=t) as r:
            ev = (await r.json() or [None])[0]
        data = (ev or {}).get("data") or {}
        return (data.get("app") or "unknown", data.get("title") or "") if data else None
    except Exception:
        return None


# ---------------- the sampler ----------------

class Sensor:
    def __init__(self, db_path=None, settings_path=None, read=foreground, idle=idle_seconds):
        self.db_path, self.settings_path, self.read, self.idle = db_path, settings_path, read, idle
        self.last = {"app": "", "title": "", "since": 0, "at": 0, "idle_secs": None, "source": ""}
        self._c = None
        self._purged = 0

    def db(self):
        if self._c is None:
            self._c = connect(self.db_path)
        return self._c

    def settings(self):
        return settings(self.settings_path)

    def sample(self, now=None, aw=None):
        """One look at the screen. Stores nothing unless watching. -> what was seen (app name only for private windows)."""
        now = now or time.time()
        s = self.settings()
        idle = self.idle()
        self.last["idle_secs"], self.last["at"] = idle, now
        if not watching(s, now):
            self.last.update(app="", title="", since=0, source="")
            return None
        if aw:
            exe, title, source = aw[0], aw[1], "activitywatch"
        else:
            exe, title = self.read()
            source = "windows"
        if exe is None:
            return None
        if self._purged < now - 3600:
            purge(self.db(), now)
            self._purged = now
        if idle is not None and idle >= IDLE_SECS:              # nobody at the keyboard: not activity
            self.last.update(app="", title="", since=0, source=source)
            return None
        a, t = clean(exe, title, s.get("block"))
        if (a, t) != (self.last["app"], self.last["title"]):
            self.last["since"] = now
        self.last.update(app=a, title=t, source=source)
        record(self.db(), exe, title, now, s.get("block"))
        return {"app": a, "title": t}

    def state(self, now=None):
        now = now or time.time()
        s = self.settings()
        cur = {"app": self.last["app"], "title": self.last["title"], "since": self.last["since"]} if self.last["app"] and now - self.last["at"] < EVERY * 4 else None
        return {"on": bool(s["on"]), "paused_until": s["paused_until"], "watching": watching(s, now), "block": s["block"], "use_aw": s["use_aw"],
                "idle_secs": self.last["idle_secs"], "idle": (self.last["idle_secs"] or 0) >= IDLE_SECS, "current": cur,
                "source": self.last["source"], "keep_days": KEEP_DAYS, "every": EVERY, "at": self.last["at"]}


SENSOR = Sensor()


async def loop(app):
    session = None
    while True:
        try:
            s = SENSOR.settings()
            aw = None
            if watching(s) and s.get("use_aw"):
                if session is None:
                    from aiohttp import ClientSession
                    session = ClientSession()
                aw = await aw_current(session)
            SENSOR.sample(aw=aw)
        except Exception as e:                                  # never print a title: only the kind of problem
            print(f"[activity] sample problem: {type(e).__name__}")
        await asyncio.sleep(EVERY)


# ---------------- routes (behind the hub's token, like every /api/ route) ----------------

async def _body(request):
    try:
        return await request.json() if request.can_read_body else {}
    except ValueError:
        return {}


async def api_state(request):
    from aiohttp import web
    return web.json_response(SENSOR.state())


async def api_switch(request):
    from aiohttp import web
    b = await _body(request)
    save_settings({"on": bool(b.get("on")), "paused_until": 0}, SENSOR.settings_path)
    return web.json_response(SENSOR.state())


async def api_pause(request):
    from aiohttp import web
    b = await _body(request)
    mins = max(0, min(int(b.get("minutes") or 0), 24 * 60))
    save_settings({"paused_until": time.time() + mins * 60 if mins else 0}, SENSOR.settings_path)
    return web.json_response(SENSOR.state())


async def api_block(request):
    from aiohttp import web
    b = await _body(request)
    save_settings({"block": b.get("words") if isinstance(b.get("words"), list) else []}, SENSOR.settings_path)
    return web.json_response(SENSOR.state())


async def api_today(request):
    from aiohttp import web
    return web.json_response({"apps": today(SENSOR.db()), "state": SENSOR.state()})


async def api_spans(request):
    from aiohttp import web
    try:
        since = float(request.query.get("since") or 0)
    except ValueError:
        since = 0
    return web.json_response({"spans": spans(SENSOR.db(), max(since, time.time() - KEEP_DAYS * 86400)), "state": SENSOR.state()})


async def api_forget(request):
    from aiohttp import web
    c = SENSOR.db()
    c.execute("DELETE FROM spans")
    c.commit()
    return web.json_response({"ok": True, "state": SENSOR.state()})


def routes():
    from aiohttp import web
    a = "/api/activity"
    return [web.get(a + "/state", api_state), web.post(a + "/switch", api_switch), web.post(a + "/pause", api_pause),
            web.post(a + "/block", api_block), web.get(a + "/today", api_today), web.get(a + "/spans", api_spans),
            web.post(a + "/forget", api_forget)]


def setup(app):
    """Called once from hub.make_app: the routes and the 15-second sampler (it stores nothing while the switch is off)."""
    app.add_routes(routes())

    async def start(app):
        app["activity_loop"] = asyncio.create_task(loop(app))

    async def stop(app):
        t = app.get("activity_loop")
        if t:
            t.cancel()
    app.on_startup.append(start)
    app.on_cleanup.append(stop)
