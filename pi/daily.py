# The morning page and the weekly review. Both are plain rules over what is saved on this Pi: no brain, nothing
# made up, nothing that costs anything. The weekly review ends with a plan you can accept in one tap; accepting
# only ever sets reminders (study sessions before tests, a nudge for anything late), which you can remove again.

import datetime
import time

import assistant
import connectors
import planner
import quick
import sites
import study

DAY = 86400
PLAN_KINDS = ("exam", "project")          # the deadlines worth spreading study sessions before


def _date(ts):
    return datetime.datetime.fromtimestamp(ts).date()


def morning(c, now=None):
    now = now or time.time()
    d = datetime.datetime.fromtimestamp(now)
    today = d.date()
    rows = assistant.due_list(c, 2, now=now)
    first = quick.c_next(c, None, {"now": now, "project": "", "cfg": {}})
    events = [{"title": e.get("summary") or "Event", "at": "" if e.get("all_day") or len(e.get("start", "")) < 16 else e["start"][11:16]} for e in connectors.today_events(c)][:8]
    pick = lambda xs: [{k: x[k] for k in ("title", "project", "when")} for x in xs]
    return {
        "hello": "Good morning" if d.hour < 12 else "Good afternoon" if d.hour < 17 else "Good evening",
        "date": d.strftime("%A %d %B").replace(" 0", " "), "day": today.isoformat(), "sunday": today.weekday() == 6,
        "first": {"text": first["reply"], "go": first["go"]},
        "events": events,
        "late": pick([x for x in rows if x["late"]]),
        "today": pick([x for x in rows if not x["late"] and _date(x["due"]) == today]),
        "tomorrow": pick([x for x in rows if not x["late"] and _date(x["due"]) == today + datetime.timedelta(days=1)]),
        "reminders": [{"text": r["text"], "when": r["when"], "now": r["now"]} for r in assistant.reminders(c, now) if _date(r["due"]) <= today][:8],
        "habits": [{"title": h["title"], "done": h["done"], "streak": h["streak"]} for h in planner.habits(c, today.isoformat())],
        "changed": [f"{g['course']}: {g['was'] or 'no grade'} to {g['now']}" for g in sites.changes(c)][:4],
        "cards": sum(r["due"] for r in study.review_everywhere(c, now)),
    }


def week(c, now=None):
    """The last seven days, and a plan for the next seven."""
    now = now or time.time()
    since = now - 7 * DAY
    today = _date(now)
    finished = [r["title"] for r in c.execute("SELECT title FROM deadlines WHERE done > ? ORDER BY done DESC LIMIT 20", (since,))]
    tasks = [r["title"] for r in c.execute("SELECT title FROM tasks WHERE done > ? ORDER BY done DESC LIMIT 20", (since,))]
    slipped = [d for d in planner.deadlines(c) if d["late"]]
    hours = [{"what": r["label"], "time": _span(r["secs"])} for r in c.execute(
        "SELECT label, SUM(stop - start) AS secs FROM nfc_sessions WHERE stop IS NOT NULL AND start > ? GROUP BY label ORDER BY secs DESC", (since,))]
    habits = [{"title": h["title"], "days": sum(h["week"]), "streak": h["streak"]} for h in planner.habits(c, today.isoformat())]
    notes = [{"project": r["project"], "n": r["n"]} for r in c.execute(
        "SELECT project, COUNT(*) AS n FROM notes WHERE created > ? AND kind IN ('note', 'photo', 'source') GROUP BY project ORDER BY n DESC LIMIT 6", (since,))]
    asked = c.execute("SELECT COUNT(*) FROM assistant_log WHERE ts > ?", (since,)).fetchone()[0]
    ahead = [d for d in planner.deadlines(c) if d["due"] and not d["late"] and d["due"] <= now + 7 * DAY]
    plan = []
    for d in ahead:
        if d["kind"] not in PLAN_KINDS or _planned(c, d["title"]):
            continue
        try:
            times = assistant.plan_days(d["due"], 3, now)
        except assistant.AssistantError:
            continue                                         # due too soon to spread anything out
        plan.append({"kind": "study", "deadline": d["id"], "text": f"Study for {d['title']}", "when": ", ".join(datetime.datetime.fromtimestamp(t).strftime("%a") for t in times) + " at 5 pm"})
    for d in slipped[:6]:
        if not _planned(c, d["title"], "Catch up: "):
            plan.append({"kind": "late", "deadline": d["id"], "text": f"Catch up: {d['title']}", "when": assistant.day_words(_nudge(now), now)})
    return {
        "range": f"{(today - datetime.timedelta(days=7)).strftime('%d %b')} to {today.strftime('%d %b')}".replace(" 0", " ").lstrip("0"),
        "finished": finished, "tasks": tasks, "slipped": [{"title": d["title"], "project": d["project"], "when": assistant.day_words(d["due"], now)} for d in slipped[:12]],
        "hours": hours, "habits": habits, "notes": notes, "asked": asked,
        "ahead": [{"title": d["title"], "project": d["project"], "when": assistant.day_words(d["due"], now), "kind": d["kind"]} for d in ahead[:14]],
        "plan": plan,
    }


def accept(c, items, now=None):
    """You tapped Accept: set the reminders for the plan lines you kept. Returns how many reminders were set."""
    now = now or time.time()
    n = 0
    for it in items or []:
        d = c.execute("SELECT * FROM deadlines WHERE id = ? AND done IS NULL", (int(it.get("deadline") or 0),)).fetchone()
        if not d:
            continue
        if it.get("kind") == "study" and not _planned(c, d["title"]):
            try:
                times = assistant.plan_days(d["due"], 3, now)
            except assistant.AssistantError:
                continue
            for i, t in enumerate(times):
                assistant.remind(c, f"Study for {d['title']} ({i + 1} of {len(times)})", t)
            n += len(times)
        elif it.get("kind") == "late" and not _planned(c, d["title"], "Catch up: "):
            assistant.remind(c, f"Catch up: {d['title']}", _nudge(now))
            n += 1
    return n


def _planned(c, title, lead="Study for "):
    return bool(c.execute("SELECT 1 FROM assistant_reminders WHERE done IS NULL AND text LIKE ?", (lead + title.replace("%", "") + "%",)).fetchone())


def _nudge(now):
    """Tomorrow at 4 pm: after school, the first chance to catch up."""
    d = _date(now) + datetime.timedelta(days=1)
    return datetime.datetime(d.year, d.month, d.day, 16, 0).timestamp()


def _span(secs):
    mins = int(round((secs or 0) / 60))
    return f"{mins} min" if mins < 60 else f"{mins // 60} h {mins % 60:02d} min" if mins % 60 else f"{mins // 60} h"


PHOTO_PROMPT = ("Read this photo for a student's notes. Copy any written or printed text exactly, keeping its order and line breaks. "
                "Then, if there are diagrams, tables or equations, describe them in plain words. Plain text only, no preamble, no markdown. "
                "If there is nothing readable, say only: Nothing readable in this photo.")


def photo_messages(image_b64, mime="image/jpeg", hint=""):
    ask = "What's in this photo?" + (f" It is from my {hint} class." if hint else "")
    return [{"role": "system", "content": PHOTO_PROMPT},
            {"role": "user", "content": [{"type": "text", "text": ask}, {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image_b64}"}}]}]
