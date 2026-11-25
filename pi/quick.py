# Instant commands: things the assistant answers by plain rules, with no brain at all.
#
# They are tried first, so "due", "grades", "todo: buy poster board" or "remind me to email Ms Lee tomorrow at 4pm"
# come back at once, cost nothing and work with the PC off. Only an exact command shape matches; any ordinary
# question falls through to the brain. Nothing here is made up: every answer is read from what is saved on this Pi.

import datetime
import random
import re
import time

import assistant
import connectors
import extras
import nextup
import patterns
import planner
import sites
import study

DAY = 86400

# what the help card and the "/" menu show: (what to type, what it does)
COMMANDS = [
    ("next", "The one thing to work on first"),
    ("due", "What's due this week (also: due today, due tomorrow, late)"),
    ("week", "The week, day by day"),
    ("busiest", "Your most crowded day coming up"),
    ("today", "Today's calendar, deadlines and reminders"),
    ("grades", "The newest grade for each class"),
    ("classes", "Every class and project with its next deadline"),
    ("deadline: lab report by friday", "Add a deadline (you confirm it)"),
    ("finished: lab report", "Mark a deadline as done (you confirm it)"),
    ("plan: unit 6 quiz", "Spread study sessions before a deadline"),
    ("days until dec 18", "Count the days to a date or a deadline"),
    ("todo: buy poster board", "Add a to-do"),
    ("tasks", "Your to-do list"),
    ("done: poster board", "Tick off a to-do or a habit"),
    ("habits", "Today's habits and streaks"),
    ("remind me to email Ms Lee tomorrow at 4pm", "Set a reminder"),
    ("reminders", "Reminders that are waiting"),
    ("note: ask about the lab makeup", "Save a note in the class on screen"),
    ("find titration", "Search your notes"),
    ("recent", "Your newest notes"),
    ("remember my chem teacher takes late work", "Keep a fact for later"),
    ("forget late work", "Remove a fact"),
    ("memory", "Everything it remembers"),
    ("quiz me", "Flashcards from the class on screen"),
    ("cards", "Flashcards due for review"),
    ("goals", "Your goals and next steps"),
    ("inbox", "Things waiting to be filed"),
    ("activities", "Your activities list with hours"),
    ("grade: have 85 want 90 worth 20", "The score you need on a test"),
    ("calc 15% of 80", "Work out a sum"),
    ("convert 5 km to miles", "Change units"),
    ("pick: pizza, tacos, pasta", "Choose one for you (also: flip a coin, roll a die)"),
    ("timer 25", "Start a focus timer"),
    ("time", "The date and time"),
    ("usage", "How much the brain was used today"),
    ("plan tonight", "Your evening in timed blocks, from what's due"),
    ("focus on lab report", "A full-screen focus session on one thing"),
    ("morning", "The morning page: today at a glance"),
    ("weekly review", "The last seven days, and a plan for the next seven"),
    ("run homework start", "Run one of your macros by name"),
    ("help", "This list"),
]


def out(reply, **extra):
    return {"reply": reply, "proposals": [], "go": [], "remembered": [], "sources": [], "left_out": "", "prepared": False, "brain": "instant", "instant": True, **extra}


def lines(rows):
    return "\n".join("• " + r for r in rows)


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def due_line(x):
    return f"{x['title']}{' (' + x['project'] + ')' if x['project'] else ''}: {'late, was due ' if x['late'] else 'due '}{x['when']}"


# ---------------- each command ----------------

def c_help(c, m, ctx):
    return out("Type any of these and I answer at once, no brain needed. Anything else goes to the brain.\n\n" + "\n".join(f"{a}\n    {b}" for a, b in COMMANDS), commands=True)


