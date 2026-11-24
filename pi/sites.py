# Research Hub - school sites other than Canvas: Infinite Campus (grades), Blackboard (courses, grades, calendar),
# and DeltaMath / AP Classroom / Outlook (read as the words on the page).
#
# Everything is read through Chrome on your PC with the sign-in it already has, exactly like Canvas. Reading only.
# Infinite Campus and Blackboard are read from the sites' own data feeds. These readers were written from those
# feeds' published shape and tested against stand-ins, not yet against your real pages. So each one is careful:
# anything it doesn't recognise is skipped instead of guessed, a grade is only kept when it is a plain number or
# letter the site gave, and when a feed looks different from what was expected the hub saves only the *shape* of it
# (field names, never your grades) in site_shapes so the reader can be corrected.

import calendar
import json
import re
import time
from urllib.parse import urlsplit

DAY = 86400
TEXT_SITES = {"deltamath": "DeltaMath", "apclassroom": "AP Classroom", "collegeboard": "AP Classroom", "outlook": "School Outlook", "office.com": "School Outlook", "office365": "School Outlook"}


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS grade_changes (id INTEGER PRIMARY KEY, course TEXT, task TEXT, was TEXT, now TEXT, at REAL, seen INTEGER DEFAULT 0)")
    c.execute("CREATE TABLE IF NOT EXISTS site_shapes (site TEXT PRIMARY KEY, shape TEXT, at REAL)")


def which(url):
    """'campus', 'blackboard', a text site's name, or None for anything else."""
    u = urlsplit(url)
    host, path = (u.hostname or "").lower(), (u.path or "").lower()
    if "infinitecampus" in host or path.startswith("/campus/") or path == "/campus":
        return "campus"
    if "blackboard" in host or path.startswith(("/ultra", "/learn/")):
        return "blackboard"
    return next((name for hint, name in TEXT_SITES.items() if hint in host), None)


def shape(data, depth=0):
    """Field names and types only: enough to fix a reader, with none of what the fields hold."""
    if isinstance(data, dict):
        return {str(k)[:40]: shape(v, depth + 1) for k, v in list(data.items())[:40]} if depth < 5 else "{…}"
    if isinstance(data, list):
        return [shape(data[0], depth + 1)] if data and depth < 5 else []
    return type(data).__name__


def _num(x):
    try:
        v = float(x)
        return v if 0 <= v <= 1000 else None
    except (TypeError, ValueError):
        return None


def grade_words(percent, letter):
    p = _num(percent)
    letter = str(letter or "").strip()[:6]
    if p is None and not letter:
        return ""
    return (f"{p:g}%" if p is not None else "") + (" " if p is not None and letter else "") + letter


async def _json(check, url):
    res = await check.get(url)
    if res.get("signed_out") or res.get("status") in (401, 403):
        return "signed_out"
    if res.get("status") != 200:
        return None
    try:
        return json.loads(re.sub(r"^while\(1\);", "", (res.get("body") or "").lstrip()))
    except ValueError:
        return None


# ---------------- Infinite Campus ----------------

def campus_grades(data):
    """[(course, teacher, task, term, percent, letter)] from the portal's grades feed. Unrecognised parts are skipped."""
    out = []
    for enr in data if isinstance(data, list) else []:
        for term in (enr.get("terms") or []) if isinstance(enr, dict) else []:
            for course in (term.get("courses") or []) if isinstance(term, dict) else []:
                if not isinstance(course, dict) or course.get("dropped"):
                    continue
                name = str(course.get("courseName") or "").strip()
                for task in course.get("gradingTasks") or []:
                    if not isinstance(task, dict) or not name:
                        continue
                    live = grade_words(task.get("progressPercent"), task.get("progressScore"))          # the running grade
                    posted = grade_words(task.get("percent"), task.get("score"))                         # a posted final grade
                    words = posted or live
                    if words:
                        out.append((name, str(course.get("teacherDisplay") or "").strip(), str(task.get("taskName") or "Grade").strip(), str(task.get("termName") or term.get("termName") or "").strip(),
                                    _num(task.get("percent") if posted else task.get("progressPercent")), words, bool(posted)))
    return out


