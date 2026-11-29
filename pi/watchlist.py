"""Watchlist: the YouTube videos you watch about tools, your notes on them, and the repos and links they point to.

What it does, in plain words:
- Save a video from a link (watch, youtu.be, shorts, embed, live). The title and channel come from YouTube's free
  oEmbed address (no key). With no internet the link is still saved and the title fills in later.
- Notes on a video: you paste a summary or type notes. The hub never fetches transcripts (there is no free official
  way), so it only knows what you paste. On save, plain rules pull out every link and every GitHub repo as "finds".
- Import a long document: it is split into one entry per YouTube link (with the text around it), and sections with no
  video become "notes only" entries. You see a preview first.
- Finds: one list across all videos, with a status you set (To try / Tried / Skip) and "To notes", which writes the
  find into a project's notes (the same notes table app.add_note writes to).
- Follow channels: resolve the channel id, read the free RSS feed. A loop checks every 3 hours; "Check now" does it on
  demand. New uploads wait for you to Save or Dismiss. Nothing is saved on its own.
- "What could help me?" sends one video's title, notes and your project names to the brain, only when you tap it.
  If the brain is online you are told first, and the request must say ok_online.

Wire-up (app.make_app):  watchlist.setup(app, db)
"""

import asyncio
import json
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import parse_qs, quote, urlsplit

from aiohttp import ClientTimeout, web

import assistant
import brain

OEMBED = "https://www.youtube.com/oembed?url={}&format=json"
FEED = "https://www.youtube.com/feeds/videos.xml?channel_id={}"
WATCH = "https://www.youtube.com/watch?v={}"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux aarch64) PiHub-Watchlist", "Accept-Language": "en", "Cookie": "CONSENT=YES+1"}
STATUSES = {"": "Not sorted", "try": "To try", "tried": "Tried", "skip": "Skip"}
FIRST_LOOK_NEW = 3            # when a channel is first followed, only its newest few uploads show as new
MAX_NOTES = 60000
MAX_DOC = 400000
MAX_PAGE = 3_000_000

VID = re.compile(r"^[A-Za-z0-9_-]{11}$")
CHANNEL_ID = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
URL_RE = re.compile(r"(?<![\w.@/])(?:https?://|www\.|(?=(?:m\.|music\.)?(?:youtube\.com|youtu\.be|github\.com)/))[^\s<>\"'`\[\]{}|\\^]+", re.I)
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
GH_OWNER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
GH_NAME = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
GH_RESERVED = {"about", "apps", "blog", "collections", "contact", "customer-stories", "enterprise", "events", "explore",
               "features", "issues", "join", "login", "marketplace", "new", "notifications", "orgs", "organizations",
               "pricing", "pulls", "readme", "search", "security", "settings", "site", "sponsors", "team", "topics",
               "trending", "users", "codespaces", "copilot", "solutions", "resources", "signup", "logout"}
