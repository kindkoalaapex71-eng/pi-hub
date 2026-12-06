# Research Hub - Papers: a reading list for research projects, filled in from OpenAlex.
#
# Paste a DOI, a doi.org link, a PubMed id (PMID:123), an arXiv id or link, or a title. The Pi looks it up in OpenAlex
# (free, no account, no key) and keeps the title, authors, year, journal, abstract, open-access link and citation count.
# Each paper gives an APA citation and a BibTeX entry, and "Use as a source" files it into the project so Study, Ask
# and the rest can cite it.
#
# Retraction watch: once a week (or when you tap Check) every saved paper is looked up again. A paper that became
# retracted raises an alert on the hub. Only the paper's id is ever sent to OpenAlex, never your notes or name.

import asyncio
import re
import time
from urllib.parse import quote

from aiohttp import ClientTimeout, web

API = "https://api.openalex.org"
WEEK = 7 * 86400
FIELDS = "id,doi,ids,title,publication_year,authorships,primary_location,cited_by_count,is_retracted,abstract_inverted_index,open_access,type"


class PaperError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS papers (id INTEGER PRIMARY KEY, project TEXT, openalex TEXT, doi TEXT, title TEXT, "
              "authors TEXT, year INTEGER, venue TEXT, abstract TEXT, url TEXT, oa_url TEXT, cited_by INTEGER, retracted INTEGER, "
              "kind TEXT, added REAL, checked REAL, sourced INTEGER)")
    c.execute("CREATE INDEX IF NOT EXISTS papers_project ON papers (project)")


# ---- pure helpers (tested) ----

def lookup_path(text):
    """What the user typed -> the OpenAlex path to ask, or ("search", words)."""
    t = (text or "").strip()
    if not t:
        raise PaperError("Paste a DOI, PubMed id, arXiv id or a title")
    m = re.search(r"(10\.\d{4,9}/\S+)", t)
    if m:
        doi = m.group(1).rstrip(".,;)]}>")
        return ("work", "/works/doi:" + quote(doi.lower(), safe="/:.()-_;"))
    m = re.match(r"(?i)^(?:pmid:?\s*)(\d{1,9})$", t) or re.search(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d{1,9})", t)
    if m:
        return ("work", "/works/pmid:" + m.group(1))
    m = re.search(r"(?i)(?:arxiv\.org/(?:abs|pdf)/|arxiv:\s*)(\d{4}\.\d{4,5})", t) or re.match(r"^(\d{4}\.\d{4,5})(v\d+)?$", t)
    if m:
        return ("work", "/works/doi:10.48550/arxiv." + m.group(1))
    m = re.search(r"openalex\.org/(W\d+)", t) or re.match(r"^(W\d{4,})$", t)
    if m:
        return ("work", "/works/" + m.group(1))
    return ("search", t[:200])


def abstract_of(inverted):
    """OpenAlex keeps abstracts as {word: [positions]}; put the words back in order."""
    if not isinstance(inverted, dict):
        return ""
    spots = [(p, w) for w, ps in inverted.items() for p in (ps or []) if isinstance(p, int)]
    return " ".join(w for _, w in sorted(spots))[:6000]


def from_work(w):
    authors = [((a.get("author") or {}).get("display_name") or "").strip() for a in (w.get("authorships") or [])]
    loc = w.get("primary_location") or {}
    doi = (w.get("doi") or "").replace("https://doi.org/", "")
    return {"openalex": (w.get("id") or "").rsplit("/", 1)[-1], "doi": doi, "title": (w.get("title") or "").strip(),
            "authors": [a for a in authors if a][:40], "year": w.get("publication_year"),
            "venue": ((loc.get("source") or {}).get("display_name") or ""), "abstract": abstract_of(w.get("abstract_inverted_index")),
            "url": ("https://doi.org/" + doi) if doi else (loc.get("landing_page_url") or w.get("id") or ""),
            "oa_url": ((w.get("open_access") or {}).get("oa_url") or ""), "cited_by": int(w.get("cited_by_count") or 0),
            "retracted": bool(w.get("is_retracted")), "kind": w.get("type") or ""}


def _apa_name(full):
    parts = full.split()
    if len(parts) < 2:
        return full
    return parts[-1] + ", " + " ".join(p[0] + "." for p in parts[:-1] if p)


