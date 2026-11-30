# Pi Hub - Factory: a small software factory in the Coding realm. You stand at the two ends only:
# you write a ticket, and you press Merge.
#
#   ticket     title + "Done looks like" (required) + an optional check picked from the repo's allowed list
#   builder    Claude Code (or Codex) on the PC, working in its own git worktree on branch factory/<id>-<slug>
#   checks     the hub itself reruns the chosen check (and the repo's default test, if one is marked) in that
#              worktree after the builder says it's done. The builder's own claim is never trusted.
#   reviewer   a different brain reads the diff against "Done looks like" and answers {verdict, notes}.
#              Order: Codex, then Gemini, then a fresh Claude session told to be adversarial. If it asks for
#              changes, the notes go back to the builder once (2 build rounds at most), then it's yours.
#   merge      one ticket at a time per repo goes through build -> check -> review (a serial queue). Merge
#              and Throw away need two taps (a short-lived confirm token, like the other risky buttons).
#              Nothing here ever pushes.
#
# States: queued, building, checking, reviewing, needs_you, ready (to merge), merged, failed, thrown.
# Every step is written to factory_events (the dated trail). "needs_you" and "ready" show on Home.
# The PC half (worktrees, runs, merge) is hub/factory_pc.py. Loops, "after #N" links, catching up with the latest code,
# routing work back to who owns the files, part locks, line comments and spec-first tickets are in pi/factory_flow.py.

import asyncio
import json
import re
import secrets
import time

from aiohttp import web

ACTIVE = ("building", "checking", "reviewing")
SPEC = ("speccing", "spec_check", "planning", "plan_check")                 # spec-first steps (pi/factory_flow.py)
OPEN = ("queued",) + ACTIVE + ("needs_you", "ready", "failed") + SPEC
DONE = ("merged", "thrown", "split")
STATE_WORDS = {"queued": "Queued", "building": "Building", "checking": "Checking", "reviewing": "Reviewing", "needs_you": "Needs you",
               "ready": "Ready to merge", "merged": "Merged", "failed": "Failed", "thrown": "Thrown away", "speccing": "Writing the spec",
               "spec_check": "Spec: check it", "planning": "Planning", "plan_check": "Plan: check it", "split": "Split into tickets"}
MAX_ROUNDS = 2                              # without "keep going until checks pass"; with it, factory_flow.cap(t) (3 by default, 5 at most)
REVIEWERS = ["codex", "gemini", "claude"]
SKIP_UNTIL = {"codex": "2026-12-20"}        # Codex is out of usage until then; the config key factory_skip_until can change it
BRAIN_NAMES = {"codex": "Codex", "gemini": "Gemini", "claude": "Claude (fresh session)"}
DIFF_FOR_REVIEW = 60_000
CONFIRM_SECONDS = 120


class FactoryError(Exception):
    pass


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS factory_tickets (id INTEGER PRIMARY KEY, repo TEXT NOT NULL, title TEXT NOT NULL, done_looks TEXT NOT NULL,"
              " check_id TEXT NOT NULL DEFAULT '', check_label TEXT NOT NULL DEFAULT '', agent TEXT NOT NULL DEFAULT 'claude',"
              " state TEXT NOT NULL DEFAULT 'queued', round INTEGER NOT NULL DEFAULT 0, slug TEXT NOT NULL DEFAULT '',"
              " branch TEXT NOT NULL DEFAULT '', base_branch TEXT NOT NULL DEFAULT '', base_sha TEXT NOT NULL DEFAULT '',"
              " run_id TEXT NOT NULL DEFAULT '', checks TEXT NOT NULL DEFAULT '[]', reviewer TEXT NOT NULL DEFAULT '',"
              " verdict TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '[]', builder_said TEXT NOT NULL DEFAULT '',"
              " diff_stat TEXT NOT NULL DEFAULT '', why TEXT NOT NULL DEFAULT '', recheck INTEGER NOT NULL DEFAULT 0,"
              " created REAL NOT NULL, updated REAL NOT NULL, archived REAL)")
    have = {r[1] for r in c.execute("PRAGMA table_info(factory_tickets)")}
    for col, decl in (("recheck", "INTEGER NOT NULL DEFAULT 0"), ("diff_stat", "TEXT NOT NULL DEFAULT ''"), ("archived", "REAL"),
                      ("mode", "TEXT NOT NULL DEFAULT 'solo'"), ("crew", "TEXT NOT NULL DEFAULT '{}'"), ("files", "TEXT NOT NULL DEFAULT '[]'"),
                      ("parts", "TEXT NOT NULL DEFAULT '[]'"), ("plan", "TEXT NOT NULL DEFAULT ''")):
        if col not in have:                                             # older tables pick up new columns
            c.execute(f"ALTER TABLE factory_tickets ADD COLUMN {col} {decl}")
    c.execute("CREATE INDEX IF NOT EXISTS factory_tickets_repo ON factory_tickets(repo, state, id)")
    c.execute("CREATE TABLE IF NOT EXISTS factory_events (id INTEGER PRIMARY KEY, ticket INTEGER NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL, at REAL NOT NULL)")
    c.execute("CREATE INDEX IF NOT EXISTS factory_events_ticket ON factory_events(ticket, id)")
    import factory_crew
    import factory_flow
    factory_crew.init(c)
    factory_flow.init(c)