YT_HOSTS = {"youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "youtube-nocookie.com"}


class WatchError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS watch_videos (id INTEGER PRIMARY KEY, vid TEXT UNIQUE, url TEXT DEFAULT '', "
              "title TEXT DEFAULT '', channel TEXT DEFAULT '', channel_url TEXT DEFAULT '', fetched INTEGER DEFAULT 0, "
              "notes TEXT DEFAULT '', help TEXT DEFAULT '', help_brain TEXT DEFAULT '', help_at REAL, "
              "source TEXT DEFAULT 'link', created REAL, updated REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS watch_finds (id INTEGER PRIMARY KEY, video_id INTEGER, kind TEXT, url TEXT, "
              "label TEXT, status TEXT DEFAULT '', noted TEXT DEFAULT '', created REAL, UNIQUE (video_id, url))")
    c.execute("CREATE INDEX IF NOT EXISTS watch_finds_video ON watch_finds (video_id)")
    c.execute("CREATE TABLE IF NOT EXISTS watch_channels (id INTEGER PRIMARY KEY, channel_id TEXT UNIQUE, title TEXT, "
              "url TEXT, last_checked REAL, last_error TEXT DEFAULT '', created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS watch_uploads (vid TEXT PRIMARY KEY, channel_id TEXT, title TEXT, "
              "published TEXT, state TEXT DEFAULT 'new', seen REAL)")


# ---------------- links ----------------

def _host(netloc):
    h = (netloc or "").lower().split("@")[-1].split(":")[0]
    return h[4:] if h.startswith("www.") else h


def _with_scheme(url):
    url = (url or "").strip()
    if not re.match(r"^[a-z][a-z0-9+.-]*://", url, re.I):
        url = "https://" + url
    return url


def video_id(url):
    """The 11-character id from a YouTube link, or None."""
    try:
        p = urlsplit(_with_scheme(url))
    except ValueError:
        return None
    host, parts = _host(p.netloc), [x for x in p.path.split("/") if x]
    cand = None
    if host == "youtu.be":
        cand = parts[0] if parts else None
    elif host in YT_HOSTS:
        if parts and parts[0] == "watch":
            cand = (parse_qs(p.query).get("v") or [None])[0]
        elif len(parts) >= 2 and parts[0] in ("shorts", "embed", "live", "v", "e"):
            cand = parts[1]
    return cand if cand and VID.match(cand) else None


def canonical(vid):
    return WATCH.format(vid)


def _trim(url):
    url = url.rstrip(".,;:!?*_~'\"")
    while url.endswith(")") and url.count("(") < url.count(")"):
        url = url[:-1].rstrip(".,;:!?*_~")
    return url


def urls_in(text):
    """Every web address in the text, in order, with trailing punctuation and markdown brackets taken off."""
    out = []
    for m in URL_RE.finditer(text or ""):
        u = _trim(m.group(0))
        if len(u) > 8:
            out.append(u)
    return out


def repo_of(url):
    """'owner/name' when the link points into a GitHub repository, else None."""
    try:
        p = urlsplit(_with_scheme(url))
    except ValueError:
        return None
    if _host(p.netloc) != "github.com":
        return None
    parts = [x for x in p.path.split("/") if x]
    if len(parts) < 2:
        return None
    owner, name = parts[0], re.sub(r"\.git$", "", parts[1], flags=re.I)
    if owner.lower() in GH_RESERVED or not GH_OWNER.match(owner) or not GH_NAME.match(name) or name in (".", ".."):
        return None
    return f"{owner}/{name}"


def _label(url):
    p = urlsplit(url)
    path = p.path.rstrip("/")
    s = _host(p.netloc) + path
    return s if len(s) <= 70 else s[:67] + "..."


def finds_in(text):
    """Plain-rule extraction: GitHub repos and other links in the text. YouTube links are the videos, not finds."""
    out, seen = [], set()
    for u in urls_in(text):
        full = _with_scheme(u)
        try:
            host = _host(urlsplit(full).netloc)
        except ValueError:
            continue
        if not host or "." not in host or host in YT_HOSTS or host.endswith(".youtube.com"):
            continue
        repo = repo_of(full)
        if repo:
            item = {"kind": "repo", "url": "https://github.com/" + repo, "label": repo}
        else:
            item = {"kind": "link", "url": full[:2000], "label": _label(full)}
        key = item["url"].lower().rstrip("/")
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def videos_in(text):
    """Video ids linked in the text, in order, each once."""
    out = []
    for u in urls_in(text):
        v = video_id(u)
        if v and v not in out:
            out.append(v)
    return out


# ---------------- splitting a document ----------------

def _sections(text):
    """[(heading, body)] by markdown headings. Text before the first heading has an empty heading."""
    out, head, lines = [], "", []
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        m = HEADING.match(line)
        if m:
            out.append((head, "\n".join(lines).strip()))
            head, lines = m.group(2).strip().strip("*_ "), []
        else:
            lines.append(line)
    out.append((head, "\n".join(lines).strip()))
    return [(h, b) for h, b in out if b or h]


def _paragraphs(body):
    return [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]


def _first_line(text, n=80):
    line = next((l.strip(" #*-_>\t") for l in text.split("\n") if l.strip(" #*-_>\t")), "")
    line = re.sub(r"\s+", " ", URL_RE.sub("", line)).strip(" :-")
    return line if len(line) <= n else line[:n - 3].rstrip() + "..."


def split_document(text):
    """One entry per YouTube video found (with the text around it) and one "notes only" entry per section without one.
    Each entry: {kind: 'video'|'notes', vid, url, title, notes, finds}."""
    text = (text or "")[:MAX_DOC]
    entries, by_vid = [], {}
    for head, body in _sections(text):
        vids = videos_in(head + "\n" + body)
        if not vids:
            if body.strip():
                title = head or _first_line(body) or "Notes"
                entries.append({"kind": "notes", "vid": None, "url": "", "title": title, "notes": body.strip()})
            continue
        pieces = {v: [] for v in vids}
        current = None
        for para in _paragraphs(body):
            here = videos_in(para)
            for v in here:
                pieces[v].append(para)
            if here:
                current = here[-1]
            else:
                pieces[current or vids[0]].append(para)
        for v in vids:
            notes = "\n\n".join(pieces[v]).strip()
            title = head if len(vids) == 1 else (_first_line(pieces[v][0]) if pieces[v] else "") or head
            if v in by_vid:                     # the same video twice in one document: one entry, both texts
                e = by_vid[v]
                e["notes"] = (e["notes"] + "\n\n" + notes).strip()
                continue
            e = {"kind": "video", "vid": v, "url": canonical(v), "title": title, "notes": notes}
            by_vid[v] = e
            entries.append(e)
    for e in entries:
        e["finds"] = finds_in(e["notes"])
    return entries


# ---------------- talking to YouTube ----------------

async def _fetch(app, url, timeout=10, want="text"):
    """GET through the shared session. Raises WatchError in plain words when it can't."""
    http = app.get("http") if hasattr(app, "get") else None
    if http is None:
        raise WatchError("The hub can't go online right now.")
    try:
        async with http.get(url, headers=UA, timeout=ClientTimeout(total=timeout)) as r:
            if r.status != 200:
                raise WatchError(f"YouTube said no ({r.status}).")
            if want == "json":
                return await r.json(content_type=None)
            text = await r.text()
            return text[:MAX_PAGE]
    except WatchError:
        raise
    except Exception as e:
        raise WatchError(f"Couldn't reach YouTube ({type(e).__name__}). Check the internet and try again.")


async def oembed(app, vid):
    """{title, channel, channel_url} for a video, from YouTube's free oEmbed address."""
    d = await _fetch(app, OEMBED.format(quote(canonical(vid), safe="")), timeout=8, want="json")
    if not isinstance(d, dict) or not d.get("title"):
        raise WatchError("YouTube didn't say what that video is.")
    return {"title": str(d.get("title"))[:300], "channel": str(d.get("author_name") or "")[:200],
            "channel_url": str(d.get("author_url") or "")[:300]}


def parse_feed(xml_text):
    """A channel's RSS feed -> {channel_id, title, url, entries: [{vid, title, published, channel}]}."""
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    if not xml_text or "<!ENTITY" in xml_text[:4000]:
        raise WatchError("That feed didn't look right.")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        raise WatchError("That feed didn't look right.")
    def txt(el, path):
        x = el.find(path, ns)
        return (x.text or "").strip() if x is not None and x.text else ""
    link = root.find("a:link[@rel='alternate']", ns)
    out = {"channel_id": txt(root, "yt:channelId"), "title": txt(root, "a:title") or txt(root, "a:author/a:name"),
           "url": link.get("href", "") if link is not None else "", "entries": []}
    if out["channel_id"] and not out["channel_id"].startswith("UC"):
        out["channel_id"] = "UC" + out["channel_id"]
    for e in root.findall("a:entry", ns):
        v = txt(e, "yt:videoId")
        if VID.match(v or ""):
            out["entries"].append({"vid": v, "title": txt(e, "a:title")[:300], "published": txt(e, "a:published"),
                                   "channel": txt(e, "a:author/a:name")})
    return out


def channel_from_link(raw):
    """('id', 'UC...') when the link holds the id, ('page', url) when the page must be read, else WatchError."""
    raw = (raw or "").strip()
    if CHANNEL_ID.match(raw):
        return "id", raw
    if raw.startswith("@") and re.match(r"^@[\w.-]{2,100}$", raw):
        return "page", "https://www.youtube.com/" + raw
    try:
        p = urlsplit(_with_scheme(raw))
    except ValueError:
        raise WatchError("That doesn't look like a YouTube channel link.")
    if _host(p.netloc) not in YT_HOSTS:
        raise WatchError("That doesn't look like a YouTube channel link.")
    parts = [x for x in p.path.split("/") if x]
    if parts and parts[0] == "channel" and len(parts) > 1 and CHANNEL_ID.match(parts[1]):
        return "id", parts[1]
    q = parse_qs(p.query).get("channel_id")
    if q and CHANNEL_ID.match(q[0]):
        return "id", q[0]
    if parts and (parts[0].startswith("@") or (parts[0] in ("c", "user") and len(parts) > 1)):
        path = parts[0] if parts[0].startswith("@") else parts[0] + "/" + parts[1]
        return "page", "https://www.youtube.com/" + path
    raise WatchError("Paste a channel link, like youtube.com/@name or youtube.com/channel/UC...")


def channel_id_in_page(html):
    """Read the channel's own id out of its page. The page mentions other channels too, so the surest spots go first."""
    for pat in (r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[A-Za-z0-9_-]{22})"',
                r'"externalId":"(UC[A-Za-z0-9_-]{22})"',
                r'<meta itemprop="(?:channelId|identifier)" content="(UC[A-Za-z0-9_-]{22})"',
                r'"browseId":"(UC[A-Za-z0-9_-]{22})"',
                r'"channelId":"(UC[A-Za-z0-9_-]{22})"'):
        m = re.search(pat, html or "")
        if m:
            return m.group(1)
    return None


