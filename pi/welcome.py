# Welcome: Coco learns when help is welcome, by plain counting (the idea is from thunlp/ProactiveAgent, minus the model).
#
# Every proactive thing Coco shows (a Lookout alert, a pattern offer, a what-next question, the tray, the idea of the day)
# ends one of four ways: acted on, opened, dismissed, or ignored (it expired unseen). Each outcome is stored with the
# hour of day and whether Hari was in a focus session.
#
# The score of a kind is a smoothed rate: a Beta prior (worth 4 samples at 50%) so two samples never decide anything,
# with old outcomes counting less (half as much after 21 days). There is also a score per kind and time of day
# (morning, afternoon, evening, night) and per kind while focusing.
#
# should_show(kind, context) -> ("yes" | "later", reason). "later" means: hold it for the daily digest, don't interrupt.
# Urgent things are never held (a failed turn-in, something due within 24 hours, a Lookout "urgent" alert).
# Hari can override any kind: "always show" or "never interrupt" (still in the digest), or reset what was learned.
#
# Anything going wrong in here must never stop an alert: gate_alerts() fails open.

import datetime
import json
import time

DAY = 86400
HALF_LIFE = 21 * DAY
PRIOR = 4.0                     # the prior is worth this many outcomes
VALUE = {"acted": 1.0, "opened": 0.6, "ignored": 0.25, "dismissed": 0.0}
OUTCOMES = tuple(VALUE)
HOLD_BELOW = 0.3                # a time slot scoring under this gets held for the digest
FOCUS_HOLD_BELOW = 0.4
MIN_SAMPLES = 3.0               # until this much (decayed) evidence exists, it always shows
URGENT_KINDS = {"lookout.submit", "lookout.soon", "lookout.late", "lookout.going"}
SLOTS = (("morning", 5, 12), ("afternoon", 12, 17), ("evening", 17, 22), ("night", 22, 29))
FAMILY_WORDS = {"lookout": "Lookout alerts", "pattern": "Pattern offers", "whatnext": "What-next questions", "tray": "Work-ahead tray",
                "ideaday": "Idea of the day", "workspace": "Offers to open your tabs", "lighter": "Lighter-day suggestions"}


def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS welcome_events (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, key TEXT NOT NULL, outcome TEXT NOT NULL,"
              " hour INTEGER, focus INTEGER DEFAULT 0, context TEXT DEFAULT '{}', ts REAL, UNIQUE (kind, key))")
    c.execute("CREATE TABLE IF NOT EXISTS welcome_overrides (kind TEXT PRIMARY KEY, mode TEXT, at REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS welcome_held (id INTEGER PRIMARY KEY, kind TEXT, key TEXT, title TEXT, reason TEXT, ts REAL, seen INTEGER DEFAULT 0, UNIQUE (kind, key))")
    c.execute("CREATE TABLE IF NOT EXISTS welcome_state (key TEXT PRIMARY KEY, value TEXT)")


def slot_of(hour):
    h = int(hour) % 24
    h = h + 24 if h < 5 else h
    return next(name for name, a, b in SLOTS if a <= h < b)


def family(kind):
    return str(kind).split(".", 1)[0]


def kind_words(kind):
    fam, _, rest = str(kind).partition(".")
    if fam == "lookout" and rest:
        try:
            import watcher
            return "Lookout: " + watcher.KIND_WORDS.get(rest, rest)
        except Exception:
            return "Lookout: " + rest
    return FAMILY_WORDS.get(fam, fam) + (f": {rest}" if rest else "")


# ---------------- focus ----------------

def set_focus(c, minutes, now=None):
    """The focus timer tells us it started (minutes > 0) or stopped (0)."""
    now = now or time.time()
    span = {"from": now, "until": now + max(0, min(int(minutes or 0), 240)) * 60}
    c.execute("INSERT OR REPLACE INTO welcome_state (key, value) VALUES ('focus', ?)", (json.dumps(span),))