# ---------------- the queue in the database ----------------

def slugify(title):
    s = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")[:30].strip("-")
    return s or "ticket"


def record(c, tid, kind, text):
    c.execute("INSERT INTO factory_events (ticket, kind, text, at) VALUES (?,?,?,?)", (tid, kind, str(text)[:1500], time.time()))


def setstate(c, tid, state, why="", **fields):
    cols = {"state": state, "why": why, "updated": time.time(), **fields}
    c.execute(f"UPDATE factory_tickets SET {', '.join(k + '=?' for k in cols)} WHERE id=?", (*cols.values(), tid))
    if state != "building":                         # nobody is building it any more: its part locks go
        c.execute("DELETE FROM factory_locks WHERE ticket=?", (tid,))


def row(c, tid):
    r = c.execute("SELECT * FROM factory_tickets WHERE id=?", (tid,)).fetchone()
    if not r:
        raise FactoryError("No such ticket")
    return r


def public(c, r, events=True):
    d = dict(r)
    d["checks"], d["notes"] = json.loads(d["checks"] or "[]"), json.loads(d["notes"] or "[]")
    d["crew"], d["files"], d["parts"] = json.loads(d.get("crew") or "{}"), json.loads(d.get("files") or "[]"), json.loads(d.get("parts") or "[]")
    d["state_words"] = STATE_WORDS.get(d["state"], d["state"])
    import factory_flow
    factory_flow.public(d)
    if events:
        d["events"] = [dict(e) for e in c.execute("SELECT kind, text, at FROM factory_events WHERE ticket=? ORDER BY id", (d["id"],))]
    return d


def add(c, repo, title, done_looks, check_id="", check_label="", agent="claude"):
    repo, title, done_looks = str(repo or "").strip(), " ".join(str(title or "").split())[:140], str(done_looks or "").strip()[:4000]
    if not repo:
        raise FactoryError("Pick a repo")
    if not title:
        raise FactoryError("Give the ticket a title")
    if not done_looks:
        raise FactoryError('Write what "done" looks like. The checks and the reviewer judge the work against it.')
    if agent not in ("claude", "codex"):
        raise FactoryError("The builder can be Claude Code or Codex")
    now = time.time()
    tid = c.execute("INSERT INTO factory_tickets (repo, title, done_looks, check_id, check_label, agent, slug, created, updated) VALUES (?,?,?,?,?,?,?,?,?)",
                    (repo, title, done_looks, str(check_id or "")[:120], str(check_label or "")[:120], agent, slugify(title), now, now)).lastrowid
    record(c, tid, "queued", "Ticket written. Waiting in line for the builder." + (f" Check: {check_label}." if check_label else " No check picked."))
    return tid


def tickets(c, repo=None, archived=False):
    q = "SELECT * FROM factory_tickets WHERE " + ("archived IS NOT NULL" if archived else "archived IS NULL") + (" AND repo=?" if repo else "") + " ORDER BY id DESC LIMIT 200"
    return [public(c, r) for r in c.execute(q, (repo,) if repo else ())]


def needs_you(c):
    """For Home's "needs you now": tickets waiting on Hari."""
    try:
        return [dict(r) for r in c.execute("SELECT id, repo, title, state, why FROM factory_tickets WHERE archived IS NULL AND state IN ('needs_you', 'ready', 'spec_check', 'plan_check') ORDER BY updated DESC LIMIT 6")]
    except Exception:
        return []


# ---------------- Captain: plain rules, one line per repo ----------------