def c_due(c, m, ctx):
    word = (m.group("span") or "").strip()
    days = {"today": 1, "tomorrow": 2, "next week": 14, "this month": 31}.get(word, 7)
    rows = assistant.due_list(c, days, now=ctx["now"])
    if word in ("today", "tomorrow"):
        want = datetime.datetime.fromtimestamp(ctx["now"]).date() + datetime.timedelta(days=word == "tomorrow")
        rows = [x for x in rows if x["late"] or datetime.datetime.fromtimestamp(x["due"]).date() == want]
    span = {"": "in the next 7 days", "soon": "in the next 7 days", "this week": "in the next 7 days", "next week": "in the next 14 days", "this month": "in the next month"}.get(word, word)
    if not rows:
        return out(f"Nothing is due {span}.")
    return out(f"{plural(len(rows), 'thing')} due {span}:\n" + lines(due_line(x) for x in rows[:20]), go=[{"label": "Open School", "route": ["school"]}])


def c_late(c, m, ctx):
    rows = [x for x in assistant.due_list(c, 1, now=ctx["now"]) if x["late"]]
    return out(f"{plural(len(rows), 'thing')} late:\n" + lines(due_line(x) for x in rows[:20]) if rows else "Nothing is late.")


def c_week(c, m, ctx):
    rows = assistant.due_list(c, 7, now=ctx["now"])
    if not rows:
        return out("Nothing is due in the next 7 days.")
    days = {}
    for x in rows:
        key = "Late" if x["late"] else datetime.datetime.fromtimestamp(x["due"]).strftime("%A %d %b")
        days.setdefault(key, []).append(x["title"] + (f" ({x['project']})" if x["project"] else ""))
    return out("\n\n".join(f"{d}\n" + lines(t) for d, t in days.items()))


def c_busiest(c, m, ctx):
    rows = [x for x in assistant.due_list(c, 14, now=ctx["now"]) if not x["late"]]
    days = {}
    for x in rows:
        days.setdefault(datetime.datetime.fromtimestamp(x["due"]).date(), []).append(x["title"])
    if not days:
        return out("Nothing is due in the next two weeks, so no day is crowded.")
    day, items = max(days.items(), key=lambda kv: (len(kv[1]), -kv[0].toordinal()))
    if len(items) < 2:
        return out("No day is crowded in the next two weeks: nothing has two things due on the same day.")
    return out(f"{day.strftime('%A %d %b')} is your busiest day, with {len(items)} things due:\n" + lines(items))


def c_next(c, m, ctx):
    """The one thing to do first, by plain rules: late work, then the soonest deadline, then cards, then the hub's own question."""
    rows = assistant.due_list(c, 7, now=ctx["now"])
    late = [x for x in rows if x["late"]]
    if late:
        x = late[0]
        more = f" {plural(len(late) - 1, 'other thing')} is late too." if len(late) > 1 else ""
        return out(f"Start with {x['title']}{' for ' + x['project'] if x['project'] else ''}. It's late (was due {x['when']}).{more}", go=_class_go(c, x["project"]))
    if rows:
        x = rows[0]
        after = f" After that: {rows[1]['title']}, due {rows[1]['when']}." if len(rows) > 1 else ""
        return out(f"Start with {x['title']}{' for ' + x['project'] if x['project'] else ''}. It's due {x['when']}, the soonest thing you have.{after}", go=_class_go(c, x["project"]))
    cards = study.review_everywhere(c, ctx["now"])
    if cards:
        return out(f"Nothing is due this week. You have {plural(cards[0]['due'], 'flashcard')} to review in {cards[0]['project']}.", go=_class_go(c, cards[0]["project"], "study"))
    t = planner.tasks(c)
    todo = t["now"] + t["next"]
    if todo:
        return out(f"Nothing is due this week. The top of your to-do list is: {todo[0]['title']}.")
    asks = nextup.asks(c, now=ctx["now"], limit=1)
    return out("Nothing is due this week and your to-do list is empty." + (f" One thing the hub wants to know: {asks[0]['q']}" if asks else ""))


def _class_go(c, project, tab=""):
    r = c.execute("SELECT name, kind FROM projects WHERE name = ? AND kind IN ('school', 'research')", (project or "",)).fetchone()
    if not r:
        return []
    route = [r["kind"], r["name"]] + ([tab] if tab else [])
    return [{"label": "Open " + r["name"], "route": route}]


