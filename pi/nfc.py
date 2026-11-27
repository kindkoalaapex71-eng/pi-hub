# NFC shortcuts: tap a tag on the hub's reader and something happens.
#
# A tag is just a number (its id). This file keeps the list of "this tag does this", works out what a tap means,
# and keeps a short list of recent taps for the screen to show. The reader itself is pi/nfc_reader.py, a small
# separate program that tells the hub "tag X was tapped"; until a reader is wired up, the NFC shortcuts app has a
# Try button that does the same thing.
#
# What a tag can do:
#   open     open a realm, a class or a research project
#   app      open one of the hub's apps
#   command  run one of the assistant's instant commands (next, timer 25, done: read, quiz me on bio, ...).
#            Only instant commands: a tag never calls the brain, so a tap can't spend anything.
#   clock    tap in / tap out: the first tap starts a session, the next one stops it, and the hours add up
#
# A tag never unlocks saved logins or sends anything: cheap tags can be copied, so a tap is treated as a button
# anyone at your desk could press.

import json
import re
import time

KINDS = {"open": "Open a class, project or realm", "app": "Open an app", "command": "Run an assistant command", "clock": "Tap in, tap out (count hours)", "wake": "Wake the PC"}
REALMS = ("home", "school", "research", "office", "coding")
READER_FRESH = 90            # the reader says hello every 30 s; quiet for longer than this means it's not connected


