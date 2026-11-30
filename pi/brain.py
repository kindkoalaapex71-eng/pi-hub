# Research Hub - the second brain that lives on the Pi.
#
# Everything here is stored on the Pi (memory.db + the brain/ folder of markdown
# files). The heavy thinking - briefs, research notebooks, spotting disagreements,
# reading photos, sorting the inbox, carrying out spoken requests - is done by
# "the Organizer": a small model running on this Pi itself in llama.cpp's
# llama-server (llm_url, OpenAI-style API, tool calling on). No PC, no cloud.
# If the model is still loading or busy, jobs wait in a queue and run later.
# Nothing is lost and nothing is sent anywhere outside.

import base64
import json
import re
import time
from pathlib import Path

from aiohttp import ClientTimeout

PROJECT_KINDS = ("general", "research", "school")
MEMBER_KINDS = ("tab", "agent", "person", "brain")
BRAIN_TARGETS = ("cli:claude", "cli:codex", "cli:gemini")   # subscription brains on the PC (hub/brains.py)
NOTEBOOK_SECTIONS = ("finding", "question", "source", "conflict")
JOB_MAX_TRIES = 8


class BrainError(Exception):
    pass


# ---------------- schema ----------------

def columns(c, table):
    return {r[1] for r in c.execute(f"PRAGMA table_info({table})")}


def init_brain(c):
    if "kind" not in columns(c, "projects"):
        c.execute("ALTER TABLE projects ADD COLUMN kind TEXT DEFAULT 'general'")
    if "relay_id" not in columns(c, "filed_replies"):
        c.execute("ALTER TABLE filed_replies ADD COLUMN relay_id TEXT")
    c.execute("""CREATE TABLE IF NOT EXISTS members (
        id INTEGER PRIMARY KEY, project TEXT, name TEXT, kind TEXT, target TEXT, role TEXT, orders TEXT, created REAL)""")
    c.execute("CREATE TABLE IF NOT EXISTS playbooks (id INTEGER PRIMARY KEY, project TEXT, name TEXT, steps TEXT, created REAL)")
    c.execute("""CREATE TABLE IF NOT EXISTS runs (
        id INTEGER PRIMARY KEY, playbook_id INTEGER, project TEXT, step INTEGER, status TEXT,
        source TEXT, question TEXT, created REAL, updated REAL)""")
    if "pending_id" not in columns(c, "runs"):
        c.execute("ALTER TABLE runs ADD COLUMN pending_id TEXT")
    c.execute("""CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER PRIMARY KEY, kind TEXT, project TEXT, payload TEXT, status TEXT, tries INTEGER DEFAULT 0,
        error TEXT, result TEXT, created REAL, finished REAL, next_try REAL DEFAULT 0)""")
    c.execute("CREATE TABLE IF NOT EXISTS docs (project TEXT, kind TEXT, text TEXT, updated REAL, PRIMARY KEY (project, kind))")
    c.execute("CREATE TABLE IF NOT EXISTS notebook (id INTEGER PRIMARY KEY, project TEXT, section TEXT, text TEXT, source TEXT, created REAL)")
    c.execute("""CREATE TABLE IF NOT EXISTS flags (
        id INTEGER PRIMARY KEY, project TEXT, relay_id TEXT, conflicts TEXT, created REAL, resolved INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS inbox (
        id INTEGER PRIMARY KEY, kind TEXT, title TEXT, text TEXT, file TEXT, suggested TEXT, status TEXT,
        ext_id TEXT UNIQUE, created REAL)""")


# ---------------- small helpers ----------------

def safe_name(name):
    return re.sub(r"[^\w\- ]+", "_", name).strip() or "General"


def project_kind(c, project):
    r = c.execute("SELECT kind FROM projects WHERE name = ?", (project,)).fetchone()
    return (r["kind"] if r else None) or "general"


def queue_job(c, kind, project="", payload=None):
    """Add a job unless the same one is already waiting."""
    payload = json.dumps(payload or {}, sort_keys=True)
    if c.execute("SELECT 1 FROM jobs WHERE kind=? AND project=? AND payload=? AND status='pending'",
                 (kind, project, payload)).fetchone():
        return None
    return c.execute("INSERT INTO jobs (kind, project, payload, status, created) VALUES (?,?,?,'pending',?)",
                     (kind, project, payload, time.time())).lastrowid


