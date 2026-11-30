"""Tab rules, sessions, sleep, lock and spotlight for the PC's Chrome tabs (needs the Relay extension 0.4.1).

Rules first, AI only for leftovers:
  rules      Hari's own table on the Tabs page: a site ("github.com") or an address pattern ("docs.google.com/document*")
             -> a PiHub group name and colour. Applied the moment a rule is saved, and with "Sort my tabs now".
  leftovers  tabs no rule matched. Only if Hari taps "Suggest groups" are their titles and sites shown to the Pi's own
             small model, which proposes groups; nothing moves until he confirms.
  sessions   save a PiHub group's pages under a name and reopen them later (at most 12 pages, like any group).
  sleep      discard a group's tabs to free memory without closing them (chrome.tabs.discard).
  lock       a locked group is never closed by Pi Hub (the extension refuses).
  spotlight  search open tabs by title and address, tap one to bring it forward.

Only http(s) tabs are touched. Nothing is ever typed, clicked or sent into a tab. Routes are added by workspace.setup.
"""

import fnmatch
import json
import re
import time
from urllib.parse import urlsplit

import workspace
from workspace import COLORS, PREFIX, WorkspaceError

RULES_MAX = 60
SESSIONS_MAX = 40


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS workspace_rules (id INTEGER PRIMARY KEY, pattern TEXT NOT NULL, title TEXT NOT NULL,"
              " color TEXT NOT NULL DEFAULT 'blue', created REAL NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS workspace_sessions (id INTEGER PRIMARY KEY, name TEXT NOT NULL, pages TEXT NOT NULL,"
              " color TEXT NOT NULL DEFAULT 'blue', created REAL NOT NULL)")


# ---------------- rules ----------------

def clean_pattern(raw):
    """A site ("github.com", "*.github.com") or an address pattern with * ("docs.google.com/document*"). No scheme."""
    p = " ".join(str(raw or "").split()).lower()
    p = re.sub(r"^https?://", "", p)
    if p.startswith("*."):
        p = p[2:]
    if not p or len(p) > 200 or " " in p:
        raise WorkspaceError("Type a site like github.com, or an address like docs.google.com/document*")
    host = re.split(r"[/*?]", p, maxsplit=1)[0]
    if host and not re.fullmatch(r"[a-z0-9.-]+(:\d+)?", host):
        raise WorkspaceError("That site name has characters a web address can't have")
    if "/" not in p and "*" not in p and not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+|localhost(:\d+)?", p):
        raise WorkspaceError("Type a whole site name, like github.com")
    return p


def group_name(raw):
    t = " ".join(str(raw or "").split())
    t = t[len(PREFIX):].strip() if t.startswith(PREFIX) else t
    if not t:
        raise WorkspaceError("Give the group a name")
    return t[:40]


def matches(pattern, url):
    try:
        u = urlsplit(url)
    except ValueError:
        return False
    if u.scheme not in ("http", "https") or not u.hostname:
        return False
    host = u.hostname.lower() + (f":{u.port}" if u.port else "")
    if "/" not in pattern and "*" not in pattern:                     # a site: itself and its subdomains
        bare = u.hostname.lower()
        return bare == pattern or bare.endswith("." + pattern) or host == pattern
    target = (host + (u.path or "/") + (("?" + u.query) if u.query else "")).lower()
    return fnmatch.fnmatchcase(target, pattern) or (not pattern.endswith("*") and fnmatch.fnmatchcase(target, pattern + "*"))


def rules(c):
    return [dict(r) for r in c.execute("SELECT id, pattern, title, color FROM workspace_rules ORDER BY id")]


def add_rule(c, pattern, title, color="blue"):
    pattern, title = clean_pattern(pattern), group_name(title)
    if c.execute("SELECT COUNT(*) FROM workspace_rules").fetchone()[0] >= RULES_MAX:
        raise WorkspaceError(f"Keep it to {RULES_MAX} rules")
    if c.execute("SELECT 1 FROM workspace_rules WHERE pattern = ?", (pattern,)).fetchone():
        c.execute("UPDATE workspace_rules SET title = ?, color = ? WHERE pattern = ?", (title, color if color in COLORS else "blue", pattern))
    else:
        c.execute("INSERT INTO workspace_rules (pattern, title, color, created) VALUES (?,?,?,?)", (pattern, title, color if color in COLORS else "blue", time.time()))
    return rules(c)


