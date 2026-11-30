# Coco gets smarter: the glue for welcome.py, nowdoing.py, dreams.py and ideatourney.py.
#
# setup(app, db) is called once from app.make_app. It adds:
#   - the tables, the /api/smarts/* routes, and one background loop (every minute):
#       copy the PC's activity (only while Hari's sensor switch is on), feed patterns, offer a project's tabs,
#       read welcome outcomes from what Lookout/patterns/what-next already save, dream once a night (1-5 am),
#       and make the idea of the day once a day (after 6 am, only when a brain is free).
#   - a tiny listener on /api/assistant and /api/assistant/stream that notes what Hari says, for dreams.py
#     (it reads the request only; it never changes or slows the answer).
# context_text(c, project) is the assistant's hook: approved lessons, and what he's working on (never a title).
# Nothing here sends, posts or emails anyone.

import asyncio
import datetime
import time

from aiohttp import web

import dreams
import ideatourney
import nowdoing
import welcome

LOOP_EVERY = 60


def init(c):
    welcome.init(c)
    nowdoing.init(c)
    dreams.init(c)
    ideatourney.init(c)


def context_text(c, project=""):
    """Extra lines for the assistant's briefing. Fails quietly: an empty string, never an error."""
    out = []
    for fn in (dreams.lessons_text, nowdoing.facts_text):
        try:
            t = fn(c)
            if t:
                out.append(t)
        except Exception:
            pass
    return ("\n".join(out) + "\n") if out else ""


def lookout_lines(c, online=True):
    """For Lookout's picture: the same plain facts (no titles; office projects left out)."""
    try:
        t = nowdoing.facts_text(c, online=online)
        return ["", t] if t else []
    except Exception:
        return []


def morning(c, cfg, now=None):
    """The morning page's extra cards: idea of the day, a lighter-day suggestion, and what was held back."""
    import daily
    now = now or time.time()
    out = {"idea": None, "lighter": None, "held": []}
    try:
        out["idea"] = ideatourney.today_card(c, now)
    except Exception:
        pass
    try:
        sug = nowdoing.lighter_suggestion(c, daily.bedtime(cfg), now)
        if sug and not c.execute("SELECT 1 FROM welcome_events WHERE kind = 'lighter' AND key = ?", (sug["key"],)).fetchone():
            out["lighter"] = None if welcome.override(c, "lighter") == "never" else sug
    except Exception:
        pass
    try:
        out["held"] = welcome.digest(c, now)
    except Exception:
        pass
    return out


# ---------------- the background loop ----------------

async def step(app, now=None):
    """One minute's work. Each part on its own, so one failing doesn't stop the rest."""
    now = now or time.time()
    db, cfg = app["db"], app["cfg"]
    try:
        await nowdoing.poll(app, now)
        with db() as c:
            if cfg.get("patterns_on", True) is not False:
                nowdoing.feed_patterns(c, now)
            nowdoing.maybe_offer(c, now, lambda k, ctx: welcome.should_show(c, k, ctx, now))
    except Exception as e:
        print(f"[smarts] activity: {type(e).__name__}")
    box = app["smarts_box"]
    if now - box.get("harvest", 0) > 600:
        box["harvest"] = now
        try:
            with db() as c:
                welcome.harvest(c, now)
        except Exception as e:
            print(f"[smarts] welcome: {type(e).__name__}")
    try:
        with db() as c:
            go = cfg.get("dreams_on", True) is not False and dreams.due(c, now)
        if go:
            await dreams.night(app, now)
    except Exception as e:
        print(f"[smarts] dreams: {type(e).__name__}")
    day = datetime.datetime.fromtimestamp(now)
    if day.hour >= 6 and box.get("idea_day") != day.date() and cfg.get("idea_day_on", True) is not False:
        box["idea_day"] = day.date()
        try:
            await ideatourney.idea_of_day(app, now)
        except Exception as e:
            print(f"[smarts] idea of the day: {type(e).__name__}")


async def loop(app):
    await asyncio.sleep(40)
    while True:
        await step(app)
        await asyncio.sleep(LOOP_EVERY)


# ---------------- the listener for dreams ----------------

