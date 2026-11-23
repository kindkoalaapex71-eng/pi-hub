"""Resource Vault, Project Notebook, and safe public-page watches."""
from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import re
import socket
import time
from contextlib import closing
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlunsplit

import aiohttp
from aiohttp.abc import AbstractResolver


class VaultError(ValueError):
    pass


def init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS vault_links (
      id INTEGER PRIMARY KEY, url TEXT NOT NULL UNIQUE, title TEXT NOT NULL,
      project TEXT NOT NULL DEFAULT 'General', tags TEXT NOT NULL DEFAULT '[]',
      note TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'unread', created REAL NOT NULL, updated REAL NOT NULL
    );
    CREATE TABLE IF NOT EXISTS notebook_pages (
      id INTEGER PRIMARY KEY, project TEXT NOT NULL DEFAULT 'General', title TEXT NOT NULL,
      content TEXT NOT NULL DEFAULT '', created REAL NOT NULL, updated REAL NOT NULL
    );
    CREATE TABLE IF NOT EXISTS page_watches (
      id INTEGER PRIMARY KEY, url TEXT NOT NULL UNIQUE, title TEXT NOT NULL,
      interval_min INTEGER NOT NULL DEFAULT 60, created REAL NOT NULL,
      last_checked REAL, last_hash TEXT, last_excerpt TEXT NOT NULL DEFAULT '',
      changed REAL, error TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS page_watch_events (
      id INTEGER PRIMARY KEY, watch_id INTEGER NOT NULL, checked REAL NOT NULL,
      changed INTEGER NOT NULL DEFAULT 0, excerpt TEXT NOT NULL DEFAULT '',
      FOREIGN KEY(watch_id) REFERENCES page_watches(id) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS page_watch_events_watch ON page_watch_events(watch_id, checked DESC);
    """)


def _url(raw):
    value = str(raw or "").strip()
    if len(value) > 2048:
        raise VaultError("That link is too long")
    try:
        p = urlsplit(value)
        port = p.port
    except ValueError as e:
        raise VaultError("Enter a valid web link") from e
    if p.scheme.lower() not in ("http", "https") or not p.hostname or p.username or p.password:
        raise VaultError("Use a public http or https link")
    if port and port not in (80, 443):
        raise VaultError("Only standard web ports are supported")
    host = p.hostname.lower()
    try:
        parsed_ip = ipaddress.ip_address(host)
        host = parsed_ip.compressed
    except ValueError:
        host = host.encode("idna").decode("ascii")
    netloc = f"[{host}]" if ":" in host else host
    if port and not ((p.scheme.lower() == "http" and port == 80) or (p.scheme.lower() == "https" and port == 443)):
        netloc += f":{port}"
    return urlunsplit((p.scheme.lower(), netloc, p.path or "/", p.query, ""))


def _tags(value):
    if isinstance(value, str):
        items = re.split(r"[,\n]", value)
    elif isinstance(value, list):
        items = value
    else:
        items = []
    return list(dict.fromkeys(str(x).strip()[:32] for x in items if str(x).strip()))[:12]


def list_links(c, query="", project="", status=""):
    sql = "SELECT * FROM vault_links WHERE 1=1"
    args = []
    if project:
        sql += " AND project=?"; args.append(project)
    if status in ("unread", "reading", "read"):
        sql += " AND status=?"; args.append(status)
    if query:
        sql += " AND (title LIKE ? OR url LIKE ? OR note LIKE ? OR tags LIKE ?)"
        like = f"%{query[:100]}%"; args.extend([like, like, like, like])
    rows = [dict(r) for r in c.execute(sql + " ORDER BY updated DESC LIMIT 200", args)]
    for row in rows:
        try: row["tags"] = json.loads(row["tags"])
        except (TypeError, json.JSONDecodeError): row["tags"] = []
    return rows


def add_link(c, body):
    url = _url(body.get("url"))
    title = str(body.get("title") or urlsplit(url).hostname).strip()[:180]
    project = str(body.get("project") or "General").strip()[:100] or "General"
    note = str(body.get("note") or "").strip()[:4000]
    tags = json.dumps(_tags(body.get("tags")), ensure_ascii=False)
    now = time.time()
    try:
        cur = c.execute("INSERT INTO vault_links(url,title,project,tags,note,created,updated) VALUES(?,?,?,?,?,?,?)", (url, title, project, tags, note, now, now))
    except Exception as e:
        if "UNIQUE" in str(e): raise VaultError("That link is already saved") from e
        raise
    return cur.lastrowid


def update_link(c, link_id, body):
    row = c.execute("SELECT * FROM vault_links WHERE id=?", (link_id,)).fetchone()
    if not row: raise VaultError("Saved link not found")
    title = str(body.get("title", row["title"]) or "").strip()[:180]
    project = str(body.get("project", row["project"]) or "General").strip()[:100] or "General"
    note = str(body.get("note", row["note"]) or "").strip()[:4000]
    status = str(body.get("status", row["status"]))
    if status not in ("unread", "reading", "read"): raise VaultError("Choose unread, reading, or read")
    tags = json.dumps(_tags(body.get("tags", json.loads(row["tags"]))), ensure_ascii=False)
    c.execute("UPDATE vault_links SET title=?,project=?,tags=?,note=?,status=?,updated=? WHERE id=?", (title, project, tags, note, status, time.time(), link_id))
    return True


def delete_link(c, link_id):
    return c.execute("DELETE FROM vault_links WHERE id=?", (link_id,)).rowcount > 0


def list_pages(c, query="", project=""):
    sql, args = "SELECT * FROM notebook_pages WHERE 1=1", []
    if project:
        sql += " AND project=?"; args.append(project)
    if query:
        like = f"%{query[:100]}%"; sql += " AND (title LIKE ? OR content LIKE ?)"; args.extend([like, like])
    return [dict(r) for r in c.execute(sql + " ORDER BY updated DESC LIMIT 200", args)]


def save_page(c, body):
    title = str(body.get("title") or "").strip()[:180]
    content = str(body.get("content") or "")[:100000]
    project = str(body.get("project") or "General").strip()[:100] or "General"
    if not title: raise VaultError("Give the page a title")
    now = time.time()
    page_id = body.get("id")
    if page_id:
        cur = c.execute("UPDATE notebook_pages SET project=?,title=?,content=?,updated=? WHERE id=?", (project, title, content, now, page_id))
        if not cur.rowcount: raise VaultError("Notebook page not found")
        return int(page_id)
    cur = c.execute("INSERT INTO notebook_pages(project,title,content,created,updated) VALUES(?,?,?,?,?)", (project, title, content, now, now))
    return cur.lastrowid


def delete_page(c, page_id):
    return c.execute("DELETE FROM notebook_pages WHERE id=?", (page_id,)).rowcount > 0


def list_watches(c):
    now = time.time()
    out = []
    for r in c.execute("SELECT * FROM page_watches ORDER BY created DESC LIMIT 100"):
        row = dict(r)
        row["due"] = not row["last_checked"] or now - row["last_checked"] >= row["interval_min"] * 60
        row["events"] = [dict(x) for x in c.execute("SELECT checked,changed,excerpt FROM page_watch_events WHERE watch_id=? ORDER BY checked DESC LIMIT 5", (row["id"],))]
        out.append(row)
    return out


def add_watch(c, body):
    url = _url(body.get("url"))
    interval = int(body.get("interval_min", 60))
    if interval not in (15, 60, 360, 1440): raise VaultError("Choose a 15 minute, hourly, 6 hour, or daily check")
    title = str(body.get("title") or urlsplit(url).hostname).strip()[:180]
    try:
        cur = c.execute("INSERT INTO page_watches(url,title,interval_min,created) VALUES(?,?,?,?)", (url, title, interval, time.time()))
    except Exception as e:
        if "UNIQUE" in str(e): raise VaultError("That page is already being watched") from e
        raise
    return cur.lastrowid


def delete_watch(c, watch_id):
    c.execute("DELETE FROM page_watch_events WHERE watch_id=?", (watch_id,))
    return c.execute("DELETE FROM page_watches WHERE id=?", (watch_id,)).rowcount > 0


def _public_addresses(host, port):
    try:
        direct = ipaddress.ip_address(host)
        addresses = [str(direct)]
    except ValueError:
        if host.endswith((".local", ".internal", ".localhost")) or host in ("localhost", "metadata.google.internal"):
            raise VaultError("Page Watch only checks public websites")
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            addresses = list(dict.fromkeys(info[4][0] for info in infos))
        except OSError as e:
            raise VaultError("Could not resolve that website") from e
    if not addresses or any(not ipaddress.ip_address(addr.split("%", 1)[0]).is_global for addr in addresses):
        raise VaultError("Page Watch only checks public websites")
    return addresses


class _PinnedResolver(AbstractResolver):
    def __init__(self, addresses): self.addresses = addresses
    async def resolve(self, host, port=0, family=socket.AF_INET):
        return [{"hostname": host, "host": addr, "port": port, "family": socket.AF_INET6 if ":" in addr else socket.AF_INET, "proto": 0, "flags": socket.AI_NUMERICHOST} for addr in self.addresses]
    async def close(self): return None


class _Text(HTMLParser):
    def __init__(self): super().__init__(); self.parts = []; self.skip = 0
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"): self.skip += 1
        if tag in ("p", "div", "br", "li", "h1", "h2", "h3", "tr"): self.parts.append(" ")
    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg") and self.skip: self.skip -= 1
        if tag in ("p", "div", "br", "li", "h1", "h2", "h3", "tr"): self.parts.append(" ")
    def handle_data(self, data):
        if not self.skip: self.parts.append(data)


async def _fetch(url):
    parsed = urlsplit(url)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    addresses = await asyncio.to_thread(_public_addresses, parsed.hostname, port)
    resolver = _PinnedResolver(addresses)
    connector = aiohttp.TCPConnector(resolver=resolver, use_dns_cache=False)
    timeout = aiohttp.ClientTimeout(total=18, connect=7, sock_read=10)
    async with aiohttp.ClientSession(connector=connector, timeout=timeout, headers={"User-Agent": "PiHubPageWatch/1.0"}) as session:
        async with session.get(url, allow_redirects=False) as response:
            if 300 <= response.status < 400: raise VaultError("This page redirected. Save its final URL instead")
            if response.status >= 400: raise VaultError(f"Website returned HTTP {response.status}")
            mime = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
            if mime not in ("text/html", "application/xhtml+xml", "text/plain", "application/json"):
                raise VaultError("Page Watch checks HTML, text, and JSON pages")
            length = response.content_length
            if length and length > 2_000_000: raise VaultError("That page is larger than the 2 MB check limit")
            chunks, size = [], 0
            async for chunk in response.content.iter_chunked(65536):
                size += len(chunk)
                if size > 2_000_000: raise VaultError("That page is larger than the 2 MB check limit")
                chunks.append(chunk)
            raw = b"".join(chunks).decode(response.charset or "utf-8", errors="replace")
            if mime in ("text/html", "application/xhtml+xml"):
                parser = _Text(); parser.feed(raw); raw = " ".join(parser.parts)
            text = re.sub(r"\s+", " ", raw).strip()[:1_000_000]
            if not text: raise VaultError("That page has no readable text")
            return hashlib.sha256(text.encode("utf-8")).hexdigest(), text[:240]


async def check_watch(c, watch_id, force=False):
    row = c.execute("SELECT * FROM page_watches WHERE id=?", (watch_id,)).fetchone()
    if not row: raise VaultError("Page Watch entry not found")
    now = time.time()
    if not force and row["last_checked"] and now - row["last_checked"] < row["interval_min"] * 60:
        raise VaultError("This page was checked recently. Try again when its interval is due")
    try:
        digest, excerpt = await _fetch(row["url"])
        changed = bool(row["last_hash"] and digest != row["last_hash"])
        c.execute("UPDATE page_watches SET last_checked=?,last_hash=?,last_excerpt=?,changed=?,error='' WHERE id=?", (now, digest, excerpt, now if changed else row["changed"], watch_id))
        c.execute("INSERT INTO page_watch_events(watch_id,checked,changed,excerpt) VALUES(?,?,?,?)", (watch_id, now, int(changed), excerpt))
        return {"changed": changed, "first_check": not bool(row["last_hash"]), "excerpt": excerpt, "checked": now}
    except VaultError as e:
        c.execute("UPDATE page_watches SET last_checked=?,error=? WHERE id=?", (now, str(e)[:300], watch_id))
        raise
    except (aiohttp.ClientError, asyncio.TimeoutError, UnicodeError) as e:
        msg = "Website could not be reached" if isinstance(e, (aiohttp.ClientError, asyncio.TimeoutError)) else "Website text could not be read"
        c.execute("UPDATE page_watches SET last_checked=?,error=? WHERE id=?", (now, msg, watch_id))
        raise VaultError(msg) from e

