# Research Hub - extras: the repo library (a growing Word doc of GitHub repos), goals for a research project
# (a goal broken into questions your AI team answers one at a time), and competitions your work could fit.
#
# Nothing here runs by itself. A repo is added when you paste it; a goal's steps start when you press Run on each;
# competitions are a fixed list of real programs matched to your projects by the words in your own notes.
# No dates are stored for competitions, because they change every year: the hub sends you to the official page.

import html
import json
import re
import time
import zipfile
from pathlib import Path


class ExtraError(ValueError):
    pass


def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS repo_library (id INTEGER PRIMARY KEY, full_name TEXT UNIQUE, url TEXT, about TEXT DEFAULT '', stars INTEGER DEFAULT 0,
                 language TEXT DEFAULT '', topics TEXT DEFAULT '', why TEXT DEFAULT '', ideas TEXT DEFAULT '', added REAL)""")
    c.execute("CREATE TABLE IF NOT EXISTS goals (id INTEGER PRIMARY KEY, project TEXT, goal TEXT, steps TEXT, status TEXT DEFAULT 'active', created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS comp_tracked (key TEXT PRIMARY KEY, project TEXT, note TEXT DEFAULT '', added REAL)")


# ---------------- repo library ----------------

REPO_RE = re.compile(r"^(?:https?://(?:www\.)?github\.com/)?([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100}?)(?:\.git)?(?:[/#?].*)?$")


def repo_name(text):
    m = REPO_RE.match(str(text or "").strip())
    if not m:
        raise ExtraError("Paste a GitHub link, or type it as owner/name")
    return f"{m.group(1)}/{m.group(2)}"


def repos(c):
    return [dict(r) for r in c.execute("SELECT * FROM repo_library ORDER BY added DESC")]


def repo_add(c, name, meta):
    name = repo_name(name)
    if c.execute("SELECT 1 FROM repo_library WHERE lower(full_name) = lower(?)", (name,)).fetchone():
        raise ExtraError("That repo is already in your library")
    meta = meta or {}
    return c.execute("INSERT INTO repo_library (full_name, url, about, stars, language, topics, added) VALUES (?,?,?,?,?,?,?)",
                     (meta.get("full_name") or name, meta.get("html_url") or f"https://github.com/{name}", (meta.get("description") or "")[:400], int(meta.get("stargazers_count") or 0),
                      meta.get("language") or "", ", ".join((meta.get("topics") or [])[:8]), time.time())).lastrowid


def repo_note(c, rid, why=None, ideas=None):
    if why is not None:
        c.execute("UPDATE repo_library SET why = ? WHERE id = ?", (str(why)[:1200], int(rid)))
    if ideas is not None:
        c.execute("UPDATE repo_library SET ideas = ? WHERE id = ?", (str(ideas)[:4000], int(rid)))


def repo_markdown(c):
    out = ["# Repo library", "", f"{len(repos(c))} repos. Kept by Pi Hub; add one on the touchscreen.", ""]
    for r in repos(c):
        out += [f"## {r['full_name']}", "", r["url"], ""]
        if r["about"]:
            out += [r["about"], ""]
        facts = ", ".join(x for x in (r["language"], f"{r['stars']:,} stars" if r["stars"] else "", r["topics"]) if x)
        if facts:
            out += [facts, ""]
        if r["why"]:
            out += ["What I'd use it for: " + r["why"], ""]
        if r["ideas"]:
            out += ["Ideas to try:", r["ideas"], ""]
    return "\n".join(out)


def docx_bytes(markdown, path=None):
    """A plain Word file from simple markdown (# and ## headings, paragraphs). Opens in Word and Google Docs."""
    def para(text, style=None):
        props = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
        return f'<w:p>{props}<w:r><w:t xml:space="preserve">{html.escape(text, quote=False)}</w:t></w:r></w:p>'
    body = []
    for line in markdown.splitlines():
        if line.startswith("## "):
            body.append(para(line[3:], "Heading2"))
        elif line.startswith("# "):
            body.append(para(line[2:], "Heading1"))
        elif line.strip():
            body.append(para(line))
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                               '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                               '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
                       'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
                                        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
        "word/styles.xml": f'<?xml version="1.0" encoding="UTF-8"?><w:styles {ns}><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:pPr><w:spacing w:after="120"/></w:pPr><w:rPr><w:sz w:val="22"/></w:rPr></w:style>'
                           '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:before="240" w:after="160"/></w:pPr><w:rPr><w:b/><w:sz w:val="36"/></w:rPr></w:style>'
                           '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:before="240" w:after="80"/></w:pPr><w:rPr><w:b/><w:sz w:val="28"/></w:rPr></w:style></w:styles>',
        "word/document.xml": f'<?xml version="1.0" encoding="UTF-8"?><w:document {ns}><w:body>{"".join(body)}<w:sectPr/></w:body></w:document>',
    }
    import io
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name, text)
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(buf.getvalue())
    return buf.getvalue()