def after_new_material(c, project):
    """Something new landed in a project: refresh its brief, and its notebook if it keeps one."""
    queue_job(c, "brief", project)
    if project_kind(c, project) in ("research", "school"):
        queue_job(c, "notebook", project)


# ---------------- team ----------------

def check_member(m):
    kind = m.get("kind", "tab")
    if kind not in MEMBER_KINDS:
        raise BrainError("A member is a chat tab, a subscription brain, an agent, or a person")
    if not (m.get("name") or "").strip():
        raise BrainError("Give the member a name")
    if kind == "tab" and "/" not in (m.get("target") or ""):
        raise BrainError("Pick which chat tab this member is")
    if kind == "brain" and m.get("target") not in BRAIN_TARGETS:
        raise BrainError("Pick which subscription brain this member is")
    return kind


def member_rows(c, project):
    return [dict(r) for r in c.execute("SELECT * FROM members WHERE project = ? ORDER BY id", (project,))]


def get_members(c, ids):
    ids = [int(i) for i in ids]
    rows = {r["id"]: dict(r) for r in c.execute(
        f"SELECT * FROM members WHERE id IN ({','.join('?' * len(ids))})", ids)} if ids else {}
    missing = [i for i in ids if i not in rows]
    if missing:
        raise BrainError(f"No member with id {missing[0]}")
    return [rows[i] for i in ids]


def split_members(members, extra=""):
    """Turn chosen members into hub targets with their standing orders on top, plus agent jobs."""
    tabs, prefixes, agents = [], {}, []
    for m in members:
        orders = "\n\n".join(x for x in ((m.get("orders") or "").strip(), (extra or "").strip()) if x)
        if m["kind"] == "tab":
            if m["target"] not in tabs:
                tabs.append(m["target"])
            prefixes[m["target"]] = "\n\n".join(x for x in (prefixes.get(m["target"], ""), (m.get("orders") or "").strip()) if x)
        elif m["kind"] == "agent":
            agents.append({"member": m["id"], "name": m["name"], "orders": orders})
    return tabs, prefixes, agents


# ---------------- playbooks ----------------

def check_steps(c, project, steps):
    if not isinstance(steps, list) or not steps:
        raise BrainError("A playbook needs at least one step")
    ids = {r["id"] for r in c.execute("SELECT id FROM members WHERE project = ?", (project,))}
    clean = []
    for i, st in enumerate(steps, 1):
        mids = [int(x) for x in st.get("members", [])]
        if not mids:
            raise BrainError(f"Step {i} needs at least one member")
        if any(x not in ids for x in mids):
            raise BrainError(f"Step {i} uses a member that isn't on this project's team")
        clean.append({"members": mids, "instruction": (st.get("instruction") or "").strip()})
    return clean


def describe_step(c, step):
    names = [m["name"] for m in get_members(c, step["members"])]
    return " + ".join(names) + (f": {step['instruction'][:60]}" if step["instruction"] else "")


# ---------------- notebook and readable brain ----------------

def notebook_markdown(c, project):
    rows = [dict(r) for r in c.execute("SELECT * FROM notebook WHERE project = ? ORDER BY id", (project,))]
    titles = {"finding": "Key findings", "question": "Open questions", "conflict": "Disagreements to check", "source": "Sources"}
    out = [f"# {project} - research notebook", ""]
    for sec in ("finding", "question", "conflict", "source"):
        items = [r for r in rows if r["section"] == sec]
        if not items:
            continue
        out += [f"## {titles[sec]}", ""]
        out += [f"- {r['text']}" + (f" _(from {r['source']})_" if r["source"] else "") for r in items]
        out.append("")
    if len(out) == 2:
        out.append("_Nothing yet. It fills in as replies and notes land in this project._")
    return "\n".join(out)