def c_today(c, m, ctx):
    now = ctx["now"]
    today = datetime.datetime.fromtimestamp(now).date()
    parts = []
    events = connectors.today_events(c)
    if events:
        parts.append("On your calendar:\n" + lines(f"{e.get('title') or e.get('summary') or 'Event'}{' at ' + e['start'][11:16] if len(e.get('start', '')) > 11 and not e.get('all_day') else ''}" for e in events[:10]))
    due = [x for x in assistant.due_list(c, 1, now=now) if x["late"] or datetime.datetime.fromtimestamp(x["due"]).date() == today]
    if due:
        parts.append("Due:\n" + lines(due_line(x) for x in due))
    rem = [r for r in assistant.reminders(c, now) if datetime.datetime.fromtimestamp(r["due"]).date() <= today]
    if rem:
        parts.append("Reminders:\n" + lines(f"{r['text']} ({r['when']})" for r in rem))
    hab = planner.habits(c, today.isoformat())
    left = [h["title"] for h in hab if not h["done"]]
    if left:
        parts.append("Habits not ticked yet:\n" + lines(left))
    return out(today.strftime("%A %d %B") + "\n\n" + ("\n\n".join(parts) if parts else "Nothing on the calendar, nothing due, no reminders."))


def c_grades(c, m, ctx):
    g = sites.grades(c)
    if not g:
        return out("No grades have been read yet. Connect a school page and tap Check first.", go=[{"label": "Open School", "route": ["school"]}])
    return out(lines(f"{x['course']}: {x['words']}" for x in g))


def c_classes(c, m, ctx):
    rows = assistant.class_overview(c, ctx["now"])
    if not rows:
        return out("There are no classes or research projects yet.")
    return out(lines(f"{r['name']} ({r['kind']}, {plural(r['notes'], 'note')})" + (f". Next: {r['next']}" if r["next"] else "") for r in rows[:40]))


def c_deadline(c, m, ctx):
    got = assistant.when(m.group("rest"), ctx["now"])
    if not got or not got[1]:
        return out("Say what and when, like: deadline: lab report by friday")
    title, project = got[1], ctx["project"]
    mm = re.search(r"\s+(?:for|in)\s+(.+)$", title, re.I)                    # "essay for English": a class that exists wins over the one on screen
    if mm:
        real = c.execute("SELECT name FROM projects WHERE lower(name) = lower(?)", (mm.group(1).strip(),)).fetchone()
        if real:
            title, project = title[:mm.start()].strip(), real["name"]
    p = assistant.propose(c, "add_deadline", {"title": title[:1].upper() + title[1:], "due": assistant.iso(got[0]), "project": project or "General"}, project or "General")
    return out("Tap to add it.", proposals=[p])


def c_finished(c, m, ctx):
    p = assistant.propose(c, "finish_deadline", {"words": m.group("rest")}, ctx["project"])
    return out("Tap to mark it done.", proposals=[p])


def c_plan(c, m, ctx):
    p = assistant.propose(c, "study_plan", {"deadline": m.group("rest"), "sessions": 3}, ctx["project"])
    return out("Here's a plan. Tap to set the reminders.", proposals=[p])


def c_days_until(c, m, ctx):
    what, now = m.group("rest").strip(" ?"), ctx["now"]
    got = assistant.when(what, now)
    if got and not got[1]:
        ts, name = got[0], datetime.datetime.fromtimestamp(got[0]).strftime("%A %d %B")
    else:
        d = assistant.find_deadline(c, what)
        ts, name = d["due"], d["title"]
    n = (datetime.datetime.fromtimestamp(ts).date() - datetime.datetime.fromtimestamp(now).date()).days
    return out(f"{name} is today." if n == 0 else f"{name} was {plural(-n, 'day')} ago." if n < 0 else f"{plural(n, 'day')} until {name}.")


def c_todo(c, m, ctx):
    planner.add_task(c, m.group("rest"))
    return out(f'Added to your to-do list: {m.group("rest").strip()[:160]}')


