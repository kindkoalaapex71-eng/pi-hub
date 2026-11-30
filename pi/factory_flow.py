# Pi Hub - Factory flow: the parts of a ticket's life between "written" and "merged" that aren't the basic conveyor.
# pi/factory.py calls in here at a few fixed points; everything else about these features lives in this file.
#
#   loop       "Keep going until checks pass": a ticket may take up to N build rounds (default 3, never more than 5).
#              Every failed round's check output goes back to the builder; after the last round it's "needs you".
#   after #N   a linked ticket waits in line until its parent is merged, then starts from the latest code.
#   catch up   when a ticket is merged, every other ready ticket in that repo is brought up to date with the new code
#              and its checks run again before Merge is offered. If it clashes, its branch is thrown away and it is
#              rebuilt from the latest code, with the clashing files named. Merge's first tap does the same check.
#   routing    failed checks, review notes, line comments and clashes go back to whoever owns the files: in a crew,
#              only the parts whose files are named are rewritten (by the member who wrote them), then the integrator.
#   locks      one holder per ticket part at a time, with a timeout (factory_lock_minutes, default 40). A builder on
#              the PC that's still running after that is stopped and the ticket waits for you; a chat tab or brain
#              that's stuck is released and the next crew member stands in.
#   comments   Hari taps a line in the diff and writes a comment; several are sent back together in one round.
#              The reviewer can leave line comments too, but they wait for Hari's approve or reject. Rejected ones
#              are remembered per repo and the reviewer is told not to raise them again (and repeats are dropped).
#   spec first an AI writes a short spec (user story, "Done looks like", edge cases; or for a bug: repro, root cause,
#              fix, regression test). Hari edits or approves it. Then a task list, which Hari approves as one build
#              (the tasks become crew parts when the crew has files for them) or as linked sub-tickets. After the
#              build the reviewer compares the result with the spec and lists gaps; gaps go back like review notes.
#              "Idea check" stops after the first step with a verdict: build / don't / need info.

import asyncio
import json
import re
import time

from aiohttp import web

import factory as F

LOOP_DEFAULT, LOOP_CAP = 3, 5
LOCK_MINUTES = 40                           # under the PC's 45-minute hard stop for a builder run
KINDS = {"feature": "Spec first", "bug": "Bug fix", "idea": "Idea check"}
VERDICTS = {"build": "Build it", "dont": "Don't build it", "need_info": "Need more info"}
SPEC_STATES = ("speccing", "spec_check", "planning", "plan_check")
WRITERS = ["cli:claude", "cli:gemini", "cli:codex"]
COLS = (("loop_rounds", "INTEGER NOT NULL DEFAULT 0"), ("after_id", "INTEGER NOT NULL DEFAULT 0"), ("parent_id", "INTEGER NOT NULL DEFAULT 0"),
        ("spec_kind", "TEXT NOT NULL DEFAULT ''"), ("spec", "TEXT NOT NULL DEFAULT ''"), ("tasks", "TEXT NOT NULL DEFAULT '[]'"),
        ("gaps", "TEXT NOT NULL DEFAULT '[]'"), ("outcome", "TEXT NOT NULL DEFAULT ''"), ("spec_note", "TEXT NOT NULL DEFAULT ''"),
        ("loop_marks", "TEXT NOT NULL DEFAULT '[]'"))       # pi/loopguard.py: which check failed how, round by round


def init(c):
    have = {r[1] for r in c.execute("PRAGMA table_info(factory_tickets)")}
    for col, decl in COLS:
        if col not in have:
            c.execute(f"ALTER TABLE factory_tickets ADD COLUMN {col} {decl}")
    c.execute("CREATE TABLE IF NOT EXISTS factory_comments (id INTEGER PRIMARY KEY, ticket INTEGER NOT NULL, repo TEXT NOT NULL, file TEXT NOT NULL DEFAULT '',"
              " line INTEGER NOT NULL DEFAULT 0, hunk TEXT NOT NULL DEFAULT '', body TEXT NOT NULL, author TEXT NOT NULL, who TEXT NOT NULL DEFAULT '',"
              " status TEXT NOT NULL, created REAL NOT NULL)")
    c.execute("CREATE INDEX IF NOT EXISTS factory_comments_ticket ON factory_comments(ticket, id)")
    c.execute("CREATE TABLE IF NOT EXISTS factory_rejected (id INTEGER PRIMARY KEY, repo TEXT NOT NULL, file TEXT NOT NULL DEFAULT '', body TEXT NOT NULL, created REAL NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS factory_locks (ticket INTEGER NOT NULL, part TEXT NOT NULL, holder TEXT NOT NULL, taken REAL NOT NULL, expires REAL NOT NULL,"
              " PRIMARY KEY (ticket, part))")


def public(d):
    """Extra fields for a ticket's JSON (d is factory.public's dict)."""
    d["spec"] = json.loads(d.get("spec") or "{}") if d.get("spec") else {}
    d["tasks"], d["gaps"] = json.loads(d.get("tasks") or "[]"), json.loads(d.get("gaps") or "[]")
    d["max_rounds"] = cap(d)
    d["kind_words"] = KINDS.get(d.get("spec_kind") or "", "")
    return d


# ---------------- loop until checks pass ----------------

