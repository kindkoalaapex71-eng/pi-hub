# Research Hub - School pages: reads the places your school posts things, and keeps a copy on this Pi.
#
# You give it one link (your Canvas, or a Google Doc with the schedule, or any class web page). It then finds
# the rest by itself: every class, what's due, announcements, the syllabus, modules, and the docs they link to.
#
# How it reads: Chrome on your PC fetches each page with the sign-in it already has (the hub passes the request on).
# No school password or key is stored. It only ever reads: it never clicks, types, submits or marks anything.
# A check runs when you tap Check or open School, never on a timer, and one check reads at most MAX_READS pages.

import asyncio
import datetime
import json
import re
import time
from html.parser import HTMLParser
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit

MAX_READS = 90          # pages one check may read
MAX_COURSES = 14
MAX_DOCS = 14           # linked docs and pages followed from what was found
TEXT_CAP = 40000        # characters kept per item
DAY = 86400
STALE = 3 * 3600        # opening School re-checks a source older than this
WORDS = re.compile(r"schedul|calendar|agenda|syllabus|pacing|week|unit|due|homework|assign|announce|plan|lesson|module|class|course|test|quiz|exam|study|review|notes", re.I)
GOOGLE = ("docs.google.com", "drive.google.com")


import sites  # noqa: E402  (the readers for the other school sites)


class PageError(Exception):
    pass


class SignedOut(PageError):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS school_sources (id INTEGER PRIMARY KEY, url TEXT UNIQUE, title TEXT, kind TEXT, "
              "status TEXT, error TEXT, note TEXT, added REAL, checked REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS school_items (id INTEGER PRIMARY KEY, source_id INTEGER, kind TEXT, course TEXT, title TEXT, "
              "url TEXT, due REAL, done INTEGER, text TEXT, key TEXT)")
    c.execute("CREATE INDEX IF NOT EXISTS school_items_source ON school_items (source_id, kind)")
    c.execute("UPDATE school_sources SET status = 'error', error = 'The last check was interrupted. Tap Check.' WHERE status = 'checking'")


# ---------------- turning a page into words and links ----------------

class _Words(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "table", "section", "article", "ul", "ol", "dd", "dt"}
    SKIP = {"script", "style", "noscript", "svg", "template", "head"}

    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.out, self.links, self.title = base, [], [], ""
        self.skip, self.a, self.in_title = 0, None, False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP and tag != "head":
            self.skip += 1
        if tag == "title":
            self.in_title = True
        if tag in self.BLOCK:
            self.out.append("\n")
        if tag == "td" or tag == "th":
            self.out.append("  ")
        if tag == "a":
            href = dict(attrs).get("href") or ""
            self.a = [urljoin(self.base, href), []] if href and not href.startswith(("#", "javascript:", "mailto:")) else None

    def handle_endtag(self, tag):
        if tag in self.SKIP and tag != "head" and self.skip:
            self.skip -= 1
        if tag == "title":
            self.in_title = False
        if tag in self.BLOCK:
            self.out.append("\n")
        if tag == "a" and self.a:
            self.links.append((" ".join("".join(self.a[1]).split())[:120], self.a[0]))
            self.a = None

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skip:
            self.out.append(data)
            if self.a:
                self.a[1].append(data)


def tidy(text):
    lines = [" ".join(l.split()) for l in str(text or "").replace("\r", "").split("\n")]
    out = []
    for l in lines:
        if l or (out and out[-1]):
            out.append(l)
    return "\n".join(out).strip()[:TEXT_CAP]


def words(html, base=""):
    """(title, text, links) of an HTML page or fragment."""
    p = _Words(base)
    try:
        p.feed(str(html or ""))
    except Exception:
        pass
    return " ".join(p.title.split())[:140], tidy("".join(p.out)), p.links


def when(iso):
    if not iso:
        return None
    try:
        return datetime.datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def clean_url(url):
    url = str(url or "").strip()
    if url and not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    u = urlsplit(url)
    if not u.hostname or "." not in u.hostname and u.hostname != "localhost":
        raise PageError("That doesn't look like a web address")
    local = u.hostname in ("127.0.0.1", "localhost")
    if u.scheme != "https" and not local:
        url = "https://" + url.split("://", 1)[1]
    return url.split("#")[0]