def c_tasks(c, m, ctx):
    t = planner.tasks(c)
    parts = [f"{name}\n" + lines(x["title"] for x in t[col]) for col, name in (("now", "Now"), ("next", "Next"), ("later", "Later")) if t[col]]
    return out("\n\n".join(parts) if parts else "Your to-do list is empty. Add one with: todo: buy poster board")


def c_done(c, m, ctx):
    words = m.group("rest")
    t = planner.tasks(c)
    open_tasks = [x for col in ("now", "next", "later") for x in t[col]]
    day = datetime.datetime.fromtimestamp(ctx["now"]).date().isoformat()
    try:
        hit = assistant.match_one(open_tasks, words, "title", "to-do")
        planner.move_task(c, hit["id"], "done")
        return out(f'Ticked off: {hit["title"]}')
    except assistant.AssistantError as first:
        if "More than one" in str(first):
            raise
    hit = assistant.match_one(planner.habits(c, day), words, "title", "to-do or habit")
    if hit["done"]:
        return out(f'{hit["title"]} was already ticked for today.')
    planner.toggle_habit(c, hit["id"], day)
    return out(f'Ticked for today: {hit["title"]} ({plural(hit["streak"] + 1, "day")} in a row).')


def c_habits(c, m, ctx):
    hab = planner.habits(c, datetime.datetime.fromtimestamp(ctx["now"]).date().isoformat())
    if not hab:
        return out("No habits are set up yet.")
    return out(lines(f"{h['title']}: {'done today' if h['done'] else 'not yet today'}, {plural(h['streak'], 'day')} in a row" for h in hab) + "\n\nTick one with: done: " + hab[0]["title"].lower())


def c_remind(c, m, ctx):
    got = assistant.when(m.group("rest"), ctx["now"], default_hour=9)
    if not got:
        return out("Say when too, like: remind me to email Ms Lee tomorrow at 4pm")
    text = re.sub(r"^(to|about|that)\s+", "", got[1], flags=re.I).strip()
    if not text:
        return out("Say what to remind you about, like: remind me to email Ms Lee tomorrow at 4pm")
    if got[0] <= ctx["now"]:
        return out("That time has already passed. Pick a later one.")
    assistant.remind(c, text[:1].upper() + text[1:], got[0])
    return out(f"I'll remind you {assistant.day_words(got[0], ctx['now'])}: {text}")


def c_reminders(c, m, ctx):
    rows = assistant.reminders(c, ctx["now"])
    return out(lines(f"{r['text']} ({'now' if r['now'] else r['when']})" for r in rows[:30]) if rows else "No reminders are waiting.", reminders=True)


def c_remember(c, m, ctx):
    text = " ".join(m.group("rest").split())[:400]
    if text.endswith("?"):                              # "remember when we...?" is a question for the brain, not a fact to keep
        return None
    assistant.remember(c, text, ctx["project"])
    return out("Got it. I'll keep that in mind.", remembered=[text])


def c_forget(c, m, ctx):
    hit = assistant.match_one(assistant.memory(c), m.group("rest"), "text", "remembered fact")
    assistant.forget(c, hit["id"])
    return out(f'Forgotten: {hit["text"]}')


def c_memory(c, m, ctx):
    rows = assistant.memory(c)
    return out(lines(r["text"] + (f" ({r['project']})" if r["project"] else "") for r in rows[:40]) if rows else "I'm not remembering anything yet. Tell me with: remember ...")