def captain(c):
    import factory_flow as flow
    by = {}
    for r in c.execute("SELECT * FROM factory_tickets WHERE archived IS NULL ORDER BY id"):
        by.setdefault(r["repo"], []).append(r)
    out = []
    for repo, ts in sorted(by.items()):
        moving = next((t for t in ts if t["state"] in ACTIVE), None)
        queued = [t for t in ts if t["state"] == "queued"]
        ready = [t for t in ts if t["state"] == "ready"]
        stuck = [t for t in ts if t["state"] in ("needs_you", "failed", "spec_check", "plan_check")]
        close = [t for t in ts if t["state"] in DONE]
        line = (f"#{moving['id']} {moving['title']} is {STATE_WORDS[moving['state']].lower()}" + (f" (round {moving['round']} of {flow.cap(moving)})" if moving["round"] > 1 else "")) if moving \
            else (f"#{queued[0]['id']} starts next" if queued else "Nothing moving")
        if queued and moving:
            line += f" · {len(queued)} waiting"
        blocked = [{"id": t["id"], "title": t["title"], "why": t["why"] or STATE_WORDS[t["state"]]} for t in stuck]
        if ready:
            later = any(t["state"] == "merged" and t["updated"] > ready[0]["updated"] for t in ts)
            nxt = f"Merge #{ready[0]['id']} {ready[0]['title']}" + (" (another ticket was merged after it started, so re-run its checks first)" if later else "")
        elif stuck:
            t = stuck[0]
            nxt = f"Look at #{t['id']}: " + ("try it again or throw it away" if t["state"] == "failed" else (t["why"] or "it needs a decision"))
        elif close:
            nxt = f"Close {len(close)} finished ticket{'s' if len(close) > 1 else ''}"
        elif moving or queued:
            nxt = "Nothing to do. It's working."
        else:
            nxt = "Write a ticket"
        out.append({"repo": repo, "moving": line, "blocked": blocked, "next": nxt, "ready": [t["id"] for t in ready],
                    "close": [{"id": t["id"], "title": t["title"], "state": t["state"]} for t in close]})
    return out


def archive(c, tid=None, repo=None):
    now = time.time()
    if tid is not None:
        t = row(c, tid)
        if t["state"] not in DONE + ("failed",):
            raise FactoryError("Only merged, thrown away or failed tickets can be closed")
        c.execute("UPDATE factory_tickets SET archived=? WHERE id=?", (now, tid))
        return 1
    return c.execute("UPDATE factory_tickets SET archived=? WHERE archived IS NULL AND repo=? AND state IN ('merged', 'thrown')", (now, repo)).rowcount


# ---------------- prompts ----------------

def check_list(t, available):
    """The checks the hub reruns: the one picked on the ticket, plus the repo's default test if it's different."""
    out = [(t["check_id"], t["check_label"] or t["check_id"])] if t["check_id"] else []
    for ch in available:
        if ch.get("default") and ch["id"] != t["check_id"]:
            out.append((ch["id"], ch["label"]))
    return out


def builder_prompt(t, feedback=None):
    import factory_flow
    lines = [f"You are the builder for ticket #{t['id']} in {t['repo']}. You are working in a separate git worktree on branch {t['branch']}.",
             "Work only inside this folder. Do not push, do not switch or delete branches, and do not touch any other folder.", "",
             f"Ticket: {t['title']}", "", "Done looks like:", t["done_looks"], ""] + factory_flow.prompt_extra(t)
    if t["check_label"]:
        lines += [f'When you finish, the hub will run this check itself in this folder: "{t["check_label"]}". Run it yourself first and make it pass.', ""]
    if feedback:
        lines += [f"This is round {t['round']} of {factory_flow.cap(t)}. The last attempt was not accepted. Fix these:"] + [f"- {n}" for n in feedback] + [""]
    lines += ["Commit your work when you are done (the hub commits anything you leave). Then reply with a short summary of what you changed."]
    return "\n".join(lines)


def review_prompt(t, diff, check_results, brain, extra=None):
    strict = brain == "claude"
    lines = ["You are a strict code reviewer. Below is a ticket and the diff that claims to finish it.",
             'Judge only this: does the diff meet every point of "Done looks like"? A point that is missing, half done, or only looks done means "changes".']
    if strict:
        lines += ["Another AI session wrote this code and will say it is finished. Assume it cut corners. Look hard for: points of the ticket it skipped,",
                  "tests that were weakened, skipped or faked, hard-coded results, changes unrelated to the ticket, and anything that only appears to work.",
                  "Do not give the benefit of the doubt."]
    lines += ['Reply with JSON only, nothing else: {"verdict": "pass" or "changes", "notes": ["short, specific note", ...]}'] + list(extra or []) + ["",
              f"TICKET #{t['id']}: {t['title']}", "Done looks like:", t["done_looks"], ""]
    if check_results:
        lines += ["Checks the hub ran itself on this code:"] + [f"- {c['label']}: {'passed' if c['ok'] else 'FAILED'}" for c in check_results] + [""]
    cut = len(diff) > DIFF_FOR_REVIEW
    lines += ["DIFF" + (" (very long, only the first part is shown)" if cut else "") + ":", diff[:DIFF_FOR_REVIEW]]
    return "\n".join(lines)


def parse_verdict(text):
    """{verdict, notes} from a brain's answer, or None if it isn't usable."""
    text = (text or "").strip()
    for cand in [text] + re.findall(r"\{.*\}", text, re.S):
        try:
            d = json.loads(cand)
        except Exception:
            continue
        if isinstance(d, dict) and str(d.get("verdict", "")).lower() in ("pass", "changes"):
            notes = d.get("notes") or []
            notes = [str(n)[:400] for n in (notes if isinstance(notes, list) else [notes]) if str(n).strip()][:12]
            return {"verdict": str(d["verdict"]).lower(), "notes": notes}
    return None


