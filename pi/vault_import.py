"""Resource Vault paste importer: every link in a pasted summary becomes a searchable vault link.

Paste a long AI-written summary of a video (markdown with links, repo names, tool names) and each web address in it
is saved to the Resource Vault with the heading and bullet it came from, a one-line description, and tags (its kind,
the source label, the date). The whole paste is kept as one Project Notebook page, so ideas without a link are
findable too. Pure parsing: nothing here touches the network.

Links are de-duplicated: tracking bits (utm_*, fbclid, YouTube's si/t, ...) are taken off, YouTube links become the
plain watch link, GitHub links become the repo (owner/name). Importing the same paste twice adds nothing new: links
already in the vault are skipped and the notebook page is found again by its fingerprint.

Used by POST /api/vault/import (pi/app.py, the Resource Vault's "Import a paste") and from the command line:
  hub\\.venv\\Scripts\\python pi\\vault_import.py summary.md --source "AI tools roundup" [--project Research]
                                              [--date 2026-11-29] [--db pi\\memory.db] [--dry-run]
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import vault
import watchlist

MAX_TEXT = 400000
MAX_NOTE = 4000
TRACKING = {"fbclid", "gclid", "gbraid", "wbraid", "dclid", "msclkid", "yclid", "mc_cid", "mc_eid", "igshid",
            "_hsenc", "_hsmi", "ref_src", "ref_url", "spm", "trk", "trkcampaign", "mkt_tok", "oly_enc_id", "oly_anon_id",
            "vero_id", "_ga", "_gl", "cmpid", "s_kwcid", "srsltid"}
YT_DROP = {"si", "t", "feature", "pp", "ab_channel", "list", "index", "start", "app"}
ESCAPED = re.compile(r"\\([\\`*_{}\[\]()#+\-.!:~|<>=&?/])")
MD_LINK = re.compile(r"\[([^\]\n]*)\]\(\s*<?([^)\s>]+)>?\s*\)")
BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
BULLET = re.compile(r"^(\s*)(?:[*+-]|\d+[.)])\s+")
DOMAINISH = re.compile(r"^(?:https?://)?(?:www\.)?[\w-]+(?:\.[\w-]+)+(?:[/?#]\S*)?$", re.I)
TIMESTAMP = re.compile(r"^\d{1,2}(?::\d{2}){1,2}$")
VAGUE = {"link", "links", "here", "this", "source", "source code", "video", "website", "site", "repo", "repository", "github",
         "github repo", "docs", "read more", "more", "homepage", "official site", "demo", "live demo", "resources", "download"}

MODEL_HOSTS = {"huggingface.co", "hf.co", "ollama.com", "civitai.com", "replicate.com", "modelscope.cn"}
PAPER_HOSTS = {"arxiv.org", "openreview.net", "paperswithcode.com", "aclanthology.org", "biorxiv.org", "doi.org"}
PACKAGE_HOSTS = {"npmjs.com", "pypi.org", "crates.io", "pkg.go.dev", "rubygems.org", "packagist.org", "nuget.org"}
SOCIAL_HOSTS = {"x.com", "twitter.com", "reddit.com", "linkedin.com", "threads.net", "bsky.app", "instagram.com",
                "tiktok.com", "facebook.com", "discord.gg", "discord.com", "news.ycombinator.com"}
ARTICLE_HOSTS = {"medium.com", "substack.com", "dev.to", "hashnode.dev", "wikipedia.org"}


# ---------------- reading the paste ----------------

def unescape(text):
    """Pastes from docs apps escape markdown (http\\://www\\.x.com); take the backslashes off."""
    return ESCAPED.sub(r"\1", (text or "").replace("\r\n", "\n").replace("00a0", " "))


def _plain(s):
    """A line as readable text: link text kept, addresses and markdown marks taken out."""
    s = MD_LINK.sub(lambda m: "" if DOMAINISH.match(m.group(1).strip()) else m.group(1), s)
    s = watchlist.URL_RE.sub("", s)
    s = BULLET.sub("", s)
    s = re.sub(r"[*_`]+", "", s).replace("[]", "").replace("()", "")
    s = re.sub(r"\(\s*[/,]?\s*\)|\[\s*\]", "", s)
    s = re.sub(r"(?:\s*[·•|/]\s*){2,}", " · ", s)
    return re.sub(r"\s+", " ", s).strip(" :;,-—/|·•.\t")


def _cap(s, n):
    s = (s or "").strip()
    return s if len(s) <= n else s[:n - 3].rstrip() + "..."


def _meaningful(text):
    t = (text or "").strip()
    return len(t) >= 3 and bool(re.search(r"[A-Za-z]", t)) and not DOMAINISH.match(t) \
        and not TIMESTAMP.match(t) and t.lower() not in VAGUE


def _bold_label(line):
    m = BOLD.search(line)
    if not m:
        return ""
    label = _plain(m.group(1) or m.group(2)).rstrip(":.").strip()
    return label if _meaningful(label) else ""


def mentions(text):
    """[{url, text, label, line, heading, parent}] for every web address, in the order they appear."""
    out, heading, parents = [], "", {}
    for raw in unescape(text).split("\n"):
        h = watchlist.HEADING.match(raw)
        if h:
            heading, parents = _plain(h.group(2)), {}
            continue
        if not raw.strip():
            continue
        b = BULLET.match(raw)
        indent = len(b.group(1).expandtabs(4)) if b else None
        if indent is not None:
            parents = {k: v for k, v in parents.items() if k < indent}
        parent = parents[max(parents)] if parents else ""
        linked = {m.group(2): _plain(m.group(1)) for m in MD_LINK.finditer(raw)}
        line = _plain(raw)
        for url in watchlist.urls_in(raw):
            out.append({"url": url, "text": linked.get(url, ""), "label": _bold_label(raw), "line": line,
                        "heading": heading, "parent": parent})
        if indent is not None and line:
            parents[indent] = _bold_label(raw) or _cap(line, 80)
        elif indent is None and BOLD.match(raw.strip()):
            heading_like = _bold_label(raw)       # a bold line on its own acts like a small heading
            if heading_like and len(line) <= 90:
                heading = heading_like
    return out


# ---------------- links ----------------

def _host(netloc):
    return watchlist._host(netloc)


def clean_url(raw):
    """The address to store: tracking bits off, YouTube as a plain watch link, GitHub as the repo. None if unusable."""
    full = watchlist._with_scheme(raw)
    vid = watchlist.video_id(full)
    if vid:
        return watchlist.canonical(vid)
    repo = watchlist.repo_of(full)
    if repo:
        return "https://github.com/" + repo
    try:
        url = vault._url(full)
    except vault.VaultError:
        return None
    p = urlsplit(url)
    host = _host(p.netloc)
    if not host or "." not in host:
        return None
    youtube = host in watchlist.YT_HOSTS or host.endswith(".youtube.com")
    query = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in TRACKING and not (youtube and k.lower() in YT_DROP)]
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(query, doseq=True), ""))


