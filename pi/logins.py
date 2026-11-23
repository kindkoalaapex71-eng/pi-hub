# Research Hub - Logins: one place to see which of your accounts Chrome on the PC is signed in to, and to sign in.
#
# The hub never sees, types or saves a password. "Sign in" opens the real sign-in page in Chrome on the PC; you type
# your password there and Chrome keeps it, like always. This file only keeps the list of sites (a name and a link)
# and asks Chrome one question per site: "does this page open, or does it send you to a sign-in page?"

import time
from urllib.parse import urlsplit

import pages

BUILT_IN = [
    {"key": "google", "name": "Google", "what": "Docs, Drive, Gmail and Gemini", "check": "https://docs.google.com/document/u/0/", "open": "https://accounts.google.com/"},
    {"key": "github", "name": "GitHub", "what": "Your code", "check": "https://github.com/settings/profile", "open": "https://github.com/login"},
]
MAX_CUSTOM = 12


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS logins (id INTEGER PRIMARY KEY, name TEXT, url TEXT UNIQUE, added REAL)")
    # Saved passwords. They are locked with your PIN on the touchscreen before they get here, so this table holds
    # only scrambled text: the Pi never sees the PIN or a password, and neither does anything that reads this file.
    c.execute("CREATE TABLE IF NOT EXISTS login_keeper (key TEXT PRIMARY KEY, box TEXT, saved REAL)")


KEEPER_META = "_keeper"          # the row that holds the salt and a locked test word (to tell a right PIN from a wrong one)
BOX_MAX = 4000


def keeper(c):
    rows = {r["key"]: r["box"] for r in c.execute("SELECT key, box FROM login_keeper")}
    meta = rows.pop(KEEPER_META, None)
    return {"meta": meta, "boxes": rows}


def keeper_put(c, key, box):
    key, box = str(key or "")[:80], str(box or "")
    if not key or not box or len(box) > BOX_MAX:
        raise pages.PageError("That couldn't be saved")
    if key != KEEPER_META and not c.execute("SELECT 1 FROM login_keeper WHERE key = ?", (KEEPER_META,)).fetchone():
        raise pages.PageError("Set a PIN first")
    if key == KEEPER_META and c.execute("SELECT 1 FROM login_keeper WHERE key = ?", (KEEPER_META,)).fetchone():
        raise pages.PageError("A PIN is already set. Start over to choose a new one.")
    c.execute("INSERT INTO login_keeper (key, box, saved) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET box = excluded.box, saved = excluded.saved", (key, box, time.time()))


def keeper_drop(c, key=None):
    """One saved password, or with no key everything including the PIN (starting over)."""
    if key:
        c.execute("DELETE FROM login_keeper WHERE key = ?", (str(key),))
    else:
        c.execute("DELETE FROM login_keeper")


def all_logins(c):
    """Built-in ones, a Canvas for each school page on Canvas, then the ones you added."""
    out = [dict(b, custom=False) for b in BUILT_IN]
    seen = set()
    for r in c.execute("SELECT url, kind FROM school_sources ORDER BY id"):
        u = urlsplit(r["url"])
        base = f"{u.scheme}://{u.netloc}"
        if (r["kind"] == "canvas" or (u.hostname or "").endswith(".instructure.com")) and base not in seen:
            seen.add(base)
            out.append({"key": "canvas:" + u.netloc, "name": "Canvas", "what": u.hostname, "check": base + "/api/v1/users/self", "open": base + "/login", "custom": False})
    for r in c.execute("SELECT * FROM logins ORDER BY id"):
        out.append({"key": f"custom:{r['id']}", "id": r["id"], "name": r["name"], "what": urlsplit(r["url"]).hostname, "check": r["url"], "open": r["url"], "custom": True})
    return out


def add(c, name, url):
    url = pages.clean_url(url)
    name = " ".join(str(name or "").split())[:40] or (urlsplit(url).hostname or "").removeprefix("www.")
    if c.execute("SELECT 1 FROM logins WHERE url = ?", (url,)).fetchone():
        raise pages.PageError("That site is already on your list")
    if c.execute("SELECT COUNT(*) FROM logins").fetchone()[0] >= MAX_CUSTOM:
        raise pages.PageError("That's the most sites it keeps. Remove one first.")
    return c.execute("INSERT INTO logins (name, url, added) VALUES (?,?,?)", (name, url, time.time())).lastrowid


def delete(c, lid):
    c.execute("DELETE FROM logins WHERE id = ?", (int(lid),))


def verdict(res):
    """in = the page opened; out = it sent you to a sign-in page; unknown = couldn't tell."""
    if not res or res.get("error") and not res.get("status"):
        return "unknown"
    if res.get("signed_out"):
        return "out"
    return "in" if res.get("status") == 200 else "unknown"