class NfcError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS nfc_tags (id INTEGER PRIMARY KEY, uid TEXT UNIQUE, name TEXT, kind TEXT, arg TEXT, taps INTEGER DEFAULT 0, last REAL, created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS nfc_events (id INTEGER PRIMARY KEY, at REAL, tag_id INTEGER, name TEXT, payload TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS nfc_sessions (id INTEGER PRIMARY KEY, tag_id INTEGER, label TEXT, start REAL, stop REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS nfc_state (key TEXT PRIMARY KEY, value TEXT, at REAL)")


def clean_uid(uid):
    """Readers print ids in different ways (04:A2:1B, 04a21b, 04-A2-1B); keep one form."""
    raw = str(uid or "").strip()
    uid = re.sub(r"[\s:\-]", "", raw.lower())
    if raw and not re.fullmatch(r"[0-9a-f]{4,32}", uid):
        raise NfcError("That doesn't look like a tag id")
    return uid


def span(secs):
    mins = int(round(secs / 60))
    return f"{mins} min" if mins < 60 else f"{mins // 60} h {mins % 60:02d} min" if mins % 60 else f"{mins // 60} h"


def describe(t):
    kind, arg = t["kind"], t["arg"] or ""
    if kind == "open":
        return "Opens " + (("Projects" if arg.lower() == "coding" else arg.capitalize()) if arg.lower() in REALMS else arg)
    if kind == "app":
        return f"Opens the {arg} app"
    if kind == "command":
        return f'Runs "{arg}"'
    if kind == "wake":
        return "Wakes the PC"
    return f"Clocks {arg} in and out"


def tags(c, now=None):
    now = now or time.time()
    out = []
    for r in c.execute("SELECT * FROM nfc_tags ORDER BY name COLLATE NOCASE").fetchall():
        t = dict(r)
        t["does"] = describe(t)
        if t["kind"] == "clock":
            done = c.execute("SELECT COALESCE(SUM(stop - start), 0) FROM nfc_sessions WHERE tag_id = ? AND stop IS NOT NULL", (t["id"],)).fetchone()[0]
            running = c.execute("SELECT start FROM nfc_sessions WHERE tag_id = ? AND stop IS NULL", (t["id"],)).fetchone()
            t["total"], t["running"] = span(done), span(now - running["start"]) if running else ""
        out.append(t)
    return out


def check(c, kind, arg, is_command):
    arg = " ".join(str(arg or "").split())
    if kind not in KINDS:
        raise NfcError("Pick what the tag does")
    if kind == "wake":
        return "PC"
    if not arg:
        raise NfcError({"open": "Pick what it opens", "app": "Pick the app", "command": "Type the command", "clock": "Name what you're clocking, like Science Olympiad"}[kind])
    if kind == "open" and arg.lower() not in REALMS:
        real = c.execute("SELECT name FROM projects WHERE lower(name) = lower(?)", (arg,)).fetchone()
        if not real:
            raise NfcError(f'There is no class or project called "{arg}"')
        arg = real["name"]
    if kind == "open" and arg.lower() in REALMS:
        arg = arg.lower()
    if kind == "app" and not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", arg):
        raise NfcError("That isn't one of the hub's apps")
    if kind == "command" and not is_command(arg):
        raise NfcError("A tag can only run an instant command (type / in the assistant to see them). It never calls the brain.")
    return arg[:200]


def save(c, body, is_command):
    name = " ".join(str(body.get("name") or "").split())[:60]
    if not name:
        raise NfcError("Give the tag a name, like Calculus binder")
    uid = clean_uid(body.get("uid")) or None                # blank is fine: set it up now, link the real tag when it's tapped
    kind = body.get("kind")
    arg = check(c, kind, body.get("arg"), is_command)
    tid = body.get("id")
    clash = c.execute("SELECT id, name FROM nfc_tags WHERE uid = ? AND id IS NOT ?", (uid, tid)).fetchone() if uid else None
    if clash:
        raise NfcError(f'That tag is already "{clash["name"]}"')
    if tid:
        if not c.execute("UPDATE nfc_tags SET name = ?, uid = ?, kind = ?, arg = ? WHERE id = ?", (name, uid, kind, arg, int(tid))).rowcount:
            raise NfcError("That shortcut is gone")
        return int(tid)
    return c.execute("INSERT INTO nfc_tags (uid, name, kind, arg, created) VALUES (?,?,?,?,?)", (uid, name, kind, arg, time.time())).lastrowid


def delete(c, tid):
    c.execute("DELETE FROM nfc_sessions WHERE tag_id = ?", (int(tid),))
    c.execute("DELETE FROM nfc_tags WHERE id = ?", (int(tid),))


def link(c, tid, uid):
    uid = clean_uid(uid)
    if not uid:
        raise NfcError("Tap the tag first")
    clash = c.execute("SELECT name FROM nfc_tags WHERE uid = ? AND id != ?", (uid, int(tid))).fetchone()
    if clash:
        raise NfcError(f'That tag is already "{clash["name"]}"')
    c.execute("UPDATE nfc_tags SET uid = ? WHERE id = ?", (uid, int(tid)))
    c.execute("DELETE FROM nfc_state WHERE key = 'unknown'")


def reader_seen(c, now=None):
    c.execute("INSERT OR REPLACE INTO nfc_state (key, value, at) VALUES ('reader', 'ok', ?)", (now or time.time(),))


def state(c, now=None):
    now = now or time.time()
    r = c.execute("SELECT at FROM nfc_state WHERE key = 'reader'").fetchone()
    u = c.execute("SELECT value, at FROM nfc_state WHERE key = 'unknown'").fetchone()
    return {"reader": bool(r and now - r["at"] < READER_FRESH), "reader_ever": bool(r),
            "unknown": u["value"] if u and now - u["at"] < 300 else ""}      # a tag nobody has set up, tapped in the last 5 minutes


def event(c, tag, payload, now=None):
    c.execute("INSERT INTO nfc_events (at, tag_id, name, payload) VALUES (?,?,?,?)", (now or time.time(), tag["id"] if tag else None, tag["name"] if tag else "", json.dumps(payload)))
    c.execute("DELETE FROM nfc_events WHERE id < (SELECT MAX(id) FROM nfc_events) - 200")


def events(c, after):
    last = c.execute("SELECT COALESCE(MAX(id), 0) FROM nfc_events").fetchone()[0]
    if after < 0:                                           # a screen that just opened: start from now, don't replay old taps
        return {"events": [], "last": last}
    rows = c.execute("SELECT * FROM nfc_events WHERE id > ? ORDER BY id LIMIT 20", (after,)).fetchall()
    return {"events": [{"id": r["id"], "at": r["at"], "name": r["name"], **json.loads(r["payload"])} for r in rows], "last": last}


def find(c, uid=None, tid=None):
    r = c.execute("SELECT * FROM nfc_tags WHERE id = ?", (int(tid),)).fetchone() if tid else c.execute("SELECT * FROM nfc_tags WHERE uid = ?", (clean_uid(uid),)).fetchone()
    return dict(r) if r else None


def tapped(c, tag, now=None):
    """What a tap on this tag means, apart from commands (the app runs those). Returns the payload for the screens."""
    now = now or time.time()
    c.execute("UPDATE nfc_tags SET taps = taps + 1, last = ? WHERE id = ?", (now, tag["id"]))
    kind, arg = tag["kind"], tag["arg"]
    if kind == "open":
        if arg in REALMS:
            return {"kind": "open", "go": [] if arg == "home" else [arg], "say": f"Opening {arg.capitalize()}"}
        p = c.execute("SELECT name, kind FROM projects WHERE name = ?", (arg,)).fetchone()
        if not p:
            return {"kind": "open", "say": f"{arg} doesn't exist any more. Edit this tag in NFC shortcuts.", "bad": True}
        return {"kind": "open", "go": ["school" if p["kind"] == "school" else "research", p["name"]], "say": f"Opening {p['name']}"}
    if kind == "app":
        return {"kind": "app", "app": arg, "say": f"Opening {tag['name']}"}
    if kind == "clock":
        running = c.execute("SELECT id, start FROM nfc_sessions WHERE tag_id = ? AND stop IS NULL", (tag["id"],)).fetchone()
        if running:
            c.execute("UPDATE nfc_sessions SET stop = ? WHERE id = ?", (now, running["id"]))
            total = c.execute("SELECT SUM(stop - start) FROM nfc_sessions WHERE tag_id = ? AND stop IS NOT NULL", (tag["id"],)).fetchone()[0]
            return {"kind": "clock", "say": f"Stopped {arg}: {span(now - running['start'])} this time, {span(total)} in total."}
        c.execute("INSERT INTO nfc_sessions (tag_id, label, start) VALUES (?,?,?)", (tag["id"], arg, now))
        return {"kind": "clock", "say": f"Started {arg}. Tap again when you stop."}
    if kind == "wake":
        return {"kind": "wake", "say": ""}                   # the app sends the wake signal
    return {"kind": "command", "command": arg}


def unknown(c, uid, now=None):
    c.execute("INSERT OR REPLACE INTO nfc_state (key, value, at) VALUES ('unknown', ?, ?)", (clean_uid(uid), now or time.time()))
    return {"kind": "unknown", "uid": clean_uid(uid), "say": "New tag. Open NFC shortcuts to choose what it does."}
