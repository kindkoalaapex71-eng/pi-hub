# Research Hub - connectors: outside things that feed the brain.
#
# Each connector type below says what it needs (fields), how to get those
# (steps, shown on the Connectors page), how to test it, and how to check it
# for new things. New items land in the inbox for you to file; nothing is ever
# posted to anyone. The one exception that talks back is Telegram, and it only
# ever replies to your own approved chat.
#
# To add a new type: add an entry to TYPES with fields/steps/every, plus a
# test_<type> and poll_<type> function.

import asyncio
import email
import email.header
import imaplib
import json
import re
import secrets
import time
import difflib
import hashlib
import xml.etree.ElementTree as ET
from html import unescape
from urllib.parse import quote_plus, urljoin
from datetime import date, datetime, timedelta, timezone
from email.utils import parseaddr

from aiohttp import ClientTimeout

import brain


class ConnectorError(Exception):
    pass


TYPES = {
    "gmail": {
        "title": "Gmail", "icon": "✉", "every": 600,
        "blurb": "Emails you star show up in your inbox. Read-only: nothing is marked, moved or sent.",
        "fields": [
            {"key": "address", "label": "Gmail address", "placeholder": "you@gmail.com"},
            {"key": "app_password", "label": "App password", "secret": True, "placeholder": "16 letters"},
        ],
        "steps": [
            "Turn on 2-Step Verification for the Google account if it isn't already.",
            "Open myaccount.google.com/apppasswords, name it 'Research Hub', and tap Create.",
            "Paste the 16-letter password here. You can delete it there any time to cut access.",
        ],
    },
    "rss": {
        "title": "News or blog feed", "icon": "📰", "every": 1800,
        "blurb": "New posts from a site (journals, arXiv, blogs) show up in your inbox.",
        "fields": [{"key": "url", "label": "Feed address", "placeholder": "https://example.com/feed.xml"}],
        "steps": ["Find the site's RSS or Atom link (often labelled RSS, or add /feed to the address).",
                  "Paste it here. The first check brings in the 5 newest posts."],
    },
    "calendar": {
        "title": "Calendar", "icon": "📅", "every": 1800,
        "blurb": "Today's and tomorrow's events appear on the morning card.",
        "fields": [{"key": "ics_url", "label": "Secret calendar address (iCal)", "secret": True, "placeholder": "https://calendar.google.com/calendar/ical/…/basic.ics"}],
        "steps": ["Google Calendar on a computer: Settings, pick your calendar, 'Integrate calendar'.",
                  "Copy 'Secret address in iCal format' and paste it here.",
                  "Repeating events only show their first date for now."],
    },
    "webhook": {
        "title": "Phone shortcut / webhook", "icon": "🔗", "every": 0,
        "blurb": "Anything that can send a web request (iPhone Shortcuts, Android Tasker, IFTTT) can drop text into your inbox.",
        "fields": [],
        "steps": ["Save this connector to get your private link.",
                  "In your shortcut, send a POST to that link with the text as the body (or JSON {\"text\": \"…\"}).",
                  "It works from anywhere on your Tailscale network. Anyone with the link can add to your inbox, so keep it private."],
    },
    "page": {
        "title": "Watch a web page", "icon": "👀", "every": 3600,
        "blurb": "Tells you when a page changes (class pages, lab sites, deadlines, prices) and what's new on it.",
        "fields": [{"key": "url", "label": "Page address", "placeholder": "https://…"},
                   {"key": "contains", "label": "Only watch the part mentioning (optional)", "optional": True, "placeholder": "e.g. Assignments"}],
        "steps": ["Paste the page address.", "Optional: a word near the part you care about, so ads and clocks don't count as changes.",
                  "It checks every hour. The first check only remembers the page."],
    },
    "json": {
        "title": "Any web API (JSON)", "icon": "🧩", "every": 1800,
        "blurb": "For sites with an API: new items in the answer land in your inbox.",
        "fields": [{"key": "url", "label": "API address", "placeholder": "https://api.example.com/items"},
                   {"key": "items", "label": "Where the list is (optional)", "optional": True, "placeholder": "e.g. data.results"},
                   {"key": "title", "label": "Title field (optional)", "optional": True, "placeholder": "e.g. title"},
                   {"key": "header", "label": "Extra header, like  Authorization: Bearer xyz  (optional)", "optional": True, "secret": True}],
        "steps": ["Paste the API address; open it in a browser first to see the shape of the answer.",
                  "If the list is inside the answer, say where (dots between levels, e.g. data.results).",
                  "Leave the rest blank and it will guess."],
    },
    "telegram": {
        "title": "Telegram", "icon": "💬", "every": 20,
        "blurb": "Message your own bot from anywhere; it lands in your inbox. Start with 'ask' to get an answer from your notes.",
        "fields": [{"key": "bot_token", "label": "Bot token", "secret": True, "placeholder": "123456:ABC…"}],
        "steps": ["In Telegram, message @BotFather, send /newbot, and pick a name.",
                  "Paste the token it gives you here and Save.",
                  "Send your new bot any message. It will appear here to approve, so only you can use it."],
    },
}