@web.middleware
async def chat_tap(request, handler):
    if request.method == "POST" and request.path in ("/api/assistant", "/api/assistant/stream"):
        try:
            body = await request.json()                   # aiohttp keeps the body, so the real handler can read it again
            with request.app["db"]() as c:
                dreams.tap(c, body if isinstance(body, dict) else {})
        except Exception:
            pass
    return await handler(request)


# ---------------- routes ----------------

def _err(fn):
    async def wrapped(request):
        try:
            return web.json_response(await fn(request))
        except (ValueError, ideatourney.TourneyError) as e:
            return web.json_response({"error": str(e)}, status=400)
        except Exception as e:
            if type(e).__name__ in ("AppError", "IdeaError", "WorkspaceError"):
                return web.json_response({"error": str(e)}, status=400)
            raise
    return wrapped


async def _body(request):
    try:
        b = await request.json() if request.can_read_body else {}
    except ValueError:
        b = {}
    return b if isinstance(b, dict) else {}


async def api_welcome(request):
    with request.app["db"]() as c:
        welcome.harvest(c)
        return welcome.overview(c)


async def api_welcome_record(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return {"ok": welcome.record(c, b.get("kind"), b.get("key"), b.get("outcome"), b.get("context") if isinstance(b.get("context"), dict) else {})}


async def api_welcome_should(request):
    q = request.query
    with request.app["db"]() as c:
        ans, why = welcome.should_show(c, q.get("kind", ""), {"urgent": q.get("urgent") == "1", "due_in_hours": q.get("due_in_hours")})
        return {"show": ans, "why": why, "best_time": welcome.best_time(c, q.get("kind", ""))}


async def api_welcome_set(request):
    b = await _body(request)
    with request.app["db"]() as c:
        if b.get("reset"):
            welcome.reset(c, str(b.get("kind") or ""))
        else:
            welcome.set_override(c, str(b.get("kind") or ""), b.get("mode"))
        return welcome.overview(c)


async def api_welcome_focus(request):
    b = await _body(request)
    with request.app["db"]() as c:
        welcome.set_focus(c, b.get("minutes") or 0)
    return {"ok": True}


async def _now_view(app):
    with app["db"]() as c:
        return {"pc": nowdoing.pc_view(app), "streak": nowdoing.streak(c), "today": nowdoing.today_summary(c), "offers": nowdoing.offers(c),
                "idle_minutes": nowdoing.idle_minutes(app)}


async def api_now(request):
    return await _now_view(request.app)


async def _pc(request, path, body):
    st = await request.app["hub_call"](request.app, "POST", path, body, timeout=15)
    nowdoing.remember_state(request.app, st)
    return await _now_view(request.app)


async def api_now_switch(request):
    b = await _body(request)
    return await _pc(request, "/api/activity/switch", {"on": bool(b.get("on"))})


async def api_now_pause(request):
    b = await _body(request)
    return await _pc(request, "/api/activity/pause", {"minutes": int(b.get("minutes") or 0)})


async def api_now_block(request):
    b = await _body(request)
    return await _pc(request, "/api/activity/block", {"words": b.get("words") if isinstance(b.get("words"), list) else []})


async def api_now_forget(request):
    got = await request.app["hub_call"](request.app, "POST", "/api/activity/forget", {}, timeout=15)
    nowdoing.remember_state(request.app, got.get("state"))
    with request.app["db"]() as c:
        nowdoing.forget(c)
        c.execute("DELETE FROM nowdoing_state")
    return await _now_view(request.app)


async def api_now_offer(request):
    b = await _body(request)
    with request.app["db"]() as c:
        o = nowdoing.offer_answer(c, b.get("id"), b.get("answer"))
        welcome.record(c, "workspace", f"{o['project']}@{int(o['created'])}", "acted" if b.get("answer") == "open" else "dismissed", {"shown_at": o["created"]})
    said = ""
    if b.get("answer") == "open":
        import workspace
        r = await workspace.open_task(request.app, o["kind"], o["key"])
        said = f"{(r.get('opened') or 0) + (r.get('reused') or 0)} tabs ready in Chrome" if isinstance(r, dict) else "Opened"
    return {**await _now_view(request.app), "said": said}


async def api_lessons(request):
    with request.app["db"]() as c:
        return {"lessons": dreams.lessons(c), "last": dreams.last_run(c), "budget": dreams.NIGHT_BUDGET}


async def api_lessons_decide(request):
    b = await _body(request)
    with request.app["db"]() as c:
        dreams.decide(c, b.get("id"), b.get("what"), b.get("text"))
        return {"lessons": dreams.lessons(c), "last": dreams.last_run(c), "budget": dreams.NIGHT_BUDGET}


async def api_lessons_dream(request):
    rep = await dreams.night(request.app)
    with request.app["db"]() as c:
        return {"report": rep, "lessons": dreams.lessons(c), "last": dreams.last_run(c), "budget": dreams.NIGHT_BUDGET}


async def api_ideas(request):
    p = request.query.get("project", "")
    with request.app["db"]() as c:
        return {"archive": ideatourney.archive(c, p), "dups": ideatourney.scan_dups(c, p),
                "matches": [dict(r) for r in c.execute("SELECT * FROM idea_matches WHERE project = ? ORDER BY id DESC LIMIT 12", (p,))]}


async def api_ideas_tourney(request):
    b = await _body(request)
    got = await ideatourney.tournament(request.app, str(b.get("project") or ""), max(1, min(int(b.get("matches") or 3), 6)))
    return {"matches": got}


async def api_ideas_devil(request):
    b = await _body(request)
    return {"fails": await ideatourney.devil(request.app, b.get("id"))}


async def api_ideas_merge(request):
    b = await _body(request)
    with request.app["db"]() as c:
        ideatourney.merge(c, b.get("keep"), b.get("drop"))
    return {"ok": True}


async def api_ideas_day(request):
    r = await ideatourney.idea_of_day(request.app)
    return {"day": r}


async def api_ideas_day_answer(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return {"idea_id": ideatourney.answer_day(c, str(b.get("day") or ""), b.get("answer"))}


async def api_morning(request):
    with request.app["db"]() as c:
        return morning(c, request.app["cfg"])


async def api_morning_lighter(request):
    b = await _body(request)
    with request.app["db"]() as c:
        welcome.record(c, "lighter", str(b.get("key") or ""), "acted" if b.get("answer") == "yes" else "dismissed")
    return {"ok": True}


def routes():
    s = "/api/smarts"
    return [web.get(s + "/welcome", _err(api_welcome)), web.post(s + "/welcome/record", _err(api_welcome_record)),
            web.get(s + "/welcome/should", _err(api_welcome_should)), web.post(s + "/welcome/set", _err(api_welcome_set)),
            web.post(s + "/welcome/focus", _err(api_welcome_focus)),
            web.get(s + "/now", _err(api_now)), web.post(s + "/now/switch", _err(api_now_switch)), web.post(s + "/now/pause", _err(api_now_pause)),
            web.post(s + "/now/block", _err(api_now_block)), web.post(s + "/now/forget", _err(api_now_forget)), web.post(s + "/now/offer", _err(api_now_offer)),
            web.get(s + "/lessons", _err(api_lessons)), web.post(s + "/lessons/decide", _err(api_lessons_decide)), web.post(s + "/lessons/dream", _err(api_lessons_dream)),
            web.get(s + "/ideas", _err(api_ideas)), web.post(s + "/ideas/tourney", _err(api_ideas_tourney)), web.post(s + "/ideas/devil", _err(api_ideas_devil)),
            web.post(s + "/ideas/merge", _err(api_ideas_merge)), web.post(s + "/ideas/day", _err(api_ideas_day)), web.post(s + "/ideas/day/answer", _err(api_ideas_day_answer)),
            web.get(s + "/morning", _err(api_morning)), web.post(s + "/morning/lighter", _err(api_morning_lighter))]


def setup(app, db):
    """Called once from app.make_app (before the app starts)."""
    with db() as c:
        init(c)
    app["nowdoing_box"] = {}
    app["smarts_box"] = {}
    app.middlewares.append(chat_tap)
    app.add_routes(routes())

    async def start(app):
        app["smarts_box"]["task"] = asyncio.create_task(loop(app))

    async def stop(app):
        t = app["smarts_box"].get("task")
        if t:
            t.cancel()
    app.on_startup.append(start)
    app.on_cleanup.append(stop)