def apa(p):
    names = [_apa_name(a) for a in p["authors"]]
    if len(names) > 20:
        who = ", ".join(names[:19]) + ", ... " + names[-1]
    elif len(names) > 1:
        who = ", ".join(names[:-1]) + ", & " + names[-1]
    else:
        who = names[0] if names else ""
    year = f"({p['year']})" if p.get("year") else "(n.d.)"
    bits = [f"{who} {year}." if who else f"{year}.", (p["title"] or "").rstrip(".") + "."]
    if p.get("venue"):
        bits.append(f"*{p['venue']}*.")
    if p.get("doi"):
        bits.append("https://doi.org/" + p["doi"])
    elif p.get("url"):
        bits.append(p["url"])
    return " ".join(bits)


def bibtex(p):
    first = (p["authors"][0].split()[-1] if p["authors"] else "paper")
    key = re.sub(r"[^A-Za-z0-9]", "", first).lower() + str(p.get("year") or "") + re.sub(r"[^a-z]", "", (p["title"] or "x").split()[0].lower())
    esc = lambda s: str(s).replace("{", "").replace("}", "")  # noqa: E731
    fields = [("title", "{" + esc(p["title"]) + "}"), ("author", " and ".join(esc(a) for a in p["authors"])), ("year", p.get("year") or ""),
              ("journal", esc(p.get("venue") or "")), ("doi", p.get("doi") or ""), ("url", p.get("url") or "")]
    body = ",\n".join(f"  {k} = {{{v}}}" if k != "title" else f"  {k} = {{{v}}}" for k, v in fields if v)
    return f"@article{{{key},\n{body}\n}}"


def row_out(r):
    p = dict(r)
    import json
    p["authors"] = json.loads(p["authors"] or "[]")
    p["retracted"] = bool(p["retracted"])
    p["sourced"] = bool(p["sourced"])
    p["apa"] = apa(p)
    p["bibtex"] = bibtex(p)
    return p


def source_text(p):
    """What 'Use as a source' files into the project (kind 'source'), so cited answers can quote it."""
    lines = [f"Paper: {p['title']}", "Citation (APA): " + apa(p)]
    if p.get("retracted"):
        lines.append("WARNING: this paper has been RETRACTED. Don't rely on its findings.")
    if p.get("abstract"):
        lines.append("Abstract: " + p["abstract"])
    if p.get("oa_url"):
        lines.append("Free full text: " + p["oa_url"])
    return "\n".join(lines)


# ---- talking to OpenAlex ----

async def _get(app, path, params=None):
    try:
        async with app["http"].get(API + path, params=params, timeout=ClientTimeout(total=20),
                                   headers={"User-Agent": "pi-hub-papers/1.0"}) as r:
            if r.status == 404:
                raise PaperError("OpenAlex doesn't know that one. Check the id, or paste the title instead")
            if r.status != 200:
                raise PaperError(f"OpenAlex answered {r.status}. Try again in a minute")
            return await r.json(content_type=None)
    except (asyncio.TimeoutError, OSError) as e:
        raise PaperError("Couldn't reach OpenAlex (is the Pi online?)") from e


async def find(app, text):
    """-> list of candidate papers (one for an id, up to 5 for a title search)."""
    how, what = lookup_path(text)
    if how == "work":
        return [from_work(await _get(app, what, {"select": FIELDS}))]
    data = await _get(app, "/works", {"search": what, "per-page": "5", "select": FIELDS})
    return [from_work(w) for w in (data.get("results") or [])]


def save(c, project, p, now=None):
    import json
    project = (project or "General").strip() or "General"
    have = c.execute("SELECT id FROM papers WHERE project = ? AND openalex = ?", (project, p["openalex"])).fetchone()
    if have:
        return have["id"], False
    c.execute("INSERT OR IGNORE INTO projects (name) VALUES (?)", (project,))
    pid = c.execute("INSERT INTO papers (project, openalex, doi, title, authors, year, venue, abstract, url, oa_url, cited_by, retracted, kind, added, checked, sourced) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)",
                    (project, p["openalex"], p["doi"], p["title"], json.dumps(p["authors"]), p["year"], p["venue"], p["abstract"], p["url"],
                     p["oa_url"], p["cited_by"], int(p["retracted"]), p["kind"], now or time.time(), now or time.time())).lastrowid
    return pid, True