def c_quiz(c, m, ctx):
    name = (m.group("rest") or ctx["project"] or "").strip()
    if not name:
        return out("Which class? Open one first, or say: quiz me on chemistry")
    real = c.execute("SELECT name FROM projects WHERE lower(name) = lower(?)", (name,)).fetchone() or \
        c.execute("SELECT name FROM projects WHERE lower(name) LIKE ? ORDER BY length(name) LIMIT 1", (f"%{name.lower()}%",)).fetchone()
    if not real:
        return out(f'There is no class called "{name}".')
    import json as _json
    cards = study.review(c, real["name"], ctx["now"], with_cards=True).get("cards") or []
    cards = [{"q": x["q"], "a": x["a"]} for x in cards]
    if len(cards) < 5:                                                        # nothing due: practise from the whole deck
        deck = [k for r in c.execute("SELECT content FROM study_items WHERE project = ? AND kind = 'cards'", (real["name"],)) for k in _json.loads(r["content"]) if k.get("q")]
        random.shuffle(deck)
        have = {x["q"] for x in cards}
        cards += [{"q": k["q"], "a": k.get("a", "")} for k in deck if k["q"] not in have][:5 - len(cards)]
    if not cards:
        return out(f"{real['name']} has no flashcards yet. Make some on its Study page first.", go=_class_go(c, real["name"], "study"))
    return out(f"{plural(len(cards[:8]), 'card')} from {real['name']}. Say the answer to yourself, then show it.", quiz=cards[:8], go=_class_go(c, real["name"], "study"))


def c_cards(c, m, ctx):
    rows = study.review_everywhere(c, ctx["now"])
    if not rows:
        return out("No flashcards are due for review.")
    return out(lines(f"{r['project']}: {plural(r['due'], 'card')} due" for r in rows), go=_class_go(c, rows[0]["project"], "study"))


def c_goals(c, m, ctx):
    rows = extras.goals(c)
    if not rows:
        return out("No goals are saved yet.")
    return out("\n\n".join(f"{g['goal']} ({g['project']})\n" + (f"    Next step: {g['steps'][g['next']]['q']}" if g.get("next") is not None else "    All steps done." if g["steps"] else "    No steps yet.") for g in rows[:10]))


def c_inbox(c, m, ctx):
    rows = c.execute("SELECT title, kind FROM inbox WHERE status = 'new' AND NOT (COALESCE(ext_id, '') LIKE 'rss:%' OR COALESCE(ext_id, '') LIKE 'json:%') ORDER BY id DESC LIMIT 20").fetchall()
    return out(f"{plural(len(rows), 'thing')} waiting to be filed:\n" + lines((r["title"] or r["kind"] or "item") for r in rows) if rows else "Your inbox is empty.")


def c_activities(c, m, ctx):
    rows = nextup.activities(c)
    if not rows:
        return out("Your activities list is empty.")
    return out(lines(f"{a['name']}{' (' + a['role'] + ')' if a.get('role') else ''}: {a['total_hours']} hours in total" for a in rows))


def c_grade(c, m, ctx):
    t = m.group(0).lower()

    def grab(*keys):
        for k in keys:
            mm = re.search(rf"\b{k}\s*(?:an?\s+|of\s+|is\s+)?(\d+(?:\.\d+)?)", t)
            if mm:
                return float(mm.group(1))
        return None

    have, want, worth = grab("have", "current(?:ly)?", "with", "got"), grab("want", "need", "get", "for"), grab("worth", "weigh(?:s|ted)?", "counts(?: for)?")
    if None in (have, want, worth):
        return out("Give me three numbers, like: grade: have 85 want 90 worth 20")
    return out(assistant.grade_needed(have, want, worth)["words"])


def c_calc(c, m, ctx):
    expr = m.group("rest").strip(" ?=")
    return out(f"{expr} = {assistant.calc(expr)}")