# ---------------- storage ----------------

def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS connectors (
        id INTEGER PRIMARY KEY, type TEXT, name TEXT, config TEXT, state TEXT, enabled INTEGER DEFAULT 1,
        last_run REAL DEFAULT 0, last_ok REAL, last_error TEXT, created REAL)""")


def row(c, cid):
    r = c.execute("SELECT * FROM connectors WHERE id = ?", (int(cid),)).fetchone()
    if not r:
        raise ConnectorError("No such connector")
    return {**dict(r), "config": json.loads(r["config"] or "{}"), "state": json.loads(r["state"] or "{}")}


def public(conn):
    """Safe to show: secrets are never sent back to the page, only whether they're set."""
    t = TYPES.get(conn["type"], {})
    secret = {f["key"] for f in t.get("fields", []) if f.get("secret")}
    cfg = {k: ("" if k in secret else v) for k, v in conn["config"].items() if k != "key"}
    out = {k: conn[k] for k in ("id", "type", "name", "enabled", "last_run", "last_ok", "last_error")}
    out.update(config=cfg, secrets_set=sorted(k for k in secret if conn["config"].get(k)), title=t.get("title"), icon=t.get("icon"))
    if conn["type"] == "webhook":
        out["path"] = f"/in/{conn['config'].get('key', '')}"
    if conn["type"] == "telegram":
        out["chat"] = conn["config"].get("chat_name") or ""
        out["waiting_chat"] = conn["state"].get("waiting_chat")
    if conn["type"] == "calendar":
        out["events"] = conn["state"].get("events", [])
    return out


def save(c, body):
    """Add (no id) or update a connector. Blank secret fields on update keep the old value."""
    ctype = body.get("type")
    if ctype not in TYPES:
        raise ConnectorError("Unknown connector type")
    given = body.get("config") or {}
    if body.get("id"):
        conn = row(c, body["id"])
        cfg = dict(conn["config"])
    else:
        conn, cfg = None, {}
    for f in TYPES[ctype]["fields"]:
        v = str(given.get(f["key"], "")).strip()
        if f.get("secret") and not v and conn:
            continue
        if not v and f.get("optional"):
            cfg.pop(f["key"], None)
            continue
        if not v:
            raise ConnectorError(f"Fill in: {f['label']}")
        cfg[f["key"]] = v
    if ctype == "gmail":
        cfg["app_password"] = cfg["app_password"].replace(" ", "")
    if ctype == "webhook" and not cfg.get("key"):
        cfg["key"] = secrets.token_urlsafe(18)
    name = (body.get("name") or "").strip() or TYPES[ctype]["title"]
    if conn:
        c.execute("UPDATE connectors SET name=?, config=?, last_error=NULL WHERE id=?", (name, json.dumps(cfg), conn["id"]))
        return conn["id"]
    return c.execute("INSERT INTO connectors (type, name, config, state, created) VALUES (?,?,?,?,?)",
                     (ctype, name, json.dumps(cfg), "{}", time.time())).lastrowid