def reviewers(cfg, builder, today=None):
    today = today or time.strftime("%Y-%m-%d")
    skip = {**SKIP_UNTIL, **(cfg.get("factory_skip_until") or {})}
    out = []
    for b in REVIEWERS:
        if b == builder and b != "claude":          # never the builder's own brain (Claude only as a fresh, adversarial session)
            continue
        if skip.get(b) and today < skip[b]:          # out of usage until then
            continue
        out.append(b)
    return out


# ---------------- the conveyor: one step at a time, one ticket moving per repo ----------------

async def pc(app, method, path, body=None, timeout=60):
    return await app["hub_call"](app, method, path, body, timeout=timeout)


def where(t):
    return f"/api/factory/repos/{t['repo']}/"


def ident(t):
    return {"id": t["id"], "slug": t["slug"]}


def text_lane(t):
    """True when the ticket is built by models that answer with text (web chat tabs, brains, a pair or a crew)."""
    crew = json.loads(t["crew"] or "{}")
    return bool(crew) and (crew.get("mode", "solo") != "solo" or not str(crew.get("builder") or "agent:").startswith("agent:"))


async def start_build(app, t, feedback=None):
    with app["db"]() as c:
        t = row(c, t["id"])
    if text_lane(t):                     # the crew lane runs from step_building on the next tick
        with app["db"]() as c:
            setstate(c, t["id"], "building", run_id="", checks="[]")
        return
    import factory_flow
    with app["db"]() as c:                # one builder per part: refuses if someone else still holds it
        factory_flow.take(c, t["id"], "build", "agent:" + t["agent"], factory_flow.lock_seconds(app))
    run = await pc(app, "POST", where(t) + "build", {**ident(t), "task": builder_prompt(t, feedback), "agent": t["agent"]})
    with app["db"]() as c:
        setstate(c, t["id"], "building", run_id=run["id"], checks="[]")
        record(c, t["id"], "building", f"Round {t['round']}: handed to {'Codex' if t['agent'] == 'codex' else 'Claude Code'}" + (" with the notes to fix." if feedback else "."))


async def step_queued(app, t):
    info = await pc(app, "POST", where(t) + "prepare", ident(t))
    with app["db"]() as c:
        setstate(c, t["id"], "building", branch=info["branch"], base_branch=info["base_branch"], base_sha=info["base_sha"], round=1, loop_marks="[]")
        record(c, t["id"], "started", f"Started in its own copy on branch {info['branch']}, from {info['base_branch']} at {info['base_sha'][:7]}.")
    await start_build(app, t, json.loads(t["notes"] or "[]") or None)


async def run_status(app, run_id):
    try:
        return await pc(app, "GET", f"/api/factory/runs/{run_id}")
    except Exception as e:
        if "RUN_GONE" in str(e):
            return {"status": "gone", "output": ""}
        raise


async def step_building(app, t):
    if text_lane(t):
        import factory_crew
        return await factory_crew.build(app, t)
    if not t["run_id"]:
        return await start_build(app, t, json.loads(t["notes"] or "[]") or None)
    r = await run_status(app, t["run_id"])
    if r["status"] == "running":
        return
    if r["status"] != "done":
        why = {"gone": "The PC hub restarted while it was building.", "stopped": "You stopped the builder."}.get(r["status"], "The builder stopped with an error.")
        with app["db"]() as c:
            setstate(c, t["id"], "failed", why, run_id="")
            record(c, t["id"], "failed", why + (" Last words: " + r["output"][-600:] if r.get("output") else ""))
        return
    await finish_build(app, t, (r.get("output") or "")[-1500:])


async def finish_build(app, t, said, who="The builder"):
    """Commit what was left, and move on to the checks (or to you, if nothing changed)."""
    done = await pc(app, "POST", where(t) + "commit", {**ident(t), "message": f"Factory #{t['id']}: {t['title']}"})
    d = await pc(app, "POST", where(t) + "diff", {**ident(t), "base": t["base_sha"]})
    with app["db"]() as c:
        if "diff --git" not in d["diff"]:
            setstate(c, t["id"], "needs_you", "The builder finished but changed nothing.", run_id="", builder_said=said)
            record(c, t["id"], "needs_you", "The builder says it's done, but there is no change to the code. Try again with a clearer ticket, or throw it away.")
            return
        setstate(c, t["id"], "checking", run_id="", builder_said=said, diff_stat=d.get("stat", ""), checks="[]")
        record(c, t["id"], "built", f"{who} says it's done" + (" and the hub committed what it left" if done.get("committed") else "") + f". {d.get('stat', '')}".rstrip(". ") + ".")