UNITS = {   # name -> (kind, how many base units)
    "mm": ("length", 0.001), "cm": ("length", 0.01), "m": ("length", 1), "km": ("length", 1000), "in": ("length", 0.0254), "ft": ("length", 0.3048), "yd": ("length", 0.9144), "mi": ("length", 1609.344),
    "mg": ("mass", 0.001), "g": ("mass", 1), "kg": ("mass", 1000), "oz": ("mass", 28.349523), "lb": ("mass", 453.59237),
    "ml": ("volume", 1), "l": ("volume", 1000), "tsp": ("volume", 4.928922), "tbsp": ("volume", 14.786765), "cup": ("volume", 236.588236), "floz": ("volume", 29.57353), "pt": ("volume", 473.176473), "qt": ("volume", 946.352946), "gal": ("volume", 3785.411784),
    "s": ("time", 1), "min": ("time", 60), "h": ("time", 3600), "day": ("time", 86400), "week": ("time", 604800),
}
ALIASES = {"millimeter": "mm", "centimeter": "cm", "meter": "m", "metre": "m", "kilometer": "km", "kilometre": "km", "inch": "in", "inche": "in", "foot": "ft", "feet": "ft", "yard": "yd", "mile": "mi",
           "milligram": "mg", "gram": "g", "kilogram": "kg", "kilo": "kg", "ounce": "oz", "pound": "lb", "lbs": "lb", "milliliter": "ml", "liter": "l", "litre": "l", "teaspoon": "tsp", "tablespoon": "tbsp",
           "pint": "pt", "quart": "qt", "gallon": "gal", "sec": "s", "second": "s", "minute": "min", "hr": "h", "hour": "h",
           "c": "c", "celsius": "c", "f": "f", "fahrenheit": "f", "k": "k", "kelvin": "k", "°c": "c", "°f": "f"}


def unit(word):
    w = word.lower().strip(".")
    for cand in (w, w[:-1] if w.endswith("s") else w):
        if cand in ALIASES:
            return ALIASES[cand]
        if cand in UNITS:
            return cand
    return None


def c_convert(c, m, ctx):
    n, a, b = float(m.group("n")), unit(m.group("a")), unit(m.group("b"))
    if not a or not b:
        return None
    temps = {"c", "f", "k"}
    if a in temps or b in temps:
        if not (a in temps and b in temps):
            return out("Those two units don't measure the same thing.")
        cels = n if a == "c" else (n - 32) * 5 / 9 if a == "f" else n - 273.15
        val = cels if b == "c" else cels * 9 / 5 + 32 if b == "f" else cels + 273.15
        return out(f"{assistant.num(n)} °{a.upper()} = {assistant.num(round(val, 2))} °{b.upper()}".replace("°K", "K"))
    if UNITS[a][0] != UNITS[b][0]:
        return out("Those two units don't measure the same thing.")
    val = n * UNITS[a][1] / UNITS[b][1]
    return out(f"{assistant.num(n)} {a} = {assistant.num(round(val, 4) if abs(val) < 1000 else round(val, 1))} {b}")


def c_pick(c, m, ctx):
    choices = [x.strip() for x in re.split(r",|\bor\b", m.group("rest")) if x.strip()]
    if len(choices) < 2:                                # "pick up milk" isn't a choice to make
        return None
    return out(f"{random.choice(choices)}.")


def c_flip(c, m, ctx):
    return out(random.choice(("Heads.", "Tails.")))


def c_roll(c, m, ctx):
    return out(f"{random.randint(1, 6)}.")


def c_timer(c, m, ctx):
    mins = max(1, min(int(m.group("n") or patterns.focus_default(c)), 180))      # no number: your usual length, 25 until the hub knows it
    return out(f"{plural(mins, 'minute')} on the clock. It's at the top of the screen.", timer=mins)


def c_time(c, m, ctx):
    return out(datetime.datetime.fromtimestamp(ctx["now"]).strftime("%A %d %B %Y, %I:%M %p").replace(", 0", ", "))


def c_tonight(c, m, ctx):
    return out("Opening tonight's plan.", open="tonight")


def c_focus_on(c, m, ctx):
    title = " ".join(m.group("rest").split()).strip(" .")[:120]
    mins = max(5, min(int(m.group("n") or 25), 90))
    return out(f"Starting {mins} minutes on {title}.", open="focus", focus={"title": title[:1].upper() + title[1:], "mins": mins})


def c_morning(c, m, ctx):
    return out("Opening the morning page.", open="morning")


def c_review(c, m, ctx):
    return out("Opening your weekly review.", open="week")


def c_run(c, m, ctx):
    return {"macro_run": m.group("rest"), "strict": bool(m.group("sep"))}       # the app runs the macro's steps (pi/deck.py)