async def campus(check, url):
    u = urlsplit(url)
    base = f"{u.scheme}://{u.netloc}/campus"
    data = await _json(check, base + "/resources/portal/grades")
    if data == "signed_out":
        raise check.SignedOut("Chrome on your PC isn't signed in to Infinite Campus. Open it there, sign in, then tap Check.")
    rows = campus_grades(data) if data is not None else []
    if not rows:
        check.shapes["campus"] = shape(data)
        check.notes.append("Infinite Campus answered, but not in the form the hub expected, so no grades were read. The hub saved the form of the answer (no grades) so the reader can be fixed.")
        return 0
    newest = {}
    for course, teacher, task, term, percent, words, posted in rows:           # one line per course and task; a later term replaces an earlier one
        newest[(course, task)] = (course, teacher, task, term, percent, words, posted)
    for course, teacher, task, term, percent, words, posted in newest.values():
        check.add("grade", f"{course}: {words}", f"grade:{course}:{task}", course, url,
                  text=f"{words} in {course}" + (f" ({task}{', ' + term if term else ''})") + (f". Teacher: {teacher}." if teacher else ".") + (" Posted grade." if posted else " Grade in progress."))
    return len({k[0] for k in newest})


# ---------------- Blackboard ----------------

def _bb_time(iso):
    try:
        return float(calendar.timegm(time.strptime(str(iso)[:19], "%Y-%m-%dT%H:%M:%S")))       # Blackboard gives times in UTC
    except (ValueError, TypeError):
        return None


async def blackboard(check, url):
    u = urlsplit(url)
    base = f"{u.scheme}://{u.netloc}"
    got = await _json(check, base + "/learn/api/public/v1/users/me/courses?expand=course&limit=100")
    if got == "signed_out":
        raise check.SignedOut("Chrome on your PC isn't signed in to Blackboard. Open it there, sign in, then tap Check.")
    rows = got.get("results") if isinstance(got, dict) else None
    if not isinstance(rows, list):
        check.shapes["blackboard"] = shape(got)
        check.notes.append("Blackboard answered, but not in the form the hub expected, so nothing was read. The hub saved the form of the answer so the reader can be fixed.")
        return 0
    courses = {}
    for r in rows:
        c = r.get("course") if isinstance(r, dict) else None
        if not isinstance(c, dict) or not c.get("id") or (c.get("availability") or {}).get("available") in ("No", "Disabled"):
            continue
        courses[c["id"]] = str(c.get("name") or c.get("courseId") or "Course").strip()
        check.add("page", courses[c["id"]], f"bbcourse:{c['id']}", courses[c["id"]], c.get("externalAccessUrl") or f"{base}/ultra/courses/{c['id']}/outline", text=str(c.get("description") or ""))
    for cid, name in list(courses.items())[:12]:
        cols = await _json(check, f"{base}/learn/api/public/v2/courses/{cid}/gradebook/columns?limit=100")
        mine = await _json(check, f"{base}/learn/api/public/v2/courses/{cid}/gradebook/users/me?limit=100")
        scores = {g.get("columnId"): g for g in (mine.get("results") or []) if isinstance(g, dict)} if isinstance(mine, dict) else {}
        for col in (cols.get("results") or []) if isinstance(cols, dict) else []:
            if not isinstance(col, dict) or not col.get("name"):
                continue
            g, possible = scores.get(col.get("id")) or {}, _num((col.get("score") or {}).get("possible"))
            score, due = _num(g.get("score")) if g else None, _bb_time((col.get("grading") or {}).get("due"))
            if (col.get("grading") or {}).get("type") == "Calculated":          # the course total
                if score is not None and possible:
                    check.add("grade", f"{name}: {score / possible * 100:.1f}%", f"grade:{name}:{col['name']}", name, f"{base}/ultra/courses/{cid}/grades", text=f"{score:g} of {possible:g} in {name} ({col['name']}).")
                continue
            done = g.get("status") in ("Graded", "NeedsGrading") or score is not None
            check.add("assignment", col["name"], f"bb:{cid}:{col.get('id')}", name, f"{base}/ultra/courses/{cid}/grades", due, done,
                      (f"{possible:g} points. " if possible else "") + (f"Your score: {score:g}." if score is not None else ""))
    now = check.now
    cal = await _json(check, f"{base}/learn/api/public/v1/calendars/items?since={time.strftime('%Y-%m-%dT00:00:00.000Z', time.gmtime(now - DAY))}&until={time.strftime('%Y-%m-%dT00:00:00.000Z', time.gmtime(now + 15 * DAY))}&limit=100")
    for e in (cal.get("results") or []) if isinstance(cal, dict) else []:
        if isinstance(e, dict) and e.get("title") and e.get("type") != "GradebookColumn":       # due dates already came with the gradebook
            check.add("event", e["title"], f"bbcal:{e.get('id')}", courses.get(e.get("calendarId"), str(e.get("calendarName") or "")), f"{base}/ultra/calendar", _bb_time(e.get("start")), text=str(e.get("description") or ""))
    return len(courses)


