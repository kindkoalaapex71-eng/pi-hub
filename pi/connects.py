"""Pages you connected from Chrome with Coco's bubble (extension 0.5.0).

About once a minute the Pi checks in with the hub on the PC: it sends its list of classes, research and projects (so
the bubble can offer them) and picks up the pages waiting for it. Each page goes where you said:
- Canvas ("All my classes", or any Canvas page) goes on School pages and gets checked, like adding it by hand.
- Anything else is saved as a link in the class, research topic or project you picked. A new name becomes a new one.
Then the Pi tells the hub what it did, so the page isn't picked up twice.
"""
import asyncio
import time
from urllib.parse import urlsplit

import brain
import pages

EVERY = 60
_hooks = {}


def places(c):
    """Classes, research and projects, for the bubble. Office ones stay off the PC's list."""
    try:
        office = {r["project"] for r in c.execute("SELECT DISTINCT project FROM mystuff WHERE place = 'office'")}
    except Exception:
        office = set()
    return [{"name": r["name"], "kind": r["kind"] or "general"} for r in c.execute("SELECT name, kind FROM projects ORDER BY name")
            if r["name"] not in office and r["name"] != "General"]


def is_canvas(url):
    return (urlsplit(url).hostname or "").endswith(".instructure.com")


def file_one(c, item, add_note, now=None):
    """Put one connected page where it belongs. -> (what happened, school source id to check or None)."""
    url, title = str(item.get("url") or ""), str(item.get("title") or "")
    if is_canvas(url) and (item.get("all_classes") or item.get("kind") == "school"):
        u = urlsplit(url)
        src = f"{u.scheme}://{u.netloc}" if item.get("all_classes") else url
        try:
            sid = pages.add_source(c, src)
        except pages.PageError as e:
            if "already" in str(e):
                return "already on School pages", None
            return str(e), None
        return "added to School pages", sid
    place = " ".join(str(item.get("place") or "").split())[:60]
    if not place:
        return "skipped: it didn't say what it's for", None
    kind = item.get("kind") if item.get("kind") in brain.PROJECT_KINDS else "general"
    fresh = not c.execute("SELECT 1 FROM projects WHERE name = ?", (place,)).fetchone()
    if fresh:
        c.execute("INSERT INTO projects (name, kind) VALUES (?, ?)", (place, kind))
    add_note(c, place, f"{title or urlsplit(url).hostname}\n{url}\n\n(Connected from Chrome)")
    return ("made " if fresh else "saved in ") + place, None


async def sync_once(app):
    """One check-in with the PC hub. -> how many pages were filed."""
    hub, db = _hooks["hub"], app["db"]
    with db() as c:
        mine = places(c)
    waiting = (await hub(app, "POST", "/api/connects/sync", {"places": mine}, timeout=20)).get("waiting") or []
    if not waiting:
        return 0
    results, checks = {}, []
    for item in waiting:
        with db() as c:
            what, sid = file_one(c, item, _hooks["add_note"])
        results[item["id"]] = what
        if sid:
            checks.append(sid)
    for sid in checks:
        _hooks["page_check_start"](app, sid)
    await hub(app, "POST", "/api/connects/done", {"results": results}, timeout=20)
    return len(results)


async def _loop(app):
    await asyncio.sleep(20)
    while True:
        try:
            await sync_once(app)
        except Exception as e:                       # the PC is off or asleep: try again next time
            app["connects_error"] = (time.time(), str(e)[:200])
        await asyncio.sleep(EVERY)


async def _start(app):
    app["connects_task"] = asyncio.create_task(_loop(app))


async def _stop(app):
    t = app.get("connects_task")
    if t:
        t.cancel()


def setup(app, db, hub, add_note, page_check_start):
    """add_note(c, project, text) saves a link note; page_check_start(app, sid) checks a new School page."""
    _hooks.update(hub=hub, add_note=add_note, page_check_start=page_check_start)
    app.on_startup.append(_start)
    app.on_cleanup.append(_stop)