def set_state(c, conn, **changes):
    state = {**conn["state"], **changes}
    c.execute("UPDATE connectors SET state = ? WHERE id = ?", (json.dumps(state), conn["id"]))
    conn["state"] = state


def add_inbox(c, kind, title, text, ext_id):
    cur = c.execute("INSERT OR IGNORE INTO inbox (kind, title, text, status, ext_id, created) VALUES (?,?,?,'new',?,?)",
                    (kind, (title or "")[:160], text, ext_id, time.time()))
    if cur.rowcount:
        brain.queue_job(c, "classify", "", {"inbox": cur.lastrowid})
        return 1
    return 0


async def fetch_text(app, url, timeout=20):
    try:
        async with app["http"].get(url, timeout=ClientTimeout(total=timeout), headers={"User-Agent": "ResearchHub/1.0"}) as r:
            if r.status != 200:
                raise ConnectorError(f"The site answered {r.status}")
            return await r.text(errors="replace")
    except ConnectorError:
        raise
    except Exception as e:
        raise ConnectorError(f"Couldn't reach it ({type(e).__name__}). Check the address and the Pi's internet.")


# ---------------- Gmail ----------------

def _decode(value):
    parts = email.header.decode_header(value or "")
    return "".join(p.decode(enc or "utf-8", errors="replace") if isinstance(p, bytes) else p for p, enc in parts)


def _plain_body(msg):
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_type() == "text/plain" and not part.get_filename():
            payload = part.get_payload(decode=True) or b""
            return payload.decode(part.get_content_charset() or "utf-8", errors="replace")
    return ""


def fetch_starred(address, app_password, limit=20):
    """Starred messages, newest first. The mailbox is opened read-only."""
    box = imaplib.IMAP4_SSL("imap.gmail.com", timeout=30)
    try:
        try:
            box.login(address, app_password)
        except imaplib.IMAP4.error:
            raise ConnectorError("Gmail refused the login. Check the address and make a new app password.")
        box.select('"[Gmail]/Starred"', readonly=True)
        _, data = box.search(None, "ALL")
        out = []
        for num in (data[0].split() or [])[-limit:][::-1]:
            _, parts = box.fetch(num, "(BODY.PEEK[])")
            msg = email.message_from_bytes(parts[0][1])
            out.append({"id": msg.get("Message-ID") or f"gmail-{num.decode()}", "subject": _decode(msg.get("Subject")),
                        "from": parseaddr(_decode(msg.get("From")))[1], "body": _plain_body(msg)[:4000]})
        return out
    finally:
        try:
            box.logout()
        except Exception:
            pass


async def test_gmail(app, conn, db):
    mails = await asyncio.to_thread(fetch_starred, conn["config"]["address"], conn["config"]["app_password"], 1)
    return f"Connected. {'Found starred mail.' if mails else 'No starred mail yet.'}"


async def poll_gmail(app, conn, db):
    mails = await asyncio.to_thread(fetch_starred, conn["config"]["address"], conn["config"]["app_password"])
    with db() as c:
        return sum(add_inbox(c, "email", m["subject"], f"From: {m['from']}\n\n{m['body']}", m["id"]) for m in mails)


# ---------------- RSS / Atom ----------------

def parse_feed(xml_text):
    try:
        root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    except ET.ParseError:
        raise ConnectorError("That address isn't a feed (RSS or Atom).")
    strip = lambda t: t.split("}", 1)[-1]  # noqa: E731
    items = []
    for el in root.iter():
        if strip(el.tag) not in ("item", "entry"):
            continue
        d = {}
        for ch in el:
            tag = strip(ch.tag)
            if tag == "link":
                d.setdefault("link", ch.get("href") or (ch.text or "").strip())
            elif tag in ("title", "guid", "id", "description", "summary"):
                d.setdefault(tag, (ch.text or "").strip())
        text = re.sub(r"<[^>]+>", " ", d.get("description") or d.get("summary") or "")
        items.append({"id": d.get("guid") or d.get("id") or d.get("link") or d.get("title", ""),
                      "title": d.get("title", "(no title)"), "link": d.get("link", ""), "text": re.sub(r"\s+", " ", text).strip()[:1500]})
    if not items and strip(root.tag) not in ("rss", "feed", "RDF"):
        raise ConnectorError("That address isn't a feed (RSS or Atom).")
    return items


