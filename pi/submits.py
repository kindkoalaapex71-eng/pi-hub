# Research Hub - Turn it in: submit a Canvas assignment from the touchscreen, now or at a time you set.
#
# Nothing here decides to submit. You open an assignment the hub found, type your answer (or paste a link to your
# doc), and either press Submit twice or pick a time. A scheduled one waits in this table until its time, then goes
# through Chrome on your PC with the sign-in Chrome already has (Canvas's own submit route), and you can cancel it
# any time before. Every one, sent or not, stays listed with what Canvas answered.
#
# Only two kinds for now: typed text and a web link. File uploads and outside tools are not done from here.

import html
import json
import re
import time
from urllib.parse import urlsplit

KINDS = {"text": "online_text_entry", "url": "online_url"}
LATE = 6 * 3600          # a scheduled one that still can't go this long after its time is marked failed
URL_RE = re.compile(r"/courses/(\d+)/assignments/(\d+)")


class SubmitError(ValueError):
    pass


def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS submits (id INTEGER PRIMARY KEY, item_id INTEGER, course TEXT, title TEXT, api TEXT, kind TEXT, body TEXT,
                 when_at REAL, status TEXT, result TEXT DEFAULT '', created REAL, sent_at REAL)""")


def target(item):
    """The Canvas submit address for a saved assignment, or a plain reason why not."""
    if not item or item.get("kind") != "assignment":
        raise SubmitError("That isn't an assignment")
    if not str(item.get("key") or "").startswith("assignment:"):
        raise SubmitError("This one is a quiz or a discussion. Those can't be turned in from here yet.")
    u = urlsplit(item.get("url") or "")
    m = URL_RE.search(u.path or "")
    if not m or not u.hostname:
        raise SubmitError("This assignment has no Canvas address to send to")
    base = f"{u.scheme}://{u.netloc}"
    return base, f"{base}/api/v1/courses/{m.group(1)}/assignments/{m.group(2)}"


def as_json(body):
    try:
        return json.loads(re.sub(r"^while\(1\);", "", str(body or "").strip()))
    except ValueError:
        return None


def about(data):
    """What Canvas says about the assignment: which kinds it takes and whether it's open."""
    types = data.get("submission_types") or []
    sub = data.get("submission") or {}
    can = [k for k, v in KINDS.items() if v in types]
    other = [t for t in types if t not in KINDS.values() and t not in ("none", "not_graded")]
    return {"name": data.get("name") or "", "can": can, "other": other, "locked": bool(data.get("locked_for_user")),
            "why_locked": (data.get("lock_explanation") or "")[:200], "already": bool(sub.get("submitted_at")), "attempt": sub.get("attempt") or 0}


def to_html(text):
    parts = [p.strip() for p in re.split(r"\n\s*\n", str(text or "").strip()) if p.strip()]
    return "".join("<p>" + html.escape(p).replace("\n", "<br>") + "</p>" for p in parts)


def row(r):
    d = dict(r)
    d["preview"] = (d.pop("body") or "")[:160]
    return d


def listing(c, limit=30):
    return [row(r) for r in c.execute("SELECT * FROM submits ORDER BY (status = 'scheduled') DESC, COALESCE(when_at, created) DESC, id DESC LIMIT ?", (limit,))]


def create(c, item, kind, body, when_at=None, now=None):
    now = now or time.time()
    _, api = target(item)
    body = str(body or "").strip()
    if kind not in KINDS:
        raise SubmitError("Pick typed text or a link")
    if not body:
        raise SubmitError("There's nothing to turn in yet. Type your answer or paste your link.")
    if kind == "url" and not re.match(r"^https://\S+$", body):
        raise SubmitError("The link has to start with https:// and have no spaces")
    if len(body) > 200000:
        raise SubmitError("That's too long to send as typed text. Turn in a link to your doc instead.")
    if when_at is not None:
        when_at = float(when_at)
        if when_at < now + 60:
            raise SubmitError("Pick a time at least a minute from now")
        if when_at > now + 30 * 86400:
            raise SubmitError("Pick a time within the next 30 days")
        if item.get("due") and when_at > item["due"]:
            raise SubmitError("That time is after it's due. Pick an earlier one, or submit now.")
        if c.execute("SELECT 1 FROM submits WHERE item_id = ? AND status = 'scheduled'", (item["id"],)).fetchone():
            raise SubmitError("This assignment already has one scheduled. Cancel that one first.")
    return c.execute("INSERT INTO submits (item_id, course, title, api, kind, body, when_at, status, created) VALUES (?,?,?,?,?,?,?,?,?)",
                     (item["id"], item.get("course") or "", item.get("title") or "", api + "/submissions", kind, body, when_at, "scheduled" if when_at else "sending", now)).lastrowid


def payload(r):
    return {"url": r["api"], "kind": KINDS[r["kind"]], "body": to_html(r["body"]) if r["kind"] == "text" else r["body"]}


def judge(res):
    """-> (ok, plain words) from what came back through Chrome."""
    status = res.get("status")
    data = as_json(res.get("body"))
    if status in (200, 201) and isinstance(data, dict) and (data.get("submitted_at") or data.get("workflow_state") in ("submitted", "pending_review", "graded")):
        return True, "Canvas has it" + (f" (attempt {data['attempt']})" if data.get("attempt") else "")
    if res.get("signed_out") or status in (401, 422) and "authenticity" in str(res.get("body") or "").lower():
        return False, "Chrome isn't signed in to Canvas. Sign in on the PC, then try again."
    if status == 401:
        return False, "Canvas said you're not signed in. Sign in on the PC, then try again."
    why = ""
    if isinstance(data, dict):
        errs = data.get("errors") or data.get("message") or ""
        why = (errs[0].get("message") if isinstance(errs, list) and errs and isinstance(errs[0], dict) else str(errs))[:160]
    return False, f"Canvas didn't take it ({status or 'no answer'}{': ' + why if why else ''})"


def finish(c, sid, ok, words, now=None):
    now = now or time.time()
    c.execute("UPDATE submits SET status = ?, result = ?, sent_at = ? WHERE id = ?", ("sent" if ok else "failed", words, now if ok else None, sid))
    if ok:
        r = c.execute("SELECT item_id FROM submits WHERE id = ?", (sid,)).fetchone()
        c.execute("UPDATE school_items SET done = 1 WHERE id = ?", (r["item_id"],))


def due(c, now=None):
    now = now or time.time()
    return [dict(r) for r in c.execute("SELECT * FROM submits WHERE status = 'scheduled' AND when_at <= ? ORDER BY when_at", (now,))]


def cancel(c, sid):
    cur = c.execute("UPDATE submits SET status = 'cancelled', result = 'You cancelled it' WHERE id = ? AND status = 'scheduled'", (int(sid),))
    if not cur.rowcount:
        raise SubmitError("That one isn't waiting any more")