def rule_for(rule_list, url):
    return next((r for r in rule_list if matches(r["pattern"], url)), None)


def sort_plan(rule_list, tabs):
    """(groups to make per profile, leftovers). Pinned tabs, tabs in your own (non-PiHub) groups and tabs already in the
    right group are left alone. Leftovers are web tabs no rule matched and not already in a PiHub group."""
    groups, leftovers = {}, []
    for t in tabs:
        url = str(t.get("url") or "")
        if not re.match(r"^https?://", url) or t.get("pinned"):
            continue
        in_group = str(t.get("group") or "")
        if in_group and not in_group.startswith(PREFIX):
            continue
        r = rule_for(rule_list, url)
        if not r:
            if not in_group:
                leftovers.append({k: t.get(k) for k in ("profile", "id", "title", "url", "host")})
            continue
        title = PREFIX + r["title"]
        if in_group == title:
            continue
        g = groups.setdefault((t.get("profile") or "", title), {"profile": t.get("profile") or "", "title": title, "color": r["color"], "tabIds": []})
        g["tabIds"].append(t.get("id"))
    return list(groups.values()), leftovers


async def all_tabs(app, profile=""):
    q = f"?profile={profile}" if profile else ""
    return (await app["hub_call"](app, "GET", "/api/tabs/list" + q, timeout=20)).get("tabs") or []


async def apply_groups(app, groups):
    done, by_profile = [], {}
    for g in groups:
        by_profile.setdefault(g["profile"], []).append({"title": g["title"], "color": g.get("color", "blue"), "tabIds": g["tabIds"]})
    for profile, gs in by_profile.items():
        done.append(await app["hub_call"](app, "POST", "/api/tabs/group", {"profile": profile, "groups": gs}, timeout=30))
    return {"grouped": sum(d.get("grouped", 0) for d in done), "groups": sorted({t for d in done for t in d.get("groups") or []})}


async def tidy(app, profile=""):
    with app["db"]() as c:
        rule_list = rules(c)
    groups, leftovers = sort_plan(rule_list, await all_tabs(app, profile))
    out = await apply_groups(app, groups) if groups else {"grouped": 0, "groups": []}
    return {**out, "leftovers": leftovers[:60]}


# ---------------- AI for leftovers (the Pi's own model; only when asked; Hari confirms) ----------------

SUGGEST = ("You sort browser tabs into a few groups. You get numbered tabs (title and site) and the group names already in use. "
           "Put tabs that belong together in one group; reuse an existing name when it fits; leave a tab out if nothing fits. "
           'Reply with JSON only: {"groups":[{"name":"short name","tabs":[1,2]}]}. At most 6 groups, names of 1-3 words.')


def parse_suggestion(data, leftovers):
    out, used = [], set()
    for g in (data or {}).get("groups") or []:
        if not isinstance(g, dict):
            continue
        try:
            name = group_name(g.get("name"))
        except WorkspaceError:
            continue
        picked = []
        for n in g.get("tabs") or []:
            try:
                i = int(n) - 1
            except (TypeError, ValueError):
                continue
            if 0 <= i < len(leftovers) and i not in used:
                used.add(i)
                picked.append(leftovers[i])
        if picked:
            out.append({"title": name, "tabs": picked})
    return out[:6]


async def suggest(app, leftovers):
    import brain
    leftovers = [t for t in leftovers if re.match(r"^https?://", str(t.get("url") or ""))][:40]
    if not leftovers:
        raise WorkspaceError("There are no leftover tabs to sort")
    with app["db"]() as c:
        names = sorted({r["title"] for r in rules(c)})
    listing = "\n".join(f"{i + 1}. {str(t.get('title') or '')[:100]} ({t.get('host') or urlsplit(t['url']).hostname})" for i, t in enumerate(leftovers))
    data = await brain.organizer(app, app["cfg"], SUGGEST, f"Groups already in use: {', '.join(names) or 'none'}\n\nTabs:\n{listing}", as_json=True, timeout=120)
    if data is None:
        raise WorkspaceError("The Pi's model isn't answering right now. Add a rule for these sites instead.")
    return parse_suggestion(data, leftovers)