def c_usage(c, m, ctx):
    u, cap = assistant.today_use(c, ctx["now"]), assistant.daily_cap(ctx["cfg"])
    used = u["tokens_in"] + u["tokens_out"]
    return out(f"Today the brain answered {plural(u['questions'], 'question')} and used {round(used / 1000, 1)}k tokens." + (f" The daily limit for an online brain is {cap // 1000}k." if cap else "") + " Instant commands like this one use none.")


# the ones that need the app's own note functions, which open the database themselves

def o_note(m, ctx):
    project = ctx["project"] or "General"
    ctx["add_note"](project, "note", m.group("rest").strip())
    return out(f"Saved as a note in {project}.")


def o_find(m, ctx):
    hits = ctx["search"](m.group("rest"), None, 8)
    if not hits:
        return out(f'Nothing saved matches "{m.group("rest").strip()}".')
    return out(f"{plural(len(hits), 'note')} match. Tap one to read it.", sources=[{"id": h["id"], "project": h["project"], "snippet": " ".join(h["text"].split())[:140]} for h in hits])


def c_recent(c, m, ctx):
    name = (m.group("rest") or "").strip()
    if name:
        rows = c.execute("SELECT id, project, text FROM notes WHERE lower(project) = lower(?) ORDER BY created DESC LIMIT 6", (name,)).fetchall()
    else:
        rows = c.execute("SELECT id, project, text FROM notes ORDER BY created DESC LIMIT 6").fetchall()
    if not rows:
        return out("No notes there yet.")
    return out("Your newest notes. Tap one to read it.", sources=[{"id": r["id"], "project": r["project"], "snippet": " ".join(r["text"].split())[:140]} for r in rows])