def loop_value(v):
    """0 (off) or the number of build rounds allowed: on/True means the default, and nothing goes past the hard cap."""
    if v in (True, "on", "true", "yes"):
        return LOOP_DEFAULT
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        raise F.FactoryError("Rounds must be a number")
    return max(0, min(n, LOOP_CAP)) if n > 0 else 0


def cap(t):
    """How many build rounds this ticket may take before it's yours."""
    try:
        n = int(t["loop_rounds"] or 0)
    except (KeyError, IndexError):
        n = 0
    return min(n, LOOP_CAP) if n > 0 else F.MAX_ROUNDS


# ---------------- writing a ticket: rounds, "after #N", spec first ----------------

def ticket_number(v):
    m = re.fullmatch(r"\s*#?\s*(\d{1,9})\s*", str(v or ""))
    if str(v or "").strip() and not m:
        raise F.FactoryError('"After" takes a ticket number, like #12')
    return int(m.group(1)) if m else 0


def on_add(c, tid, b):
    """The extra options on a new ticket. Runs in the same transaction as the insert, so a bad option undoes it."""
    t = F.row(c, tid)
    loop, after, kind = loop_value(b.get("loop")), ticket_number(b.get("after")), str(b.get("spec") or "").strip()
    if kind and kind not in KINDS:
        raise F.FactoryError("Spec first can be a feature spec, a bug fix or an idea check")
    if after:
        p = c.execute("SELECT id, repo, state, title FROM factory_tickets WHERE id=?", (after,)).fetchone()
        if not p or p["id"] == tid:
            raise F.FactoryError(f"There's no ticket #{after} to wait for")
        if p["repo"] != t["repo"]:
            raise F.FactoryError(f"#{after} is in {p['repo']}; a ticket can only wait for one in the same repo")
        if p["state"] == "thrown":
            raise F.FactoryError(f"#{after} was thrown away")
    c.execute("UPDATE factory_tickets SET loop_rounds=?, after_id=?, spec_kind=? WHERE id=?", (loop, after if after and p["state"] != "merged" else 0, kind, tid))
    bits = []
    if loop:
        bits.append(f"It keeps going until the checks pass, up to {loop} rounds.")
    if after:
        bits.append(f"It waits for #{after} to be merged, then starts from the latest code." if p["state"] != "merged" else f"#{after} is already merged.")
    if kind:
        c.execute("UPDATE factory_tickets SET state='speccing', why='' WHERE id=?", (tid,))
        bits.append({"feature": "Spec first: an AI writes a short spec for you to check before anything is built.",
                     "bug": "Bug fix: an AI writes the repro, root cause, fix and regression test for you to check first.",
                     "idea": "Idea check: an AI says build it, don't, or what it needs to know. Nothing is built."}[kind])
    if bits:
        F.record(c, tid, "options", " ".join(bits))


def waiting(c, r):
    """True while a linked ticket's parent isn't merged yet (and says so on the ticket)."""
    if not r["after_id"]:
        return False
    p = c.execute("SELECT id, title, state FROM factory_tickets WHERE id=?", (r["after_id"],)).fetchone()
    if p and p["state"] == "merged":
        c.execute("UPDATE factory_tickets SET after_id=0, why='' WHERE id=?", (r["id"],))
        F.record(c, r["id"], "linked", f"#{p['id']} is merged, so this one starts now, from the latest code.")
        return False
    if not p or p["state"] in ("thrown", "split"):
        F.setstate(c, r["id"], "needs_you", f"#{r['after_id']} " + ("was split into sub-tickets" if p and p["state"] == "split" else "was thrown away") + ", so this one won't start on its own",
                   after_id=0)
        F.record(c, r["id"], "needs_you", f"It was waiting for #{r['after_id']}, which won't be merged. Tap Try again to start it anyway, or throw it away.")
        return True
    why = f"Waiting for #{p['id']} {p['title']} to be merged"
    c.execute("UPDATE factory_tickets SET why=? WHERE id=? AND why!=?", (why, r["id"], why))
    return True


def retry_state(t):
    """Where Try again puts a ticket: a spec ticket that never got past its spec or plan goes back to that step."""
    if t["spec_kind"] and not t["branch"]:
        if not t["spec"] or t["state"] in ("speccing", "spec_check") or t["spec_kind"] == "idea":
            return "speccing"
        if not json.loads(t["tasks"] or "[]"):
            return "planning"
    return "queued"


# ---------------- locks: one holder per part, with a timeout ----------------

def lock_seconds(app):
    return float(app["cfg"].get("factory_lock_minutes", LOCK_MINUTES)) * 60


def take(c, tid, part, holder, seconds):
    now = time.time()
    r = c.execute("SELECT holder, expires FROM factory_locks WHERE ticket=? AND part=?", (tid, part)).fetchone()
    if r and r["holder"] != holder and r["expires"] > now:
        raise F.FactoryError(f"{part} of #{tid} is already being worked on by {r['holder']}; two builders never work on the same part")
    c.execute("INSERT OR REPLACE INTO factory_locks (ticket, part, holder, taken, expires) VALUES (?,?,?,?,?)", (tid, part, holder, now, now + seconds))


def release(c, tid, part=None):
    c.execute("DELETE FROM factory_locks WHERE ticket=?" + (" AND part=?" if part else ""), (tid, part) if part else (tid,))