def google_export(url):
    """The plain-text address of a Google Doc, Sheet or Slides file, or None."""
    u = urlsplit(url)
    if u.hostname != "docs.google.com":
        return None
    m = re.match(r"^/(document|spreadsheets|presentation)/(?:u/\d+/)?d/([A-Za-z0-9_-]{20,})", u.path)
    if not m or m.group(2) == "e":
        return None
    kind, doc = m.groups()
    if kind == "document":
        return f"https://docs.google.com/document/d/{doc}/export?format=txt"
    if kind == "presentation":
        return f"https://docs.google.com/presentation/d/{doc}/export/txt"
    gid = (parse_qs(u.query).get("gid") or re.findall(r"gid=(\d+)", u.fragment) or [""])[0]
    return f"https://docs.google.com/spreadsheets/d/{doc}/export?format=csv" + (f"&gid={gid}" if gid else "")


def file_name(disposition):
    m = re.search(r"filename\*=UTF-8''([^;]+)", disposition or "", re.I) or re.search(r'filename="?([^";]+)', disposition or "", re.I)
    return re.sub(r"\.(txt|csv)$", "", unquote(m.group(1)).strip(), flags=re.I)[:140] if m else ""


def doc_key(url):
    u = urlsplit(url)
    m = re.search(r"/d/([A-Za-z0-9_-]{20,})", u.path)
    return "doc:" + (m.group(1) if m else (u.hostname or "") + u.path.rstrip("/"))


# ---------------- one check ----------------