def export_project(c, project, brain_dir):
    """Write the project out as plain markdown (opens in Obsidian or any editor)."""
    folder = Path(brain_dir) / safe_name(project)
    (folder / "notes").mkdir(parents=True, exist_ok=True)
    brief = c.execute("SELECT text FROM docs WHERE project=? AND kind='brief'", (project,)).fetchone()
    (folder / "brief.md").write_text(f"# {project} - brief\n\n" + (brief["text"] if brief else "_No brief yet._") + "\n", encoding="utf-8")
    if project_kind(c, project) in ("research", "school"):
        (folder / "notebook.md").write_text(notebook_markdown(c, project) + "\n", encoding="utf-8")
    team = ["# Team", ""] + [f"- **{m['name']}** ({m['kind']}{', ' + m['target'] if m['kind'] == 'tab' else ''}) - {m['role'] or 'no role'}"
                             + (f"\n  - Orders: {m['orders']}" if m["orders"] else "") for m in member_rows(c, project)]
    (folder / "team.md").write_text("\n".join(team) + "\n", encoding="utf-8")
    for n in c.execute("SELECT * FROM notes WHERE project = ?", (project,)):
        day = time.strftime("%Y-%m-%d", time.localtime(n["created"]))
        f = folder / "notes" / f"{day}-{n['id']}-{n['kind']}.md"
        if not f.exists():
            f.write_text(f"---\nproject: {project}\nkind: {n['kind']}\ncreated: {day}\n---\n\n{n['text']}\n", encoding="utf-8")


# ---------------- the Organizer (llama-server on this Pi) ----------------

async def llm_chat(app, cfg, messages, tools=None, json_mode=False, timeout=600, max_tokens=None):
    """One chat turn with the local model. Returns the reply message (may hold tool_calls), or None if it's unreachable."""
    body = {"messages": messages, "temperature": 0.2, "stream": False}
    if tools:
        body["tools"] = tools
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if max_tokens:
        body["max_tokens"] = max_tokens
    try:
        async with app["http"].post(cfg["llm_url"].rstrip("/") + "/v1/chat/completions", json=body,
                                    timeout=ClientTimeout(total=timeout)) as r:
            if r.status != 200:
                return None
            return (await r.json())["choices"][0]["message"]
    except Exception:
        return None


def parse_json(text):
    """Small models sometimes wrap JSON in ``` fences or add a sentence; take the object out."""
    text = (text or "").strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    candidates = [fenced.group(1).strip()] if fenced else []
    candidates.append(text)
    for opener, closer in (("{", "}"), ("[", "]")):       # the widest {...} or [...] in the reply
        i, j = text.find(opener), text.rfind(closer)
        if 0 <= i < j:
            candidates.append(text[i:j + 1])
    for cand in candidates:
        try:
            out = json.loads(cand)
        except Exception:
            continue
        if isinstance(out, list):                          # a bare list: keep it, callers know which list they asked for
            return {"_list": out}
        if isinstance(out, dict):
            return out
    return None


async def organizer(app, cfg, system, user, as_json=False, images=None, timeout=600):
    """Ask the local model once. Returns text (or a dict with as_json), or None if it can't answer right now."""
    content = user
    if images:
        content = [{"type": "text", "text": user}] + [
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img}"}} for img in images]
    msg = await llm_chat(app, cfg, [{"role": "system", "content": system}, {"role": "user", "content": content}],
                         json_mode=as_json, timeout=timeout)
    if msg is None:
        return None
    text = (msg.get("content") or "").strip()
    return parse_json(text) if as_json else text


def recent_notes(c, project, since=0, limit=12):
    return [dict(r) for r in c.execute(
        "SELECT * FROM notes WHERE project = ? AND created > ? AND kind NOT IN ('brief') ORDER BY created DESC LIMIT ?",
        (project, since, limit))][::-1]


def note_block(notes, size=1500):
    return "\n\n".join(f"[{n['kind']} #{n['id']}] {n['text'][:size]}" for n in notes)


async def job_brief(app, cfg, c, job):
    p = job["project"]
    old = c.execute("SELECT text FROM docs WHERE project=? AND kind='brief'", (p,)).fetchone()
    notes = recent_notes(c, p)
    if not notes:
        return "nothing to summarise"
    text = await organizer(app, cfg,
        "You keep a one-page status brief for a project. Use only the notes given. Markdown with these headings: "
        "Goal, Where it stands, Latest findings, Next steps, Open problems. Under 250 words. Don't invent facts.",
        f"Project: {p}\n\nPrevious brief:\n{old['text'] if old else '(none yet)'}\n\nLatest notes:\n{note_block(notes)}")
    if text is None:
        return None
    c.execute("INSERT OR REPLACE INTO docs VALUES (?, 'brief', ?, ?)", (p, text, time.time()))
    return "brief updated"