async def test_rss(app, conn, db):
    items = parse_feed(await fetch_text(app, conn["config"]["url"]))
    return f"Works. {len(items)} posts in the feed" + (f", newest: {items[0]['title'][:60]}" if items else "")


async def poll_rss(app, conn, db):
    items = parse_feed(await fetch_text(app, conn["config"]["url"]))
    seen = conn["state"].get("seen")
    first = seen is None
    seen = set(seen or [])
    added = 0
    with db() as c:
        for i, it in enumerate(items):
            if it["id"] in seen:
                continue
            if not first or i < 5:  # the first check brings only the 5 newest; older posts are just remembered
                added += add_inbox(c, "link", it["title"], f"{it['link']}\n\n{it['text']}", f"rss:{conn['id']}:{it['id']}")
            seen.add(it["id"])
        keep = [it["id"] for it in items if it["id"] in seen][:500]
        set_state(c, conn, seen=keep)
    return added


# ---------------- Calendar (iCal) ----------------

def _ics_time(value, params):
    value = value.strip()
    if "VALUE=DATE" in params or re.fullmatch(r"\d{8}", value):
        return datetime.combine(datetime.strptime(value[:8], "%Y%m%d").date(), datetime.min.time()), True
    if value.endswith("Z"):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None), False
    return datetime.strptime(value[:15], "%Y%m%dT%H%M%S"), False  # TZID or floating: treated as local time


def parse_ics(text, now=None, days=2):
    """Events from now until the end of tomorrow (or `days` ahead), soonest first."""
    now = now or datetime.now()
    end = datetime.combine(now.date() + timedelta(days=days), datetime.min.time())
    lines = re.sub(r"\r?\n[ \t]", "", text).splitlines()  # unfold wrapped lines
    events, cur = [], None
    for ln in lines:
        if ln == "BEGIN:VEVENT":
            cur = {}
        elif ln == "END:VEVENT" and cur is not None:
            if "start" in cur:
                events.append(cur)
            cur = None
        elif cur is not None and ":" in ln:
            head, value = ln.split(":", 1)
            name, _, params = head.partition(";")
            if name == "DTSTART":
                try:
                    cur["start"], cur["all_day"] = _ics_time(value, params)
                except ValueError:
                    pass
            elif name == "SUMMARY":
                cur["summary"] = value.replace("\\,", ",").replace("\\n", " ").strip()
    out = []
    for e in events:
        if (e["all_day"] and now.date() <= e["start"].date() < end.date()) or (not e["all_day"] and now - timedelta(hours=1) <= e["start"] < end):
            out.append({"start": e["start"].isoformat(timespec="minutes"), "all_day": e["all_day"], "summary": e.get("summary", "(busy)")})
    return sorted(out, key=lambda e: e["start"])[:20]


async def test_calendar(app, conn, db):
    text = await fetch_text(app, conn["config"]["ics_url"])
    if "BEGIN:VCALENDAR" not in text:
        raise ConnectorError("That isn't an iCal calendar address.")
    ev = parse_ics(text)
    return f"Works. {len(ev)} events today and tomorrow."


async def poll_calendar(app, conn, db):
    ev = parse_ics(await fetch_text(app, conn["config"]["ics_url"]))
    with db() as c:
        set_state(c, conn, events=ev)
    return 0


# ---------------- Webhook (incoming only) ----------------

async def test_webhook(app, conn, db):
    return "Ready. Send a POST with some text to the link shown on the card."


async def poll_webhook(app, conn, db):
    return 0


def find_webhook(c, key):
    for r in c.execute("SELECT * FROM connectors WHERE type='webhook' AND enabled=1"):
        if secrets.compare_digest(json.loads(r["config"]).get("key", ""), key or ""):
            return r["id"]
    return None


