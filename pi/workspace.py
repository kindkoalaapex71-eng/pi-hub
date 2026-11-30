"""Task workspaces: the browser tabs a task needs, opened on the PC in one named, coloured Chrome tab group.

Each kind of task works out its own pages:
  flow       a Research flow: the chat sites of its tab teammates
  ticket     a Factory ticket: its crew's chat sites, the repo's GitHub page (if its remote is on GitHub), local previews
  mission    a Mission Control mission: links saved on the mission and Resource Vault links for that project
  assistant  pages the assistant proposed with open_workspace (shown with an "Open them" tap unless
             the setting "Open task tabs automatically" is on)
  repo       the Coding agent page of a repo: its GitHub page and local previews

This only opens and arranges tabs (through the hub and the Relay extension 0.4.0). Nothing is ever typed, clicked or
sent into those tabs by this module. Closing or collapsing a group only happens when you tap it.
"""

import asyncio
import json
import re
import time
from urllib.parse import urlsplit

from aiohttp import web

PREFIX = "PiHub · "
MAX_TABS = 12
COLORS = ("grey", "blue", "red", "yellow", "green", "pink", "purple", "cyan", "orange")
KIND_COLOR = {"flow": "blue", "ticket": "green", "mission": "purple", "assistant": "cyan", "repo": "orange"}
KINDS = tuple(KIND_COLOR)
# Where a chat tab lives when the hub has never seen it: by the words in its name.
CHAT_SITES = (("chatgpt", "https://chatgpt.com/"), ("openai", "https://chatgpt.com/"), ("gpt", "https://chatgpt.com/"),
              ("gemini", "https://gemini.google.com/app"), ("claude", "https://claude.ai/new"),
              ("perplexity", "https://www.perplexity.ai/"), ("copilot", "https://copilot.microsoft.com/"),
              ("grok", "https://grok.com/"), ("deepseek", "https://chat.deepseek.com/"), ("mistral", "https://chat.mistral.ai/chat"))
MISSING = ("not open", "not connected", "No tab is registered", "its tab isn't open")


class WorkspaceError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS workspace_links (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, key TEXT NOT NULL,"
              " url TEXT NOT NULL, title TEXT NOT NULL DEFAULT '', created REAL NOT NULL)")
    c.execute("CREATE INDEX IF NOT EXISTS workspace_links_key ON workspace_links(kind, key, id)")
    c.execute("CREATE TABLE IF NOT EXISTS workspace_proposals (id INTEGER PRIMARY KEY, title TEXT NOT NULL, urls TEXT NOT NULL,"
              " project TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'new', created REAL NOT NULL)")


# ---------------- addresses ----------------

def clean_url(raw):
    """An http(s) address, or WorkspaceError. file:, chrome:, javascript:, data: and the like are refused."""
    text = str(raw or "").strip()
    if text and "://" not in text and re.fullmatch(r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}(/\S*)?", text):
        text = "https://" + text                       # "github.com/x/y" means the web page
    try:
        u = urlsplit(text)
    except ValueError:
        raise WorkspaceError("That isn't a web address")
    if u.scheme.lower() not in ("http", "https") or not u.hostname:
        raise WorkspaceError(f"Only http and https pages can be opened (not {u.scheme or 'that'}:)" if u.scheme else "That isn't a web address")
    if u.username or u.password:
        raise WorkspaceError("Addresses with a sign-in inside them aren't opened")
    return text[:2000]


def page_key(url):
    u = urlsplit(url)
    return (u.scheme.lower(), (u.hostname or "").lower(), u.port, u.path.rstrip("/"))


def clean_tabs(tabs):
    """[{url, label, chat?}] -> (kept, refused). Same page twice is kept once; at most MAX_TABS."""
    kept, refused, seen = [], [], set()
    for t in tabs or []:
        t = t if isinstance(t, dict) else {"url": t}
        try:
            url = clean_url(t.get("url"))
        except WorkspaceError as e:
            refused.append({"url": str(t.get("url") or "")[:200], "why": str(e)})
            continue
        key = ("chat", t["chat"]) if t.get("chat") else page_key(url)
        if key in seen:
            continue
        seen.add(key)
        kept.append({"url": url, "label": str(t.get("label") or urlsplit(url).hostname or url)[:80], **({"chat": t["chat"]} if t.get("chat") else {})})
    return kept[:MAX_TABS], refused


def chat_url(target, host=""):
    """The page a chat tab target (profile/name) lives on: the site it was registered on, or a guess from its name."""
    host = (host or "").strip().lower()
    if host and re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}(:\d+)?", host):
        return f"https://{host}/"
    name = target.split("/", 1)[-1].lower()
    return next((url for word, url in CHAT_SITES if word in name), "")