async def sweep(app):
    """Builders on the PC that held their lock too long: stop them and hand the ticket to Hari."""
    import factory_crew as C
    now = time.time()
    with app["db"]() as c:
        stale = [dict(r) for r in c.execute("SELECT l.ticket, l.part, l.holder, l.taken, t.state, t.run_id FROM factory_locks l JOIN factory_tickets t ON t.id=l.ticket"
                                            " WHERE l.expires < ? AND l.holder LIKE 'agent:%'", (now,))]
    for s in stale:
        if s["run_id"]:
            try:
                await F.pc(app, "POST", f"/api/code/runs/{s['run_id']}/stop", {})
            except Exception:
                pass
        task = app.get("factory_task_of", {}).get(s["ticket"])
        if task and not task.done():
            task.cancel()
        mins = max(1, round((now - s["taken"]) / 60))
        with app["db"]() as c:
            release(c, s["ticket"])
            if s["state"] == "building":
                F.setstate(c, s["ticket"], "needs_you", f"The builder was stuck for {mins} min, so it was released", run_id="")
                F.record(c, s["ticket"], "needs_you", f"{C.label(s['holder'])} held {s['part']} for {mins} min without finishing. "
                         "It was stopped and released, so nothing else is working on it. Try again, or throw it away.")


async def ask_locked(app, t, part, wanted, pool, prompt, tabs):
    """factory_crew.ask_any with a lock on this part and a timeout: if the member is stuck, it's released and the next one stands in."""
    import factory_crew as C
    secs, pool, tried = lock_seconds(app), list(pool), []
    i = pool.index(wanted) if wanted in pool else -1
    left = [wanted] + [m for m in pool[i + 1:] + pool[:max(i, 0)] if m != wanted]      # the same order ask_any uses
    while left:
        who = left[0]
        with app["db"]() as c:
            take(c, t["id"], part, who, secs)
        try:
            text, by, note = await asyncio.wait_for(C.ask_any(app, who, left, prompt, tabs), secs)
            if tried:
                note = "; ".join(filter(None, [f"{C.label(by)} stood in after {' and '.join(tried)}", note]))
            return text, by, note
        except asyncio.TimeoutError:
            tried.append(f"{C.label(who)} was stuck for {round(secs / 60, 1)} min")
            with app["db"]() as c:
                F.record(c, t["id"], "released", f"{part}: {C.label(who)} was stuck for {round(secs / 60, 1)} min, so it was released." + (" The next crew member stands in." if len(left) > 1 else ""))
            left = left[1:]
        finally:
            with app["db"]() as c:
                release(c, t["id"], part)
    raise F.FactoryError(f"No one in the crew finished {part}: " + "; ".join(tried))


# ---------------- routing: send work back to whoever owns the files ----------------

def files_named(text, known):
    """The files from `known` that a check's output, a note or a comment names (by path, or by file name if that's unique)."""
    text = str(text or "").replace("\\", "/")
    out, names = [], {}
    for f in known:
        names.setdefault(f.rsplit("/", 1)[-1], []).append(f)
    for f in known:
        base = f.rsplit("/", 1)[-1]
        if re.search(r"(?<![\w.-])" + re.escape(f) + r"(?![\w-])", text) or \
           (len(names[base]) == 1 and re.search(r"(?<![\w.-])" + re.escape(base) + r"(?![\w-])", text)):
            out.append(f)
    return out


def route(c, tid, notes, files=()):
    """Mark the crew parts that own the files named in `notes` (or `files`) for a rewrite. Says on the trail who gets it."""
    import factory_crew as C
    t = F.row(c, tid)
    parts = json.loads(t["parts"] or "[]")
    real = [p for p in parts if p.get("title") != "Integration" and p.get("files")]
    if t["mode"] != "crew" or not real:
        return []
    known = sorted({f for p in real for f in p["files"]})
    hit = set(files_named("\n".join(map(str, notes)), known)) | (set(files) & set(known))
    owners = []
    for i, p in enumerate(parts):
        if p in real and hit & set(p["files"]):
            p["status"], p["redo"] = "redo", sorted(hit & set(p["files"]))
            owners.append(f"Part {i + 1} {p['title']} ({C.label(p.get('by') or p.get('who'))}, owns {', '.join(p['redo'])})")
    c.execute("UPDATE factory_tickets SET parts=? WHERE id=?", (json.dumps(parts), tid))
    F.record(c, tid, "routed", ("Sent to " + "; ".join(owners) + ", then the integrator.") if owners
             else "No part owns the files it names, so the integrator takes it.")
    return owners


# ---------------- catching up with the latest code, and clashes ----------------

async def rebuild(app, t, files, why):
    """The branch clashes with the latest code: throw the branch away and build again from the latest code, with the clash named."""
    if t["branch"]:
        try:
            await F.pc(app, "POST", F.where(t) + "discard", F.ident(t))
        except Exception:
            pass
    note = why + (" The files that clashed: " + ", ".join(files) + "." if files else "") + " This is a fresh copy of the latest code: do the ticket again on top of it."
    with app["db"]() as c:
        parts = json.loads(t["parts"] or "[]")
        for p in parts:
            p.pop("status", None)
        parts = [p for p in parts if p.get("title") != "Integration"]
        F.setstate(c, t["id"], "queued", "Rebuilding on the latest code", round=0, run_id="", checks="[]", verdict="", recheck=0, branch="", base_sha="",
                   notes=json.dumps([note]), parts=json.dumps(parts))
        F.record(c, t["id"], "rebuild", note)
        if parts and files:
            route(c, t["id"], [], files)