async def step_checking(app, t):
    results = json.loads(t["checks"] or "[]")
    if results and results[-1].get("status") == "running":
        r = await run_status(app, results[-1]["run"])
        if r["status"] == "running":
            return
        results[-1].update(status=r["status"], ok=r["status"] == "done", tail=(r.get("output") or "")[-2000:])
        with app["db"]() as c:
            setstate(c, t["id"], "checking", checks=json.dumps(results))
            record(c, t["id"], "check", f"{results[-1]['label']}: {'passed' if results[-1]['ok'] else 'failed'} (run by the hub, not the builder).")
    available = (await pc(app, "GET", where(t) + "checks"))["checks"]
    todo = [x for x in check_list(t, available) if x[0] not in {r["id"] for r in results}]
    if todo and all(r["ok"] for r in results):
        cid, label = todo[0]
        run = await pc(app, "POST", where(t) + "check", {**ident(t), "check": cid})
        results.append({"id": cid, "label": label, "run": run["id"], "status": "running", "ok": False, "tail": ""})
        with app["db"]() as c:
            setstate(c, t["id"], "checking", checks=json.dumps(results))
        return
    failed = [r for r in results if not r["ok"]]
    with app["db"]() as c:
        if not results:
            record(c, t["id"], "check", "No check was picked and the repo has no default test, so nothing was run.")
        if failed:
            import factory_flow
            notes = [f'The check "{r["label"]}" failed when the hub ran it. The end of its output:\n{r["tail"][-1200:]}' for r in failed]
            last = " · ".join(f"{r['label']}: " + ((r["tail"] or "").strip().splitlines() or ["no output"])[-1][:160] for r in failed)
            import loopguard                      # the same check failing the same way two rounds running isn't built a third time
            guard = loopguard.Guard(json.loads(t["loop_marks"] or "[]") if "loop_marks" in t.keys() else [])
            for r in failed:
                guard.saw("check", {"check": r["id"]}, r["tail"] or "")
            stuck = not t["recheck"] and any(guard.blocked("check", {"check": r["id"]}) for r in failed)
            setstate(c, t["id"], "checking", loop_marks=json.dumps(guard.history))
            if stuck and t["round"] < factory_flow.cap(t):
                setstate(c, t["id"], "needs_you", f"{failed[0]['label']} fails the same way every round", notes=json.dumps(notes), recheck=0)
                record(c, t["id"], "needs_you", f"Round {t['round']} of {factory_flow.cap(t)}: the check failed with exactly the same output as last round ({last}). "
                       "The loop guard stopped it rather than build the same thing again. It's your call now.")
                return
            if t["recheck"] or t["round"] >= factory_flow.cap(t):
                setstate(c, t["id"], "needs_you", f"{failed[0]['label']} fails" + ("" if t["recheck"] else f" after {t['round']} rounds"), notes=json.dumps(notes), recheck=0)
                record(c, t["id"], "needs_you", f"Round {t['round']} of {factory_flow.cap(t)}: the check still fails ({last}). It's your call now.")
                return
            setstate(c, t["id"], "building", round=t["round"] + 1, notes=json.dumps(notes), run_id="")
            record(c, t["id"], "sent_back", f"Round {t['round']} of {factory_flow.cap(t)}: the check failed ({last}), so it goes back to the builder with the output.")
            factory_flow.route(c, t["id"], notes)
            t2 = row(c, t["id"])
        elif t["recheck"] and t["verdict"] == "pass":
            setstate(c, t["id"], "ready", recheck=0)
            record(c, t["id"], "ready", "Checks pass again. Ready to merge.")
            return
        else:
            setstate(c, t["id"], "reviewing", recheck=0)
            return
    await start_build(app, t2, json.loads(t2["notes"]))


