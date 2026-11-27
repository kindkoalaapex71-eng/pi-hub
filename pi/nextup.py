# Research Hub - What next: the hub asks you things by itself, and keeps the list of every feature and what it needs.
#
# asks(c) looks at what is really saved (your sites, classes, notes, deadlines, projects, activities) and turns the
# gaps into questions with buttons: "Where is your Infinite Campus?", "Unit 6 quiz is tomorrow. Make a study guide?",
# "Fast-DeformPtyINR has 16 files and no brief. Write one?". Nothing is invented and no AI is asked: these are plain
# rules. An answer is remembered, so a question you answered or told to go away does not come back.
# features(c) is the whole wish list from the feature spec, each marked: works now, needs you, or not built yet.
# Also here: the activities list (your extracurriculars, with hours and proof) and which section a class sits in.

import time
from urllib.parse import urlsplit

import logins
import pages

DAY = 86400
SECTIONS = ("High school", "Wake Tech", "Science Olympiad team", "Learning and college")

# Sites the spec wants connected. reads=True: the hub also follows the page (School pages); False: sign-in only for now.
SITES = [
    {"key": "canvas", "name": "Canvas", "hints": ("instructure", "canvas"), "reads": True, "section": "High school", "url": "",
     "what": "assignments, announcements and due dates"},
    {"key": "campus", "name": "Infinite Campus", "hints": ("infinitecampus", "campus", "ncsis"), "reads": True, "section": "High school", "url": "",
     "what": "grades, absences and tardies"},
    {"key": "deltamath", "name": "DeltaMath", "hints": ("deltamath",), "reads": True, "section": "High school", "url": "https://www.deltamath.com/app/student",
     "what": "math assignments and topics"},
    {"key": "apclassroom", "name": "AP Classroom", "hints": ("apclassroom", "collegeboard"), "reads": True, "section": "High school", "url": "https://apclassroom.collegeboard.org/",
     "what": "AP assignments, the course guide and videos"},
    {"key": "outlook", "name": "School Outlook", "hints": ("outlook", "office.com", "office365"), "reads": False, "section": "High school", "url": "https://outlook.office.com/mail/",
     "what": "school email"},
    {"key": "alltimely", "name": "All Timely", "hints": ("alltimely", "all-timely"), "reads": True, "section": "High school", "url": "",
     "what": "the weekly club sign-up"},
    {"key": "band", "name": "Band", "hints": ("band.us",), "reads": False, "section": "High school", "url": "https://band.us/", "what": "club messages"},
    {"key": "remind", "name": "Remind", "hints": ("remind.com",), "reads": False, "section": "High school", "url": "https://www.remind.com/classes", "what": "club messages"},
    {"key": "groupme", "name": "GroupMe", "hints": ("groupme",), "reads": False, "section": "High school", "url": "https://web.groupme.com/chats", "what": "club messages"},
    {"key": "blackboard", "name": "Wake Tech Blackboard", "hints": ("blackboard",), "reads": True, "section": "Wake Tech", "url": "",
     "what": "Wake Tech courses, calendar and assignments"},
    {"key": "classroom", "name": "Google Classroom (ENIGMA-U)", "hints": ("classroom.google",), "reads": True, "section": "Learning and college", "url": "https://classroom.google.com/",
     "what": "the ENIGMA-U course and its quizzes"},
    {"key": "sciolysite", "name": "Science Olympiad team website", "hints": (), "reads": True, "section": "Science Olympiad team", "url": "", "what": "the team's site"},
    {"key": "ncreporter", "name": "NC reporter login", "hints": (), "reads": False, "section": "Science Olympiad team", "url": "", "what": "the team's reporting site"},
    {"key": "whatsapp", "name": "WhatsApp groups", "hints": ("whatsapp",), "reads": False, "section": "Science Olympiad team", "url": "https://web.whatsapp.com/", "what": "the team's group chats"},
]
SITE = {s["key"]: s for s in SITES}