# ---------------- sessions ----------------

def sessions(c):
    return [{**dict(r), "pages": json.loads(r["pages"])} for r in c.execute("SELECT * FROM workspace_sessions ORDER BY created DESC")]


def save_session(c, name, pages, color="blue"):
    name = group_name(name)
    kept, refused = workspace.clean_tabs([{"url": p.get("url"), "label": p.get("title")} for p in pages or [] if isinstance(p, dict)])
    if not kept:
        raise WorkspaceError("That group has no web pages to save")
    if c.execute("SELECT COUNT(*) FROM workspace_sessions").fetchone()[0] >= SESSIONS_MAX and not c.execute("SELECT 1 FROM workspace_sessions WHERE name = ?", (name,)).fetchone():
        raise WorkspaceError(f"Keep it to {SESSIONS_MAX} saved sessions; delete an old one first")
    c.execute("DELETE FROM workspace_sessions WHERE name = ?", (name,))
    sid = c.execute("INSERT INTO workspace_sessions (name, pages, color, created) VALUES (?,?,?,?)",
                    (name, json.dumps([{"url": t["url"], "title": t["label"]} for t in kept]), color if color in COLORS else "blue", time.time())).lastrowid
    return {"id": sid, "name": name, "pages": len(kept), "refused": refused}


# ---------------- spotlight ----------------

def spotlight(tabs, q, limit=30):
    words = [w for w in str(q or "").lower().split() if w][:6]
    found = []
    for t in tabs:
        url = str(t.get("url") or "")
        if not re.match(r"^https?://", url):
            continue
        title = str(t.get("title") or "")
        hay = f"{title} {url}".lower()
        if not all(w in hay for w in words):
            continue
        score = sum(3 if w in title.lower() else 1 for w in words) + (2 if words and title.lower().startswith(words[0]) else 0)
        found.append((score, {k: t.get(k) for k in ("profile", "id", "title", "url", "host", "group", "asleep")}))
    found.sort(key=lambda x: -x[0])
    return [t for _, t in found[:limit]]


# ---------------- routes ----------------

def _profile(b):
    return str(b.get("profile") or "")[:60]


async def api_rules(request):
    with request.app["db"]() as c:
        return {"rules": rules(c), "colors": list(COLORS)}


async def api_rule_add(request):
    b = await workspace._body(request)
    with request.app["db"]() as c:
        out = {"rules": add_rule(c, b.get("pattern"), b.get("title"), str(b.get("color") or "blue"))}
    try:                                    # rules apply the moment they're saved
        out["applied"] = await tidy(request.app, _profile(b))
    except Exception as e:                  # PC off or old extension: the rule is still saved
        out["applied"], out["note"] = None, f"Saved. It applies when Chrome is reachable ({e})."
    return out


async def api_rule_delete(request):
    b = await workspace._body(request)
    with request.app["db"]() as c:
        c.execute("DELETE FROM workspace_rules WHERE id = ?", (workspace._int(b.get("id")),))
        return {"rules": rules(c)}


async def api_tidy(request):
    return await tidy(request.app, _profile(await workspace._body(request)))


async def api_suggest(request):
    b = await workspace._body(request)
    return {"groups": await suggest(request.app, b.get("tabs") or []), "note": "Only the titles and sites of these tabs were shown to the Pi's own model."}