def in_focus(c, ts=None):
    """Was Hari in a focus session at this moment? A running timer, a finished one that covered it, or an NFC session."""
    ts = ts or time.time()
    try:
        r = c.execute("SELECT value FROM welcome_state WHERE key = 'focus'").fetchone()
        span = json.loads(r[0]) if r else {}
        if span and span["from"] <= ts < span["until"]:
            return True
    except Exception:
        pass
    for sql in ("SELECT 1 FROM focus_log WHERE at >= ? AND at - mins * 60 <= ? LIMIT 1",           # at = when the timer finished
                "SELECT 1 FROM nfc_sessions WHERE start <= ? AND (stop IS NULL OR stop >= ?) LIMIT 1"):
        try:
            if c.execute(sql, (ts, ts)).fetchone():
                return True
        except Exception:
            continue
    return False


# ---------------- recording ----------------

def record(c, kind, key, outcome, context=None, now=None):
    """Note what happened to one proactive thing. An 'acted' outcome is final; otherwise the latest outcome counts.
    context may carry hour, focus, shown_at. -> True if stored."""
    kind, key = str(kind or "")[:80], str(key or "")[:200]
    if not kind or not key or outcome not in VALUE:
        return False
    now = now or time.time()
    ctx = dict(context or {})
    at = float(ctx.get("shown_at") or now)
    hour = int(ctx["hour"]) if str(ctx.get("hour", "")).isdigit() else datetime.datetime.fromtimestamp(at).hour
    focus = ctx["focus"] if isinstance(ctx.get("focus"), bool) else in_focus(c, at)
    old = c.execute("SELECT outcome FROM welcome_events WHERE kind = ? AND key = ?", (kind, key)).fetchone()
    if old and old[0] == "acted":
        return False
    safe = {k: v for k, v in ctx.items() if k in ("urgent", "due_in_hours", "shown_at", "source") and isinstance(v, (int, float, str, bool))}
    c.execute("INSERT OR REPLACE INTO welcome_events (kind, key, outcome, hour, focus, context, ts) VALUES (?,?,?,?,?,?,?)",
              (kind, key, outcome, hour, 1 if focus else 0, json.dumps(safe), now))
    return True


def reset(c, kind):
    c.execute("DELETE FROM welcome_events WHERE kind = ?", (kind,))
    c.execute("DELETE FROM welcome_overrides WHERE kind = ?", (kind,))


def set_override(c, kind, mode, now=None):
    if mode in ("", "auto", None):
        c.execute("DELETE FROM welcome_overrides WHERE kind = ?", (kind,))
    elif mode in ("always", "never"):
        c.execute("INSERT OR REPLACE INTO welcome_overrides (kind, mode, at) VALUES (?,?,?)", (kind, mode, now or time.time()))
    else:
        raise ValueError("unknown setting")


def override(c, kind):
    r = c.execute("SELECT mode FROM welcome_overrides WHERE kind = ?", (kind,)).fetchone()
    return r[0] if r else ""


# ---------------- scoring ----------------

def _rows(c, kind=None):
    if kind is None:
        return c.execute("SELECT kind, outcome, hour, focus, ts FROM welcome_events").fetchall()
    return c.execute("SELECT kind, outcome, hour, focus, ts FROM welcome_events WHERE kind = ? OR kind LIKE ?", (kind, kind + ".%")).fetchall()


def rate(rows, now=None, prior_mean=0.5, prior=PRIOR):
    """Smoothed, decayed rate. -> (score 0..1, evidence count after decay, raw count)."""
    now = now or time.time()
    s = w = 0.0
    for r in rows:
        weight = 0.5 ** (max(0.0, now - r[4]) / HALF_LIFE)
        s += weight * VALUE.get(r[1], 0.0)
        w += weight
    return (prior * prior_mean + s) / (prior + w), w, len(rows)