def repo_export(c, folder):
    """Keep the Word doc and a markdown twin next to your other notes. -> the .docx path"""
    md = repo_markdown(c)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "Repo library.md").write_text(md + "\n", encoding="utf-8")
    docx_bytes(md, folder / "Repo library.docx")
    return folder / "Repo library.docx"


# ---------------- goals ----------------

def _steps(raw):
    try:
        return [s for s in json.loads(raw or "[]") if isinstance(s, dict) and s.get("q")]
    except ValueError:
        return []


def goal_row(c, r):
    d = dict(r)
    steps = _steps(d.pop("steps"))
    for s in steps:                                # a step is done when a research answer to that exact question finished
        f = c.execute("SELECT id, status FROM flows WHERE project = ? AND question = ? ORDER BY id DESC LIMIT 1", (d["project"], s["q"])).fetchone()
        s["flow"], s["state"] = (f["id"], {"done": "done", "running": "running", "review": "waiting", "failed": "failed"}.get(f["status"], "started")) if f else (None, "todo")
    d["steps"] = steps
    d["next"] = next((i for i, s in enumerate(steps) if s["state"] != "done"), None)
    d["done"] = bool(steps) and d["next"] is None
    return d


def goals(c, project=None):
    q, args = "SELECT * FROM goals WHERE status = 'active'", []
    if project:
        q += " AND project = ?"; args.append(project)
    return [goal_row(c, r) for r in c.execute(q + " ORDER BY id DESC", args)]


def clean_steps(steps):
    out = []
    for s in steps or []:
        q = " ".join(str(s.get("q") if isinstance(s, dict) else s or "").split())[:400]
        if q and q not in [x["q"] for x in out]:
            out.append({"q": q})
    return out[:8]


def goal_save(c, project, goal, steps, gid=None):
    goal = " ".join(str(goal or "").split())[:300]
    if not goal:
        raise ExtraError("Say what the goal is first")
    if not c.execute("SELECT 1 FROM projects WHERE name = ?", (project,)).fetchone():
        raise ExtraError("Pick a project for this goal")
    steps = clean_steps(steps)
    if gid:
        c.execute("UPDATE goals SET goal = ?, steps = ? WHERE id = ?", (goal, json.dumps(steps), int(gid)))
        return int(gid)
    return c.execute("INSERT INTO goals (project, goal, steps, created) VALUES (?,?,?,?)", (project, goal, json.dumps(steps), time.time())).lastrowid


def plan_prompt(goal, notes):
    return ("Break this research goal into 3 to 5 questions that can each be answered by reading and reasoning, in the order they should be answered. "
            "Each question must stand on its own and be one sentence. Reply with only a JSON list of strings.\n\nGoal: " + goal + ("\n\nWhat the project's notes say so far:\n" + notes[:5000] if notes else ""))


def plan_parse(text):
    m = re.search(r"\[.*\]", str(text or ""), re.S)
    try:
        return clean_steps(json.loads(m.group(0))) if m else []
    except ValueError:
        return []


# ---------------- competitions ----------------
# Real programs. No dates here on purpose: check the official page each year.