# ---------------- Telegram (your own bot, your own chat only) ----------------

TELEGRAM_API = "https://api.telegram.org"


async def tg(app, conn, method, **params):
    url = f"{conn['config'].get('api', TELEGRAM_API)}/bot{conn['config']['bot_token']}/{method}"
    try:
        async with app["http"].post(url, json=params, timeout=ClientTimeout(total=30)) as r:
            data = await r.json(content_type=None)
    except Exception as e:
        raise ConnectorError(f"Couldn't reach Telegram ({type(e).__name__})")
    if not data.get("ok"):
        raise ConnectorError("Telegram refused the bot token." if data.get("error_code") in (401, 404) else f"Telegram: {data.get('description')}")
    return data["result"]


async def test_telegram(app, conn, db):
    me = await tg(app, conn, "getMe")
    who = conn["config"].get("chat_name")
    return f"Connected as @{me.get('username')}." + (f" Talking only to {who}." if who else " Now send your bot a message and approve it here.")


async def poll_telegram(app, conn, db, answer=None):
    updates = await tg(app, conn, "getUpdates", offset=conn["state"].get("offset", 0), timeout=0)
    added = 0
    for u in updates:
        with db() as c:
            set_state(c, conn, offset=u["update_id"] + 1)
        msg = u.get("message") or {}
        chat, text = msg.get("chat") or {}, (msg.get("text") or msg.get("caption") or "").strip()
        if not chat:
            continue
        allowed = conn["config"].get("chat_id")
        if not allowed:  # first contact: wait for you to approve it on the Connectors page
            name = " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x) or chat.get("username") or str(chat["id"])
            with db() as c:
                set_state(c, conn, waiting_chat={"id": chat["id"], "name": name})
            continue
        if str(chat["id"]) != str(allowed) or not text:
            continue
        if text.lower().startswith("ask ") and answer:
            reply = await answer(text[4:])
        else:
            with db() as c:
                added += add_inbox(c, "text", text[:60], text, f"tg:{conn['id']}:{msg.get('message_id')}")
            reply = "Saved to your inbox ✅"
        await tg(app, conn, "sendMessage", chat_id=chat["id"], text=reply[:4000])
    return added


def approve_chat(c, cid):
    conn = row(c, cid)
    waiting = conn["state"].get("waiting_chat")
    if conn["type"] != "telegram" or not waiting:
        raise ConnectorError("No chat is waiting for approval")
    cfg = {**conn["config"], "chat_id": waiting["id"], "chat_name": waiting["name"]}
    c.execute("UPDATE connectors SET config = ? WHERE id = ?", (json.dumps(cfg), conn["id"]))
    set_state(c, conn, waiting_chat=None)


# ---------------- running them ----------------

# ---------------- Watch a web page ----------------

def page_text(html, contains=""):
    """Readable text of a page, without scripts, styles or tags. With `contains`, only the lines around that word."""
    html = re.sub(r"(?is)<(script|style|noscript|svg|head)\b.*?</\1>", " ", html)
    html = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr|section|article)>", "\n", html)
    text = unescape(re.sub(r"<[^>]+>", " ", html))
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if len(ln) > 1]
    if contains:
        hits = [i for i, ln in enumerate(lines) if contains.lower() in ln.lower()]
        if not hits:
            return []
        lines = lines[max(0, hits[0] - 5): hits[-1] + 40]
    return lines[:2000]


def page_title(html):
    m = re.search(r"(?is)<title[^>]*>(.*?)</title>", html)
    return re.sub(r"\s+", " ", unescape(m.group(1))).strip()[:80] if m else ""


async def test_page(app, conn, db):
    html = await fetch_text(app, conn["config"]["url"])
    lines = page_text(html, conn["config"].get("contains", ""))
    if not lines:
        raise ConnectorError("Couldn't find that word on the page." if conn["config"].get("contains") else "The page looks empty to me.")
    return f"Works. Watching {len(lines)} lines of “{page_title(html) or conn['config']['url']}”."