def title_for(kind, text):
    t = " ".join(str(text or "").split())[:50] or "Task"
    return {"flow": "Research: ", "ticket": "Ticket ", "mission": "Mission: ", "repo": "Code: "}.get(kind, "") + t


def full_title(title):
    t = " ".join(str(title or "").split())
    t = t[len(PREFIX):].strip() if t.startswith(PREFIX) else t
    return PREFIX + (t[:60] or "Task")


# ---------------- what the hub can see ----------------

async def hub_state(app):
    try:
        return await app["hub_call"](app, "GET", "/api/state", timeout=8)
    except Exception:
        return None


def chat_status(st, target):
    """(registered, open, host) for profile/name in the hub's state."""
    profile, _, name = target.partition("/")
    for t in ((st or {}).get("profiles") or {}).get(profile) or []:
        if t.get("name") == name:
            return True, bool(t.get("open", True)), t.get("host") or ""
    return False, False, ""


def chat_tab(st, target, label=""):
    """A tab entry for a chat target, or None when there is no way to know its page."""
    _, _, host = chat_status(st, target)
    url = chat_url(target, host)
    return {"url": url, "label": label or f"{target.split('/', 1)[-1]} chat", "chat": target} if url else None


# ---------------- each task's pages ----------------

def _flow_targets(c, fid):
    import flows
    import brain
    try:
        flow = flows.get(c, fid)
    except flows.FlowError:
        raise WorkspaceError("That question is gone")
    ids = list(dict.fromkeys(i for s in flow["steps"] for i in s.get("members") or []))
    try:
        members = brain.get_members(c, ids)
    except Exception:
        members = [dict(r) for r in c.execute(f"SELECT * FROM members WHERE id IN ({','.join('?' * len(ids))})", ids)] if ids else []
    targets = [(m["target"], m["name"]) for m in members if m.get("kind") == "tab" and "/" in str(m.get("target") or "")]
    done = flow["status"] not in ("review", "running")
    return flow, targets, done


def _ticket_bits(c, tid):
    import factory
    import factory_crew
    try:
        t = factory.public(c, factory.row(c, int(tid)), events=False)
    except factory.FactoryError:
        raise WorkspaceError("No such ticket")
    crew = t.get("crew") or {}
    if not crew and t["state"] == "queued":
        crew = factory_crew.settings(c, t["repo"])
    people = [crew.get("builder") or ""] + list(crew.get("members") or []) + [crew.get("planner") or "", crew.get("integrator") or "", crew.get("reviewer") or ""]
    targets = list(dict.fromkeys(p[4:] for p in people if str(p).startswith("tab:")))
    return t, targets, t["state"] in factory.DONE


def mission_links(c, project):
    rows = [dict(r) for r in c.execute("SELECT id, url, title FROM workspace_links WHERE kind='mission' AND key=? ORDER BY id", (project,))]
    return rows


def vault_links(c, project):
    """Resource Vault links filed under the project or tagged with its name; unread and reading ones first."""
    try:
        rows = c.execute("SELECT url, title, tags, status, project FROM vault_links ORDER BY CASE status WHEN 'reading' THEN 0 WHEN 'unread' THEN 1 ELSE 2 END, updated DESC LIMIT 300").fetchall()
    except Exception:
        return []
    want, out = project.strip().lower(), []
    for r in rows:
        try:
            tags = [str(x).strip().lower() for x in json.loads(r["tags"] or "[]")]
        except (TypeError, ValueError):
            tags = []
        if (r["project"] or "").strip().lower() == want or want in tags:
            out.append({"url": r["url"], "label": r["title"] or r["url"]})
    return out


async def repo_links(app, repo):
    try:
        r = await app["hub_call"](app, "GET", "/api/repo-links?name=" + re.sub(r"[^A-Za-z0-9._-]", "", repo)[:100], timeout=15)
    except Exception:
        return []
    out = [{"url": r["github"], "label": "GitHub: " + repo}] if r.get("github") else []
    return out + [{"url": u, "label": "Preview " + (urlsplit(u).netloc or u)} for u in r.get("previews") or []]


