# Research Hub - World map: every class, project and thing the hub found is a town, and its files live there.
#
# This only reads what is already saved (classes, projects, notes, study material, research answers, deadlines and
# what School pages found). Nothing is made up: a town exists because something real does. The touchscreen adds the
# Coding and Office towns itself, from the PC and the office.

FILE_CAP = 60          # files listed per town (the count is still the real total)


def _title(text, n=70):
    line = next((l.strip() for l in str(text or "").splitlines() if l.strip()), "")
    return line[:n] or "Untitled"


def _town(name, kind, realm, go):
    return {"id": f"{realm}:{name}", "name": name, "realm": realm, "kind": kind, "go": go, "files": [], "count": 0, "founded": None}


def _add(town, kind, title, go, when=None, note=None):
    town["count"] += 1
    if when and (town["founded"] is None or when < town["founded"]):
        town["founded"] = when
    if len(town["files"]) < FILE_CAP:
        town["files"].append({"type": kind, "title": title, "go": go, "when": when, **({"note": note} if note else {})})


def towns(c):
    out = {"school": [], "research": [], "office": []}
    by_name = {}
    mine = {r["note_id"]: r for r in c.execute("SELECT note_id, type, place FROM mystuff")}       # files brought over from the PC
    office = {r["project"] for r in c.execute("SELECT DISTINCT project FROM mystuff WHERE place = 'office'")}
    for p in c.execute("SELECT name, COALESCE(kind, 'general') AS kind FROM projects ORDER BY name"):
        realm = "school" if p["kind"] == "school" else "research" if p["kind"] == "research" else "office" if p["name"] in office else None
        if not realm:
            continue
        n = p["name"]
        t = _town(n, {"school": "class", "research": "project"}.get(realm, "the office's memory"), realm, [realm, n] if realm != "office" else ["office"])
        for r in c.execute("SELECT id, kind, text, created FROM notes WHERE project = ? ORDER BY created DESC, id DESC", (n,)):
            if realm == "office" and r["id"] not in mine:
                continue
            _add(t, mine[r["id"]]["type"] if r["id"] in mine else {"photo": "Photo", "email": "Email", "voice": "Voice note", "link": "Link"}.get(r["kind"], "Note"), _title(r["text"]),
                 [realm, n, "notes" if realm == "school" else "memory"] if realm != "office" else ["office"], r["created"], r["id"])
        for r in c.execute("SELECT kind, title, created FROM study_items WHERE project = ? ORDER BY id DESC", (n,)):
            _add(t, {"guide": "Study guide", "cards": "Flashcards", "quiz": "Quiz", "map": "Mind map", "answer": "Answer"}.get(r["kind"], "Study"), r["title"] or "Untitled",
                 ["school", n, "study"] if realm == "school" else [realm, n, "notebook"], r["created"])
        for r in c.execute("SELECT id, question, created FROM flows WHERE project = ? ORDER BY id DESC", (n,)):
            _add(t, "Research answer", _title(r["question"]), ["research", n, "ask", r["id"]], r["created"])
        if realm == "school":
            for r in c.execute("SELECT title, created FROM deadlines WHERE project = ? ORDER BY due", (n,)):
                _add(t, "Deadline", r["title"], ["school", n, "due"], r["created"])
        out[realm].append(t)
        by_name[n.strip().lower()] = t
    # what School pages found: it joins the class with the same name, or founds its own town
    for r in c.execute("SELECT i.id, i.kind, i.course, i.title, s.added FROM school_items i JOIN school_sources s ON s.id = i.source_id ORDER BY i.course, i.title"):
        course = (r["course"] or "").strip() or "School pages"
        t = by_name.get(course.lower())
        if not t:
            t = _town(course, "found", "school", ["school", "School pages"])
            out["school"].append(t)
            by_name[course.lower()] = t
        _add(t, {"assignment": "School work", "announcement": "Announcement", "event": "Date", "doc": "Doc", "page": "Page"}.get(r["kind"], "Found"), r["title"],
             ["school", "School pages", "item", r["id"]], r["added"])
    for realm in out:
        out[realm].sort(key=lambda t: (t["founded"] is None, t["founded"] or 0, t["name"]))
    return out