async def step_reviewing(app, t):
    d = await pc(app, "POST", where(t) + "diff", {**ident(t), "base": t["base_sha"]})
    results = json.loads(t["checks"] or "[]")
    import factory_crew
    tried = []
    whos = await factory_crew.reviewer_order(app, t) if text_lane(t) else ["cli:" + b for b in reviewers(app["cfg"], t["agent"])]
    import factory_flow
    with app["db"]() as c:
        extra = factory_flow.review_extra(c, t)
    for b in whos:
        try:
            text = await factory_crew.ask(app, b, review_prompt(t, d["diff"], results, "claude" if b == "cli:claude" else b, extra))
            v = parse_verdict(text)
            if not v:
                tried.append(f"{who_name(b)} didn't answer in the right shape")
                continue
            break
        except Exception as e:
            tried.append(f"{who_name(b)}: {str(e)[:160]}")
    else:
        with app["db"]() as c:
            setstate(c, t["id"], "needs_you", "No reviewer could look at it")
            record(c, t["id"], "needs_you", "No reviewer could look at it. " + " · ".join(tried or ["No reviewer is set up."]))
        return
    with app["db"]() as c:
        v = factory_flow.after_review(c, t, text, v, who_name(b))      # line comments wait for Hari; spec gaps count as changes
        skipped = (" (" + "; ".join(tried) + ")") if tried else ""
        fields = dict(reviewer=who_name(b), verdict=v["verdict"], notes=json.dumps(v["notes"]))
        if v["verdict"] == "pass":
            setstate(c, t["id"], "ready", **fields)
            record(c, t["id"], "ready", f"Reviewed by {who_name(b)}: pass{skipped}. Ready to merge.")
            return
        if t["round"] >= factory_flow.cap(t):
            setstate(c, t["id"], "needs_you", f"{who_name(b)} still wants changes after {t['round']} rounds", **fields)
            record(c, t["id"], "needs_you", f"Reviewed by {who_name(b)}: still wants changes{skipped}. Stopped after {factory_flow.cap(t)} rounds; it's yours now.")
            return
        setstate(c, t["id"], "building", round=t["round"] + 1, run_id="", **fields)
        record(c, t["id"], "sent_back", f"Reviewed by {who_name(b)}: wants changes{skipped}. Sent back to the builder (round {t['round'] + 1} of {factory_flow.cap(t)}) with {len(v['notes'])} note(s).")
        factory_flow.route(c, t["id"], v["notes"])
        t2 = row(c, t["id"])
    await start_build(app, t2, v["notes"])


def who_name(who):
    import factory_crew
    return BRAIN_NAMES.get(who[4:]) if who.startswith("cli:") else factory_crew.label(who)


async def step_speccing(app, t):
    import factory_flow
    return await factory_flow.step_speccing(app, t)


async def step_planning(app, t):
    import factory_flow
    return await factory_flow.step_planning(app, t)


STEPS = {"queued": step_queued, "building": step_building, "checking": step_checking, "reviewing": step_reviewing,
         "speccing": step_speccing, "planning": step_planning}


async def advance(app, tid):
    try:
        with app["db"]() as c:
            t = row(c, tid)
        if t["state"] in STEPS and t["archived"] is None:
            await STEPS[t["state"]](app, t)
            with app["db"]() as c:
                c.execute("UPDATE factory_tickets SET why='' WHERE id=? AND why LIKE 'Waiting for the PC%'", (tid,))
    except Exception as e:
        msg = str(e)[:300]
        with app["db"]() as c:
            t = row(c, tid)
            pc_down = "Can't reach the hub" in msg or "hub token" in msg
            if pc_down:                     # the PC is off: keep its place and try again later
                c.execute("UPDATE factory_tickets SET why=? WHERE id=?", ("Waiting for the PC: " + msg, tid))
            elif t["state"] in STEPS:
                setstate(c, tid, "failed", msg, run_id="")
                record(c, tid, "failed", msg)
    finally:
        app["factory_busy"].discard(tid)


def due(c):
    """Which tickets to move on now: everything already moving, plus the next in line where a repo is free."""
    import factory_flow
    out, busy_repos = [], set()
    for r in c.execute("SELECT id, repo, state FROM factory_tickets WHERE archived IS NULL AND state IN ('queued', 'building', 'checking', 'reviewing', 'speccing', 'planning') ORDER BY id"):
        if r["state"] in ACTIVE:
            out.append(r["id"]); busy_repos.add(r["repo"])
        elif r["state"] in SPEC:                  # writing a spec or a plan doesn't touch the repo, so it doesn't hold the line
            out.append(r["id"])
    for r in c.execute("SELECT id, repo, after_id FROM factory_tickets WHERE archived IS NULL AND state='queued' ORDER BY id"):
        if r["repo"] not in busy_repos and not factory_flow.waiting(c, r):      # "after #N" waits for its parent's merge
            out.append(r["id"]); busy_repos.add(r["repo"])
    return out


async def tick(app):
    import factory_flow
    try:
        await factory_flow.sweep(app)             # builders stuck past their lock's timeout are released
    except Exception:
        pass
    with app["db"]() as c:
        ids = due(c)
    for tid in ids:
        if tid not in app["factory_busy"]:
            app["factory_busy"].add(tid)
            app["factory_tasks"].add(task := asyncio.create_task(advance(app, tid)))
            app.setdefault("factory_task_of", {})[tid] = task
            task.add_done_callback(app["factory_tasks"].discard)


async def loop(app):
    while True:
        try:
            if app["cfg"].get("hub_token"):
                await tick(app)
        except Exception:
            pass
        await asyncio.sleep(app["cfg"].get("factory_tick", 4))


# ---------------- Hari's buttons ----------------

def ask_confirm(app, tid, action):
    token = secrets.token_urlsafe(12)
    now = time.time()
    app["factory_confirm"] = {k: v for k, v in app["factory_confirm"].items() if v[2] > now}
    app["factory_confirm"][token] = (tid, action, now + CONFIRM_SECONDS)
    return token