def score(c, kind, now=None, slot=None, focus=None):
    """The kind's score, using its family as the prior; narrowed to a time slot and/or focus when given."""
    now = now or time.time()
    fam = family(kind)
    fam_score = rate(_rows(c, fam), now)[0] if fam != kind else 0.5
    rows = [r for r in c.execute("SELECT kind, outcome, hour, focus, ts FROM welcome_events WHERE kind = ?", (kind,)).fetchall()] if fam != kind else _rows(c, fam)
    base = rate(rows, now, fam_score)
    if slot is None and focus is None:
        return base
    narrow = [r for r in rows if (slot is None or slot_of(r[2] or 0) == slot) and (focus is None or bool(r[3]) == focus)]
    return rate(narrow, now, base[0])


def urgent(kind, context):
    ctx = context or {}
    if ctx.get("urgent") or ctx.get("level") == "urgent" or kind in URGENT_KINDS:
        return True
    try:
        return ctx.get("due_in_hours") is not None and float(ctx["due_in_hours"]) <= 24
    except (TypeError, ValueError):
        return False


def should_show(c, kind, context=None, now=None):
    """-> ("yes" | "later", plain reason). "later" = hold it for the daily digest instead of interrupting."""
    now = now or time.time()
    ctx = context or {}
    if urgent(kind, ctx):
        return "yes", "It's urgent, so it always shows."
    mode = override(c, kind) or override(c, family(kind))
    if mode == "always":
        return "yes", "You chose: always show these."
    if mode == "never":
        return "later", "You chose: never interrupt for these (they wait for the daily digest)."
    hour = int(ctx["hour"]) if str(ctx.get("hour", "")).isdigit() else datetime.datetime.fromtimestamp(now).hour
    focus = ctx["focus"] if isinstance(ctx.get("focus"), bool) else in_focus(c, now)
    overall, n, _ = score(c, kind, now)
    if n < MIN_SAMPLES:
        return "yes", "Still learning: not enough answers yet to hold these back."
    if focus:
        f, fn, _ = score(c, kind, now, focus=True)
        if fn >= 2 and f < FOCUS_HOLD_BELOW:
            return "later", f"During focus sessions these helped only {round(f * 100)}% of the time, so it waits."
    slot = slot_of(hour)
    s, sn, _ = score(c, kind, now, slot=slot)
    if s < HOLD_BELOW:
        return "later", f"In the {slot} these helped only {round(s * 100)}% of the time, so it waits for the digest."
    return "yes", f"These help about {round(overall * 100)}% of the time."


def best_time(c, kind, now=None):
    """The time of day this kind is most welcome, or None until there's enough to say."""
    best = None
    for name, _, _ in SLOTS:
        s, n, _ = score(c, kind, now, slot=name)
        if n >= 2 and (best is None or s > best[1]):
            best = (name, s)
    return best[0] if best else None


# ---------------- the digest ----------------

def hold(c, kind, key, title, reason, now=None):
    c.execute("INSERT OR IGNORE INTO welcome_held (kind, key, title, reason, ts) VALUES (?,?,?,?,?)", (kind, str(key)[:200], str(title or "")[:200], reason[:200], now or time.time()))


def digest(c, now=None, mark=False):
    """What was held back so it wouldn't interrupt, newest first (last 2 days)."""
    now = now or time.time()
    rows = [dict(r) for r in c.execute("SELECT * FROM welcome_held WHERE seen = 0 AND ts > ? ORDER BY ts DESC LIMIT 20", (now - 2 * DAY,))]
    if mark and rows:
        c.execute("UPDATE welcome_held SET seen = 1 WHERE id IN (%s)" % ",".join(str(r["id"]) for r in rows))
    c.execute("DELETE FROM welcome_held WHERE ts < ?", (now - 14 * DAY,))
    return rows


# ---------------- Lookout's hook ----------------