def url_key(url):
    """Two addresses with the same key are the same link (scheme, www., a trailing slash and query order don't count)."""
    p = urlsplit(url)
    query = "&".join(sorted(f"{k}={v}" for k, v in parse_qsl(p.query, keep_blank_values=True)))
    return _host(p.netloc) + (p.path.rstrip("/") or "") + ("?" + query if query else "")


def kind_of(url):
    p = urlsplit(url)
    host, path = _host(p.netloc), p.path.lower()

    def on(hosts):
        return any(host == h or host.endswith("." + h) for h in hosts)

    if host == "github.com" or host.endswith(".github.io") or host == "gist.github.com":
        return "github"
    if host in watchlist.YT_HOSTS or host.endswith(".youtube.com"):
        return "youtube"
    if on(MODEL_HOSTS) and not path.startswith(("/spaces", "/docs", "/blog")) or host == "fish.audio" and path.startswith("/m/") \
            or host == "openrouter.ai" and path.startswith("/models") or host == "ollama.com" and path.startswith("/library"):
        return "model"
    if on(PAPER_HOSTS):
        return "paper"
    if on(PACKAGE_HOSTS):
        return "package"
    if host.startswith(("docs.", "developer.", "developers.", "learn.", "api.")) or on({"readthedocs.io", "readthedocs.org", "gitbook.io"}) \
            or re.search(r"/(docs?|documentation|guides?|reference|api-reference|manual|tutorials?)(/|$)", path):
        return "docs"
    if on(SOCIAL_HOSTS):
        return "social"
    if on(ARTICLE_HOSTS) or host.startswith("blog.") or re.search(r"/(blog|posts?|articles?|news)(/|$)", path):
        return "article"
    return "tool"