def take_confirm(app, tid, action, token):
    v = app["factory_confirm"].pop(str(token or ""), None)
    if not v or v[0] != tid or v[1] != action or v[2] < time.time():
        raise FactoryError("That needs two taps. Tap the button again.")


async def merge(app, tid, token=None):
    with app["db"]() as c:
        t = row(c, tid)
    if t["state"] != "ready":
        raise FactoryError("Only a ticket that is ready to merge can be merged")
    import factory_flow
    if not token:
        await factory_flow.gate(app, t)           # built on the latest code? If not: catch up and recheck, or rebuild on a clash
        return {"confirm": ask_confirm(app, tid, "merge"), "message": f"Tap again to merge {t['branch']} into {t['repo']}. Nothing is pushed."}
    take_confirm(app, tid, "merge", token)
    try:
        out = await pc(app, "POST", where(t) + "merge", {**ident(t), "confirmed": True}, timeout=180)
    except Exception as e:
        if "didn't merge cleanly" in str(e):
            await factory_flow.rebuild(app, t, [], "It clashed with the latest code when you merged it.")
            raise FactoryError("It clashes with the latest code, so it's being rebuilt on top of it. Nothing was merged.")
        with app["db"]() as c:
            setstate(c, tid, "needs_you", str(e)[:300])
            record(c, tid, "needs_you", "Merge didn't happen: " + str(e)[:300])
        raise FactoryError(str(e)[:300])
    with app["db"]() as c:
        setstate(c, tid, "merged")
        record(c, tid, "merged", f"Merged by you into {out['into']} ({'fast-forward' if out.get('fast_forward') else 'merge commit'}, now at {out['sha']}). Not pushed.")
    await factory_flow.refresh_others(app, t)     # the other ready tickets catch up with this before their Merge is offered
    return {"merged": True, **out}


async def discard(app, tid, token=None):
    with app["db"]() as c:
        t = row(c, tid)
    if t["state"] in ACTIVE:
        raise FactoryError("Stop it first, then throw it away")
    if t["state"] in DONE:
        raise FactoryError("It's already finished")
    if not token:
        return {"confirm": ask_confirm(app, tid, "discard"), "message": "Tap again to throw away this ticket's branch and its work."}
    take_confirm(app, tid, "discard", token)
    if t["branch"]:
        await pc(app, "POST", where(t) + "discard", ident(t))
    with app["db"]() as c:
        setstate(c, tid, "thrown")
        record(c, tid, "thrown", "Thrown away by you. The branch and its copy are deleted.")
    return {"thrown": True}


async def stop(app, tid):
    with app["db"]() as c:
        t = row(c, tid)
    if t["state"] not in ACTIVE:
        raise FactoryError("It isn't working right now")
    runs = [t["run_id"]] + [r["run"] for r in json.loads(t["checks"] or "[]") if r.get("status") == "running"]
    for rid in filter(None, runs):
        try:
            await pc(app, "POST", f"/api/code/runs/{rid}/stop", {})
        except Exception:
            pass
    with app["db"]() as c:
        setstate(c, tid, "failed", "You stopped it.", run_id="")
        record(c, tid, "failed", "Stopped by you.")
    return {"ok": True}


def retry(c, tid):
    t = row(c, tid)
    if t["state"] not in ("failed", "needs_you"):
        raise FactoryError("Only a failed ticket or one that needs you can be tried again")
    import factory_flow
    setstate(c, tid, factory_flow.retry_state(t), round=0, run_id="", checks="[]", verdict="", recheck=0, after_id=0)
    record(c, tid, "queued", "Back in line, by you. It keeps the work done so far" + (" and the reviewer's notes." if t["notes"] != "[]" else "."))


def recheck(c, tid):
    t = row(c, tid)
    if t["state"] not in ("ready", "needs_you"):
        raise FactoryError("Checks can be run again on a ticket that's ready or waiting for you")
    if not t["branch"]:
        raise FactoryError("It hasn't been built yet")
    c.execute("UPDATE factory_tickets SET state='checking', why='', checks='[]', recheck=1, updated=? WHERE id=?", (time.time(), tid))
    record(c, tid, "check", "Running the checks again, by you.")


# ---------------- routes (factory.setup adds them; the logic stays here) ----------------

def _err(fn):
    async def wrapped(request):
        try:
            return web.json_response(await fn(request))
        except FactoryError as e:
            return web.json_response({"error": str(e)}, status=400)
    return wrapped


async def _body(request):
    return await request.json() if request.can_read_body else {}


def _tid(request):
    try:
        return int(request.match_info["id"])
    except ValueError:
        raise FactoryError("No such ticket")