async def plan(app, kind, key, st=None):
    """What a task's workspace holds. {kind, id, title, color, tabs, missing, refused, done, note}."""
    if kind not in KINDS:
        raise WorkspaceError("Unknown kind of task")
    st = st if st is not None else await hub_state(app)
    tabs, targets, done, note = [], [], False, ""
    with app["db"]() as c:
        if kind == "flow":
            flow, mates, done = _flow_targets(c, _int(key))
            title = title_for(kind, flow["question"])
            targets = [t for t, _ in mates]
            tabs = [chat_tab(st, t, n) for t, n in mates]
        elif kind == "ticket":
            t, targets, done = _ticket_bits(c, _int(key))
            title, repo = title_for(kind, f"#{t['id']} {t['title']}"), t["repo"]
            tabs = [chat_tab(st, x) for x in targets]
        elif kind == "mission":
            project = str(key or "").strip()
            r = c.execute("SELECT status FROM missions WHERE project=?", (project,)).fetchone() if _has(c, "missions") else None
            if not r:
                raise WorkspaceError("No mission for that project")
            done = r["status"] == "done"
            title = title_for(kind, project)
            tabs = [{"url": x["url"], "label": x["title"] or x["url"]} for x in mission_links(c, project)] + vault_links(c, project)
        elif kind == "assistant":
            r = c.execute("SELECT * FROM workspace_proposals WHERE id=?", (_int(key),)).fetchone()
            if not r:
                raise WorkspaceError("That list of tabs is gone")
            title, tabs = r["title"], json.loads(r["urls"])
        else:
            repo, title = str(key or ""), title_for(kind, key)
    if kind == "ticket":
        tabs += await repo_links(app, repo)
    elif kind == "repo":
        tabs = await repo_links(app, repo)
    unknown = [t for t, x in zip(targets, tabs[:len(targets)]) if x is None] if kind in ("flow", "ticket") else []
    tabs, refused = clean_tabs([x for x in tabs if x])
    missing = [t for t in targets if not chat_status(st, t)[1]]
    if st is None:
        note = "The PC hub isn't answering, so it can't tell which chat tabs are open."
    elif unknown:
        note = "No page is known for " + ", ".join(unknown) + ". Connect it once from the Connect page."
    return {"kind": kind, "id": key, "title": full_title(title), "color": KIND_COLOR[kind], "tabs": tabs, "chats": targets,
            "missing": missing, "refused": refused, "done": done, "note": note}


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        raise WorkspaceError("No such task")


def _has(c, table):
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())


# ---------------- opening, waiting, closing ----------------

def by_profile(p, profile=""):
    """{profile: [items]}: a chat tab goes to its own profile; every other page to the chosen one (or the first chat's)."""
    first = profile or next((t["chat"].split("/", 1)[0] for t in p["tabs"] if t.get("chat")), "")
    out = {}
    for t in p["tabs"]:
        if t.get("chat"):
            prof, name = t["chat"].split("/", 1)
            out.setdefault(prof, []).append({"url": t["url"], "name": name})
        else:
            out.setdefault(first, []).append(t["url"])
    return out


async def open_plan(app, p, profile="", focus=True):
    if not p["tabs"]:
        raise WorkspaceError("This task has no pages to open yet" + (". " + p["note"] if p.get("note") else ""))
    results, errors = [], []
    for prof, items in by_profile(p, profile).items():
        try:
            r = await app["hub_call"](app, "POST", "/api/groups/open", {"profile": prof, "title": p["title"], "color": p["color"], "urls": items, "focus": focus}, timeout=45)
            results.append(r)
        except Exception as e:
            errors.append(str(e)[:200])
    if not results:
        raise WorkspaceError(errors[0] if errors else "Nothing was opened")
    return {"title": p["title"], "opened": sum(r.get("opened", 0) for r in results), "reused": sum(r.get("reused", 0) for r in results),
            "refused": p["refused"] + [x for r in results for x in r.get("refused") or []], "profiles": [r.get("profile") for r in results], "errors": errors}


async def wait_for(app, targets, timeout=None):
    """Wait until these chat tabs are connected (open in Chrome). Returns the ones still missing."""
    deadline = time.time() + float(timeout if timeout is not None else app["cfg"].get("workspace_wait", 25))
    left = list(targets)
    while left:
        st = await hub_state(app)
        left = [t for t in left if not chat_status(st, t)[1]]
        if not left or time.time() >= deadline:
            break
        await asyncio.sleep(float(app["cfg"].get("workspace_poll", 1.5)))
    return left


async def open_task(app, kind, key, profile="", focus=True, wait=False, carry_on=False):
    p = await plan(app, kind, key)
    out = await open_plan(app, p, profile, focus)
    out["still_missing"] = await wait_for(app, p["chats"]) if (wait or carry_on) and p["chats"] else []
    if kind == "assistant":
        with app["db"]() as c:
            c.execute("UPDATE workspace_proposals SET status='opened' WHERE id=?", (_int(key),))
    if carry_on and not out["still_missing"]:
        out["carried_on"] = await carry(app, kind, key)
    return out