class Check:
    """Reads one source and everything it leads to. `read(url, tab_mode)` is the only way out to the web."""
    SignedOut, PageError, tidy = SignedOut, PageError, staticmethod(tidy)      # for the other sites' readers (sites.py)

    def __init__(self, read, now=None):
        self.read, self.now = read, now or time.time()
        self.shapes = {}                                   # site -> the form of an answer the hub didn't understand (never its contents)
        self.reads, self.items, self.seen, self.todo, self.notes = 0, {}, set(), [], []

    async def get(self, url, tab_mode=False):
        if self.reads >= MAX_READS:
            raise PageError("Stopped: that's the most one check reads")
        self.reads += 1
        res = await self.read(url, tab_mode)
        if res.get("error") and not res.get("status"):
            raise PageError(res["error"])
        return res

    def add(self, kind, title, key, course="", url="", due=None, done=False, text=""):
        title = " ".join(str(title or "").split())[:160]
        if not title:
            return
        old = self.items.get(key) or {}
        self.items[key] = {"kind": kind, "course": course or old.get("course", ""), "title": title, "url": url or old.get("url", ""),
                           "due": due if due is not None else old.get("due"), "done": bool(done or old.get("done")),
                           "text": tidy(text) or old.get("text", ""), "key": key}

    def want(self, links, host, course=""):
        """Queue the linked docs and pages worth reading: Google files always, same-site pages when they sound useful."""
        for label, href in links:
            u = urlsplit(href)
            if u.scheme not in ("http", "https") or not u.hostname:
                continue
            if u.hostname == "docs.google.com" and re.match(r"^/(document|spreadsheets|presentation)/", u.path):
                score = 3 + bool(WORDS.search(label))
            elif u.hostname == host and re.match(r"^/courses/\d+/pages/[^/]+$", u.path):
                score = 2 + bool(WORDS.search(label + " " + u.path))
            elif u.hostname == host and WORDS.search(label + " " + u.path) and not re.search(r"\.(png|jpe?g|gif|zip|mp4|pptx?|docx?|xlsx?)$|/files/|/login|logout", u.path, re.I):
                score = 1
            else:
                continue
            key = doc_key(href)
            if key not in self.seen:
                self.seen.add(key)
                self.todo.append((score, len(self.todo), label, href.split("#")[0] if u.hostname != "docs.google.com" else href, course))

    # ---- Google files ----

    async def google(self, url, label="", course=""):
        export = google_export(url)
        if not export:                                   # a published doc is an ordinary web page
            return await self.page(url, label, course, follow=False)
        res = await self.get(export)
        if res.get("signed_out") or "html" in (res.get("ctype") or ""):
            self.notes.append(f"Couldn't open the doc “{label or url[:60]}”. Chrome on the PC isn't signed in to an account that can see it.")
            return False
        if res.get("status") != 200:
            self.notes.append(f"The doc “{label or url[:60]}” didn't open (error {res.get('status')}).")
            return False
        title = file_name(res.get("name")) or label or "Google doc"
        self.add("doc", title, doc_key(url), course, url.split("#")[0], text=res.get("body") or "")
        return True

    # ---- an ordinary web page ----

    async def page(self, url, label="", course="", follow=True):
        res = await self.get(url)
        if res.get("signed_out"):
            raise SignedOut("Chrome on your PC isn't signed in to this page. Open it there, sign in, then tap Check.")
        if res.get("status") != 200:
            raise PageError(f"That page didn't open (error {res.get('status')})")
        final = res.get("url") or url
        title, text, links = words(res.get("body"), final)
        if len(text) < 400:                              # drawn by script: let Chrome open it properly and copy the words
            try:
                tab = await self.get(url, True)
                if len(tab.get("text") or "") > len(text):
                    title, text, links = tab.get("title") or title, tidy(tab.get("text")), [tuple(l) for l in tab.get("links") or []]
            except PageError:
                pass
        self.add("page", label or title or urlsplit(final).path.strip("/") or final, doc_key(url), course, url, text=text)
        if follow:
            self.want(links, urlsplit(final).hostname, course)
        return title

    # ---- Canvas ----

    async def canvas_json(self, base, path):
        res = await self.get(base + path)
        if res.get("signed_out"):
            raise SignedOut("Chrome on your PC isn't signed in to Canvas. Open Canvas there, sign in, then tap Check.")
        if res.get("status") != 200:
            return None, ""
        try:
            return json.loads(re.sub(r"^while\(1\);", "", (res.get("body") or "").lstrip())), res.get("link") or ""
        except ValueError:
            return None, ""

    async def canvas(self, base):
        host = urlsplit(base).hostname
        courses, _ = await self.canvas_json(base, "/api/v1/courses?enrollment_state=active&per_page=50&include[]=syllabus_body")
        courses = [c for c in (courses or []) if isinstance(c, dict) and c.get("name") and c.get("id")][:MAX_COURSES]
        names = {c["id"]: c["name"] for c in courses}
        since = datetime.datetime.fromtimestamp(self.now - 7 * DAY, datetime.timezone.utc).strftime("%Y-%m-%d")

        # everything on the planner, across all classes
        path, pages = f"/api/v1/planner/items?start_date={since}&per_page=100", 0
        while path and pages < 3:
            got, link = await self.canvas_json(base, path)
            pages += 1
            for it in got or []:
                p, kind = it.get("plannable") or {}, it.get("plannable_type") or ""
                sub = it.get("submissions") if isinstance(it.get("submissions"), dict) else {}
                done = bool(sub.get("submitted") or sub.get("graded") or (it.get("planner_override") or {}).get("marked_complete"))
                mine = {"assignment": "assignment", "quiz": "assignment", "discussion_topic": "assignment", "announcement": "announcement",
                        "calendar_event": "event", "planner_note": "event", "wiki_page": "page"}.get(kind)
                if not mine:
                    continue
                self.add(mine, p.get("title") or p.get("name"), f"{kind}:{it.get('plannable_id')}", it.get("context_name") or names.get(it.get("course_id"), ""),
                         urljoin(base, it.get("html_url") or ""), when(it.get("plannable_date") or p.get("due_at") or p.get("todo_date") or p.get("start_at")), done,
                         words(p.get("message") or p.get("description") or p.get("details") or "")[1])
            m = re.search(r'<([^>]+)>;\s*rel="next"', link or "")
            path = (urlsplit(m.group(1)).path + "?" + urlsplit(m.group(1)).query) if m else None

        # recent announcements, one request for every class
        if courses:
            codes = "&".join(f"context_codes[]=course_{c['id']}" for c in courses)
            start = datetime.datetime.fromtimestamp(self.now - 14 * DAY, datetime.timezone.utc).strftime("%Y-%m-%d")
            got, _ = await self.canvas_json(base, f"/api/v1/announcements?{codes}&start_date={start}&per_page=40")
            for a in got or []:
                cid = int((a.get("context_code") or "course_0").split("_")[-1] or 0)
                _, text, links = words(a.get("message"), base)
                self.add("announcement", a.get("title"), f"announcement:{a.get('id')}", names.get(cid, ""), a.get("html_url") or "", when(a.get("posted_at")), text=text)
                self.want(links, host, names.get(cid, ""))

        async def one(c):
            cid, name = c["id"], c["name"]
            if c.get("syllabus_body"):
                _, text, links = words(c["syllabus_body"], base)
                if text:
                    self.add("page", "Syllabus", f"syllabus:{cid}", name, f"{base}/courses/{cid}/assignments/syllabus", text=text)
                self.want(links, host, name)
            got, _ = await self.canvas_json(base, f"/api/v1/courses/{cid}/assignments?bucket=upcoming&per_page=50&order_by=due_at&include[]=submission")
            for a in got or []:
                key = f"quiz:{a['quiz_id']}" if a.get("quiz_id") else f"discussion_topic:{(a.get('discussion_topic') or {}).get('id')}" if a.get("discussion_topic") else f"assignment:{a.get('id')}"
                sub = a.get("submission") or {}
                _, text, links = words(a.get("description"), base)
                points = f"{a['points_possible']:g} points. " if isinstance(a.get("points_possible"), (int, float)) and a["points_possible"] else ""
                self.add("assignment", a.get("name"), key, name, a.get("html_url") or "", when(a.get("due_at")),
                         bool(sub.get("submitted_at") or sub.get("workflow_state") in ("submitted", "graded")), points + text)
                self.want(links, host, name)
            got, _ = await self.canvas_json(base, f"/api/v1/courses/{cid}/front_page")
            if isinstance(got, dict) and got.get("body"):
                _, text, links = words(got["body"], base)
                self.add("page", got.get("title") or "Home page", f"front:{cid}", name, got.get("html_url") or f"{base}/courses/{cid}", text=text)
                self.want(links, host, name)
            got, _ = await self.canvas_json(base, f"/api/v1/courses/{cid}/modules?include[]=items&per_page=40")
            lines, links = [], []
            for m in got or []:
                lines.append(f"\n{m.get('name')}")
                for it in m.get("items") or []:
                    lines.append(f"  - {it.get('title')}")
                    href = it.get("external_url") or it.get("html_url") or ""
                    if it.get("type") == "Page" and it.get("page_url"):
                        href = f"{base}/courses/{cid}/pages/{it['page_url']}"
                    if href:
                        links.append((it.get("title") or "", href))
            if len(lines) > 1:
                self.add("page", "Modules", f"modules:{cid}", name, f"{base}/courses/{cid}/modules", text="\n".join(lines))
                self.want(links, host, name)

        for i in range(0, len(courses), 3):               # three classes at a time: gentle on the school's server
            await asyncio.gather(*(one(c) for c in courses[i:i + 3]))
        return len(courses)

    async def follow(self, base=""):
        """Read the queued docs and pages, best first."""
        self.todo.sort(key=lambda t: (-t[0], t[1]))
        skipped = 0
        for n, (_, _, label, href, course) in enumerate(self.todo):
            if n >= MAX_DOCS or self.reads >= MAX_READS - 1:
                skipped = len(self.todo) - n
                break
            try:
                u = urlsplit(href)
                m = re.match(r"^/courses/(\d+)/pages/([^/]+)$", u.path)
                if u.hostname == "docs.google.com":
                    await self.google(href, label, course)
                elif m and base:
                    got, _ = await self.canvas_json(base, f"/api/v1/courses/{m.group(1)}/pages/{quote(unquote(m.group(2)))}")
                    if isinstance(got, dict) and got.get("body"):
                        self.add("page", got.get("title") or label, doc_key(href), course, href, text=words(got["body"], base)[1])
                else:
                    await self.page(href, label, course, follow=False)
            except SignedOut:
                self.notes.append(f"“{label or href[:60]}” needs a sign-in Chrome doesn't have.")
            except PageError as e:
                self.notes.append(f"“{label or href[:60]}”: {e}")
        if skipped:
            self.notes.append(f"{skipped} more linked page{'s' if skipped != 1 else ''} weren't read (a check reads the {MAX_DOCS} most useful).")

    async def run(self, url):
        """Returns (kind, title). The found things are in self.items."""
        u = urlsplit(url)
        base = f"{u.scheme}://{u.netloc}"
        if u.hostname in GOOGLE:
            self.seen.add(doc_key(url))
            if not await self.google(url):
                raise PageError(self.notes.pop() if self.notes else "That doc didn't open")
            return "doc", next(iter(self.items.values()))["title"]
        site = sites.which(url)
        if site == "campus":
            n = await sites.campus(self, url)
            return "campus", f"Infinite Campus · {n} class{'es' if n != 1 else ''}"
        if site == "blackboard":
            n = await sites.blackboard(self, url)
            return "blackboard", f"Blackboard · {n} course{'s' if n != 1 else ''}"
        if site:
            await sites.text_site(self, url, site)
            return "page", site
        me, _ = await self.canvas_json(base, "/api/v1/users/self") if (u.hostname or "").endswith(".instructure.com") else (None, "")
        if me is None and not (u.hostname or "").endswith(".instructure.com"):
            res = await self.get(base + "/api/v1/users/self")           # Canvas on the school's own address answers this too
            if res.get("status") == 200 and '"id"' in (res.get("body") or "")[:400] and "json" in (res.get("ctype") or ""):
                me = True
            elif res.get("status") == 401 and "json" in (res.get("ctype") or ""):
                raise SignedOut("Chrome on your PC isn't signed in to Canvas. Open Canvas there, sign in, then tap Check.")
        if me:
            n = await self.canvas(base)
            await self.follow(base)
            return "canvas", f"Canvas · {n} class{'es' if n != 1 else ''}"
        if (u.hostname or "").endswith(".instructure.com"):
            raise PageError("Canvas didn't answer. Open it in Chrome on the PC and tap Check again.")
        self.seen.add(doc_key(url))
        title = await self.page(url)
        await self.follow()
        return "page", title or u.hostname