async def poll_page(app, conn, db):
    html = await fetch_text(app, conn["config"]["url"])
    lines = page_text(html, conn["config"].get("contains", ""))
    digest = hashlib.sha256("\n".join(lines).encode()).hexdigest()
    old = conn["state"].get("lines")
    added = 0
    with db() as c:
        if old is not None and digest != conn["state"].get("hash"):
            new = [ln[2:] for ln in difflib.ndiff(old, lines) if ln.startswith("+ ")]
            gone = [ln[2:] for ln in difflib.ndiff(old, lines) if ln.startswith("- ")]
            body = conn["config"]["url"] + "\n\nNew on the page:\n" + "\n".join(new[:40] or ["(only removals)"])
            if gone:
                body += "\n\nNo longer there:\n" + "\n".join(gone[:15])
            added = add_inbox(c, "link", f"Changed: {page_title(html) or conn['name']}", body[:4000], f"page:{conn['id']}:{digest}")
        set_state(c, conn, hash=digest, lines=lines[:800])
    return added


# ---------------- Any web API (JSON) ----------------

def dig(data, path):
    for part in [p for p in (path or "").split(".") if p]:
        if isinstance(data, list) and part.isdigit():
            data = data[int(part)] if int(part) < len(data) else None
        elif isinstance(data, dict):
            data = data.get(part)
        else:
            return None
    return data


def find_list(data, path=""):
    """The list of items: at the given path, or the first list of objects found."""
    got = dig(data, path) if path else data
    if isinstance(got, list):
        return got
    level = [got] if isinstance(got, dict) else []
    for _ in range(4):  # look a few levels down, nearest first
        nxt = []
        for d in level:
            for v in d.values():
                if isinstance(v, list) and v and isinstance(v[0], dict):
                    return v
                if isinstance(v, dict):
                    nxt.append(v)
        level = nxt
    raise ConnectorError("Couldn't find a list of items in the answer. Say where it is (e.g. data.results).")


def json_items(data, cfg):
    out = []
    for i, it in enumerate(find_list(data, cfg.get("items", ""))[:50]):
        if not isinstance(it, dict):
            it = {"value": it}
        tkey = cfg.get("title") or next((k for k in ("title", "name", "headline", "subject", "summary") if k in it), None)
        title = str(it.get(tkey, "") if tkey else "")[:160] or f"Item {i + 1}"
        ident = str(it.get("id") or it.get("url") or it.get("link") or hashlib.sha1(json.dumps(it, sort_keys=True, default=str).encode()).hexdigest())
        out.append({"id": ident, "title": title, "text": json.dumps(it, indent=1, default=str, ensure_ascii=False)[:2500]})
    return out


async def fetch_json(app, conn):
    headers = {"User-Agent": "ResearchHub/1.0", "Accept": "application/json"}
    h = conn["config"].get("header", "")
    if ":" in h:
        k, v = h.split(":", 1)
        headers[k.strip()] = v.strip()
    try:
        async with app["http"].get(conn["config"]["url"], headers=headers, timeout=ClientTimeout(total=20)) as r:
            if r.status != 200:
                raise ConnectorError(f"The API answered {r.status}" + (" (needs a key? add the header)" if r.status in (401, 403) else ""))
            return json.loads(await r.text())
    except ConnectorError:
        raise
    except json.JSONDecodeError:
        raise ConnectorError("That address didn't answer with JSON.")
    except Exception as e:
        raise ConnectorError(f"Couldn't reach it ({type(e).__name__}).")


async def test_json(app, conn, db):
    items = json_items(await fetch_json(app, conn), conn["config"])
    return f"Works. {len(items)} items" + (f", e.g. “{items[0]['title'][:60]}”" if items else "")


async def poll_json(app, conn, db):
    items = json_items(await fetch_json(app, conn), conn["config"])
    seen = conn["state"].get("seen")
    first, seen = seen is None, set(seen or [])
    added = 0
    with db() as c:
        for i, it in enumerate(items):
            if it["id"] in seen:
                continue
            if not first or i < 5:
                added += add_inbox(c, "link", it["title"], it["text"], f"json:{conn['id']}:{it['id']}")
            seen.add(it["id"])
        set_state(c, conn, seen=[it["id"] for it in items if it["id"] in seen][:500])
    return added