class NextError(ValueError):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS next_answers (key TEXT PRIMARY KEY, answer TEXT, value TEXT, at REAL, until REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS next_setup (key TEXT PRIMARY KEY, value TEXT, at REAL)")
    c.execute("""CREATE TABLE IF NOT EXISTS activities (id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT DEFAULT '', org TEXT DEFAULT '', started TEXT DEFAULT '',
                 ended TEXT DEFAULT '', hours_week REAL DEFAULT 0, weeks_year REAL DEFAULT 0, stats TEXT DEFAULT '', proof TEXT DEFAULT '', framing TEXT DEFAULT '', created REAL)""")


def setup(c):
    return {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM next_setup")}


# ---------------- sites ----------------

def _known_hosts(c):
    urls = [r["url"] for r in c.execute("SELECT url FROM school_sources")] + [r["url"] for r in c.execute("SELECT url FROM logins")]
    return [(urlsplit(u).hostname or "").lower() + urlsplit(u).path.lower() for u in urls]


def site_state(c):
    """key -> the link the hub has for that site, or '' when it doesn't know it yet."""
    saved, hosts = setup(c), _known_hosts(c)
    out = {}
    for s in SITES:
        link = saved.get("site:" + s["key"], "")
        if not link and any(h in host for h in s["hints"] for host in hosts):
            link = "known"
        out[s["key"]] = link
    return out


def connect_site(c, key, url):
    s = SITE.get(key)
    if not s:
        raise NextError("That isn't a site the hub knows")
    try:
        url = pages.clean_url(url or s["url"])
    except pages.PageError as e:
        raise NextError(str(e))
    for add in ([lambda: logins.add(c, s["name"], url)] + ([lambda: pages.add_source(c, url)] if s["reads"] else [])):
        try:
            add()
        except pages.PageError:
            pass                                  # already on the list, or the list is full: the link is still remembered below
    c.execute("INSERT OR REPLACE INTO next_setup (key, value, at) VALUES (?,?,?)", ("site:" + key, url, time.time()))
    return url


# ---------------- activities ----------------

def activity_row(r):
    d = dict(r)
    years = 1.0
    try:
        a, b = int(str(d["started"])[:4]), int(str(d["ended"])[:4] or time.strftime("%Y"))
        years = max(1.0, b - a + 1)
    except ValueError:
        pass
    d["total_hours"] = round((d["hours_week"] or 0) * (d["weeks_year"] or 0) * years)
    return d


def activities(c):
    return [activity_row(r) for r in c.execute("SELECT * FROM activities ORDER BY id")]


def save_activity(c, body):
    name = " ".join(str(body.get("name") or "").split())[:80]
    if not name:
        raise NextError("Give the activity a name first")
    num = lambda k, top: max(0.0, min(top, float(body.get(k) or 0)))
    try:
        vals = (name, str(body.get("role") or "")[:80], str(body.get("org") or "")[:100], str(body.get("started") or "")[:10], str(body.get("ended") or "")[:10],
                num("hours_week", 100), num("weeks_year", 52), str(body.get("stats") or "")[:600], str(body.get("proof") or "")[:600], str(body.get("framing") or "")[:600])
    except (TypeError, ValueError):
        raise NextError("Hours and weeks need to be numbers")
    if body.get("id"):
        c.execute("UPDATE activities SET name=?, role=?, org=?, started=?, ended=?, hours_week=?, weeks_year=?, stats=?, proof=?, framing=? WHERE id=?", (*vals, int(body["id"])))
        return int(body["id"])
    return c.execute("INSERT INTO activities (name, role, org, started, ended, hours_week, weeks_year, stats, proof, framing, created) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (*vals, time.time())).lastrowid


# ---------------- the questions ----------------

def _later(label="Not now"):
    return {"label": label, "act": {"answer": "later"}}


def _never(label="Don't ask again"):
    return {"label": label, "act": {"answer": "never"}}


def _site_ask(s):
    opts = []
    if s["url"]:
        opts.append({"label": "Yes, connect it", "main": True, "act": {"answer": "connect", "value": s["url"]}})
        opts.append({"label": "Mine is a different link", "act": {"input": "Paste the link you use for " + s["name"]}})
    else:
        opts.append({"label": "Paste the link", "main": True, "act": {"input": "Paste the link you use for " + s["name"]}})
    return {"key": "site:" + s["key"], "realm": "school", "kind": "setup", "q": (f"Connect {s['name']}?" if s["url"] else f"Where is your {s['name']}?"),
            "why": f"For {s['what']}. The hub remembers the link, and you sign in once in Chrome on the PC." + ("" if s["reads"] else " For now it only keeps you signed in; reading it comes next."),
            "options": opts + [_later(), _never("I don't use it")]}


def asks(c, now=None, limit=8):
    now = now or time.time()
    done = {r["key"]: r for r in c.execute("SELECT * FROM next_answers")}
    out = []

    def put(prio, ask):
        a = done.get(ask["key"])
        if a and (a["answer"] != "later" or (a["until"] or 0) > now):
            return
        out.append((prio, len(out), ask))

    classes = [r["name"] for r in c.execute("SELECT name FROM projects WHERE kind = 'school' ORDER BY name")]
    research = [r["name"] for r in c.execute("SELECT name FROM projects WHERE kind = 'research' ORDER BY name")]
    count = lambda sql, *a: c.execute(sql, a).fetchone()[0]

    # 1. things that need a decision right now
    for f in c.execute("SELECT id, project, question FROM flows WHERE status = 'review' ORDER BY updated DESC LIMIT 2"):
        put(0, {"key": f"flow:{f['id']}", "realm": "research", "kind": "work", "q": "Your research team is waiting for your OK. Look at it?", "why": (f["question"] or "")[:140],
                "options": [{"label": "Open it", "main": True, "act": {"go": ["research", f["project"], "ask", f["id"]]}}, _later()]})
    for d in c.execute("SELECT id, project, title, due FROM deadlines WHERE done IS NULL AND due BETWEEN ? AND ? ORDER BY due LIMIT 3", (now, now + 2 * DAY)):
        made = count("SELECT COUNT(*) FROM study_items WHERE project = ? AND created > ?", d["project"], now - 7 * DAY)
        notes = count("SELECT COUNT(*) FROM notes WHERE project = ?", d["project"])
        hours = max(1, round((d["due"] - now) / 3600))
        if notes and not made:
            put(1, {"key": f"prep:{d['id']}", "realm": "school", "kind": "work", "q": f"{d['title']} is due in {hours} h. Make a study guide from your {d['project']} notes?",
                    "why": f"{d['project']} has {notes} notes and nothing made for studying this week.",
                    "options": [{"label": "Yes, open Study", "main": True, "act": {"go": ["school", d["project"], "study"]}}, {"label": "It's done", "act": {"post": f"/api/deadlines/{d['id']}/done", "body": {}, "said": "Marked done"}}, _later()]})

    try:
        import sites
        for ch in sites.changes(c)[:2]:
            put(1, {"key": f"grade:{ch['id']}", "realm": "school", "kind": "work", "q": f"Your {ch['course']} grade changed: {ch['was']} to {ch['now']}. See what you need next?",
                    "why": (ch["task"] or "") + ". Read from your school's grade site.",
                    "options": [{"label": "Open the grade calculator", "main": True, "act": {"open": "grade", "cls": ch["course"]}}, {"label": "Got it", "act": {"post": "/api/school/grades/seen", "body": {}, "said": "OK"}}]})
    except Exception:
        pass

    # 2. the sites: one question at a time, in the order they matter
    state = site_state(c)
    asked = 0
    for s in SITES:
        if not state[s["key"]] and asked < 2:
            before = len(out)
            put(2 + asked, _site_ask(s))
            asked += len(out) - before

    # 3. your own material that nothing has been made from yet
    for name in research:
        notes = count("SELECT COUNT(*) FROM notes WHERE project = ?", name)
        brief = count("SELECT COUNT(*) FROM docs WHERE project = ? AND kind = 'brief' AND length(text) > 40", name)
        if notes >= 2 and not brief:
            put(5, {"key": f"brief:{name}", "realm": "research", "kind": "work", "q": f"{name} has {notes} files and no summary yet. Write one?",
                    "why": "It reads the project's notes and writes a short brief and notebook. This sends those notes to your AI.",
                    "options": [{"label": "Yes, write it", "main": True, "act": {"post": "/api/brain/refresh", "body": {"project": name}, "said": "Queued. It takes a minute or two."}}, {"label": "Open the project", "act": {"go": ["research", name, "memory"]}}, _later(), _never()]})
            break
    for name in classes:
        notes = count("SELECT COUNT(*) FROM notes WHERE project = ?", name)
        if notes >= 3 and not count("SELECT COUNT(*) FROM study_items WHERE project = ?", name):
            put(6, {"key": f"study:{name}", "realm": "school", "kind": "work", "q": f"{name} has {notes} notes and no flashcards or study guide. Make some?", "why": "You pick what to make on the Study page.",
                    "options": [{"label": "Open Study", "main": True, "act": {"go": ["school", name, "study"]}}, _later(), _never()]})
            break
    for name in classes:
        if count("SELECT COUNT(*) FROM notes WHERE project = ?", name) and not count("SELECT COUNT(*) FROM deadlines WHERE project = ? AND done IS NULL", name):
            put(7, {"key": f"due:{name}:{time.strftime('%Y-%W', time.localtime(now))}", "realm": "school", "kind": "work", "q": f"Nothing is listed as due in {name}. What's the next thing due?",
                    "why": "Add it and the hub counts down to it and offers to help you prepare.",
                    "options": [{"label": "Add what's due", "main": True, "act": {"go": ["school", name, "due"]}}, {"label": "Nothing due", "act": {"answer": "never"}}, _later()]})
            break
    for name in research:
        last = c.execute("SELECT MAX(created) FROM notes WHERE project = ?", (name,)).fetchone()[0]
        if last and last < now - 14 * DAY:
            put(8, {"key": f"stale:{name}:{time.strftime('%Y-%m', time.localtime(now))}", "realm": "research", "kind": "work", "q": f"{name} hasn't moved in {round((now - last) / DAY)} days. What's the next step?",
                    "why": "Type it and it's saved in the project as a note, so the plan isn't only in your head.",
                    "options": [{"label": "Type the next step", "main": True, "act": {"input": "The next step for " + name, "note": name}}, {"label": "It's finished", "act": {"answer": "never"}}, _later()]})
            break

    for name in classes:
        missing = [n["label"].lower() for n in class_needs(c, name) if not n["have"]]
        if len(missing) >= 2:
            put(4, {"key": f"needs:{name}:{len(missing)}", "realm": "school", "kind": "setup", "q": f"{name} is missing {len(missing)} things: {', '.join(missing[:3])}{' and more' if len(missing) > 3 else ''}. Add them?",
                    "why": "There's a box for each one at the top of the class. Paste a link or type it in.",
                    "options": [{"label": "Open " + name, "main": True, "act": {"go": ["school", name]}}, _later(), _never()]})
            break

    try:
        import extras
        for g in extras.goals(c):
            if g["next"] is not None and g["steps"][g["next"]]["state"] == "todo":
                step = g["steps"][g["next"]]
                put(3, {"key": f"goal:{g['id']}:{g['next']}", "realm": "research", "kind": "work", "q": f"Step {g['next'] + 1} of your goal is next: {step['q'][:90]} Run it?",
                        "why": f"Goal: {g['goal']}. It opens the question for your AI team; you still press Go.",
                        "options": [{"label": "Open the step", "main": True, "act": {"ask": [g["project"], step["q"]]}}, _later(), _never()]})
                break
    except Exception:
        pass

    # 4. things the hub still doesn't know about you
    if classes and not any(k.startswith("section:") for k in setup(c)):
        put(9, {"key": "sections", "realm": "school", "kind": "setup", "q": "Which of your classes are Wake Tech, and which are the Science Olympiad team?", "why": "School then groups them, so each has its own area.",
                "options": [{"label": "Sort my classes", "main": True, "act": {"open": "sections"}}, _later(), _never()]})
    if not count("SELECT COUNT(*) FROM activities"):
        put(10, {"key": "activities", "realm": "school", "kind": "setup", "q": "What's your first extracurricular? I'll start your activities list.", "why": "Each one keeps its hours, numbers and proof, ready for applications.",
                 "options": [{"label": "Add one", "main": True, "act": {"open": "activities"}}, _later(), _never()]})
    if not count("SELECT COUNT(*) FROM login_keeper"):
        put(11, {"key": "keeper", "realm": "home", "kind": "setup", "q": "Set a PIN for saved passwords?", "why": "They're locked on this Pi with the PIN. Nothing is kept as plain text.",
                 "options": [{"label": "Open Logins", "main": True, "act": {"open": "logins"}}, _later(), _never()]})
    inbox = count("SELECT COUNT(*) FROM inbox WHERE status = 'new' AND NOT (COALESCE(ext_id, '') LIKE 'rss:%' OR COALESCE(ext_id, '') LIKE 'json:%')")
    if inbox >= 3:
        put(12, {"key": f"inbox:{inbox // 3}", "realm": "office", "kind": "work", "q": f"{inbox} things are sitting in your inbox. File them?", "why": "", "options": [{"label": "Open the inbox", "main": True, "act": {"go": ["office", "inbox"]}}, _later()]})
    return [a for _, _, a in sorted(out, key=lambda x: x[:2])][:limit]


def answer(c, key, ans, value="", add_note=None, now=None):
    now = now or time.time()
    key, ans, value = str(key or "")[:120], str(ans or "")[:20], str(value or "").strip()[:2000]
    if not key or ans not in ("later", "never", "done", "connect", "text"):
        raise NextError("That answer didn't make sense")
    said = ""
    if ans in ("connect", "text") and key.startswith("site:"):
        link = connect_site(c, key[5:], value)
        ans, said = "done", f"Saved. Now sign in to it once: Apps, Logins, then Open on {SITE[key[5:]]['name']}."
        value = link
    elif ans == "text":
        if not value:
            raise NextError("Type something first")
        if add_note and key.startswith("stale:"):
            add_note(key.split(":")[1], "note", "Next step: " + value)
            said = "Saved in the project"
        ans = "done"
    c.execute("INSERT OR REPLACE INTO next_answers (key, answer, value, at, until) VALUES (?,?,?,?,?)", (key, ans, value, now, now + DAY if ans == "later" else None))
    return said


def set_section(c, cls, section):
    if section not in SECTIONS:
        raise NextError("That isn't one of the sections")
    c.execute("INSERT OR REPLACE INTO next_setup (key, value, at) VALUES (?,?,?)", ("section:" + str(cls)[:120], section, time.time()))


def sections(c):
    return {k[8:]: v for k, v in setup(c).items() if k.startswith("section:")}


# ---------------- every feature in the spec, and where it stands ----------------
# state: works = you can use it today; needs = built, waiting on you (the ask says what); later = not built yet.

def features(c):
    state = site_state(c)
    F = []

    def add(section, name, st, note):
        F.append({"section": section, "name": name, "state": st, "note": note})

    for s in SITES:
        add(s["section"], s["name"], "needs" if not state[s["key"]] else "works" if s["key"] == "canvas" else "needs",
            ("Tell the hub where it is." if not state[s["key"]] else "The link is saved. Sign in once in Chrome on the PC." if s["key"] != "canvas" else "Reads assignments, announcements and dates.")
            + ("" if s["key"] == "canvas" else " The hub then reads the page as plain text; a proper reader for this site is still to build."))
    core = [("Core", "Connectors page", "works", "Apps, then Connectors."), ("Core", "Logins and locked passwords", "works", "Apps, then Logins. Passwords are locked with your PIN."),
            ("Core", "Memory for every class and project", "works", "Notes, files from your PC, and everything the hub reads."), ("Core", "World map", "works", "The Map button."),
            ("Core", "The island", "works", "The pill in the top bar."), ("Core", "The hub asks you what's next", "works", "This list."), ("Core", "Search everything", "works", "On Home."),
            ("Core", "Local model on the Pi", "needs", "Needs the real Pi with its model installed."), ("Core", "Push-to-talk and Bluetooth replies", "needs", "Needs the real Pi, a USB mic and a speaker."),
            ("Core", "Scan paper into a class", "works", "Camera in the dock, then pick the class."), ("Core", "AI usage page", "works", "Apps, then AI usage. Plans don't report what's left, so it counts what the hub asked and flags one that says it's out."),
            ("Core", "Command line", "later", ""), ("Core", "Light and dark modes", "later", ""), ("Core", "Its own Gmail and phone number", "needs", "You create the accounts; then they're added as connectors."),
            ("High school", "Study guides, flashcards, quizzes, Ask", "works", "In each class."), ("High school", "Grade calculator", "works", "On the School page."),
            ("High school", "Deadlines and crowded-week warning", "works", ""), ("High school", "Turn in Canvas work from the hub, now or on a schedule", "needs", "Built for typed answers and links. Needs Canvas connected and the Chrome extension reloaded. File uploads, quizzes and other sites are not built."),
            ("High school", "Grade alerts", "needs", "Reads Infinite Campus grades and asks you when one changes. Built from the site's published format; not yet checked on your real page. Absences are not built."), ("High school", "SAT prep by topic", "later", ""),
            ("High school", "Mistake bank", "later", ""), ("Wake Tech", "Lecture transcripts into course memory", "later", ""), ("Wake Tech", "Writing help and feedback on drafts", "works", "Ask in the class, with your draft saved as a note."),
            ("Wake Tech", "Discussion posts", "later", "The hub drafts; you press Post or schedule it."), ("Learning and college", "Activities list", "works", "On the School page."),
            ("Learning and college", "ENIGMA-U schedule and notes", "later", "Quiz prep, not quiz answers."), ("Learning and college", "HOSA resources", "later", ""),
            ("Learning and college", "Summer programs search", "later", ""), ("Research", "AI team with roles and relays", "works", "In each research project."),
            ("Research", "Research notebook per project", "works", ""), ("Research", "Set a goal and run the steps", "works", "Apps, then Goals. You press Run on each step."), ("Research", "Competition finder", "works", "Apps, then Competitions."), ("Research", "Help filling ISEF and Conrad forms", "later", ""),
            ("Research", "Professor outreach", "later", "The hub drafts; you send each one."), ("Office", "Kind Koalas HQ and the full office", "works", ""),
            ("Office", "Talk to Coco by voice", "needs", "Needs the real Pi's mic and speaker."), ("Office", "Agent hand-offs, shifts, decks", "later", "These are changes inside the office."),
            ("Projects", "Repos, T3 Code, coding agent", "works", "T3 Code needs its pairing link once."), ("Projects", "Repo library doc", "works", "Apps, then Repo library. Paste a repo and it goes into the Word doc."), ("Projects", "GitHub search and star-to-add", "later", ""),
            ("Projects", "Your own devices (ESP32 button and others)", "needs", "Apps, then Devices. Add a device and it gets its own key and starter code. Not yet tried on a real board."), ("Projects", "Drone or car control", "later", "Needs the actual drone or car."), ("Writing", "Pages: endless handwriting with history", "works", "Apps, then Pages. Any stylus; pen only once a pen is seen."), ("Writing", "A pen device that writes into Pages", "needs", "Add it under Devices; it sends strokes to a page. The pen itself still has to be built."), ("Writing", "TECJOE board as the surface", "later", "The board has no way to send what you write. It needs a sensing layer or a camera first.")]
    for row in core:
        add(*row)
    return F


# ---------------- what each class still needs from you ----------------
# Shown inside the class with a box right there, so you never go to the Connectors page for it.

def _slots(name, section):
    low = name.lower()
    tool = (("DeltaMath or the math site you use", "The link to this class in DeltaMath (or whatever your teacher uses for practice).") if any(w in low for w in ("calc", "math", "algebra", "geometry", "stat"))
            else ("AP Classroom course", "The link to this course in AP Classroom, for its videos and progress checks.") if low.startswith("ap ")
            else ("Textbook or site you use", "The online book, practice site or shared folder for this class."))
    page = ("Blackboard course page", "The link to this course in Wake Tech Blackboard.") if section == "Wake Tech" else ("Team website or shared drive", "Where the team keeps its files and schedule.") if section == "Science Olympiad team" \
        else ("Class page", "The link to this class in Canvas (or Google Classroom), so the hub knows which course is this one.")
    return [("page", page[0], "link", page[1]),
            ("syllabus", "Syllabus or unit planner", "either", "Paste the text, or a link to the doc. The hub keeps it in this class's memory."),
            ("grading", "How it's graded", "text", "For example: tests 60%, quizzes 25%, homework 15%."),
            ("teacher", "Teacher", "text", "Their name, and anything you know about how they grade."),
            ("tool", tool[0], "link", tool[1])]


def class_needs(c, name):
    saved = {k.split("|", 2)[2]: v for k, v in setup(c).items() if k.startswith(f"need|{name}|")}
    has_plan = c.execute("SELECT 1 FROM notes WHERE project = ? AND (text LIKE '%syllabus%' OR text LIKE '%planner%') LIMIT 1", (name,)).fetchone()
    out = []
    for key, label, kind, why in _slots(name, sections(c).get(name, "High school")):
        value = saved.get(key, "")
        out.append({"key": key, "label": label, "kind": kind, "why": why, "value": value, "have": bool(value) or (key == "syllabus" and bool(has_plan))})
    return out


def give(c, name, slot, value):
    """Save one thing a class needs. -> (label, note text to file in the class, or '')."""
    value = str(value or "").strip()[:20000]
    spec = next((s for s in _slots(name, sections(c).get(name, "High school")) if s[0] == slot), None)
    if not spec or not c.execute("SELECT 1 FROM projects WHERE name = ?", (name,)).fetchone():
        raise NextError("That class or box isn't there any more")
    if not value:
        raise NextError("Type or paste it first")
    is_link = value.lower().startswith(("http://", "https://")) and " " not in value
    if spec[2] == "link" and not is_link:
        raise NextError("That box takes a link. It starts with https://")
    if is_link:
        try:
            value = pages.clean_url(value)
        except pages.PageError as e:
            raise NextError(str(e))
        if slot in ("syllabus", "page"):
            try:
                pages.add_source(c, value)        # so the hub reads it too; fine if it's already followed or the list is full
            except pages.PageError:
                pass
    c.execute("INSERT OR REPLACE INTO next_setup (key, value, at) VALUES (?,?,?)", (f"need|{name}|{slot}", value[:2000], time.time()))
    return spec[1], f"{spec[1]}\n\n{value}"
