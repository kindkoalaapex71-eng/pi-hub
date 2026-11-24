# Research Hub - your own devices, and Ink (handwritten pages).
#
# Devices: a small gadget you built (an ESP32 pocket button, a pen, a sensor) can talk to the hub. You add it on the
# touchscreen and it gets its own key, shown once. The gadget sends that key with everything. A device can do only
# three things: say a button was pressed, send a typed note (it lands in your inbox), or send pen strokes (they land
# on an Ink page). It can also ask for messages you queued for it. It can read nothing else on the hub.
# Devices use their own door (config "device_port"), which is closed unless you set it, so the rest of the hub is
# never opened to your Wi-Fi.
#
# Ink: pages you write on with a stylus. Each page is a list of strokes, saved on this Pi, with older versions kept.

import hashlib
import json
import secrets
import time

KINDS = {"button": "Pocket button", "pen": "Pen", "sensor": "Sensor", "other": "Something else"}
MAX_STROKES, MAX_POINTS, KEEP_VERSIONS, VERSION_GAP = 6000, 4000, 20, 300


class DeviceError(ValueError):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS devices (id INTEGER PRIMARY KEY, name TEXT, kind TEXT, key_hash TEXT UNIQUE, last_seen REAL, last_event TEXT DEFAULT '', created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS device_events (id INTEGER PRIMARY KEY, device_id INTEGER, type TEXT, text TEXT DEFAULT '', at REAL, seen INTEGER DEFAULT 0)")
    c.execute("CREATE TABLE IF NOT EXISTS device_outbox (id INTEGER PRIMARY KEY, device_id INTEGER, text TEXT, at REAL, taken REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS ink_docs (id INTEGER PRIMARY KEY, title TEXT, strokes TEXT DEFAULT '[]', height INTEGER DEFAULT 1400, created REAL, updated REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS ink_versions (id INTEGER PRIMARY KEY, doc_id INTEGER, strokes TEXT, at REAL)")


def _hash(key):
    return hashlib.sha256(str(key).encode("utf-8")).hexdigest()


# ---------------- devices ----------------

def listing(c):
    out = []
    for r in c.execute("SELECT id, name, kind, last_seen, last_event, created FROM devices ORDER BY id"):
        d = dict(r)
        d["kind_name"] = KINDS.get(d["kind"], "Device")
        d["waiting"] = c.execute("SELECT COUNT(*) FROM device_outbox WHERE device_id = ? AND taken IS NULL", (d["id"],)).fetchone()[0]
        out.append(d)
    return out


def add(c, name, kind):
    name = " ".join(str(name or "").split())[:40]
    if not name:
        raise DeviceError("Give the device a name first")
    if kind not in KINDS:
        raise DeviceError("Pick what kind of device it is")
    if c.execute("SELECT COUNT(*) FROM devices").fetchone()[0] >= 20:
        raise DeviceError("That's the most devices it keeps. Remove one first.")
    key = "dev_" + secrets.token_urlsafe(24)
    did = c.execute("INSERT INTO devices (name, kind, key_hash, created) VALUES (?,?,?,?)", (name, kind, _hash(key), time.time())).lastrowid
    return did, key                                # the key is shown once and never stored


def remove(c, did):
    for table in ("device_events", "device_outbox"):
        c.execute(f"DELETE FROM {table} WHERE device_id = ?", (int(did),))
    c.execute("DELETE FROM devices WHERE id = ?", (int(did),))


def who(c, key):
    r = c.execute("SELECT * FROM devices WHERE key_hash = ?", (_hash(key or ""),)).fetchone() if key else None
    if not r:
        raise DeviceError("unknown device key")
    return dict(r)


def queue(c, did, text):
    text = str(text or "").strip()[:500]
    if not text:
        raise DeviceError("Type the message first")
    c.execute("INSERT INTO device_outbox (device_id, text, at) VALUES (?,?,?)", (int(did), text, time.time()))


def take(c, dev, now=None):
    rows = [dict(r) for r in c.execute("SELECT id, text, at FROM device_outbox WHERE device_id = ? AND taken IS NULL ORDER BY id LIMIT 10", (dev["id"],))]
    c.executemany("UPDATE device_outbox SET taken = ? WHERE id = ?", [(now or time.time(), r["id"]) for r in rows])
    c.execute("UPDATE devices SET last_seen = ? WHERE id = ?", (now or time.time(), dev["id"]))
    return rows


def event(c, dev, body, now=None):
    """One thing a device says. -> a short word about what the hub did with it."""
    now = now or time.time()
    kind = str(body.get("type") or "")
    if kind == "button":
        text, did = str(body.get("text") or "")[:120], "noted"
    elif kind == "note":
        text = str(body.get("text") or "").strip()[:4000]
        if not text:
            raise DeviceError("empty note")
        c.execute("INSERT INTO inbox (kind, title, text, status, created) VALUES ('text', ?, ?, 'new', ?)", (f"From {dev['name']}", text, now))
        did = "in your inbox"
    elif kind == "strokes":
        doc = ink_target(c, body.get("page"), dev["name"], now)
        n = ink_append(c, doc, body.get("strokes"), now)
        text, did = f"{n} strokes on {doc['title']}", f"on page {doc['id']}"
    else:
        raise DeviceError("a device can send button, note or strokes")
    c.execute("INSERT INTO device_events (device_id, type, text, at) VALUES (?,?,?,?)", (dev["id"], kind, text[:300], now))
    c.execute("DELETE FROM device_events WHERE device_id = ? AND id NOT IN (SELECT id FROM device_events WHERE device_id = ? ORDER BY id DESC LIMIT 200)", (dev["id"], dev["id"]))
    c.execute("UPDATE devices SET last_seen = ?, last_event = ? WHERE id = ?", (now, {"button": "Button pressed", "note": "Sent a note", "strokes": "Sent pen strokes"}[kind], dev["id"]))
    return did


def fresh_events(c, mark=False):
    rows = [dict(r) for r in c.execute("SELECT e.id, e.type, e.text, e.at, d.name FROM device_events e JOIN devices d ON d.id = e.device_id WHERE e.seen = 0 ORDER BY e.id DESC LIMIT 10")]
    if mark:
        c.execute("UPDATE device_events SET seen = 1")
    return rows


def starter(kind, address, key):
    """MicroPython for an ESP32, with the address and key filled in. Written to the published MicroPython API; not run on a real board here."""
    head = f'''# Pi Hub {KINDS.get(kind, "device")} - MicroPython for an ESP32. Put your Wi-Fi name and password in, then save as main.py.
import network, time, urequests, machine

WIFI, PASSWORD = "your wifi name", "your wifi password"
HUB = "{address}"            # the Pi's address on your Wi-Fi and its device port
KEY = "{key}"                # this device's own key. Keep it on the device only.

wlan = network.WLAN(network.STA_IF); wlan.active(True); wlan.connect(WIFI, PASSWORD)
while not wlan.isconnected():
    time.sleep(0.3)

def say(body):
    r = urequests.post(HUB + "/api/device/event", json=body, headers={{"X-Device-Key": KEY}})
    r.close()
'''
    if kind == "pen":
        return head + '''
# Send strokes as lists of [x, y] points (0 to 1100 across, any height down). Fill pts from your sensor.
def send_stroke(pts):
    say({"type": "strokes", "strokes": [{"p": pts}]})

send_stroke([[100, 100], [160, 140], [220, 100]])      # a test mark, so you can see it arrive on the page
'''
    return head + '''
button = machine.Pin(0, machine.Pin.IN, machine.Pin.PULL_UP)      # the BOOT button on most ESP32 boards
while True:
    if button.value() == 0:
        say({"type": "button"})
        time.sleep(0.6)          # one press, one message
    time.sleep(0.03)
'''


# ---------------- ink ----------------

def clean_strokes(strokes):
    out = []
    for s in strokes if isinstance(strokes, list) else []:
        pts = []
        for p in (s.get("p") if isinstance(s, dict) else None) or []:
            try:
                pts.append([round(float(p[0]), 1), round(float(p[1]), 1)] + ([round(max(0.0, min(1.0, float(p[2]))), 2)] if len(p) > 2 else []))
            except (TypeError, ValueError, IndexError):
                continue
        if pts:
            color = str(s.get("c") or "#1c2942")
            out.append({"c": color if len(color) <= 9 and color.startswith("#") else "#1c2942", "s": max(1.0, min(40.0, float(s.get("s") or 4))) if isinstance(s.get("s"), (int, float)) else 4.0, "p": pts[:MAX_POINTS]})
    return out[:MAX_STROKES]


def ink_list(c):
    return [{"id": r["id"], "title": r["title"], "updated": r["updated"], "created": r["created"], "strokes": r["n"]}
            for r in c.execute("SELECT id, title, updated, created, json_array_length(strokes) AS n FROM ink_docs ORDER BY updated DESC")]


def ink_new(c, title="", now=None):
    now = now or time.time()
    title = " ".join(str(title or "").split())[:80] or time.strftime("Page from %b %d, %I:%M %p", time.localtime(now)).replace(" 0", " ")
    return c.execute("INSERT INTO ink_docs (title, created, updated) VALUES (?,?,?)", (title, now, now)).lastrowid


def ink_get(c, did):
    r = c.execute("SELECT * FROM ink_docs WHERE id = ?", (int(did),)).fetchone()
    if not r:
        raise DeviceError("That page isn't saved here any more")
    d = dict(r)
    d["strokes"] = json.loads(d["strokes"] or "[]")
    d["versions"] = [dict(v) for v in c.execute("SELECT id, at, json_array_length(strokes) AS strokes FROM ink_versions WHERE doc_id = ? ORDER BY id DESC", (d["id"],))]
    return d


def _keep_version(c, doc, now):
    last = c.execute("SELECT MAX(at) FROM ink_versions WHERE doc_id = ?", (doc["id"],)).fetchone()[0]
    if doc["strokes"] and (not last or now - last >= VERSION_GAP):
        c.execute("INSERT INTO ink_versions (doc_id, strokes, at) VALUES (?,?,?)", (doc["id"], json.dumps(doc["strokes"]), doc["updated"]))
        c.execute("DELETE FROM ink_versions WHERE doc_id = ? AND id NOT IN (SELECT id FROM ink_versions WHERE doc_id = ? ORDER BY id DESC LIMIT ?)", (doc["id"], doc["id"], KEEP_VERSIONS))


def ink_save(c, did, strokes=None, title=None, now=None):
    now = now or time.time()
    doc = ink_get(c, did)
    if strokes is not None:
        _keep_version(c, doc, now)                 # what was there before this save can be brought back
        new = clean_strokes(strokes)
        height = max(1400, int(max((p[1] for s in new for p in s["p"]), default=0)) + 900)
        c.execute("UPDATE ink_docs SET strokes = ?, height = ?, updated = ? WHERE id = ?", (json.dumps(new), height, now, doc["id"]))
    if title is not None and " ".join(str(title).split()):
        c.execute("UPDATE ink_docs SET title = ? WHERE id = ?", (" ".join(str(title).split())[:80], doc["id"]))
    return ink_get(c, did)


def ink_restore(c, did, version_id, now=None):
    v = c.execute("SELECT strokes FROM ink_versions WHERE id = ? AND doc_id = ?", (int(version_id), int(did))).fetchone()
    if not v:
        raise DeviceError("That older version is gone")
    return ink_save(c, did, json.loads(v["strokes"]), now=now)


def ink_delete(c, did):
    c.execute("DELETE FROM ink_versions WHERE doc_id = ?", (int(did),))
    c.execute("DELETE FROM ink_docs WHERE id = ?", (int(did),))


def ink_target(c, page, device_name, now):
    """The page a device writes on: the one it names, or its own page (made the first time)."""
    if page:
        return ink_get(c, page)
    title = f"From {device_name}"
    r = c.execute("SELECT id FROM ink_docs WHERE title = ? ORDER BY id DESC LIMIT 1", (title,)).fetchone()
    return ink_get(c, r["id"] if r else ink_new(c, title, now))


def ink_append(c, doc, strokes, now=None):
    new = clean_strokes(strokes)
    if not new:
        raise DeviceError("no strokes")
    ink_save(c, doc["id"], (doc["strokes"] + new)[-MAX_STROKES:], now=now)
    return len(new)