async def job_notebook(app, cfg, c, job):
    p = job["project"]
    last = c.execute("SELECT updated FROM docs WHERE project=? AND kind='notebook'", (p,)).fetchone()
    notes = recent_notes(c, p, since=last["updated"] if last else 0, limit=8)
    notes = [n for n in notes if n["kind"] in ("reply", "note", "photo", "email", "voice", "agent")]
    if not notes:
        return "nothing new"
    out = await organizer(app, cfg,
        "You maintain a research notebook. From the new material, pull out what is worth keeping. Reply with JSON only: "
        '{"findings":[{"text":"one clear finding","source":"who or what said it"}],'
        '"questions":["open question still unanswered"],"sources":["paper, site or citation mentioned"]}. '
        "Short items. Only what the material actually says. Empty lists are fine.",
        f"Project: {p}\n\nNew material:\n{note_block(notes, 2500)}", as_json=True)
    if not isinstance(out, dict):
        return None
    have = {r["text"].lower() for r in c.execute("SELECT text FROM notebook WHERE project = ?", (p,))}
    added = 0
    now = time.time()

    junk = {"", "unknown", "unclear", "n/a", "none", "null", "not specified", "source"}
    left_out = []

    def add(section, text, source=""):
        nonlocal added
        text = str(text or "").strip()
        source = "" if str(source or "").strip().lower() in junk else str(source).strip()
        if text.lower() in junk:
            return
        import secretish                                  # a finding that looks like a password, key, card or SSN isn't kept
        if secretish.why_secret(text) or secretish.why_secret(source):
            left_out.append(text)
            return
        if text and text.lower() not in have:
            have.add(text.lower())
            c.execute("INSERT INTO notebook (project, section, text, source, created) VALUES (?,?,?,?,?)", (p, section, text[:600], str(source or "")[:120], now))
            added += 1

    for f in out.get("findings") or []:
        if isinstance(f, dict):
            add("finding", f.get("text"), f.get("source"))
        else:
            add("finding", f)
    for q in out.get("questions") or []:
        add("question", q)
    for s in out.get("sources") or []:
        add("source", s)
    c.execute("INSERT OR REPLACE INTO docs VALUES (?, 'notebook', '', ?)", (p, max(n["created"] for n in notes)))
    return f"{added} new notebook items" + (f", {len(left_out)} left out because they looked like a password, key or card number" if left_out else "")


async def job_compare(app, cfg, c, job):
    pay = json.loads(job["payload"])
    notes = get_notes(c, pay["notes"])
    if len(notes) < 2:
        return "not enough replies"
    out = await organizer(app, cfg,
        "Several AI assistants answered the same request. Find real disagreements: claims that can't both be true, "
        "different numbers, opposite recommendations. Ignore differences in style or level of detail. Reply with JSON only: "
        '{"conflicts":[{"point":"what they disagree about","sides":["who says what","who says what"]}]}. '
        "Use an empty list if they agree.",
        note_block(notes, 3000), as_json=True)
    if not isinstance(out, dict):
        return None
    conflicts = [x for x in (out.get("conflicts") or []) if isinstance(x, dict) and x.get("point")]
    if not conflicts:
        return "they agree"
    c.execute("INSERT INTO flags (project, relay_id, conflicts, created) VALUES (?,?,?,?)",
              (job["project"], pay.get("relay_id", ""), json.dumps(conflicts), time.time()))
    for x in conflicts:
        sides = "; ".join(str(s) for s in x.get("sides") or [])
        c.execute("INSERT INTO notebook (project, section, text, source, created) VALUES (?,?,?,?,?)",
                  (job["project"], "conflict", f"{x['point']}: {sides}"[:600], "disagreement check", time.time()))
    return f"{len(conflicts)} disagreements flagged"


async def job_agent(app, cfg, c, job):
    """A team member played by the Organizer: its standing orders, applied to the text it was sent."""
    pay = json.loads(job["payload"])
    text = await organizer(app, cfg, pay["orders"] or "Organise this clearly and point out anything important.", pay["text"][:12000])
    if text is None:
        return None
    nid = c.execute("INSERT INTO notes (project, kind, text, created) VALUES (?,?,?,?)",
                    (job["project"], "agent", f"[{pay['name']} (Organizer)]\n{text}", time.time())).lastrowid
    after_new_material(c, job["project"])
    return f"saved as note {nid}"