async def carry(app, kind, key):
    """After a missing chat tab connected: let the task go on the way it would have. Returns what happened, in words."""
    if kind == "ticket":
        import factory
        with app["db"]() as c:
            t = factory.row(c, _int(key))
            if t["state"] in ("failed", "needs_you") and any(m in (t["why"] or "") for m in MISSING + ("No one in the crew",)):
                factory.retry(c, t["id"])
                return "Back in line with the tab open."
        return "Its tab is open; the next step uses it."
    if kind == "flow":
        import flows
        async with app["flow_lock"]:                          # the flow loop holds the same lock while it moves flows along
            with app["db"]() as c:
                f = flows.get(c, _int(key))
                if f["status"] == "review":
                    return "The tabs are open. Tap Go when you're ready."
                reps = [r for r in f["replies"] if r["step"] == f["step"]]
                why = " ".join([f.get("error") or ""] + [r["error"] or "" for r in reps])
                stuck = ((f["status"] == "failed" and not reps) or (f["status"] in ("failed", "running") and reps and all(r["status"] == "failed" for r in reps)))                     and any(m in why for m in MISSING)
                if not stuck:                                 # others answered: the flow went on without it, as before
                    return "The tabs are open. The next step uses them."
                c.execute("DELETE FROM flow_replies WHERE flow_id=? AND step=?", (f["id"], f["step"]))
                c.execute("UPDATE flows SET status='running', error=NULL, alerted=NULL, updated=? WHERE id=?", (time.time(), f["id"]))
            await flows.send_step(app, f["id"], f["step"])    # the step you already pressed Go on, sent again by the flow itself
        return f"Step {f['step'] + 1} sent again now that the tab is open."
    return ""


async def close_task(app, kind, key, mode="close"):
    title = (await plan(app, kind, key, st={}))["title"] if kind != "assistant" else full_title(_proposal(app, key)["title"])
    r = await app["hub_call"](app, "POST", "/api/groups/close", {"title": title, "mode": "collapse" if mode == "collapse" else "close"}, timeout=30)
    return {"title": title, **r}


def _proposal(app, key):
    with app["db"]() as c:
        r = c.execute("SELECT * FROM workspace_proposals WHERE id=?", (_int(key),)).fetchone()
    if not r:
        raise WorkspaceError("That list of tabs is gone")
    return dict(r)


async def groups(app):
    try:
        return (await app["hub_call"](app, "GET", "/api/groups", timeout=20)).get("groups", [])
    except Exception:
        return []


# ---------------- the assistant's tool ----------------

TOOL = {"type": "function", "function": {"name": "open_workspace", "description":
        "When the user asks to do a task that needs web pages (sites, docs, a repo, chat sites), propose the browser tabs for it. "
        "They open on their PC in one tab group called title. Only http(s) addresses, at most 12. The user taps Open them "
        "(unless they switched on opening task tabs automatically). Nothing is typed into the pages.",
        "parameters": {"type": "object", "properties": {"title": {"type": "string", "description": "Short name of the task"},
                                                        "urls": {"type": "array", "items": {"type": "string"}, "description": "Page addresses"}},
                       "required": ["title", "urls"]}}}


async def from_assistant(app, db, args, project=""):
    """open_workspace(title, urls): saved as a proposal the screen shows with an Open them tap, or opened now when
    the setting "Open task tabs automatically" is on."""
    title = " ".join(str(args.get("title") or "").split())[:60] or "Task"
    urls = args.get("urls") if isinstance(args.get("urls"), list) else [u for u in re.split(r"[\s,]+", str(args.get("urls") or "")) if u]
    tabs, refused = clean_tabs(urls)
    if not tabs:
        raise WorkspaceError("None of those can be opened" + (f": {refused[0]['why']}" if refused else ": give the page addresses"))
    with db() as c:
        pid = c.execute("INSERT INTO workspace_proposals (title, urls, project, created) VALUES (?,?,?,?)",
                        (title, json.dumps(tabs), project or "", time.time())).lastrowid
    card = {"id": pid, "title": full_title(title), "tabs": tabs, "refused": refused, "opened": False}
    if app["cfg"].get("workspace_auto") is True:
        try:
            r = await open_task(app, "assistant", pid)
            card.update(opened=True, said=f"Opened {r['opened'] + r['reused']} tabs in {r['title']}.")
            return card, {"done": card["said"]}
        except Exception as e:
            card["error"] = str(e)[:200]
    return card, {"waiting": "Shown to the user with an Open them button.", "tabs": [t["url"] for t in tabs], "refused": refused}


