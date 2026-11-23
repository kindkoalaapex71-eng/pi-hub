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