async def api_list(request):
    repo = request.query.get("repo") or None
    with request.app["db"]() as c:
        return {"tickets": tickets(c, repo), "closed": tickets(c, repo, archived=True)[:20], "captain": captain(c), "rounds": MAX_ROUNDS}


async def api_checks(request):
    return await pc(request.app, "GET", f"/api/factory/repos/{request.query.get('repo') or ''}/checks")


async def api_add(request):
    b = await _body(request)
    label = ""
    if b.get("check"):
        allowed = (await pc(request.app, "GET", f"/api/factory/repos/{b.get('repo') or ''}/checks"))["checks"]
        ch = next((x for x in allowed if x["id"] == b["check"]), None)
        if not ch:
            raise FactoryError("That check isn't on the allowed list for this repo")
        label = ch["label"]
    with request.app["db"]() as c:
        import factory_crew
        crew = factory_crew.settings(c, str(b.get("repo") or ""))
        agent = str(b.get("agent") or (crew["builder"][6:] if crew["builder"].startswith("agent:") else "claude"))
        files = factory_crew.clean_list(b.get("files"))
        tid = add(c, b.get("repo"), b.get("title"), b.get("done_looks"), b.get("check") or "", label, agent)
        factory_crew.attach(c, tid, crew, files)
        import factory_flow
        factory_flow.on_add(c, tid, b)            # keep going until checks pass, "after #N", spec first
        out = public(c, row(c, tid))
    asyncio.create_task(tick(request.app))
    return {"ticket": out}


async def api_get(request):
    with request.app["db"]() as c:
        return {"ticket": public(c, row(c, _tid(request)))}


async def api_diff(request):
    with request.app["db"]() as c:
        t = row(c, _tid(request))
    if not t["base_sha"]:
        raise FactoryError("Nothing has been built yet")
    if t["state"] in DONE:
        raise FactoryError("This branch is gone now. See the repo's Changes page.")
    return await pc(request.app, "POST", where(t) + "diff", {**ident(t), "base": t["base_sha"]})


async def api_merge(request):
    return await merge(request.app, _tid(request), (await _body(request)).get("confirm"))


async def api_discard(request):
    return await discard(request.app, _tid(request), (await _body(request)).get("confirm"))


async def api_stop(request):
    return await stop(request.app, _tid(request))


async def api_retry(request):
    with request.app["db"]() as c:
        retry(c, _tid(request))
    return {"ok": True}


async def api_recheck(request):
    with request.app["db"]() as c:
        recheck(c, _tid(request))
    return {"ok": True}


async def api_close(request):
    with request.app["db"]() as c:
        return {"closed": archive(c, tid=_tid(request))}


async def api_close_repo(request):
    with request.app["db"]() as c:
        return {"closed": archive(c, repo=str((await _body(request)).get("repo") or ""))}


async def api_crew(request):
    import factory_crew
    repo = request.query.get("repo") or ""
    with request.app["db"]() as c:
        s = factory_crew.settings(c, repo)
    return {"settings": s, "choices": await factory_crew.choices(request.app), "modes": list(factory_crew.MODES)}


async def api_crew_save(request):
    import factory_crew
    b = await _body(request)
    with request.app["db"]() as c:
        return {"settings": factory_crew.save(c, str(b.get("repo") or ""), b.get("settings") or {})}


async def api_files(request):
    import factory_crew
    b = await _body(request)
    with request.app["db"]() as c:
        return {"files": factory_crew.set_files(c, _tid(request), b.get("files"))}


async def on_startup(app):
    app["factory_busy"], app["factory_tasks"], app["factory_confirm"] = set(), set(), {}
    app["factory_tab_locks"] = {}
    app["factory_loop"] = asyncio.create_task(loop(app))


async def on_cleanup(app):
    app["factory_loop"].cancel()
    for t in list(app["factory_tasks"]):
        t.cancel()


def setup(app, db):
    """Called once from app.make_app: tables, routes and the conveyor loop."""
    with db() as c:
        init(c)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    t = "/api/factory/tickets/{id}"
    app.add_routes([web.get("/api/factory", _err(api_list)), web.get("/api/factory/checks", _err(api_checks)),
                    web.post("/api/factory/tickets", _err(api_add)), web.get(t, _err(api_get)), web.get(t + "/diff", _err(api_diff)),
                    web.post(t + "/merge", _err(api_merge)), web.post(t + "/discard", _err(api_discard)), web.post(t + "/stop", _err(api_stop)),
                    web.post(t + "/retry", _err(api_retry)), web.post(t + "/recheck", _err(api_recheck)), web.post(t + "/close", _err(api_close)),
                    web.post("/api/factory/close", _err(api_close_repo)), web.get("/api/factory/crew", _err(api_crew)),
                    web.post("/api/factory/crew", _err(api_crew_save)), web.post(t + "/files", _err(api_files))])
    import factory_flow
    app.add_routes(factory_flow.routes())