async def catch_up(app, t, because=""):
    """Bring a built ticket up to date with its repo. Returns 'current', 'rechecking' or 'rebuilding'."""
    r = await F.pc(app, "POST", F.where(t) + "refresh", F.ident(t), timeout=180)
    if not r.get("stale"):
        return "current"
    if r.get("conflict"):
        await rebuild(app, t, r.get("files") or [], f"It clashes with the latest code on {t['base_branch'] or 'the repo'}{because}.")
        return "rebuilding"
    with app["db"]() as c:
        F.setstate(c, t["id"], "checking", "", base_sha=r["base_sha"], checks="[]", recheck=1)
        F.record(c, t["id"], "caught_up", f"The repo moved on{because}. This branch was brought up to date with it (no clashes) and its checks run again before you merge.")
    return "rechecking"


async def refresh_others(app, merged):
    """After a merge, every other ready ticket in the repo catches up before Merge is offered again."""
    with app["db"]() as c:
        others = c.execute("SELECT * FROM factory_tickets WHERE repo=? AND id!=? AND state='ready' AND archived IS NULL ORDER BY id", (merged["repo"], merged["id"])).fetchall()
    for o in others:
        try:
            await catch_up(app, o, f" (#{merged['id']} was merged)")
        except Exception as e:
            with app["db"]() as c:
                F.record(c, o["id"], "check", f"Couldn't bring it up to date after #{merged['id']} was merged: {str(e)[:200]}. Run its checks again before merging.")


async def gate(app, t):
    """Merge's first tap: only offer Merge when the branch is built on the latest code."""
    state = await catch_up(app, t, " since this was checked")
    if state == "rechecking":
        raise F.FactoryError("The repo moved on since this was checked. It's been brought up to date and its checks are running again; Merge comes back when they pass.")
    if state == "rebuilding":
        raise F.FactoryError("It clashes with the latest code, so it's being rebuilt on top of it. Merge comes back when it's ready again.")


# ---------------- line comments ----------------

def norm(text):
    return set(re.findall(r"[a-z0-9]+", str(text or "").lower())) - {"the", "a", "an", "to", "of", "and", "is", "it", "this", "that", "in", "on", "be", "should"}


def similar(a, b):
    x, y = norm(a), norm(b)
    return bool(x and y) and len(x & y) / len(x | y) >= 0.6


def rejected(c, repo, limit=15):
    return [dict(r) for r in c.execute("SELECT file, body FROM factory_rejected WHERE repo=? ORDER BY id DESC LIMIT ?", (repo, limit))]


def was_rejected(c, repo, file, body):
    return any((not r["file"] or not file or r["file"] == file) and similar(r["body"], body) for r in rejected(c, repo, 200))


def comments(c, tid):
    return [dict(r) for r in c.execute("SELECT id, file, line, hunk, body, author, who, status, created FROM factory_comments WHERE ticket=? ORDER BY id", (tid,))]