# ---------------- One-tap recipes (all become a feed connector) ----------------

RECIPES = [
    {"id": "arxiv", "title": "arXiv papers", "icon": "📄", "ask": "Topic", "example": "brain imaging",
     "url": "https://export.arxiv.org/api/query?search_query=all:{q}&sortBy=submittedDate&sortOrder=descending&max_results=20"},
    {"id": "biorxiv", "title": "bioRxiv subject", "icon": "🧬", "ask": "Subject", "example": "neuroscience",
     "url": "https://connect.biorxiv.org/biorxiv_xml/{raw}"},
    {"id": "news", "title": "News about…", "icon": "🗞", "ask": "Search words", "example": "raspberry pi",
     "url": "https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"},
    {"id": "youtube", "title": "YouTube channel", "icon": "▶", "ask": "Channel link or ID (UC…)", "example": "UC…",
     "url": "https://www.youtube.com/feeds/videos.xml?channel_id={raw}"},
    {"id": "github", "title": "GitHub releases", "icon": "🐙", "ask": "owner/repo", "example": "ggml-org/llama.cpp",
     "url": "https://github.com/{raw}/releases.atom"},
    {"id": "reddit", "title": "Subreddit", "icon": "👽", "ask": "Subreddit", "example": "raspberry_pi",
     "url": "https://www.reddit.com/r/{raw}/.rss"},
    {"id": "hn", "title": "Hacker News", "icon": "🔶", "ask": "Search words (optional)", "example": "local llm", "optional": True,
     "url": "https://hnrss.org/newest?q={q}", "url_blank": "https://hnrss.org/frontpage"},
]


def recipe_config(recipe_id, value):
    r = next((r for r in RECIPES if r["id"] == recipe_id), None)
    if not r:
        raise ConnectorError("Unknown recipe")
    v = (value or "").strip()
    if r["id"] == "youtube":
        m = re.search(r"(UC[\w-]{20,})", v)
        v = m.group(1) if m else v
    if r["id"] == "github":
        v = re.sub(r"^https?://github\.com/", "", v).strip("/")
    if r["id"] == "reddit":
        v = re.sub(r"^(https?://(www\.)?reddit\.com)?/?r/", "", v).strip("/")
    if not v and not r.get("optional"):
        raise ConnectorError(f"Fill in: {r['ask']}")
    if not v:
        return {"type": "rss", "name": r["title"], "config": {"url": r["url_blank"]}}
    raw = re.sub(r"[^\w./-]", "", v)
    url = r["url"].replace("{q}", quote_plus(v)).replace("{raw}", raw)
    return {"type": "rss", "name": f"{r['title']}: {v}"[:60], "config": {"url": url}}


# ---------------- Paste anything: work out what kind of connector it is ----------------

FEED_LINK = re.compile(r"""<link[^>]+type=["']application/(?:rss|atom)\+xml["'][^>]*>""", re.I)


