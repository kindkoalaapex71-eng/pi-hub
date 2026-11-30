"""Screen care and the time bars: settings for an always-on screen, and the school year dates.

The screen side lives in pi/ui/hub-screencare.js (burn-in care: a 2px pixel shift, dimming the idle clock, a black
night clock between set hours) and pi/ui/hub-timebars.js (day, week, month, year and school-year bars on Home).
This file only keeps their settings, checked, in their own table, so nothing here needs config.json.

Note: a web page can't turn the Pi's backlight down. "Dim" makes the picture darker, which is what protects the
pixels; the backlight stays as the screen's own setting has it.
"""
import datetime
import json
import re

from aiohttp import web


class ScreenError(Exception):
    pass


DEFAULTS = {
    "idle_after": 3,         # minutes with nobody touching it before the idle clock comes up
    "dim_after": 10,         # minutes of idle clock before it dims (0 = never)
    "dim_level": 40,         # how bright the dimmed clock is, in percent
    "shift_on": True,        # move everything by up to 2px every 2 minutes
    "night_on": True,        # the black night clock between night_from and night_to
    "night_from": "22:00",
    "night_to": "06:00",
    "school_start": "",      # YYYY-MM-DD; blank until you set it (the bar says so rather than guess)
    "school_end": "",
}
RANGES = {"idle_after": (1, 120), "dim_after": (0, 240), "dim_level": (10, 90)}
WORDS = {"idle_after": "Idle clock after (minutes)", "dim_after": "Dim after (minutes)", "dim_level": "Dim brightness (percent)",
         "night_from": "Night clock from", "night_to": "Night clock until", "school_start": "First day of school", "school_end": "Last day of school"}


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS screen_set (key TEXT PRIMARY KEY, value TEXT NOT NULL)")


def clean(key, value):
    """One setting, checked. -> the value to keep. Raises ScreenError with a plain reason."""
    if key not in DEFAULTS:
        raise ScreenError(f"{key} isn't a screen setting")
    default = DEFAULTS[key]
    if isinstance(default, bool):
        if isinstance(value, bool):
            return value
        v = str(value).strip().lower()
        if v not in ("true", "false", "on", "off", "yes", "no", "1", "0"):
            raise ScreenError("Say on or off")
        return v in ("true", "on", "yes", "1")
    if isinstance(default, int):
        lo, hi = RANGES[key]
        try:
            n = int(float(str(value).strip()))
        except ValueError:
            raise ScreenError(f"{WORDS[key]} must be a number")
        if not lo <= n <= hi:
            raise ScreenError(f"{WORDS[key]} goes from {lo} to {hi}")
        return n
    v = str(value or "").strip()
    if key in ("night_from", "night_to"):
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", v)
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            raise ScreenError(f"Write {WORDS[key].lower()} like 22:00")
        return f"{int(m.group(1)):02d}:{m.group(2)}"
    if not v:
        return ""
    try:
        return datetime.date.fromisoformat(v).isoformat()
    except ValueError:
        raise ScreenError(f"Write the {WORDS[key].lower()} like 2026-08-25")


def settings(c):
    out = dict(DEFAULTS)
    for r in c.execute("SELECT key, value FROM screen_set"):
        if r[0] in DEFAULTS:
            try:
                out[r[0]] = json.loads(r[1])
            except ValueError:
                pass
    return out


def save(c, changes):
    """Check every change first, then keep them all (or none). -> the settings now."""
    if not isinstance(changes, dict):
        raise ScreenError("Send the settings as an object")
    now = settings(c)
    picked = {k: clean(k, v) for k, v in changes.items()}
    after = {**now, **picked}
    if after["school_start"] and after["school_end"] and after["school_start"] >= after["school_end"]:
        raise ScreenError("The last day of school has to come after the first day")
    if after["night_on"] and after["night_from"] == after["night_to"]:
        raise ScreenError("The night clock needs a start and an end that aren't the same time")
    for k, v in picked.items():
        c.execute("INSERT INTO screen_set (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (k, json.dumps(v)))
    return settings(c)


def reset(c):
    """Screen settings back to the defaults. The school year dates stay."""
    c.execute("DELETE FROM screen_set WHERE key NOT LIKE 'school_%'")
    return settings(c)


def setup(app, db):
    with db() as c:
        init(c)

    async def api_get(request):
        with db() as c:
            return web.json_response({"settings": settings(c), "defaults": DEFAULTS})

    async def api_set(request):
        try:
            body = await request.json()
        except ValueError:
            body = None
        try:
            with db() as c:
                out = reset(c) if isinstance(body, dict) and body.get("reset") is True else save(c, body)
        except ScreenError as e:
            return web.json_response({"error": str(e)}, status=400)
        return web.json_response({"settings": out, "defaults": DEFAULTS})

    app.add_routes([web.get("/api/screen", api_get), web.post("/api/screen/set", api_set)])