async def api_suggest_apply(request):
    """Hari confirmed (and maybe edited) the suggested groups. Optionally remember them as site rules."""
    b = await workspace._body(request)
    groups = []
    for g in (b.get("groups") or [])[:10]:
        title = PREFIX + group_name(g.get("title"))
        color = g.get("color") if g.get("color") in COLORS else "cyan"
        for t in g.get("tabs") or []:
            if not re.match(r"^https?://", str(t.get("url") or "https://")):
                continue
            hit = next((x for x in groups if x["profile"] == str(t.get("profile") or "") and x["title"] == title), None)
            if not hit:
                hit = {"profile": str(t.get("profile") or ""), "title": title, "color": color, "tabIds": []}
                groups.append(hit)
            hit["tabIds"].append(workspace._int(t.get("id")))
    if not groups:
        raise WorkspaceError("Nothing to group")
    out = await apply_groups(request.app, groups)
    if b.get("remember"):
        with request.app["db"]() as c:
            for g in b.get("groups") or []:
                for t in g.get("tabs") or []:
                    host = urlsplit(str(t.get("url") or "")).hostname or ""
                    if host:
                        try:
                            add_rule(c, host[4:] if host.startswith("www.") else host, g.get("title"), g.get("color") or "cyan")
                        except WorkspaceError:
                            pass
            out["rules"] = rules(c)
    return out


async def api_sessions(request):
    with request.app["db"]() as c:
        return {"sessions": sessions(c)}


async def api_session_save(request):
    b = await workspace._body(request)
    title = workspace.full_title(b.get("title"))
    got = await request.app["hub_call"](request.app, "GET", f"/api/groups/pages?title={_q(title)}" + (f"&profile={_q(_profile(b))}" if _profile(b) else ""), timeout=20)
    with request.app["db"]() as c:
        return save_session(c, b.get("name") or title, got.get("pages") or [], str(b.get("color") or "blue"))


async def api_session_open(request):
    b = await workspace._body(request)
    with request.app["db"]() as c:
        r = c.execute("SELECT * FROM workspace_sessions WHERE id = ?", (workspace._int(b.get("id")),)).fetchone()
    if not r:
        raise WorkspaceError("That session is gone")
    pages = [p["url"] for p in json.loads(r["pages"])]
    body = {"title": r["name"], "color": r["color"], "urls": pages, "focus": b.get("focus", True) is not False}
    if _profile(b):
        body["profile"] = _profile(b)
    return await request.app["hub_call"](request.app, "POST", "/api/groups/open", body, timeout=45)


async def api_session_delete(request):
    b = await workspace._body(request)
    with request.app["db"]() as c:
        c.execute("DELETE FROM workspace_sessions WHERE id = ?", (workspace._int(b.get("id")),))
        return {"sessions": sessions(c)}


async def api_sleep(request):
    b = await workspace._body(request)
    return await request.app["hub_call"](request.app, "POST", "/api/groups/sleep", {"title": workspace.full_title(b.get("title")), "profile": _profile(b)}, timeout=30)


async def api_lock(request):
    b = await workspace._body(request)
    return await request.app["hub_call"](request.app, "POST", "/api/groups/lock", {"title": workspace.full_title(b.get("title")), "profile": _profile(b),
                                                                                    "locked": b.get("locked") is not False}, timeout=20)


async def api_spotlight(request):
    return {"tabs": spotlight(await all_tabs(request.app), request.query.get("q", ""))}


async def api_focus(request):
    b = await workspace._body(request)
    return await request.app["hub_call"](request.app, "POST", "/api/tabs/focus", {"profile": _profile(b), "tabId": workspace._int(b.get("id"))}, timeout=20)


def _q(s):
    from urllib.parse import quote
    return quote(str(s or ""), safe="")


def routes(err):
    from aiohttp import web
    w = "/api/workspace"
    return [web.get(w + "/rules", err(api_rules)), web.post(w + "/rules", err(api_rule_add)), web.post(w + "/rules/delete", err(api_rule_delete)),
            web.post(w + "/tidy", err(api_tidy)), web.post(w + "/suggest", err(api_suggest)), web.post(w + "/suggest/apply", err(api_suggest_apply)),
            web.get(w + "/sessions", err(api_sessions)), web.post(w + "/sessions/save", err(api_session_save)),
            web.post(w + "/sessions/open", err(api_session_open)), web.post(w + "/sessions/delete", err(api_session_delete)),
            web.post(w + "/sleep", err(api_sleep)), web.post(w + "/lock", err(api_lock)),
            web.get(w + "/spotlight", err(api_spotlight)), web.post(w + "/focus", err(api_focus))]