# ---------------- routes (workspace.setup adds them) ----------------

def _err(fn):
    async def wrapped(request):
        try:
            return web.json_response(await fn(request))
        except WorkspaceError as e:
            return web.json_response({"error": str(e)}, status=400)
        except Exception as e:
            name = type(e).__name__
            if name in ("FactoryError", "FlowError", "AppError"):
                return web.json_response({"error": str(e)}, status=400 if name != "AppError" else 502)
            raise
    return wrapped


async def _body(request):
    return await request.json() if request.can_read_body else {}


def _kind_key(d):
    kind = str(d.get("kind") or "")
    if kind not in KINDS:
        raise WorkspaceError("Unknown kind of task")
    return kind, d.get("id")


async def api_plan(request):
    kind, key = _kind_key(request.query)
    p = await plan(request.app, kind, key)
    titles = {g.get("title") for g in await groups(request.app)} if request.query.get("groups") else set()
    p["group_open"] = p["title"] in titles
    p["auto"] = request.app["cfg"].get("workspace_auto") is True
    return p


async def api_open(request):
    b = await _body(request)
    kind, key = _kind_key(b)
    return await open_task(request.app, kind, key, str(b.get("profile") or ""), b.get("focus", True) is not False, bool(b.get("wait")), bool(b.get("carry_on")))


async def api_close(request):
    b = await _body(request)
    kind, key = _kind_key(b)
    return await close_task(request.app, kind, key, str(b.get("mode") or "close"))


async def api_groups(request):
    return {"groups": await groups(request.app)}


async def api_link_add(request):
    b = await _body(request)
    project = str(b.get("project") or "").strip()[:100]
    if not project:
        raise WorkspaceError("Pick a mission")
    url = clean_url(b.get("url"))
    with request.app["db"]() as c:
        if c.execute("SELECT COUNT(*) FROM workspace_links WHERE kind='mission' AND key=?", (project,)).fetchone()[0] >= 40:
            raise WorkspaceError("A mission keeps at most 40 links")
        c.execute("INSERT INTO workspace_links (kind, key, url, title, created) VALUES ('mission',?,?,?,?)",
                  (project, url, " ".join(str(b.get("title") or "").split())[:120], time.time()))
        return {"links": mission_links(c, project)}


async def api_link_delete(request):
    b = await _body(request)
    with request.app["db"]() as c:
        r = c.execute("SELECT key FROM workspace_links WHERE id=?", (_int(b.get("id")),)).fetchone()
        c.execute("DELETE FROM workspace_links WHERE id=?", (_int(b.get("id")),))
        return {"links": mission_links(c, r["key"]) if r else []}


async def api_links(request):
    with request.app["db"]() as c:
        return {"links": mission_links(c, str(request.query.get("project") or ""))}


async def api_proposal_drop(request):
    b = await _body(request)
    with request.app["db"]() as c:
        c.execute("UPDATE workspace_proposals SET status='dropped' WHERE id=? AND status='new'", (_int(b.get("id")),))
    return {"ok": True}


async def api_relay_choose(request):
    """Retry / Skip / Cancel / "It went" for a held or uncertain relay reply (the hub decides what's allowed)."""
    b = await _body(request)
    wid = re.sub(r"[^0-9a-f]", "", str(request.match_info["id"]))[:16]
    body = {"choice": str(b.get("choice") or "")[:10]}
    if b.get("sure") is True:
        body["sure"] = True
    return await request.app["hub_call"](request.app, "POST", f"/api/watches/{wid}/choose", body, timeout=90)


def setup(app, db):
    """Called once from app.make_app: tables and routes (also the tab tools in tabrules.py and the relay choices)."""
    import tabrules
    with db() as c:
        init(c)
        tabrules.init(c)
    app.add_routes(tabrules.routes(_err) + [web.post("/api/relay/watches/{id}/choose", _err(api_relay_choose))])
    w = "/api/workspace"
    app.add_routes([web.get(w + "/plan", _err(api_plan)), web.post(w + "/open", _err(api_open)), web.post(w + "/close", _err(api_close)),
                    web.get(w + "/groups", _err(api_groups)), web.get(w + "/links", _err(api_links)),
                    web.post(w + "/links", _err(api_link_add)), web.post(w + "/links/delete", _err(api_link_delete)),
                    web.post(w + "/drop", _err(api_proposal_drop))])