def add_comment(c, tid, file, line, body, hunk="", author="you", who="", status="draft"):
    t = F.row(c, tid)
    body = str(body or "").strip()[:2000]
    if not body:
        raise F.FactoryError("Write the comment first")
    try:
        line = max(0, int(line or 0))
    except (TypeError, ValueError):
        line = 0
    file = str(file or "").strip().replace("\\", "/")[:300]
    return c.execute("INSERT INTO factory_comments (ticket, repo, file, line, hunk, body, author, who, status, created) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (tid, t["repo"], file, line, str(hunk or "")[:1500], body, author, who, status, time.time())).lastrowid


def act_on_comment(c, cid, action, body=None):
    r = c.execute("SELECT * FROM factory_comments WHERE id=?", (cid,)).fetchone()
    if not r:
        raise F.FactoryError("No such comment")
    if r["status"] == "sent":
        raise F.FactoryError("That comment was already sent to the builder")
    if action == "delete":
        if r["author"] != "you":
            raise F.FactoryError("Reject the reviewer's comment instead; that way it isn't raised again")
        c.execute("DELETE FROM factory_comments WHERE id=?", (cid,))
    elif action == "edit":
        if not str(body or "").strip():
            raise F.FactoryError("Write the comment first")
        c.execute("UPDATE factory_comments SET body=? WHERE id=?", (str(body).strip()[:2000], cid))
    elif action in ("approve", "reject"):
        if r["author"] != "reviewer":
            raise F.FactoryError("Only the reviewer's comments wait for approval")
        c.execute("UPDATE factory_comments SET status=? WHERE id=?", ("approved" if action == "approve" else "rejected", cid))
        if action == "reject":
            c.execute("INSERT INTO factory_rejected (repo, file, body, created) VALUES (?,?,?,?)", (r["repo"], r["file"], r["body"], time.time()))
            F.record(c, r["ticket"], "comment", f"You rejected a reviewer comment on {r['file'] or 'the change'}. The reviewer won't raise it again in {r['repo']}.")
    else:
        raise F.FactoryError("Approve, reject, edit or delete")
    return comments(c, r["ticket"])


def comment_note(r):
    where = f"{r['file']}" + (f" line {r['line']}" if r["line"] else "") if r["file"] else "General"
    return f"{where}: {r['body']}" + (f"\n  (at: {r['hunk'][:300].strip()})" if r["hunk"] else "")


def send_comments(c, tid):
    """Hari's drafts plus the reviewer comments he approved go back to the builder together, as one new round."""
    t = F.row(c, tid)
    if t["state"] not in ("ready", "needs_you", "failed") or not t["branch"]:
        raise F.FactoryError("Comments can be sent once it's built and waiting: ready, needs you, or failed")
    rows = [r for r in comments(c, tid) if (r["author"] == "you" and r["status"] == "draft") or (r["author"] == "reviewer" and r["status"] == "approved")]
    if not rows:
        raise F.FactoryError("There are no comments to send. Tap a line in the diff to write one, or approve the reviewer's.")
    notes = ["Comments on your change, from the person who owns this repo (fix every one):"] + [comment_note(r) for r in rows]
    c.execute(f"UPDATE factory_comments SET status='sent' WHERE id IN ({','.join('?' * len(rows))})", [r["id"] for r in rows])
    F.setstate(c, tid, "building", "", round=t["round"] + 1, run_id="", checks="[]", verdict="", recheck=0, notes=json.dumps(notes))
    F.record(c, tid, "sent_back", f"You sent {len(rows)} comment(s) back to the builder (round {t['round'] + 1}).")
    route(c, tid, notes, [r["file"] for r in rows if r["file"]])
    return len(rows)


# ---------------- the reviewer: line comments, spec gaps, and what it was told not to repeat ----------------

def review_extra(c, t):
    """Lines added to the reviewer's prompt."""
    lines = ['You may also add line comments for specific places in the diff: "comments": [{"file": "path", "line": 12, "text": "..."}].',
             "They go to the repo owner for approval, so keep them few and specific."]
    old = rejected(c, t["repo"])
    if old:
        lines += ["The repo owner already rejected these comments. Don't raise them, or anything like them, again:"] + [f"- {r['file'] + ': ' if r['file'] else ''}{r['body'][:200]}" for r in old]
    spec = json.loads(t["spec"] or "{}") if t["spec"] else {}
    if spec:
        lines += ["", "This ticket has an approved spec. Compare the result with every point of it and list each point that isn't met in \"gaps\" "
                  '(an empty list means it converged): "gaps": ["..."].', spec_text(t["spec_kind"], spec)]
        if t["spec_kind"] == "bug":
            lines += ['Also say whether the fix is proven: "outcome": "verified" (the regression test shows it), "partial", or "failed".']
        tasks = json.loads(t["tasks"] or "[]")
        if tasks:
            lines += ["The approved task list:"] + [f"- {x['title']}: {x.get('done', '')}" for x in tasks]
    return lines


def after_review(c, t, text, v, who):
    """Store the reviewer's line comments (minus ones Hari rejected before) and fold spec gaps into the verdict."""
    import brain
    obj = brain.parse_json(text) if text else None
    obj = obj if isinstance(obj, dict) else {}
    kept = dropped = 0
    for x in (obj.get("comments") or [])[:20] if isinstance(obj.get("comments"), list) else []:
        if not isinstance(x, dict) or not str(x.get("text") or "").strip():
            continue
        if was_rejected(c, t["repo"], str(x.get("file") or ""), x["text"]):
            dropped += 1
            continue
        add_comment(c, t["id"], x.get("file"), x.get("line"), x["text"], author="reviewer", who=who, status="pending")
        kept += 1
    if kept or dropped:
        F.record(c, t["id"], "comment", f"{who} left {kept} line comment(s) for you to approve or reject" + (f"; {dropped} you'd rejected before were dropped" if dropped else "") + ".")
    if not t["spec"]:
        return v
    gaps = [str(g)[:400] for g in (obj.get("gaps") or []) if str(g).strip()][:12] if isinstance(obj.get("gaps"), list) else []
    outcome = str(obj.get("outcome") or "").lower() if t["spec_kind"] == "bug" else ""
    outcome = outcome if outcome in ("verified", "partial", "failed") else ""
    c.execute("UPDATE factory_tickets SET gaps=?, outcome=? WHERE id=?", (json.dumps(gaps), outcome, t["id"]))
    if gaps:
        F.record(c, t["id"], "converge", f"Not converged yet: {len(gaps)} gap(s) against the spec." + (f" Fix: {outcome}." if outcome else ""))
        return {"verdict": "changes", "notes": v["notes"] + [f"Spec gap: {g}" for g in gaps]}
    if v["verdict"] == "pass":
        F.record(c, t["id"], "converge", "Converged: every point of the spec is met." + (f" Fix: {outcome}." if outcome else ""))
    return v


# ---------------- spec first ----------------

SPEC_SHAPES = {
    "feature": ('{"story": "As a ..., I want ..., so that ...", "done": ["a checkable point", ...], "edge_cases": ["...", ...]}',
                "3 to 8 done points and 2 to 6 edge cases. Don't invent requirements the ticket doesn't imply; put open questions in edge_cases as \"Question: ...\"."),
    "bug": ('{"repro": "the steps that show the bug", "root_cause": "your best reading of why (say if unsure)", "fix": "what will change",'
            ' "regression_test": "the test that fails before the fix and passes after", "done": ["a checkable point", ...]}',
            "Keep each part short and concrete."),
    "idea": ('{"verdict": "build" or "dont" or "need_info", "why": "two or three sentences", "questions": ["what you need to know", ...],'
             ' "story": "if build: As a ..., I want ...", "done": ["if build: a checkable point", ...]}',
             "Be honest: \"dont\" is a fine answer when the cost is bigger than the value or it duplicates something."),
}
SPEC_FIELDS = {"feature": ("story", "done", "edge_cases"), "bug": ("repro", "root_cause", "fix", "regression_test", "done"),
               "idea": ("verdict", "why", "questions", "story", "done")}
FIELD_WORDS = {"story": "User story", "done": "Done looks like", "edge_cases": "Edge cases", "repro": "Repro", "root_cause": "Root cause", "fix": "Fix",
               "regression_test": "Regression test", "verdict": "Verdict", "why": "Why", "questions": "Questions"}


def spec_prompt(t):
    kind = t["spec_kind"]
    shape, rule = SPEC_SHAPES[kind]
    first = {"feature": "Write a short spec for this ticket before anyone builds it.",
             "bug": "This ticket is a bug. Write the bug-fix plan before anyone touches the code.",
             "idea": "This ticket is an idea. Assess it: should it be built?"}[kind]
    lines = [f"You are the spec writer in a software factory. {first}", "", f"Repo: {t['repo']}", f"Ticket #{t['id']}: {t['title']}", "", "What the owner wrote:", t["done_looks"]]
    if t["spec"]:
        lines += ["", "Your last version:", t["spec"]]
    if t["spec_note"]:
        lines += ["", "The owner's notes on it (follow them):", t["spec_note"]]
    lines += ["", "Reply with JSON only: " + shape, rule]
    return "\n".join(lines)


def clean_spec(kind, obj):
    """The spec in its shape, or a FactoryError saying what's missing."""
    if not isinstance(obj, dict):
        raise F.FactoryError("it wasn't the JSON asked for")
    out = {}
    for k in SPEC_FIELDS[kind]:
        v = obj.get(k)
        if isinstance(v, list) or k in ("done", "edge_cases", "questions"):
            v = [str(x).strip()[:400] for x in (v if isinstance(v, list) else str(v or "").splitlines()) if str(x).strip().lstrip("-• ").strip()][:12]
            v = [x.lstrip("-• ").strip() for x in v]
        else:
            v = str(v or "").strip()[:1500]
        out[k] = v
    if kind == "idea":
        out["verdict"] = out["verdict"].lower().replace("'", "").replace(" ", "_").replace("don_t", "dont")
        if out["verdict"] not in VERDICTS:
            raise F.FactoryError("the verdict must be build, dont or need_info")
    need = {"feature": ("story", "done"), "bug": ("repro", "fix", "regression_test"), "idea": ("verdict", "why")}[kind]
    missing = [FIELD_WORDS[k] for k in need if not out.get(k)]
    if missing:
        raise F.FactoryError("it left out " + ", ".join(missing))
    return out


def spec_text(kind, spec):
    out = []
    for k in SPEC_FIELDS.get(kind, ()):
        v = spec.get(k)
        if not v:
            continue
        if k == "verdict":
            v = VERDICTS.get(v, v)
        out.append(f"{FIELD_WORDS[k]}:" + ("\n" + "\n".join(f"- {x}" for x in v) if isinstance(v, list) else f" {v}"))
    return "\n".join(out)


def plan_prompt(t):
    spec = json.loads(t["spec"] or "{}")
    lines = ["You are the planner in a software factory. Turn this approved spec into a short task list, in build order.", "",
             f"Repo: {t['repo']}", f"Ticket #{t['id']}: {t['title']}", "", spec_text(t["spec_kind"], spec)]
    if t["spec_note"]:
        lines += ["", "The owner's notes (follow them):", t["spec_note"]]
    lines += ["", "1 to 6 tasks, each small enough to build and review on its own. List the files each task will change if you can tell (paths from the repo root); "
              "a file belongs to one task only.", 'Reply with JSON only: {"tasks": [{"title": "...", "done": "how to tell it is done", "files": ["path"]}]}']
    return "\n".join(lines)


def clean_tasks(obj):
    import factory_crew as C
    items = obj.get("tasks") if isinstance(obj, dict) else obj
    if not isinstance(items, list) or not items:
        raise F.FactoryError("there was no task list")
    out, owner = [], {}
    for i, x in enumerate(items[:6]):
        if isinstance(x, str):
            x = {"title": x}
        if not isinstance(x, dict) or not str(x.get("title") or "").strip():
            raise F.FactoryError(f"task {i + 1} has no title")
        files = []
        for f in x.get("files") if isinstance(x.get("files"), list) else []:
            try:
                p = C.clean_path(f)
            except F.FactoryError:
                continue
            if p not in owner:
                owner[p] = i
                files.append(p)
        out.append({"title": " ".join(str(x["title"]).split())[:140], "done": str(x.get("done") or "").strip()[:600], "files": files})
    return out


async def writer_ask(app, t, prompt):
    """The spec writer and planner: the crew's planner if there is one, else Claude, Gemini, Codex (whoever's in)."""
    import factory_crew as C
    crew = json.loads(t["crew"] or "{}")
    pool = ([crew["planner"]] if crew.get("planner") else []) + [w for w in WRITERS if w != crew.get("planner")]
    return await C.ask_any(app, pool[0], pool, prompt, await C.open_tabs(app) if any(p.startswith("tab:") for p in pool) else set())


async def step_speccing(app, t):
    import brain
    why = ""
    for attempt in (1, 2):
        text, by, note = await writer_ask(app, t, spec_prompt(t) + (f"\n\nYour last reply was refused: {why}. Fix that." if why else ""))
        try:
            spec = clean_spec(t["spec_kind"], brain.parse_json(text))
        except F.FactoryError as e:
            why = str(e)
            continue
        import factory_crew as C
        with app["db"]() as c:
            if F.row(c, t["id"])["state"] != "speccing":     # thrown away or stopped meanwhile
                return
            if t["spec_kind"] == "idea":
                F.setstate(c, t["id"], "spec_check", f"Verdict: {VERDICTS[spec['verdict']]}. Read it and decide", spec=json.dumps(spec), outcome=spec["verdict"], spec_note="")
                F.record(c, t["id"], "spec", f"{C.label(by)} assessed the idea{' (' + note + ')' if note else ''}: {VERDICTS[spec['verdict']]}. {spec['why'][:300]}")
            else:
                F.setstate(c, t["id"], "spec_check", "The spec is ready: edit it or approve it", spec=json.dumps(spec), spec_note="")
                F.record(c, t["id"], "spec", f"{C.label(by)} wrote the {'bug-fix plan' if t['spec_kind'] == 'bug' else 'spec'}{' (' + note + ')' if note else ''}. It waits for you to edit or approve it.")
        return
    with app["db"]() as c:
        F.setstate(c, t["id"], "needs_you", f"The spec writer's answer couldn't be used: {why}")
        F.record(c, t["id"], "needs_you", f"The spec writer's answer couldn't be used twice: {why}. Try again, or throw it away.")


async def step_planning(app, t):
    import brain
    import factory_crew as C
    why = ""
    for attempt in (1, 2):
        text, by, note = await writer_ask(app, t, plan_prompt(t) + (f"\n\nYour last reply was refused: {why}. Fix that." if why else ""))
        try:
            tasks = clean_tasks(brain.parse_json(text))
        except F.FactoryError as e:
            why = str(e)
            continue
        with app["db"]() as c:
            if F.row(c, t["id"])["state"] != "planning":
                return
            F.setstate(c, t["id"], "plan_check", "The task list is ready: build it as one ticket or split it into linked tickets", tasks=json.dumps(tasks), spec_note="")
            F.record(c, t["id"], "plan", f"{C.label(by)} made a plan of {len(tasks)} task(s){' (' + note + ')' if note else ''}: " + "; ".join(x["title"] for x in tasks))
        return
    with app["db"]() as c:
        F.setstate(c, t["id"], "needs_you", f"The planner's answer couldn't be used: {why}")
        F.record(c, t["id"], "needs_you", f"The planner's answer couldn't be used twice: {why}. Try again, or throw it away.")


def save_spec(c, tid, spec, approve=False, again=False, note=""):
    t = F.row(c, tid)
    if t["state"] != "spec_check":
        raise F.FactoryError("The spec can be changed while it waits for you")
    kind = t["spec_kind"]
    spec = clean_spec(kind, spec if spec is not None else json.loads(t["spec"] or "{}"))
    c.execute("UPDATE factory_tickets SET spec=?, updated=? WHERE id=?", (json.dumps(spec), time.time(), tid))
    if again:
        F.setstate(c, tid, "speccing", "", spec_note=str(note or "")[:2000])
        F.record(c, tid, "spec", "You asked for another version" + (f": {str(note)[:300]}" if note else "."))
        return
    if not approve:
        F.record(c, tid, "spec", "You edited the spec.")
        return
    if kind == "idea":
        if spec["verdict"] != "build":
            raise F.FactoryError("Only an idea with the verdict \"build\" goes on to a spec. Change the verdict, ask again with answers, or throw it away.")
        c.execute("UPDATE factory_tickets SET spec_kind='feature', spec='', why='' WHERE id=?", (tid,))
        F.setstate(c, tid, "speccing", "", spec_note="The idea was assessed as worth building:\n" + spec_text("idea", spec))
        F.record(c, tid, "spec", "You agreed: build it. Next, a short spec for you to check.")
        return
    done = spec["done"] + ([f"Regression test: {spec['regression_test']}"] if kind == "bug" else [])
    looks = t["done_looks"].split("\n\nFrom the approved spec:")[0] + "\n\nFrom the approved spec:\n" + "\n".join(f"- {d}" for d in done)
    F.setstate(c, tid, "planning", "", done_looks=looks[:4000])
    F.record(c, tid, "spec", "You approved the spec. Next, a task list.")


def save_plan(c, tid, tasks, approve=False, split="one", again=False, note=""):
    import factory_crew as C
    t = F.row(c, tid)
    if t["state"] != "plan_check":
        raise F.FactoryError("The task list can be changed while it waits for you")
    tasks = clean_tasks({"tasks": tasks}) if tasks is not None else json.loads(t["tasks"] or "[]")
    c.execute("UPDATE factory_tickets SET tasks=?, updated=? WHERE id=?", (json.dumps(tasks), time.time(), tid))
    if again:
        F.setstate(c, tid, "planning", "", spec_note=str(note or "")[:2000])
        F.record(c, tid, "plan", "You asked for another plan" + (f": {str(note)[:300]}" if note else "."))
        return []
    if not approve:
        F.record(c, tid, "plan", "You edited the task list.")
        return []
    if split == "tickets" and len(tasks) > 1:
        crew, kids, prev = json.loads(t["crew"] or "{}"), [], t["after_id"] or 0
        for i, x in enumerate(tasks):
            kid = F.add(c, t["repo"], x["title"], (x["done"] or x["title"]) + f"\n\n(Task {i + 1} of {len(tasks)} from #{tid}: {t['title']})", t["check_id"], t["check_label"], t["agent"])
            c.execute("UPDATE factory_tickets SET mode=?, crew=?, files=?, loop_rounds=?, after_id=?, parent_id=?, spec_kind=?, spec=?, tasks=? WHERE id=?",
                      (t["mode"], json.dumps(crew), json.dumps(x["files"]), t["loop_rounds"], prev, tid, t["spec_kind"], t["spec"], json.dumps([x]), kid))
            F.record(c, kid, "linked", f"Task {i + 1} of {len(tasks)} from #{tid}." + (f" It waits for #{prev} to be merged." if prev else ""))
            kids.append(kid)
            prev = kid
        F.setstate(c, tid, "split", "Split into " + ", ".join(f"#{k}" for k in kids))
        F.record(c, tid, "split", f"You split it into {len(kids)} linked tickets: " + ", ".join(f"#{k}" for k in kids) + ". Each waits for the one before it to be merged.")
        return kids
    if t["mode"] == "crew" and len(tasks) > 1 and all(x["files"] for x in tasks):
        members = json.loads(t["crew"] or "{}").get("members") or []
        parts = [{"title": x["title"], "files": x["files"], "interfaces": x["done"], "who": members[i % len(members)]} for i, x in enumerate(tasks)] if members else []
        if parts:
            c.execute("UPDATE factory_tickets SET parts=?, plan=?, files=? WHERE id=?", (json.dumps(parts), json.dumps({"summary": t["title"], "parts": parts}),
                                                                                       json.dumps(sorted({f for p in parts for f in p["files"]})), tid))
            F.record(c, tid, "plan", "The tasks become the crew's parts: " + "; ".join(f"{p['title']} to {C.label(p['who'])}" for p in parts) + ".")
    F.setstate(c, tid, "queued", "")
    F.record(c, tid, "queued", f"You approved the plan of {len(tasks)} task(s). It waits in line for the builder.")
    return []


def prompt_extra(t):
    """Lines for the builder's prompt when the ticket has an approved spec or plan, and which round of how many this is."""
    lines = []
    try:
        spec = json.loads(t["spec"] or "{}") if t["spec"] else {}
        tasks = json.loads(t["tasks"] or "[]")
    except (KeyError, IndexError):
        return lines
    if spec:
        lines += ["The approved spec (build exactly this):", spec_text(t["spec_kind"], spec), ""]
    if tasks:
        lines += ["The approved task list, in order:"] + [f"{i + 1}. {x['title']}" + (f": {x['done']}" if x.get("done") else "") for i, x in enumerate(tasks)] + [""]
    return lines


# ---------------- routes ----------------

def _tid(request):
    return F._tid(request)


async def api_comments(request):
    with request.app["db"]() as c:
        F.row(c, _tid(request))
        return {"comments": comments(c, _tid(request))}


async def api_add_comment(request):
    b = await F._body(request)
    with request.app["db"]() as c:
        add_comment(c, _tid(request), b.get("file"), b.get("line"), b.get("body"), b.get("hunk") or "")
        return {"comments": comments(c, _tid(request))}


async def api_comment(request):
    b = await F._body(request)
    try:
        cid = int(request.match_info["cid"])
    except ValueError:
        raise F.FactoryError("No such comment")
    with request.app["db"]() as c:
        return {"comments": act_on_comment(c, cid, str(b.get("action") or ""), b.get("body"))}


async def api_send(request):
    with request.app["db"]() as c:
        n = send_comments(c, _tid(request))
    asyncio.create_task(F.tick(request.app))
    return {"sent": n}


async def api_spec(request):
    b = await F._body(request)
    with request.app["db"]() as c:
        save_spec(c, _tid(request), b.get("spec"), b.get("approve") is True, b.get("again") is True, b.get("note") or "")
        out = F.public(c, F.row(c, _tid(request)))
    asyncio.create_task(F.tick(request.app))
    return {"ticket": out}


async def api_plan(request):
    b = await F._body(request)
    with request.app["db"]() as c:
        kids = save_plan(c, _tid(request), b.get("tasks"), b.get("approve") is True, str(b.get("split") or "one"), b.get("again") is True, b.get("note") or "")
        out = F.public(c, F.row(c, _tid(request)))
    asyncio.create_task(F.tick(request.app))
    return {"ticket": out, "tickets": kids}


def routes():
    t = "/api/factory/tickets/{id}"
    return [web.get(t + "/comments", F._err(api_comments)), web.post(t + "/comments", F._err(api_add_comment)),
            web.post("/api/factory/comments/{cid}", F._err(api_comment)), web.post(t + "/send", F._err(api_send)),
            web.post(t + "/spec", F._err(api_spec)), web.post(t + "/plan", F._err(api_plan))]