# ---------------- videos ----------------

def _row(c, vid_row_id):
    r = c.execute("SELECT * FROM watch_videos WHERE id=?", (vid_row_id,)).fetchone()
    if not r:
        raise WatchError("That video isn't in your Watchlist any more.")
    return r


def _id(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        raise WatchError("That one wasn't found.")


def _excerpt(text, n=200):
    t = re.sub(r"\s+", " ", text or "").strip()
    return t if len(t) <= n else t[:n - 3].rstrip() + "..."


def video_view(c, r, full=False):
    finds = [dict(f) for f in c.execute("SELECT id, kind, url, label, status, noted FROM watch_finds WHERE video_id=? ORDER BY id", (r["id"],))]
    out = {"id": r["id"], "vid": r["vid"], "url": r["url"], "title": r["title"] or "", "channel": r["channel"] or "",
           "channel_url": r["channel_url"] or "", "fetched": bool(r["fetched"]), "kind": "video" if r["vid"] else "notes",
           "has_notes": bool((r["notes"] or "").strip()), "excerpt": _excerpt(r["notes"]), "finds_count": len(finds),
           "source": r["source"], "created": r["created"], "updated": r["updated"]}
    if full:
        try:
            help_ = json.loads(r["help"]) if r["help"] else None
        except ValueError:
            help_ = None
        out.update(notes=r["notes"] or "", finds=finds, help=help_, help_brain=r["help_brain"] or "", help_at=r["help_at"])
    return out


def set_finds(c, video_row_id, text, now=None):
    """Re-read the notes: add new finds, keep the ones you already marked, drop unmarked ones no longer in the notes."""
    now = now or time.time()
    found = finds_in(text)
    keep = {f["url"] for f in found}
    for f in c.execute("SELECT id, url, status, noted FROM watch_finds WHERE video_id=?", (video_row_id,)).fetchall():
        if f["url"] not in keep and not f["status"] and not f["noted"]:
            c.execute("DELETE FROM watch_finds WHERE id=?", (f["id"],))
    for f in found:
        c.execute("INSERT OR IGNORE INTO watch_finds (video_id, kind, url, label, created) VALUES (?,?,?,?,?)",
                  (video_row_id, f["kind"], f["url"], f["label"], now))
    return found


def insert_video(c, vid, title="", channel="", channel_url="", fetched=False, notes="", source="link", now=None):
    """Add a video (or a notes-only entry when vid is None). Returns (row id, created?)."""
    now = now or time.time()
    if vid:
        old = c.execute("SELECT id FROM watch_videos WHERE vid=?", (vid,)).fetchone()
        if old:
            return old["id"], False
    cur = c.execute("INSERT INTO watch_videos (vid, url, title, channel, channel_url, fetched, notes, source, created, updated) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)", (vid, canonical(vid) if vid else "", title or "", channel or "",
                                                     channel_url or "", 1 if fetched else 0, (notes or "")[:MAX_NOTES], source, now, now))
    rid = cur.lastrowid
    if notes:
        set_finds(c, rid, notes, now)
    if vid:
        c.execute("UPDATE watch_uploads SET state='saved' WHERE vid=?", (vid,))
    return rid, True


async def save_link(app, url):
    """Save a video from a pasted link. Returns (view, said)."""
    vid = video_id(url)
    if not vid:
        raise WatchError("That doesn't look like a YouTube video link. Paste a watch, youtu.be or shorts link.")
    with app["db"]() as c:
        old = c.execute("SELECT * FROM watch_videos WHERE vid=?", (vid,)).fetchone()
        if old:
            return video_view(c, old), "Already in your Watchlist."
    meta, said = {}, "Saved."
    try:
        meta = await oembed(app, vid)
    except WatchError:
        said = "Saved. The title fills in when the hub can reach YouTube."
    with app["db"]() as c:
        rid, _ = insert_video(c, vid, meta.get("title", ""), meta.get("channel", ""), meta.get("channel_url", ""), bool(meta))
        return video_view(c, _row(c, rid)), said


async def refetch(app, rid):
    with app["db"]() as c:
        r = _row(c, rid)
    if not r["vid"]:
        raise WatchError("Notes-only entries have no video to look up.")
    meta = await oembed(app, r["vid"])
    with app["db"]() as c:
        c.execute("UPDATE watch_videos SET title=?, channel=?, channel_url=?, fetched=1, updated=? WHERE id=?",
                  (meta["title"], meta["channel"], meta["channel_url"], time.time(), rid))
        return video_view(c, _row(c, rid), full=True)


async def fill_missing(app, limit=8):
    """Look up titles that couldn't be fetched when the video was saved. Quietly stops at the first failure."""
    with app["db"]() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM watch_videos WHERE vid IS NOT NULL AND fetched=0 ORDER BY id LIMIT ?", (limit,))]
    done = 0
    for rid in ids:
        try:
            await refetch(app, rid)
            done += 1
        except WatchError:
            break
    return done


def save_notes(c, rid, notes, now=None):
    now = now or time.time()
    _row(c, rid)
    notes = (notes or "")[:MAX_NOTES]
    c.execute("UPDATE watch_videos SET notes=?, updated=? WHERE id=?", (notes, now, rid))
    set_finds(c, rid, notes, now)
    return video_view(c, _row(c, rid), full=True)


def delete_video(c, rid):
    r = _row(c, rid)
    c.execute("DELETE FROM watch_finds WHERE video_id=?", (rid,))
    c.execute("DELETE FROM watch_videos WHERE id=?", (rid,))
    if r["vid"]:
        c.execute("UPDATE watch_uploads SET state='dismissed' WHERE vid=?", (r["vid"],))


# ---------------- importing a document ----------------

def preview_import(c, text):
    entries = split_document(text)
    for i, e in enumerate(entries):
        e["index"] = i
        if e["vid"]:
            old = c.execute("SELECT id, title FROM watch_videos WHERE vid=?", (e["vid"],)).fetchone()
        else:
            old = c.execute("SELECT id, title FROM watch_videos WHERE vid IS NULL AND title=? AND notes=?", (e["title"], e["notes"])).fetchone()
        e["exists"] = bool(old)
        e["excerpt"] = _excerpt(e["notes"], 240)
    return entries


async def do_import(app, text, skip=()):
    """Save what the preview showed (minus the ones you unticked). Videos already saved get the new text added."""
    skip = {int(s) for s in skip or [] if str(s).lstrip("-").isdigit()}
    with app["db"]() as c:
        entries = [e for e in preview_import(c, text) if e["index"] not in skip]
    if not entries:
        raise WatchError("Nothing to import. Paste a document with YouTube links or notes in it.")
    metas = {}
    todo = [e["vid"] for e in entries if e["vid"] and not e["exists"]]
    if todo:
        sem = asyncio.Semaphore(4)

        async def one(v):
            async with sem:
                try:
                    metas[v] = await oembed(app, v)
                except WatchError:
                    pass
        await asyncio.gather(*(one(v) for v in todo[:60]))
    made = added = same = 0
    now = time.time()
    with app["db"]() as c:
        for e in entries:
            if e["vid"]:
                old = c.execute("SELECT id, notes FROM watch_videos WHERE vid=?", (e["vid"],)).fetchone()
                if old:
                    if e["notes"] and e["notes"] not in (old["notes"] or ""):
                        notes = ((old["notes"] or "") + "\n\n" + e["notes"]).strip()
                        c.execute("UPDATE watch_videos SET notes=?, updated=? WHERE id=?", (notes[:MAX_NOTES], now, old["id"]))
                        set_finds(c, old["id"], notes, now)
                        added += 1
                    else:
                        same += 1
                    continue
                m = metas.get(e["vid"])
                insert_video(c, e["vid"], m["title"] if m else e["title"], m["channel"] if m else "", m["channel_url"] if m else "",
                             bool(m), e["notes"], "import", now)
                made += 1
            elif e["exists"]:
                same += 1
            else:
                insert_video(c, None, e["title"], notes=e["notes"], source="import", now=now)
                made += 1
    bits = [f"{made} new"] + ([f"{added} updated"] if added else []) + ([f"{same} already there"] if same else [])
    missing = sum(1 for v in todo if v not in metas)
    said = "Imported: " + ", ".join(bits) + "." + (f" {missing} title{'s' if missing != 1 else ''} will fill in when the hub can reach YouTube." if missing else "")
    return {"made": made, "updated": added, "same": same, "said": said}


# ---------------- finds ----------------

def finds_list(c, q="", status=None, limit=400):
    sql = ("SELECT f.id, f.kind, f.url, f.label, f.status, f.noted, f.video_id, v.title AS video_title, v.vid AS vid, v.channel AS channel "
           "FROM watch_finds f JOIN watch_videos v ON v.id = f.video_id")
    where, args = [], []
    if q:
        like = "%" + q.strip() + "%"
        where.append("(f.label LIKE ? OR f.url LIKE ? OR v.title LIKE ? OR v.channel LIKE ?)")
        args += [like] * 4
    if status is not None and status in STATUSES:
        where.append("f.status = ?")
        args.append(status)
    sql += (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY f.id DESC LIMIT ?"
    return [dict(r) for r in c.execute(sql, args + [limit])]


def _find(c, fid):
    f = c.execute("SELECT f.*, v.title AS video_title, v.url AS video_url FROM watch_finds f JOIN watch_videos v ON v.id=f.video_id WHERE f.id=?", (_id(fid),)).fetchone()
    if not f:
        raise WatchError("That find isn't there any more.")
    return f


def set_status(c, fid, status):
    status = (status or "").strip()
    if status not in STATUSES:
        raise WatchError("Pick To try, Tried or Skip.")
    _find(c, fid)
    c.execute("UPDATE watch_finds SET status=? WHERE id=?", (status, _id(fid)))
    return dict(c.execute("SELECT id, kind, url, label, status, noted FROM watch_finds WHERE id=?", (_id(fid),)).fetchone())


def projects(c):
    try:
        return [r["name"] for r in c.execute("SELECT name FROM projects ORDER BY name COLLATE NOCASE LIMIT 60")]
    except Exception:
        return []


def to_notes(c, fid, project, now=None):
    """Write a find into a project's notes, the same way app.add_note does (notes table, kind 'link')."""
    f = _find(c, fid)
    project = (project or "").strip()
    if not project:
        raise WatchError("Pick a project first.")
    vt = f["video_title"] or "a video in your Watchlist"
    text = f"{f['label']}\n{f['url']}\n\nFrom the video: {vt}" + (f" ({f['video_url']})" if f["video_url"] else "")
    c.execute("INSERT OR IGNORE INTO projects (name) VALUES (?)", (project,))
    nid = c.execute("INSERT INTO notes (project, kind, text, created) VALUES (?,?,?,?)", (project, "link", text, now or time.time())).lastrowid
    try:
        brain.after_new_material(c, project)        # same follow-up app.add_note does for a new link
    except Exception:
        pass
    c.execute("UPDATE watch_finds SET noted=? WHERE id=?", (project, f["id"]))
    return nid


# ---------------- channels ----------------

def store_feed(c, channel_id, feed, first=False, now=None):
    """Put the feed's uploads in. On the first look only the newest few count as new, so following doesn't flood you."""
    now = now or time.time()
    saved = {r["vid"] for r in c.execute("SELECT vid FROM watch_videos WHERE vid IS NOT NULL")}
    fresh = 0
    for i, e in enumerate(feed["entries"]):
        if c.execute("SELECT 1 FROM watch_uploads WHERE vid=?", (e["vid"],)).fetchone():
            continue
        state = "saved" if e["vid"] in saved else ("old" if first and i >= FIRST_LOOK_NEW else "new")
        c.execute("INSERT INTO watch_uploads (vid, channel_id, title, published, state, seen) VALUES (?,?,?,?,?,?)",
                  (e["vid"], channel_id, e["title"], e["published"], state, now))
        fresh += state == "new"
    return fresh


async def follow(app, raw):
    how, val = channel_from_link(raw)
    if how == "page":
        try:
            page = await _fetch(app, val, timeout=12)
        except WatchError as e:
            raise WatchError(f"Couldn't look up that channel. {e}")
        cid = channel_id_in_page(page)
        if not cid:
            raise WatchError("Couldn't find that channel on YouTube. Check the link.")
    else:
        cid = val
    with app["db"]() as c:
        if c.execute("SELECT 1 FROM watch_channels WHERE channel_id=?", (cid,)).fetchone():
            return {"said": "You already follow that channel."}
    feed, err = None, ""
    try:
        feed = parse_feed(await _fetch(app, FEED.format(cid), timeout=12))
    except WatchError as e:
        err = str(e)
    now = time.time()
    title = (feed or {}).get("title") or (raw.strip() if how == "page" else cid)
    with app["db"]() as c:
        c.execute("INSERT INTO watch_channels (channel_id, title, url, last_checked, last_error, created) VALUES (?,?,?,?,?,?)",
                  (cid, title[:200], "https://www.youtube.com/channel/" + cid, now if feed else None, err, now))
        fresh = store_feed(c, cid, feed, first=True, now=now) if feed else 0
    if not feed:
        return {"said": f"Following. Its uploads show up after the next check ({err})"}
    return {"said": f"Following {title}." + (f" {fresh} recent upload{'s' if fresh != 1 else ''} below." if fresh else "")}


def _lock(app):
    lk = app.get("watchlist_lock") if hasattr(app, "get") else None
    if lk is None:
        lk = _LOCK.setdefault("lock", asyncio.Lock())
    return lk


_LOCK = {}


async def check_channels(app):
    """Read every followed channel's feed once. Returns {checked, fresh, problems}."""
    async with _lock(app):
        with app["db"]() as c:
            chans = [dict(r) for r in c.execute("SELECT id, channel_id, title, last_checked FROM watch_channels ORDER BY id")]
        fresh, problems = 0, []
        for ch in chans:
            try:
                feed = parse_feed(await _fetch(app, FEED.format(ch["channel_id"]), timeout=12))
            except WatchError as e:
                problems.append(f"{ch['title']}: {e}")
                with app["db"]() as c:
                    c.execute("UPDATE watch_channels SET last_error=? WHERE id=?", (str(e), ch["id"]))
                continue
            with app["db"]() as c:
                fresh += store_feed(c, ch["channel_id"], feed, first=ch["last_checked"] is None)
                c.execute("UPDATE watch_channels SET last_checked=?, last_error='', title=COALESCE(NULLIF(?, ''), title) WHERE id=?",
                          (time.time(), feed.get("title") or "", ch["id"]))
        return {"checked": len(chans), "fresh": fresh, "problems": problems}


def save_upload(c, vid):
    u = c.execute("SELECT u.*, ch.title AS channel, ch.url AS channel_url FROM watch_uploads u "
                  "LEFT JOIN watch_channels ch ON ch.channel_id=u.channel_id WHERE u.vid=?", (vid,)).fetchone()
    if not u:
        raise WatchError("That upload isn't there any more.")
    rid, _ = insert_video(c, vid, u["title"], u["channel"] or "", u["channel_url"] or "", bool(u["title"]), source="channel")
    c.execute("UPDATE watch_uploads SET state='saved' WHERE vid=?", (vid,))
    return rid


def dismiss_upload(c, vid):
    if not c.execute("SELECT 1 FROM watch_uploads WHERE vid=?", (vid,)).fetchone():
        raise WatchError("That upload isn't there any more.")
    c.execute("UPDATE watch_uploads SET state='dismissed' WHERE vid=?", (vid,))


def unfollow(c, chid):
    ch = c.execute("SELECT * FROM watch_channels WHERE id=?", (_id(chid),)).fetchone()
    if not ch:
        raise WatchError("You don't follow that channel.")
    c.execute("DELETE FROM watch_uploads WHERE channel_id=? AND state IN ('new', 'old')", (ch["channel_id"],))
    c.execute("DELETE FROM watch_channels WHERE id=?", (ch["id"],))


# ---------------- the brain, only when asked ----------------

def help_messages(title, channel, notes, project_names):
    plist = ", ".join(project_names) if project_names else "none listed"
    shape = '{"gist": "...", "matches": [{"idea": "...", "project": "..."}]}'
    return [
        {"role": "system", "content": "You help a high-school student decide what to do with a video they watched about tools. "
                                      "Use only the notes they give you. Answer with JSON only, no other words."},
        {"role": "user", "content": f"Video: {title or 'untitled'}\nChannel: {channel or 'unknown'}\n\nTheir notes:\n{notes[:6000]}\n\n"
                                    f"Their projects: {plist}\n\nReply with JSON only, shaped like {shape}. "
                                    "gist: 2 or 3 plain sentences on what the video covers, from the notes. "
                                    "matches: up to 5 things from the notes that could help one of their projects; idea is one short sentence, "
                                    "project is one of the project names exactly, or empty if none fits. If the notes are too thin, say so in the gist and leave matches empty."},
    ]


def read_help(reply, project_names):
    d = brain.parse_json(assistant.clean(reply or ""))
    if not isinstance(d, dict) or not str(d.get("gist") or "").strip():
        raise WatchError("The brain answered, but not in a way the hub could read. Try again.")
    names = {p.lower(): p for p in project_names}
    matches = []
    for m in d.get("matches") or []:
        if not isinstance(m, dict) or not str(m.get("idea") or "").strip():
            continue
        matches.append({"idea": str(m["idea"]).strip()[:300], "project": names.get(str(m.get("project") or "").strip().lower(), "")})
        if len(matches) == 5:
            break
    return {"gist": str(d["gist"]).strip()[:1200], "matches": matches}


def brain_info(cfg):
    b = assistant.brain_cfg(cfg or {})
    name, local = b["name"], bool(b["local"])
    if local:
        line = f"Uses {name}. It runs on your own things, so your notes stay here."
    else:
        line = f"Uses {name}. Your title and notes for this video go to that company when you tap."
    return {"name": name, "local": local, "line": line}


async def ask_help(app, rid, ok_online=False):
    cfg = app["cfg"]
    info = brain_info(cfg)
    with app["db"]() as c:
        r = _row(c, rid)
        names = projects(c)
    if not (r["notes"] or "").strip():
        raise WatchError("Paste a summary or some notes first. The brain only sees what you paste.")
    if not info["local"] and not ok_online:
        raise WatchError(f"This goes to {info['name']}, an online brain. Tap again to send it.")
    try:
        msg, _usage = await assistant.chat(app, cfg, help_messages(r["title"], r["channel"], r["notes"], names), max_tokens=600)
    except assistant.AssistantError as e:
        raise BrainDown(str(e))
    out = read_help((msg or {}).get("content") or "", names)
    with app["db"]() as c:
        c.execute("UPDATE watch_videos SET help=?, help_brain=?, help_at=? WHERE id=?", (json.dumps(out), info["name"], time.time(), rid))
        return video_view(c, _row(c, rid), full=True)


class BrainDown(Exception):
    pass


# ---------------- search and the overview ----------------

def search(c, q, limit=100):
    q = (q or "").strip()
    if not q:
        return {"videos": [], "finds": []}
    like = "%" + q + "%"
    rows = c.execute("SELECT DISTINCT v.* FROM watch_videos v LEFT JOIN watch_finds f ON f.video_id=v.id "
                     "WHERE v.title LIKE ? OR v.channel LIKE ? OR v.notes LIKE ? OR f.label LIKE ? OR f.url LIKE ? "
                     "ORDER BY v.updated DESC LIMIT ?", (like, like, like, like, like, limit)).fetchall()
    return {"videos": [video_view(c, r) for r in rows], "finds": finds_list(c, q, limit=limit)}


def overview(c, cfg=None):
    vids = [video_view(c, r) for r in c.execute("SELECT * FROM watch_videos ORDER BY updated DESC LIMIT 300")]
    ups = [dict(r) for r in c.execute("SELECT u.vid, u.title, u.published, u.channel_id, ch.title AS channel FROM watch_uploads u "
                                      "LEFT JOIN watch_channels ch ON ch.channel_id=u.channel_id WHERE u.state='new' ORDER BY u.published DESC LIMIT 60")]
    chans = [dict(r) for r in c.execute("SELECT id, channel_id, title, url, last_checked, last_error FROM watch_channels ORDER BY title COLLATE NOCASE")]
    counts = {k: c.execute("SELECT COUNT(*) FROM watch_finds WHERE status=?", (k,)).fetchone()[0] for k in STATUSES}
    return {"videos": vids, "uploads": ups, "channels": chans, "find_counts": counts,
            "finds_total": sum(counts.values()), "brain": brain_info(cfg or {}), "projects": projects(c),
            "statuses": STATUSES}


# ---------------- routes ----------------

def _err(fn):
    async def wrapped(request):
        try:
            return web.json_response(await fn(request))
        except WatchError as e:
            return web.json_response({"error": str(e)}, status=400)
        except BrainDown as e:
            return web.json_response({"error": str(e), "brain_down": True}, status=502)
    return wrapped


async def _body(request):
    if not request.can_read_body:
        return {}
    try:
        b = await request.json()
    except ValueError:
        raise WatchError("That request didn't make sense.")
    return b if isinstance(b, dict) else {}


async def api_get(request):
    with request.app["db"]() as c:
        return overview(c, request.app["cfg"])


async def api_search(request):
    with request.app["db"]() as c:
        return search(c, request.query.get("q", ""))


async def api_save(request):
    b = await _body(request)
    view, said = await save_link(request.app, str(b.get("url") or ""))
    return {"video": view, "said": said}


async def api_video(request):
    with request.app["db"]() as c:
        return {"video": video_view(c, _row(c, _id(request.match_info["id"])), full=True), "brain": brain_info(request.app["cfg"]),
                "projects": projects(c)}


async def api_notes(request):
    b = await _body(request)
    with request.app["db"]() as c:
        v = save_notes(c, _id(request.match_info["id"]), str(b.get("notes") or ""))
    n = len(v["finds"])
    return {"video": v, "said": f"Saved. {n} find{'s' if n != 1 else ''} on this video." if n else "Saved."}


async def api_refetch(request):
    return {"video": await refetch(request.app, _id(request.match_info["id"])), "said": "Title filled in."}


async def api_delete(request):
    with request.app["db"]() as c:
        delete_video(c, _id(request.match_info["id"]))
    return {"said": "Removed from your Watchlist."}


async def api_help(request):
    b = await _body(request)
    v = await ask_help(request.app, _id(request.match_info["id"]), ok_online=b.get("ok_online") is True)
    return {"video": v}


async def api_preview(request):
    b = await _body(request)
    text = str(b.get("text") or "")
    if not text.strip():
        raise WatchError("Paste the document first.")
    with request.app["db"]() as c:
        return {"entries": preview_import(c, text)}


async def api_import(request):
    b = await _body(request)
    return await do_import(request.app, str(b.get("text") or ""), b.get("skip") or [])


async def api_finds(request):
    st = request.query.get("status")
    with request.app["db"]() as c:
        return {"finds": finds_list(c, request.query.get("q", ""), st if st in STATUSES else None), "projects": projects(c)}


async def api_find_status(request):
    b = await _body(request)
    with request.app["db"]() as c:
        return {"find": set_status(c, request.match_info["id"], b.get("status"))}


async def api_find_note(request):
    b = await _body(request)
    project = str(b.get("project") or "")
    with request.app["db"]() as c:
        to_notes(c, request.match_info["id"], project)
    return {"said": f"Added to the notes for {project.strip()}."}


async def api_follow(request):
    b = await _body(request)
    return await follow(request.app, str(b.get("url") or ""))


async def api_unfollow(request):
    with request.app["db"]() as c:
        unfollow(c, request.match_info["id"])
    return {"said": "Stopped following."}


async def api_check(request):
    r = await check_channels(request.app)
    await fill_missing(request.app)
    if not r["checked"]:
        said = "You don't follow any channels yet."
    else:
        said = (f"{r['fresh']} new upload{'s' if r['fresh'] != 1 else ''}." if r["fresh"] else "Nothing new.") + \
               (f" Couldn't check {len(r['problems'])}." if r["problems"] else "")
    return {**r, "said": said}


async def api_upload_save(request):
    with request.app["db"]() as c:
        rid = save_upload(c, request.match_info["vid"])
        return {"video": video_view(c, _row(c, rid)), "said": "Saved to your Watchlist."}


async def api_upload_dismiss(request):
    with request.app["db"]() as c:
        dismiss_upload(c, request.match_info["vid"])
    return {"said": "Dismissed."}


async def loop(app):
    await asyncio.sleep(float(app["cfg"].get("watchlist_start", 120)))
    while True:
        try:
            await check_channels(app)
            await fill_missing(app)
        except Exception as e:
            print(f"[watchlist] problem: {type(e).__name__}: {e}")
        await asyncio.sleep(float(app["cfg"].get("watchlist_every", 3 * 3600)))


async def _start(app):
    app["watchlist_loop"] = asyncio.create_task(loop(app))


async def _stop(app):
    t = app.get("watchlist_loop")
    if t:
        t.cancel()


def setup(app, db):
    """Called once from app.make_app: tables, routes and the 3-hourly channel check."""
    with db() as c:
        init(c)
    app["watchlist_lock"] = asyncio.Lock()
    a = "/api/watchlist"
    app.add_routes([
        web.get(a, _err(api_get)), web.get(a + "/search", _err(api_search)),
        web.post(a + "/videos", _err(api_save)), web.get(a + "/videos/{id}", _err(api_video)),
        web.post(a + "/videos/{id}/notes", _err(api_notes)), web.post(a + "/videos/{id}/refetch", _err(api_refetch)),
        web.post(a + "/videos/{id}/delete", _err(api_delete)), web.post(a + "/videos/{id}/help", _err(api_help)),
        web.post(a + "/import/preview", _err(api_preview)), web.post(a + "/import", _err(api_import)),
        web.get(a + "/finds", _err(api_finds)), web.post(a + "/finds/{id}/status", _err(api_find_status)),
        web.post(a + "/finds/{id}/to-notes", _err(api_find_note)),
        web.post(a + "/channels", _err(api_follow)), web.post(a + "/channels/{id}/unfollow", _err(api_unfollow)),
        web.post(a + "/check", _err(api_check)),
        web.post(a + "/uploads/{vid}/save", _err(api_upload_save)), web.post(a + "/uploads/{vid}/dismiss", _err(api_upload_dismiss)),
    ])
    app.on_startup.append(_start)
    app.on_cleanup.append(_stop)