COMPETITIONS = [
    {"key": "ncsef", "name": "NC Science and Engineering Fair", "url": "https://ncsciencefair.org", "tags": ("any",), "who": "NC students, through your regional fair",
     "wants": "A finished research project with a display and an abstract. It is the road to ISEF from North Carolina."},
    {"key": "isef", "name": "Regeneron ISEF", "url": "https://www.societyforscience.org/isef/", "tags": ("any",), "who": "Grades 9 to 12, by winning a place at an affiliated fair",
     "wants": "The same project, plus the ISEF forms (research plan, approvals) done before you start experiments."},
    {"key": "jshs", "name": "Junior Science and Humanities Symposium", "url": "https://jshs.org", "tags": ("any",), "who": "Grades 9 to 12, through a regional symposium",
     "wants": "A written research paper and a short talk in front of judges."},
    {"key": "sts", "name": "Regeneron Science Talent Search", "url": "https://www.societyforscience.org/regeneron-sts/", "tags": ("any",), "who": "High school seniors only",
     "wants": "One individual research report plus essays and recommendations. Worth planning for now, entering in senior year."},
    {"key": "conrad", "name": "Conrad Challenge", "url": "https://www.conradchallenge.org", "tags": ("device", "health", "software", "environment"), "who": "Teams of 2 to 5, ages 13 to 18",
     "wants": "An invention or service that solves a real problem, with a business plan."},
    {"key": "davidson", "name": "Davidson Fellows", "url": "https://www.davidsongifted.org/gifted-programs/fellows-scholarship/", "tags": ("any",), "who": "Age 18 or under",
     "wants": "One significant piece of work, judged at a near-professional level. Scholarships."},
    {"key": "biogeneius", "name": "BioGENEius Challenge", "url": "https://www.biotechinstitute.org", "tags": ("bio", "health"), "who": "High school students",
     "wants": "Original biotechnology research."},
    {"key": "genius", "name": "GENIUS Olympiad", "url": "https://www.geniusolympiad.org", "tags": ("environment",), "who": "High school students, worldwide",
     "wants": "A project with an environmental focus."},
    {"key": "think", "name": "MIT THINK Scholars", "url": "https://think.mit.edu", "tags": ("device", "software", "bio"), "who": "US high school students",
     "wants": "A proposal for a project you have not finished yet. Good for an idea that needs a little funding and a mentor."},
    {"key": "cac", "name": "Congressional App Challenge", "url": "https://www.congressionalappchallenge.us", "tags": ("software",), "who": "Middle and high school students, by congressional district",
     "wants": "An app you built, with a short demo video."},
    {"key": "exploravision", "name": "ExploraVision", "url": "https://www.exploravision.org", "tags": ("device", "health"), "who": "Teams of 2 to 4 with a teacher",
     "wants": "A vision of a technology 10 or more years out, built on real science."},
    {"key": "hosa", "name": "HOSA competitive events", "url": "https://hosa.org", "tags": ("health",), "who": "HOSA members, through your chapter",
     "wants": "Health science events: tests, skills and presentations."},
]
WORDS = {"bio": ("gene", "protein", "cell", "bcl", "protease", "virus", "expression", "rna", "tumour", "tumor", "molecul"),
         "health": ("patient", "clinical", "asthma", "cough", "atrial", "disease", "symptom", "seizure", "health", "drug", "cancer"),
         "device": ("sensor", "wearable", "hardware", "esp32", "raspberry", "microphone", "prototype", "pcb", "device"),
         "software": ("model", "neural", "algorithm", "app", "software", "machine learning", "benchmark", "code"),
         "environment": ("pollut", "water", "toxic", "environment", "ecolog", "planaria", "quinone", "climate")}


def project_tags(c, project):
    text = " ".join(r["text"][:3000].lower() for r in c.execute("SELECT text FROM notes WHERE project = ? ORDER BY id DESC LIMIT 40", (project,)))
    hits = {tag: sum(text.count(w) for w in words) for tag, words in WORDS.items()}
    return {t: n for t, n in hits.items() if n >= 3}


def competitions(c):
    """Each competition with the research projects it could fit, and why (the words found in that project's notes)."""
    projects = {r["name"]: project_tags(c, r["name"]) for r in c.execute("SELECT name FROM projects WHERE kind = 'research' ORDER BY name")}
    tracked = {r["key"]: dict(r) for r in c.execute("SELECT * FROM comp_tracked")}
    out = []
    for comp in COMPETITIONS:
        fits = []
        for name, tags in projects.items():
            if not tags:
                continue
            shared = [t for t in comp["tags"] if t in tags]
            if "any" in comp["tags"] or shared:
                fits.append({"project": name, "because": ", ".join(shared or sorted(tags, key=tags.get, reverse=True)[:2])})
        out.append({**{k: v for k, v in comp.items() if k != "tags"}, "fits": fits[:8], "tracked": tracked.get(comp["key"])})
    return out


def track(c, key, project="", note="", on=True):
    if key not in {x["key"] for x in COMPETITIONS}:
        raise ExtraError("That competition isn't on the list")
    if on:
        c.execute("INSERT OR REPLACE INTO comp_tracked (key, project, note, added) VALUES (?,?,?,?)", (key, str(project)[:120], str(note)[:300], time.time()))
    else:
        c.execute("DELETE FROM comp_tracked WHERE key = ?", (key,))