def _title(m, url, kind, repo):
    text = m["text"]
    if kind == "youtube" and not _meaningful(text):
        name = m["label"] if m["label"] and not TIMESTAMP.match(m["text"] or "x") else ""
        base = name or (f"Video from {m['heading']}" if m["heading"] else "YouTube video")
        return _cap(base, 180)
    title = text if _meaningful(text) else next((x for x in (m["label"], m["parent"], m["heading"]) if _meaningful(x)), "")
    if repo:
        title = repo if not title or repo.lower() in title.lower() else f"{repo} · {title}"
    return _cap(title or watchlist._label(url), 180)


def _describe(m):
    line = m["line"]
    if line.lower() in VAGUE or not re.search(r"[A-Za-z]{3}", re.sub(r"^\w+:", "", line)):
        line = m["heading"] or m["parent"] or line      # "Links: GitHub · Site" says nothing; the heading does
    if m["label"] and line.lower().startswith(m["label"].lower()):
        rest = line[len(m["label"]):].strip(" :.—-")
        line = f"{m['label']}: {rest}" if rest else m["label"]
    if len(line) < 25 and m["parent"] and m["parent"].lower() not in line.lower():
        line = f"{m['parent']}: {line}" if line else m["parent"]
    if m["text"] and TIMESTAMP.match(m["text"]):
        line = f"[{m['text']}] {line}"
    return _cap(line, 300)


def extract(text, source="", date=""):
    """[{url, title, kind, repo, tags, note}], one per distinct link, in first-seen order."""
    links, order = {}, []
    for m in mentions(text):
        url = clean_url(m["url"])
        if not url:
            continue
        key = url_key(url)
        kind = kind_of(url)
        repo = watchlist.repo_of(url) if kind == "github" else None
        desc = _describe(m)
        if key not in links:
            tags = [kind] + (["repo"] if repo else []) + ([source] if source else []) + ([date] if date else []) + ["import"]
            links[key] = {"url": url, "title": _title(m, url, kind, repo), "kind": kind, "repo": repo, "tags": tags,
                          "descriptions": [], "sections": [], "also": []}
            order.append(key)
        item = links[key]
        if desc and desc not in item["descriptions"] and desc != m["heading"]:
            item["descriptions"].append(desc)
        if m["heading"] and m["heading"] not in item["sections"]:
            item["sections"].append(m["heading"])
        full = watchlist._with_scheme(m["url"])
        if full.rstrip("/") != url.rstrip("/") and kind == "github" and len(item["also"]) < 5 and full not in item["also"]:
            item["also"].append(full)       # a deep link into a repo: keep where it pointed
    out = []
    for key in order:
        item = links.pop(key)
        parts = list(item.pop("descriptions"))
        sections, also = item.pop("sections"), item.pop("also")
        if item["repo"]:
            parts.append(f"GitHub repo: {item['repo']}")
        if also:
            parts.append("Also linked: " + " ".join(also))
        if sections:
            parts.append("Section: " + " | ".join(sections[:6]))
        if source or date:
            parts.append(f"From: {source or 'a pasted summary'}" + (f" ({date})" if date else ""))
        item["note"] = _cap("\n".join(parts), MAX_NOTE)
        out.append(item)
    return out


# ---------------- saving ----------------

def fingerprint(text):
    return hashlib.sha256(re.sub(r"\s+", " ", unescape(text)).strip().encode("utf-8")).hexdigest()[:16]