# ---------------- what's saved ----------------

def source_row(r, c):
    d = dict(r)
    d["counts"] = {k: n for k, n in c.execute("SELECT kind, COUNT(*) FROM school_items WHERE source_id = ? GROUP BY kind", (r["id"],))}
    d["stale"] = d["status"] != "checking" and (d["checked"] or 0) < time.time() - STALE
    return d


def sources(c):
    return [source_row(r, c) for r in c.execute("SELECT * FROM school_sources ORDER BY id")]


def add_source(c, url):
    url = clean_url(url)
    if c.execute("SELECT 1 FROM school_sources WHERE url = ?", (url,)).fetchone():
        raise PageError("That page is already on your list")
    if c.execute("SELECT COUNT(*) FROM school_sources").fetchone()[0] >= 12:
        raise PageError("That's the most pages it follows. Remove one first.")
    u = urlsplit(url)
    return c.execute("INSERT INTO school_sources (url, title, kind, status, added) VALUES (?,?,?,?,?)",
                     (url, u.hostname, "canvas" if (u.hostname or "").endswith(".instructure.com") else "doc" if u.hostname in GOOGLE else "page", "new", time.time())).lastrowid


def delete_source(c, sid):
    c.execute("DELETE FROM school_items WHERE source_id = ?", (int(sid),))
    c.execute("DELETE FROM school_sources WHERE id = ?", (int(sid),))