def retraction_alert(p):
    return {"key": f"paper-retracted-{p['openalex']}-{p['project']}", "kind": "paper-retracted", "level": "warn",
            "title": f"Retracted: {p['title'][:120]}", "body": f"A paper saved in {p['project']} has been retracted. Check anything that cites it.",
            "act": {}}


async def recheck(app, db, raise_alert, force=False, now=None):
    """Look every paper up again (weekly unless forced). -> how many were checked and which became retracted."""
    now = now or time.time()
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM papers WHERE ? OR checked IS NULL OR checked < ?", (int(force), now - WEEK))]
    newly, checked = [], 0
    for r in rows[:200]:
        try:
            w = from_work(await _get(app, "/works/" + r["openalex"], {"select": FIELDS}))
        except PaperError:
            continue
        checked += 1
        with db() as c:
            c.execute("UPDATE papers SET cited_by = ?, retracted = ?, checked = ? WHERE id = ?", (w["cited_by"], int(w["retracted"]), now, r["id"]))
            if w["retracted"] and not r["retracted"]:
                r.update(retracted=True)
                newly.append(r["title"])
                raise_alert(c, retraction_alert(r), src="papers")
        await asyncio.sleep(0.2)                        # be gentle with a free service
    return {"checked": checked, "retracted": newly}


def setup(app, db, add_note, raise_alert):
    async def api_list(request):
        project = request.query.get("project")
        with db() as c:
            sql, args = "SELECT * FROM papers", []
            if project:
                sql, args = sql + " WHERE project = ?", [project]
            return web.json_response({"papers": [row_out(r) for r in c.execute(sql + " ORDER BY id DESC", args)]})

    async def api_find(request):
        b = await request.json()
        try:
            return web.json_response({"found": await find(request.app, b.get("query"))})
        except PaperError as e:
            return web.json_response({"error": str(e)}, status=400)

    async def api_add(request):
        b = await request.json()
        p = b.get("paper")
        try:
            if not isinstance(p, dict) or not p.get("openalex"):
                found = await find(request.app, b.get("query"))
                if not found:
                    raise PaperError("Nothing matched. Try the DOI")
                p = found[0]
            else:
                p = from_work(await _get(request.app, "/works/" + re.sub(r"[^A-Za-z0-9]", "", p["openalex"]), {"select": FIELDS}))
        except PaperError as e:
            return web.json_response({"error": str(e)}, status=400)
        with db() as c:
            pid, new = save(c, b.get("project"), p)
            out = row_out(c.execute("SELECT * FROM papers WHERE id = ?", (pid,)).fetchone())
        return web.json_response({"paper": out, "new": new})

    async def api_source(request):
        with db() as c:
            r = c.execute("SELECT * FROM papers WHERE id = ?", (int(request.match_info["id"]),)).fetchone()
            if not r:
                return web.json_response({"error": "That paper is gone"}, status=404)
            p = row_out(r)
            c.execute("UPDATE papers SET sourced = 1 WHERE id = ?", (p["id"],))
        add_note(p["project"], "source", source_text(p))
        return web.json_response({"ok": True})

    async def api_delete(request):
        with db() as c:
            c.execute("DELETE FROM papers WHERE id = ?", (int(request.match_info["id"]),))   # kept in the recycle bin
        return web.json_response({"ok": True})

    async def api_check(request):
        return web.json_response(await recheck(request.app, db, raise_alert, force=True))

    async def weekly(app_):
        while True:
            await asyncio.sleep(3600)
            try:
                await recheck(app_, db, raise_alert)
            except Exception:  # noqa: BLE001  (offline: try next hour)
                pass

    async def start(app_):
        app_["papers_task"] = asyncio.create_task(weekly(app_))

    async def stop(app_):
        t = app_.get("papers_task")
        if t:
            t.cancel()

    app.on_startup.append(start)
    app.on_cleanup.append(stop)
    app.add_routes([web.get("/api/papers", api_list), web.post("/api/papers/find", api_find), web.post("/api/papers/add", api_add),
                    web.post("/api/papers/{id}/source", api_source), web.post("/api/papers/{id}/delete", api_delete),
                    web.post("/api/papers/check", api_check)])