def _existing_keys(c):
    return {url_key(r[0]) for r in c.execute("SELECT url FROM vault_links")}


def _find_page(c, fp):
    row = c.execute("SELECT id FROM notebook_pages WHERE content LIKE ? ORDER BY id LIMIT 1", (f"%fingerprint {fp}%",)).fetchone()
    return row[0] if row else None


def default_source(text):
    for raw in unescape(text).split("\n"):
        h = watchlist.HEADING.match(raw)
        if h and _plain(h.group(2)):
            return _cap(_plain(h.group(2)), 60)
    return "Pasted summary"


def run(c, text, source="", project="", date="", dry_run=False):
    """Import a paste. Returns {added, skipped, total, links, page_id, page_new}. The caller commits."""
    text = str(text or "")
    if not text.strip():
        raise vault.VaultError("Paste the summary first")
    if len(text) > MAX_TEXT:
        raise vault.VaultError(f"That paste is too long (over {MAX_TEXT:,} characters)")
    source = _cap(re.sub(r"\s+", " ", str(source or "")).strip() or default_source(text), 60)
    project = str(project or "General").strip()[:100] or "General"
    date = str(date or datetime.date.today().isoformat())[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise vault.VaultError("Write the date as YYYY-MM-DD")
    found = extract(text, source, date)
    have = _existing_keys(c)
    added, skipped, links = 0, 0, []
    for item in found:
        new = url_key(item["url"]) not in have
        if new and not dry_run:
            try:
                vault.add_link(c, {"url": item["url"], "title": item["title"], "project": project,
                                   "tags": item["tags"], "note": item["note"]})
            except vault.VaultError:
                new = False
        if new:
            added += 1
            have.add(url_key(item["url"]))
        else:
            skipped += 1
        links.append({k: item[k] for k in ("url", "title", "kind", "repo", "tags")} | {"new": new})
    fp = fingerprint(text)
    page_id, page_new = _find_page(c, fp), False
    if page_id is None and not dry_run:
        header = (f"Imported from {source} on {date} · {len(found)} links · fingerprint {fp}\n"
                  f"(Links are in the Resource Vault, tagged \"{_cap(source, 32)}\".)\n\n")
        page_id = vault.save_page(c, {"title": _cap(f"Source: {source} ({date})", 180), "project": project,
                                      "content": header + unescape(text)})
        page_new = True
    return {"added": added, "skipped": skipped, "total": len(found), "links": links, "page_id": page_id,
            "page_new": page_new or (page_id is None and dry_run), "source": source, "date": date, "dry_run": bool(dry_run)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Import every link in a pasted summary into Pi Hub's Resource Vault.")
    ap.add_argument("file", help="a .md or .txt file ('-' reads the paste from standard input)")
    ap.add_argument("--source", default="", help="a short label, e.g. the video or newsletter name (default: the first heading)")
    ap.add_argument("--project", default="General")
    ap.add_argument("--date", default="", help="YYYY-MM-DD (default: today)")
    ap.add_argument("--db", default=str(Path(__file__).parent / "memory.db"), help="the Pi Hub database (default: pi/memory.db)")
    ap.add_argument("--dry-run", action="store_true", help="show what would be added, save nothing")
    a = ap.parse_args(argv)
    text = sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8", errors="replace")
    conn = sqlite3.connect(a.db)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            vault.init(conn)
            out = run(conn, text, a.source, a.project, a.date, dry_run=a.dry_run)
    except vault.VaultError as e:
        print(f"Couldn't import: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    kinds = {}
    for link in out["links"]:
        kinds[link["kind"]] = kinds.get(link["kind"], 0) + 1
    word = "Would add" if a.dry_run else "Added"
    print(f"{word} {out['added']} new links ({out['skipped']} already in the vault) from {out['total']} distinct links.")
    print("Kinds: " + ", ".join(f"{k} {n}" for k, n in sorted(kinds.items(), key=lambda x: -x[1])))
    if not a.dry_run:
        print(f"Notebook page {out['page_id']}: " + ("saved" if out["page_new"] else "already saved"))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