async def job_vision(app, cfg, c, job):
    pay = json.loads(job["payload"])
    item = c.execute("SELECT * FROM inbox WHERE id = ?", (pay["inbox"],)).fetchone()
    if not item:
        return "inbox item gone"
    if not cfg.get("llm_vision"):
        reader = app.get("photo_words") if hasattr(app, "get") else None
        if reader:                                # the Pi reads the words itself (photoread.py), so the photo can still be sorted
            try:
                got = await reader(Path(item["file"]))
            except Exception:
                got = None
            if got and got["text"].strip():
                c.execute("UPDATE inbox SET text = ? WHERE id = ?", ("Words read on the Pi:\n" + got["text"], item["id"]))
                queue_job(c, "classify", "", {"inbox": item["id"]})
                return "photo words read on the Pi"
        c.execute("UPDATE inbox SET text = ? WHERE id = ? AND (text IS NULL OR text = '')",
                  ("(Photo reading is off, so add a caption yourself. Turn it on in Connectors > Local brain.)", item["id"]))
        return "photo reading off"
    data = base64.b64encode(Path(item["file"]).read_bytes()).decode()
    text = await organizer(app, cfg,
        "Read this photo for a student's notes. Copy any written or printed text exactly, then describe diagrams, "
        "tables or equations in words. Plain text, no preamble.", "What's in this photo?", images=[data])
    if text is None:
        return None
    c.execute("UPDATE inbox SET text = ? WHERE id = ?", (text, item["id"]))
    queue_job(c, "classify", "", {"inbox": item["id"]})
    return "photo read"


async def job_classify(app, cfg, c, job):
    pay = json.loads(job["payload"])
    item = c.execute("SELECT * FROM inbox WHERE id = ?", (pay["inbox"],)).fetchone()
    if not item or item["status"] != "new":
        return "already handled"
    projects = [dict(r) for r in c.execute("SELECT name, kind FROM projects ORDER BY name")]
    if not projects:
        return "no projects"
    out = await organizer(app, cfg,
        "Pick the project this item belongs to. Reply with JSON only: "
        '{"project":"<exact name from the list, or empty if none fits>","title":"<short title, under 8 words>"}',
        f"Projects: {json.dumps(projects)}\n\nItem ({item['kind']}): {(item['title'] or '')}\n{(item['text'] or '')[:3000]}", as_json=True)
    if not isinstance(out, dict):
        return None
    names = {p["name"] for p in projects}
    guess = out.get("project") if out.get("project") in names else ""
    c.execute("UPDATE inbox SET suggested = ?, title = COALESCE(NULLIF(title, ''), ?) WHERE id = ?",
              (guess, str(out.get("title") or "")[:120], item["id"]))
    return f"suggested {guess or 'nothing'}"


JOBS = {"brief": job_brief, "notebook": job_notebook, "compare": job_compare, "agent": job_agent,
        "vision": job_vision, "classify": job_classify}


def get_notes(c, ids):
    ids = [int(i) for i in ids]
    if not ids:
        return []
    return [dict(r) for r in c.execute(f"SELECT * FROM notes WHERE id IN ({','.join('?' * len(ids))}) ORDER BY id", ids)]


async def run_one_job(app, cfg, db, brain_dir):
    """Run the oldest job that is due. Returns True if one ran (whether it worked or must wait)."""
    with db() as c:
        job = c.execute("SELECT * FROM jobs WHERE status='pending' AND next_try <= ? ORDER BY id LIMIT 1", (time.time(),)).fetchone()
        job = dict(job) if job else None
    if not job:
        return False
    with db() as c:
        try:
            result = await JOBS[job["kind"]](app, cfg, c, job)
        except Exception as e:  # a bug or a bad file: record it, don't retry forever
            c.execute("UPDATE jobs SET status='failed', error=?, finished=? WHERE id=?", (f"{type(e).__name__}: {e}"[:300], time.time(), job["id"]))
            return True
        if result is None:  # the Organizer wasn't reachable: try again later, waiting longer each time
            tries = job["tries"] + 1
            status = "failed" if tries >= JOB_MAX_TRIES else "pending"
            c.execute("UPDATE jobs SET tries=?, status=?, error=?, next_try=? WHERE id=?",
                      (tries, status, "The local brain model didn't answer (still loading or busy)", time.time() + min(900, 30 * 2 ** tries), job["id"]))
            return True
        c.execute("UPDATE jobs SET status='done', result=?, finished=?, error=NULL WHERE id=?", (str(result)[:300], time.time(), job["id"]))
        if job["project"]:
            export_project(c, job["project"], brain_dir)
    return True