# ---------------- sites read as the words on the page ----------------

DUE_LINE = re.compile(r"(?i)\bdue\b[^\n]{0,60}")


async def text_site(check, url, name):
    """Open the page in a background tab, keep its words, and pick out lines that say something is due."""
    tab = await check.get(url, True)
    if tab.get("signed_out") or re.search(r"(?i)\b(sign in|log in|login)\b", (tab.get("title") or "")):
        raise check.SignedOut(f"Chrome on your PC isn't signed in to {name}. Open it there, sign in, then tap Check.")
    text = check.tidy(tab.get("text") or "")
    if len(text) < 40:
        raise check.PageError(f"{name} opened but showed nothing to read. Open it in Chrome once, then tap Check.")
    check.add("page", name, f"site:{name}", name, url, text=text[:60000])
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    found = 0
    for i, line in enumerate(lines):
        if DUE_LINE.search(line) and found < 40 and name != "School Outlook":
            title = line if len(line) > 14 and not line.lower().startswith("due") else (lines[i - 1] if i else line)
            check.add("page", f"{name}: {title[:110]}", f"site:{name}:due:{found}", name, url, text="\n".join(lines[max(0, i - 1):i + 2]))
            found += 1
    return found


# ---------------- grade changes ----------------

def note_grade_changes(c, sid, items, now=None):
    """Call before saving a check: remember any grade whose words changed since the last check."""
    old = {r["key"]: r["title"] for r in c.execute("SELECT key, title FROM school_items WHERE source_id = ? AND kind = 'grade'", (int(sid),))}
    n = 0
    for i in items:
        if i["kind"] == "grade" and i["key"] in old and old[i["key"]] != i["title"]:
            course, _, task = i["key"][6:].partition(":")
            c.execute("INSERT INTO grade_changes (course, task, was, now, at) VALUES (?,?,?,?,?)", (course, task, old[i["key"]].split(": ", 1)[-1], i["title"].split(": ", 1)[-1], now or time.time()))
            n += 1
    return n


def changes(c, unseen=True):
    return [dict(r) for r in c.execute("SELECT * FROM grade_changes" + (" WHERE seen = 0" if unseen else "") + " ORDER BY id DESC LIMIT 20")]


def grades(c):
    """One line per course for the grade calculator: the newest grade the hub has read."""
    out = {}
    for r in c.execute("SELECT course, title, text FROM school_items WHERE kind = 'grade' ORDER BY id"):
        m = re.search(r"(\d+(?:\.\d+)?)%", r["title"])
        out[r["course"]] = {"course": r["course"], "words": r["title"].split(": ", 1)[-1], "percent": float(m.group(1)) if m else None, "about": r["text"]}
    return list(out.values())