def save(c, sid, kind, title, items, notes, now=None):
    keep = {r["key"]: r["id"] for r in c.execute("SELECT id, key FROM school_items WHERE source_id = ?", (int(sid),))}      # a thing found again keeps its number
    c.execute("DELETE FROM school_items WHERE source_id = ?", (int(sid),))
    c.executemany("INSERT INTO school_items (id, source_id, kind, course, title, url, due, done, text, key) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  [(keep.get(i["key"]), int(sid), i["kind"], i["course"], i["title"], i["url"], i["due"], int(i["done"]), i["text"], i["key"]) for i in list(items)[:800]])
    c.execute("UPDATE school_sources SET kind = ?, title = ?, status = 'ok', error = '', note = ?, checked = ? WHERE id = ?",
              (kind, title[:140], "\n".join(notes[:8]), now or time.time(), int(sid)))


def item_row(r, full=False):
    d = dict(r)
    d["done"] = bool(d["done"])
    text = d.pop("text") or ""
    if full:
        d["text"] = text
    else:
        d["snippet"] = " ".join(text.split())[:180]
    return d


def items(c, kind=None, source=None, limit=300):
    q, args = "SELECT * FROM school_items WHERE 1=1", []
    if kind:
        q, args = q + " AND kind = ?", args + [kind]
    if source:
        q, args = q + " AND source_id = ?", args + [int(source)]
    order = {"assignment": "done, due IS NULL, due", "event": "due IS NULL, due", "announcement": "due DESC"}.get(kind, "course, title")
    return [item_row(r) for r in c.execute(f"{q} ORDER BY {order} LIMIT ?", args + [limit])]


def item(c, iid):
    r = c.execute("SELECT * FROM school_items WHERE id = ?", (int(iid),)).fetchone()
    return item_row(r, True) if r else None


def coming_up(c, now=None, days=14, late_days=5):
    """Work that's due soon and not handed in, soonest first."""
    now = now or time.time()
    rows = c.execute("SELECT * FROM school_items WHERE kind IN ('assignment', 'event') AND done = 0 AND due IS NOT NULL AND due > ? AND due < ? ORDER BY due LIMIT 60",
                     (now - late_days * DAY, now + days * DAY))
    out = []
    for r in rows:
        d = item_row(r)
        d["late"] = r["kind"] == "assignment" and r["due"] < now
        out.append(d)
    return out


def search(c, q, limit=8):
    like = f"%{q}%"
    label = {"assignment": "School work", "announcement": "Announcement", "event": "School date", "doc": "School doc", "page": "School page"}
    return [{"type": label.get(r["kind"], "School"), "title": r["title"], "sub": r["course"] or "", "go": f"school/School pages/item/{r['id']}"}
            for r in c.execute("SELECT id, kind, title, course FROM school_items WHERE title LIKE ? OR text LIKE ? ORDER BY (title LIKE ?) DESC, due DESC LIMIT ?", (like, like, like, limit))]


STOP = set("the a an and or of to in on for is are was what when whats do does did i my me have has it this that with at by be due there any how which about from".split())


def context(c, question, now=None, budget=9000):
    """The saved school text that best fits a question: the due list first, then the closest pages."""
    now = now or time.time()
    day = lambda t: datetime.datetime.fromtimestamp(t).strftime("%a %d %b %H:%M")
    due = [f"- {d['title']} ({d['course'] or 'no class'}), due {day(d['due'])}{' (late)' if d.get('late') else ''}" for d in coming_up(c, now, 21)[:40]]
    parts = ["Today is " + datetime.datetime.fromtimestamp(now).strftime("%A %d %B %Y") + ".", "Due soon and not handed in:\n" + ("\n".join(due) if due else "(nothing found)")]
    terms = [w for w in re.findall(r"[a-z0-9']{3,}", question.lower()) if w not in STOP]
    scored = []
    for r in c.execute("SELECT kind, course, title, text, due FROM school_items WHERE text != '' OR kind = 'announcement'"):
        hay = f"{r['title']} {r['course']} {r['text']}".lower()
        score = sum(3 if t in (r["title"] or "").lower() else 1 for t in terms if t in hay)
        if r["kind"] == "doc" and re.search(r"schedul|calendar|agenda|week", (r["title"] or "") + question, re.I):
            score += 2
        if score:
            scored.append((score, r))
    scored.sort(key=lambda s: -s[0])
    used, n = sum(len(p) for p in parts), 0
    for _, r in scored[:8]:
        text = r["text"] or ""
        hit = min((text.lower().find(t) for t in terms if t in text.lower()), default=0)
        chunk = text[max(0, hit - 600):max(0, hit - 600) + 2200] if len(text) > 2400 else text
        piece = f"[{n + 1}] {r['kind']}: {r['title']} ({r['course'] or 'school'})" + (f", {day(r['due'])}" if r["due"] else "") + f"\n{chunk}"
        if used + len(piece) > budget:
            break
        parts.append(piece)
        used, n = used + len(piece), n + 1
    return "\n\n".join(parts), n