def gate_alerts(db, alerts, now=None):
    """Lookout calls this with the alerts it's about to buzz for. -> the ones that should interrupt now.
    The rest stay on the Lookout list as usual (nothing is hidden) and are noted for the digest.
    Fails open: any problem in here returns the list unchanged."""
    try:
        now = now or time.time()
        keep = []
        with db() as c:
            init(c)
            for a in alerts:
                kind = "lookout." + str(a.get("kind") or "")
                ans, why = should_show(c, kind, {"level": a.get("level")}, now)
                if ans == "yes":
                    keep.append(a)
                else:
                    hold(c, kind, a.get("key") or a.get("id"), a.get("title"), why, now)
        return keep
    except Exception:
        return alerts


# ---------------- learning from what's already saved (no hooks needed) ----------------

def harvest(c, now=None):
    """Read outcomes from the tables other parts already keep: Lookout alerts, pattern answers, what-next answers. -> how many new."""
    now = now or time.time()
    n = 0
    try:
        mutes = {r[0]: r[1] for r in c.execute("SELECT kind, at FROM alert_mutes")}
        for r in c.execute("SELECT id, key, kind, level, state, snooze, popped, created FROM alerts WHERE created > ?", (now - 30 * DAY,)).fetchall():
            kind, ctx = "lookout." + r["kind"], {"shown_at": r["created"], "level": r["level"]}
            if r["state"] == "done":
                out = "dismissed" if r["kind"] in mutes and mutes[r["kind"]] >= r["created"] else "acted"
            elif r["state"] == "new" and r["snooze"] and r["snooze"] > r["created"]:
                out = "opened"
            elif r["state"] == "new" and not r["popped"] and r["created"] < now - 2 * DAY:
                out = "ignored"
            else:
                continue
            if _changed(c, kind, r["key"], out):
                n += record(c, kind, r["key"], out, ctx, now)
    except Exception:
        pass
    try:
        for r in c.execute("SELECT pid, answer, ts FROM pattern_feedback").fetchall():
            if _changed(c, "pattern", r["pid"], "dismissed"):
                n += record(c, "pattern", r["pid"], "dismissed", {"shown_at": r["ts"]}, now)
    except Exception:
        pass
    try:
        for r in c.execute("SELECT key, answer, at FROM next_answers").fetchall():
            out = {"done": "acted", "connect": "acted", "text": "acted", "later": "opened", "never": "dismissed"}.get(r["answer"])
            if out and _changed(c, "whatnext", r["key"], out):
                n += record(c, "whatnext", r["key"], out, {"shown_at": r["at"]}, now)
    except Exception:
        pass
    return n


def _changed(c, kind, key, outcome):
    r = c.execute("SELECT outcome FROM welcome_events WHERE kind = ? AND key = ?", (kind, str(key)[:200])).fetchone()
    return not r or (r[0] != outcome and r[0] != "acted")


# ---------------- the "What I've learned about interrupting you" screen ----------------

def overview(c, now=None):
    now = now or time.time()
    kinds = sorted({r[0] for r in c.execute("SELECT kind FROM welcome_events")} | {r[0] for r in c.execute("SELECT kind FROM welcome_overrides")})
    out = []
    for k in kinds:
        s, n, raw = score(c, k, now)
        counts = {o: 0 for o in OUTCOMES}
        for r in c.execute("SELECT outcome FROM welcome_events WHERE kind = ?", (k,)):
            counts[r[0]] = counts.get(r[0], 0) + 1
        ans, why = should_show(c, k, {}, now)
        mode = override(c, k)
        out.append({"kind": k, "words": kind_words(k), "score": round(s, 2), "helped": round(s * 100), "samples": raw, "counts": counts,
                    "best_time": best_time(c, k, now), "now": ans, "why": why, "mode": mode or "auto",
                    "behaviour": "Always shows" if mode == "always" else "Never interrupts (digest only)" if mode == "never"
                    else "Still learning" if n < MIN_SAMPLES else "Shows now" if ans == "yes" else "Waits for the digest right now"})
    return {"kinds": out, "held": digest(c, now), "rules": {"prior": PRIOR, "half_life_days": HALF_LIFE // DAY, "hold_below": HOLD_BELOW, "min": MIN_SAMPLES}}