async def detect(app, text):
    """Guess the connector from whatever was pasted. Returns {type, name, config, why} for you to check, never saves."""
    t = (text or "").strip()
    if not t:
        raise ConnectorError("Paste a link, an email address or a token first")
    if re.fullmatch(r"\d{6,12}:[\w-]{30,}", t):
        return {"type": "telegram", "name": "Telegram", "config": {"bot_token": t}, "why": "That's a Telegram bot token."}
    if re.fullmatch(r"[\w.+-]+@(gmail|googlemail)\.com", t, re.I):
        return {"type": "gmail", "name": "Gmail", "config": {"address": t}, "why": "A Gmail address: add an app password to finish."}
    if t.lower().startswith("webcal://"):
        t = "https://" + t[9:]
    if not re.match(r"https?://", t, re.I):
        if re.fullmatch(r"[\w-]+/[\w.-]+", t):
            return {**recipe_config("github", t), "why": "Looks like a GitHub repo: you'll get its new releases."}
        return {**recipe_config("news", t), "why": "Not a link, so here's a news search for those words."}
    for rid, pat in (("youtube", r"youtube\.com/channel/UC"), ("github", r"^https?://github\.com/[\w-]+/[\w.-]+/?$"), ("reddit", r"reddit\.com/r/")):
        if re.search(pat, t, re.I):
            return {**recipe_config(rid, t), "why": f"Recognised a {rid} link."}
    body = await fetch_text(app, t)
    head = body.lstrip()[:600]
    if "BEGIN:VCALENDAR" in head:
        return {"type": "calendar", "name": "Calendar", "config": {"ics_url": t}, "why": "That's a calendar (iCal)."}
    if head.startswith("{") or head.startswith("["):
        try:
            json_items(json.loads(body), {})
            return {"type": "json", "name": "Web API", "config": {"url": t}, "why": "That answers with JSON items."}
        except (ValueError, ConnectorError):
            pass
    if head.startswith("<?xml") or re.match(r"<(rss|feed|rdf)", head, re.I):
        try:
            items = parse_feed(body)
            title = re.search(r"<title[^>]*>(.*?)</title>", body, re.S)
            return {"type": "rss", "name": (unescape(title.group(1)).strip() if title else "Feed")[:60], "config": {"url": t},
                    "why": f"That's a feed with {len(items)} posts."}
        except ConnectorError:
            pass
    m = FEED_LINK.search(body)
    if m:
        href = re.search(r"""href=["']([^"']+)""", m.group(0))
        if href:
            return {"type": "rss", "name": page_title(body) or "Feed", "config": {"url": urljoin(t, unescape(href.group(1)))},
                    "why": "That page has a feed, so you'll get each new post."}
    return {"type": "page", "name": f"Watch: {page_title(body) or t}"[:60], "config": {"url": t},
            "why": "A normal web page, so I'll tell you when it changes."}


TESTS = {"gmail": test_gmail, "rss": test_rss, "calendar": test_calendar, "webhook": test_webhook, "telegram": test_telegram,
         "page": test_page, "json": test_json}
POLLS = {"gmail": poll_gmail, "rss": poll_rss, "calendar": poll_calendar, "webhook": poll_webhook, "telegram": poll_telegram,
         "page": poll_page, "json": poll_json}


async def run(app, conn, db, test=False, **extra):
    """Test or check one connector, and record how it went."""
    fn = (TESTS if test else POLLS)[conn["type"]]
    try:
        result = await fn(app, conn, db, **extra)
        with db() as c:
            c.execute("UPDATE connectors SET last_run=?, last_ok=?, last_error=NULL WHERE id=?", (time.time(), time.time(), conn["id"]))
        return result
    except Exception as e:
        msg = str(e) if isinstance(e, ConnectorError) else f"{type(e).__name__}: {e}"
        with db() as c:
            c.execute("UPDATE connectors SET last_run=?, last_error=? WHERE id=?", (time.time(), msg[:300], conn["id"]))
        raise ConnectorError(msg)


async def poll_due(app, db, **extra):
    """Check every enabled connector whose time has come. Returns how many new inbox items arrived."""
    with db() as c:
        due = [row(c, r["id"]) for r in c.execute("SELECT id, type, last_run FROM connectors WHERE enabled = 1")
               if TYPES.get(r["type"], {}).get("every") and time.time() - (r["last_run"] or 0) >= TYPES[r["type"]]["every"]]
    added = 0
    for conn in due:
        try:
            added += await run(app, conn, db, **(extra if conn["type"] == "telegram" else {})) or 0
        except ConnectorError:
            pass
    return added


def today_events(c):
    out = []
    for r in c.execute("SELECT state FROM connectors WHERE type='calendar' AND enabled=1"):
        out += json.loads(r["state"] or "{}").get("events", [])
    today = date.today().isoformat()
    return sorted((e for e in out if e["start"][:10] == today), key=lambda e: e["start"])