_Q = r"\s*\??\s*"
_SEP = r"\s*[:\-]\s*"
RULES = [  # (regex on the whole message, function, needs the database)
    (rf"(help|commands|what can you do){_Q}", c_help),
    (rf"(what'?s |what is |whats )?(late|overdue){_Q}", c_late),
    (rf"(what'?s |what is |whats )?(due|deadlines)(\s+(?P<span>today|tomorrow|soon|this week|next week|this month))?{_Q}", c_due),
    (rf"(my |plan my |this )?week( plan)?{_Q}", c_week),
    (rf"(what'?s my |my )?(busiest|most crowded)( day)?{_Q}", c_busiest),
    (rf"(what'?s |whats )?next{_Q}|what should i (do|work on|start with)( first| next| now)?{_Q}", c_next),
    (rf"(today|my day|calendar|what'?s on today){_Q}", c_today),
    (rf"(what are )?(my )?grades{_Q}", c_grades),
    (rf"(my )?(classes|projects){_Q}", c_classes),
    (rf"(deadline|due){_SEP}(?P<rest>.+)", c_deadline),
    (rf"(finished|handed in|turned in|submitted){_SEP}(?P<rest>.+)", c_finished),
    (rf"(study )?plan{_SEP}(for )?(?P<rest>.+)", c_plan),
    (rf"(how many )?days (un)?till? (?P<rest>.+)", c_days_until),
    (rf"(todo|to-do|task){_SEP}(?P<rest>.+)", c_todo),
    (rf"(my )?(tasks|todos|to-dos|todo list|to-do list){_Q}", c_tasks),
    (rf"(done|did){_SEP}(?P<rest>.+)", c_done),
    (rf"(my )?habits{_Q}", c_habits),
    (r"(remind me|reminder\s*[:\-])\s*(?P<rest>.+)", c_remind),
    (rf"(my )?reminders{_Q}", c_reminders),
    (r"remember(\s+that)?\s*[:\-]?\s+(?P<rest>.+)", c_remember),
    (r"forget(\s+that)?\s*[:\-]?\s+(?P<rest>.+)", c_forget),
    (rf"(memory|what do you remember){_Q}", c_memory),
    (rf"quiz( me)?(\s+on\s+(?P<rest>.+?))?{_Q}", c_quiz),
    (rf"(cards|flashcards|review|what should i review){_Q}", c_cards),
    (rf"(my )?goals{_Q}", c_goals),
    (rf"(my )?inbox{_Q}", c_inbox),
    (rf"(my )?activities{_Q}", c_activities),
    (r"(grade|grade needed)\s*[:\-]\s*.+|what (grade |score )?do i need .*\d.*\d.*\d.*", c_grade),
    (r"calc(ulate)?\s*[:\-]?\s+(?P<rest>.+)", c_calc),
    (rf"(what'?s |what is |whats )?(?P<rest>[\d(.\-][\d\s.+\-*/^%()x×÷,]*[+\-*/^x×÷%][\d\s.+\-*/^%()x×÷,]*|\d+(\.\d+)?\s*%\s*of\s*\d+(\.\d+)?){_Q}=?", c_calc),
    (rf"(convert\s+)?(?P<n>-?\d+(\.\d+)?)\s*(?P<a>°?[a-z]+)\s+(to|in|into)\s+(?P<b>°?[a-z]+){_Q}", c_convert),
    (r"(pick|choose)( one)?\s*[:\-]?\s+(?P<rest>.+)", c_pick),
    (rf"flip( a coin)?{_Q}|heads or tails{_Q}", c_flip),
    (rf"roll( a (die|dice))?{_Q}", c_roll),
    (rf"(timer|focus|pomodoro)(\s+(for\s+)?(?P<n>\d+)(\s*min(ute)?s?)?)?{_Q}", c_timer),
    (rf"(what )?(time|date|day)( is it)?{_Q}|what'?s the (time|date){_Q}", c_time),
    (rf"(usage|how much have i used){_Q}", c_usage),
    (r"(run|macro)\s*(?P<sep>[:\-])?\s+(?P<rest>.+)", c_run),
    (rf"(good )?morning( page| screen)?{_Q}", c_morning),
    (rf"(plan )?(my )?(tonight|evening|night)( plan)?{_Q}|plan (my |the )?(tonight|evening|night){_Q}|what should i do tonight{_Q}", c_tonight),
    (r"focus on (?P<rest>.+?)(\s+for\s+(?P<n>\d+)(\s*min(ute)?s?)?)?", c_focus_on),
    (rf"(my )?(weekly|week in) review{_Q}|review (my|the) week{_Q}", c_review),
    (rf"(recent|latest|newest)( notes)?(\s+in\s+(?P<rest>.+?))?{_Q}", c_recent),
]
OUTSIDE = [
    (rf"note{_SEP}(?P<rest>.+)", o_note),
    (r"(find|search)(?!\s+out\b)(\s+for)?\s*[:\-]?\s+(?P<rest>.+)", o_find),
]
RULES = [(re.compile(rx, re.I | re.S), fn) for rx, fn in RULES]
OUTSIDE = [(re.compile(rx, re.I | re.S), fn) for rx, fn in OUTSIDE]


def is_command(text):
    """True when these words are one of the instant commands (so they never reach the brain)."""
    t = " ".join(str(text or "").split()).lstrip("/").strip()
    return bool(t) and len(t) <= 300 and any(rx.fullmatch(t) for rx, _ in OUTSIDE + RULES)


def handle(db, text, project="", env=None):
    """Answer by rules, or return None so the brain gets the question. env: search, add_note, cfg, now."""
    env = env or {}
    t = " ".join(str(text or "").split())
    if not t or len(t) > 300:
        return None
    if t.startswith("/"):
        t = t[1:].strip()
    ctx = {"project": (project or "").strip(), "now": env.get("now") or time.time(), "cfg": env.get("cfg") or {}, "search": env.get("search"), "add_note": env.get("add_note")}
    for rx, fn in OUTSIDE:
        m = rx.fullmatch(t)
        if m and ctx["search"] and ctx["add_note"]:
            return fn(m, ctx)
    for rx, fn in RULES:
        m = rx.fullmatch(t)
        if not m:
            continue
        try:
            with db() as c:
                res = fn(c, m, ctx)
            if isinstance(res, dict):
                res.setdefault("cmd", fn.__name__[2:])        # which command this was, so the hub can learn what you use
            return res
        except (assistant.AssistantError, planner.PlanError) as e:
            return out(str(e))
    return None
